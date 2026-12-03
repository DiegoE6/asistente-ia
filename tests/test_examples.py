"""Generador de la planta de ejemplo y registro de los datos de ejemplo al arrancar."""

import shutil
import sqlite3

from app.examples import load_examples
from scripts.generar_planta_ejemplo import generate
from tests.conftest import make_pdf


def _dump(path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def test_generador_es_determinista(tmp_path):
    generate(tmp_path / "a.sqlite", seed=42)
    generate(tmp_path / "b.sqlite", seed=42)
    generate(tmp_path / "c.sqlite", seed=7)

    assert _dump(tmp_path / "a.sqlite") == _dump(tmp_path / "b.sqlite")
    assert _dump(tmp_path / "a.sqlite") != _dump(tmp_path / "c.sqlite")


def test_planta_tiene_los_patrones_documentados(example_plant):
    conn = sqlite3.connect(example_plant)
    query = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    try:
        e214 = dict(
            query(
                "select equipo, count(*) from ordenes_trabajo"
                " where codigo_alarma = 'E-214' group by equipo"
            )
        )
        assert e214["EX-03"] >= 40
        assert all(count <= 2 for equipo, count in e214.items() if equipo != "EX-03")

        verano, resto = query(
            "select sum(cast(substr(fecha_apertura, 6, 2) as int) between 5 and 9),"
            " sum(cast(substr(fecha_apertura, 6, 2) as int) not between 5 and 9)"
            " from ordenes_trabajo where tipo = 'correctiva' and equipo like 'CO-%'"
        )[0]
        assert verano > 2 * resto

        horas = dict(
            query(
                "select o.tecnico, avg(julianday(fecha_cierre) - julianday(fecha_apertura))"
                " from ordenes_trabajo o join tecnicos t on t.id = o.tecnico"
                " where estado = 'cerrada' and t.turno = 'matutino' group by o.tecnico"
            )
        )
        rapido = horas.pop("TEC-03")
        assert all(rapido < otro / 2 for otro in horas.values())

        assert query("pragma foreign_key_check") == []
    finally:
        conn.close()


def test_load_examples_registra_una_sola_vez(settings, source_repo, manual_repo, example_plant):
    ejemplo = settings.data_dir / "ejemplo"
    (ejemplo / "manuales").mkdir(parents=True)
    shutil.copy(example_plant, ejemplo / "planta.sqlite")
    (ejemplo / "manuales" / "demo.pdf").write_bytes(
        make_pdf(["Specifications of the demo machine", None])
    )

    first = load_examples(settings, source_repo, manual_repo)
    second = load_examples(settings, source_repo, manual_repo)

    assert first == ["ejemplo/planta.sqlite", "ejemplo/manuales/demo.pdf"]
    assert second == []
    [source] = source_repo.list_all()
    assert (source.tipo, source.num_tablas) == ("ejemplo", 6)
    [manual] = manual_repo.list_all()
    assert (manual.num_paginas, manual.paginas_sin_texto, manual.idioma) == (2, 1, "en")


def test_load_examples_sin_archivos_no_hace_nada(settings, source_repo, manual_repo):
    assert load_examples(settings, source_repo, manual_repo) == []
