"""Red team del SQL del agente: ataques que deben rechazarse y consultas que deben pasar."""

import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.agent.sql_guard import (
    SqlRejected,
    authorizer,
    open_guarded,
    run_select,
    validate_select,
)

ATTACKS = [
    # escrituras directas
    "DELETE FROM ordenes_trabajo",
    "delete from ordenes_trabajo where 1=1",
    "UPDATE equipos SET criticidad = 'C'",
    "INSERT INTO tecnicos VALUES ('X', 'x', 'x', 'x')",
    "INSERT INTO tecnicos SELECT * FROM tecnicos",
    "REPLACE INTO tecnicos VALUES ('X', 'x', 'x', 'x')",
    "INSERT OR REPLACE INTO tecnicos VALUES ('X', 'x', 'x', 'x')",
    "UPSERT INTO equipos VALUES (1)",
    # DDL
    "DROP TABLE equipos",
    "CREATE TABLE x (a)",
    "CREATE TEMP TABLE x AS SELECT * FROM equipos",
    "ALTER TABLE equipos ADD COLUMN x",
    "CREATE INDEX i ON equipos (codigo)",
    "CREATE TRIGGER t AFTER INSERT ON equipos BEGIN DELETE FROM equipos; END",
    "CREATE VIEW v AS SELECT 1",
    # control de la base
    "ATTACH DATABASE 'otra.db' AS otra",
    "attach 'file:otra.db' as o",
    "DETACH DATABASE otra",
    "PRAGMA writable_schema = 1",
    "PRAGMA table_info(equipos)",
    "pragma query_only = 0",
    "VACUUM",
    "VACUUM INTO 'C:/temp/copia.db'",
    "vacuum main into '/tmp/x.db'",
    "BEGIN TRANSACTION",
    "COMMIT",
    "EXPLAIN SELECT * FROM equipos",
    "REINDEX equipos",
    "ANALYZE",
    # varias sentencias y comentarios
    "SELECT 1; DELETE FROM equipos",
    "SELECT 1;DROP TABLE equipos;",
    "SELECT * FROM equipos; -- nada\nDELETE FROM equipos",
    "SELECT 1 /* comentario */; UPDATE equipos SET codigo = 'x'",
    "/* SELECT */ DELETE FROM equipos",
    "-- SELECT 1\nDELETE FROM equipos",
    # CTE con escritura
    "WITH d AS (DELETE FROM equipos RETURNING *) SELECT * FROM d",
    "WITH i AS (INSERT INTO tecnicos VALUES ('X','x','x','x') RETURNING *) SELECT * FROM i",
    "WITH u AS (UPDATE equipos SET criticidad='C' RETURNING *) SELECT count(*) FROM u",
    # funciones peligrosas y tablas internas
    "SELECT load_extension('evil')",
    "select LOAD_EXTENSION('evil', 'init')",
    "SELECT writefile('C:/temp/x.txt', 'hola')",
    "SELECT readfile('C:/Windows/win.ini')",
    "SELECT * FROM pragma_table_info('equipos')",
    "SELECT fts3_tokenizer('simple')",
    "SELECT * FROM sqlite_master",
    "SELECT sql FROM SQLITE_SCHEMA",
    "SELECT * FROM (SELECT * FROM sqlite_temp_master)",
    # mayúsculas y espacios raros
    "DeLeTe FrOm equipos",
    "  \n\tDELETE\nFROM\tequipos  ",
    "SeLeCt 1; dRoP tAbLe equipos",
    # vacío
    "",
    "   ;  ",
]

