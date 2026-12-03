"""La conexión de solo lectura no deja escribir nada, sin importar el SQL."""

import sqlite3

import pytest

from app.sources.readonly import open_readonly

WRITES = [
    "insert into equipos (codigo, nombre, tipo, marca, modelo, linea, area, fecha_instalacion,"
    " criticidad) values ('X-1', 'x', 'x', 'x', 'x', 'x', 'x', '2025-01-01', 'A')",
    "update ordenes_trabajo set horas_paro = 0",
    "delete from refacciones",
    "drop table tecnicos",
    "create table intruso (id integer)",
]


@pytest.mark.parametrize("sql", WRITES)
def test_solo_lectura_rechaza_escrituras(example_plant, sql):
    conn = open_readonly(example_plant)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute(sql)
    finally:
        conn.close()


def test_solo_lectura_permite_select(example_plant):
    conn = open_readonly(example_plant)
    try:
        assert conn.execute("select count(*) from equipos").fetchone()[0] == 15
    finally:
        conn.close()


def test_solo_lectura_no_crea_archivos(tmp_path):
    missing = tmp_path / "no_existe.sqlite"

    with pytest.raises(sqlite3.OperationalError):
        open_readonly(missing)
    assert not missing.exists()
