"""Normalización de nombres de tablas y columnas."""

from app.sources.naming import to_snake_case, unique_names


def test_nombres_en_snake_case():
    assert to_snake_case("Fecha de Apertura") == "fecha_de_apertura"
    assert to_snake_case("HorasParo") == "horas_paro"
    assert to_snake_case("Año / Mes") == "ano_mes"
    assert to_snake_case("2025 ventas") == "c_2025_ventas"
    assert unique_names(["", "Equipo", "equipo"], "columna") == ["columna_1", "equipo", "equipo_2"]