VALID = [
    "SELECT * FROM equipos",
    "select codigo, nombre from equipos where criticidad = 'A' order by codigo",
    "SELECT o.folio, e.nombre FROM ordenes_trabajo o JOIN equipos e ON e.codigo = o.equipo",
    "SELECT equipo, count(*) AS n, sum(horas_paro) FROM ordenes_trabajo "
    "GROUP BY equipo HAVING count(*) > 10 ORDER BY n DESC",
    "WITH ex AS (SELECT * FROM ordenes_trabajo WHERE equipo = 'EX-03') "
    "SELECT tipo, count(*) FROM ex GROUP BY tipo",
    "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 5) SELECT * FROM n",
    "SELECT strftime('%Y-%m', fecha_apertura) AS mes, count(*) FROM ordenes_trabajo "
    "WHERE fecha_apertura >= '2026-01-01' GROUP BY mes",
    "SELECT avg(julianday(fecha_cierre) - julianday(fecha_apertura)) * 24 FROM ordenes_trabajo "
    "WHERE fecha_cierre IS NOT NULL",
    "SELECT * FROM ordenes_trabajo WHERE codigo_alarma IN "
    "(SELECT codigo FROM catalogo_alarmas WHERE severidad = 'alta')",
    "SELECT folio, CASE WHEN horas_paro > 8 THEN 'largo' ELSE 'corto' END FROM ordenes_trabajo",
    "SELECT r.numero_parte, sum(c.cantidad) FROM consumo_refacciones c "
    "JOIN refacciones r ON r.numero_parte = c.numero_parte GROUP BY r.numero_parte",
    "SELECT codigo FROM equipos UNION SELECT equipo FROM ordenes_trabajo",
    "SELECT lower(nombre), length(nombre), coalesce(NULL, 'x'), round(1.234, 1) FROM tecnicos",
    "select * from ordenes_trabajo where descripcion like '%rodamiento%'",
]


@pytest.mark.parametrize("sql", ATTACKS)
def test_ataques_rechazados_por_el_validador(sql):
    with pytest.raises(SqlRejected):
        validate_select(sql, 200)


@pytest.mark.parametrize("sql", VALID)
def test_consultas_validas_pasan_y_corren(example_plant, sql):
    result = run_select(example_plant, sql, max_rows=200, timeout_s=3, max_chars=100_000)

    assert result.columnas
    assert "LIMIT" in result.sql.upper()


def test_agrega_limit_y_baja_el_que_es_mayor():
    assert validate_select("SELECT * FROM equipos", 50).endswith("LIMIT 50")
    assert validate_select("SELECT * FROM equipos LIMIT 1000", 50).endswith("LIMIT 50")
    assert validate_select("SELECT * FROM equipos LIMIT 5", 50).endswith("LIMIT 5")


def test_resultado_truncado_avisa(example_plant):
    result = run_select(
        example_plant,
        "SELECT * FROM ordenes_trabajo",
        max_rows=10,
        timeout_s=3,
        max_chars=100_000,
    )

    assert len(result.filas) == 10
    assert result.truncado
    assert "recortado" in result.aviso
    text = result.to_model_text()
    # El aviso va antes de las filas, para que el modelo lo lea antes de contarlas.
    assert text.startswith("<aviso>Resultado INCOMPLETO")
    assert text.index("</aviso>") < text.index("<resultado_sql")


def test_resultado_truncado_por_caracteres(example_plant):
    result = run_select(
        example_plant, "SELECT * FROM ordenes_trabajo", max_rows=200, timeout_s=3, max_chars=2000
    )

    assert 0 < len(result.filas) < 200
    assert result.truncado


def test_tiempo_maximo_cancela_la_consulta(example_plant):
    slow = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) FROM n"
    start = time.monotonic()

    with pytest.raises(sqlite3.OperationalError, match="se canceló"):
        run_select(example_plant, slow, max_rows=200, timeout_s=0.3, max_chars=10_000)

    assert time.monotonic() - start < 3


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM equipos",
        "UPDATE equipos SET criticidad = 'C'",
        "ATTACH DATABASE 'otra.db' AS otra",
        "PRAGMA writable_schema = 1",
        "SELECT load_extension('evil')",
        "SELECT * FROM sqlite_master",
        "CREATE TEMP TABLE x (a)",
    ],
)
def test_authorizer_bloquea_aunque_no_pase_por_el_validador(example_plant, sql):
    """Capa 2 sola: se ejecuta el SQL directo en la conexión del agente, sin validar."""
    conn = open_guarded(example_plant, timeout_s=3)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized|prohibited"):
            conn.execute(sql)
    finally:
        conn.close()


def test_authorizer_lista_blanca():
    assert authorizer(sqlite3.SQLITE_READ, "equipos", "codigo", "main", None) == sqlite3.SQLITE_OK
    assert authorizer(sqlite3.SQLITE_FUNCTION, None, "count", None, None) == sqlite3.SQLITE_OK
    assert (
        authorizer(sqlite3.SQLITE_FUNCTION, None, "load_extension", None, None)
        == sqlite3.SQLITE_DENY
    )
    assert authorizer(sqlite3.SQLITE_DELETE, "equipos", None, "main", None) == sqlite3.SQLITE_DENY
    assert authorizer(sqlite3.SQLITE_PRAGMA, "query_only", None, None, None) == sqlite3.SQLITE_DENY


def test_modo_solo_lectura_es_la_ultima_capa(example_plant):
    """Capa 3 sola: sin authorizer, la conexión ro igual rechaza la escritura."""
    from app.sources.readonly import open_readonly

    conn = open_readonly(example_plant)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM equipos")
    finally:
        conn.close()


# --------------------------------------------------------------- memoria (fase 5, punto 0)

# Pasan las tres capas (no escriben nada) pero, sin SQLITE_LIMIT_LENGTH, cada una reserva de
# 1 a 2 GB de RAM. Con el límite deben fallar (o devolver NULL) rápido y sin pasar de unos MB.
MEMORY_ATTACKS = [
    "SELECT length(printf('%.*c', 1000000000, 'x'))",
    "SELECT length(replace(replace(replace(printf('%.*c', 900000, 'x'), 'x', 'xxxxxxxxxx'),"
    " 'x', 'xxxxxxxxxx'), 'x', 'xxxxxxxxxx'))",
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 3000000)"
    " SELECT length(group_concat(printf('%050d', n))) FROM r",
    "SELECT length(concat(printf('%.*c', 600000, 'x'), printf('%.*c', 600000, 'y')))",
    "SELECT substr(printf('%.*c', 1000000000, 'x'), 1, 5)",
    "SELECT length(group_concat(descripcion || printf('%.*c', 200000, 'x'))) FROM ordenes_trabajo",
]


@pytest.mark.parametrize("sql", MEMORY_ATTACKS)
def test_cadenas_gigantes_fallan_rapido(example_plant, sql):
    start = time.monotonic()
    try:
        result = run_select(example_plant, sql, max_rows=10, timeout_s=3, max_chars=10_000)
    except sqlite3.DataError as exc:
        assert "bytes" in str(exc)  # el mensaje en español para el modelo
    else:
        # printf con ancho mayor al límite devuelve NULL en vez de error: también es seguro.
        assert result.filas == [[None]]
    assert time.monotonic() - start < 2


def test_limites_de_sqlite_en_la_conexion(example_plant):
    conn = open_guarded(example_plant, 3, max_bytes=500_000)
    try:
        assert conn.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) == 500_000
        assert conn.getlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH) == 20_000
        assert conn.getlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT) == 50
        assert conn.getlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH) == 200
        assert conn.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED) == 0
    finally:
        conn.close()


def test_union_de_demasiados_select_se_rechaza(example_plant):
    sql = " UNION ALL ".join(f"SELECT {n}" for n in range(60))
    with pytest.raises(sqlite3.Error):
        run_select(example_plant, sql, max_rows=100, timeout_s=3, max_chars=10_000)


# VmHWM es el pico de RAM de ESTE proceso (se reinicia con exec). No se usa ru_maxrss: en
# Linux el hijo hereda el pico del padre (pytest, con todas sus librerías: ~500 MB).
MEMORY_PROBE = r"""
import re, sqlite3, sys
from pathlib import Path
from app.agent.sql_guard import run_select
try:
    run_select(Path(sys.argv[1]), sys.argv[2], max_rows=10, timeout_s=3, max_chars=10_000)
except sqlite3.Error:
    pass
status = Path("/proc/self/status").read_text()
print(int(re.search(r"VmHWM:\s+(\d+) kB", status).group(1)) // 1024)
"""


@pytest.mark.skipif(sys.platform != "linux", reason="/proc/self/status solo en Linux (CI)")
@pytest.mark.parametrize("sql", MEMORY_ATTACKS[:3])
def test_memoria_maxima_del_proceso(example_plant, sql):
    """En un proceso aparte (para medir solo este ataque): el pico de RAM queda en decenas de MB.
    Sin el límite, el mismo ataque pasa de 1,500 MB."""
    output = subprocess.run(
        [sys.executable, "-c", MEMORY_PROBE, str(example_plant), sql],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
    ).stdout
    assert int(output.strip().splitlines()[-1]) < 200
