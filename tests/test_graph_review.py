"""revision_salida sin grafo: fuente (nivel 1) y números verificables (nivel 2)."""

import pytest

from app.graph.review import number_forms, review

SQL = '<resultado_sql filas=1>\n{"columnas": ["n"], "filas": [[26]]}\n</resultado_sql>'
MANUAL = "Grease: EP2, 35 g every 2000 h. Alarm at 7.1 mm/s RMS, trip at 11.0 mm/s. Oil 0.8 bar."


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("2,000", "2000"),
        ("2.000", "2000"),
        ("0,8", "0.8"),
        ("11.0", "11"),
        ("03", "3"),
        ("7.10", "7.1"),
    ],
)
def test_formas_de_un_numero(token, expected):
    assert expected in number_forms(token)


def test_numeros_de_la_evidencia_se_verifican():
    answer = "Hubo 26 correctivas. Engrasa con 35 g cada 2,000 h; alarma a 7.1 mm/s y 0,8 bar."
    result = review(answer, [SQL, MANUAL], has_citations=True, has_sql=True)
    assert result["numeros_no_verificados"] == []
    assert result["numeros_verificados"] == result["numeros_revisados"] == 5
    assert result["advertencias"] == []


def test_numero_inventado_se_reporta():
    result = review("Hubo 27 correctivas y 26 preventivas.", [SQL], True, True)
    assert result["numeros_no_verificados"] == ["27"]
    assert result["numeros_verificados"] == 1
    assert "27" in result["advertencias"][0]


def test_ignora_pasos_citas_ids_y_enteros_chicos():
    answer = (
        "1. Aplica LOTO [1]\n2. Revisa 3 veces el rodamiento [2]\n"
        "Orden 3d14351b-790f-4967-b896-5b207a687c1e creada."
    )
    result = review(answer, [], has_citations=True, has_sql=False)
    assert result["numeros_revisados"] == 0
    assert result["advertencias"] == []


def test_datos_concretos_sin_fuente():
    result = review("Revisa la alarma E-214.", [], has_citations=False, has_sql=False)
    assert result["datos_concretos"] is True and result["con_fuente"] is False
    assert "sin cita" in result["advertencias"][0]


def test_respuesta_sin_datos_no_avisa():
    result = review("¡Hola! ¿En qué equipo te ayudo?", [], False, False)
    assert result["datos_concretos"] is False and result["advertencias"] == []


def test_orden_resuelta_cuenta_como_fuente():
    answer = "Queda la orden para EX-03 por la alarma E-214, prioridad alta."
    result = review(answer, [answer], has_citations=False, has_sql=False, has_resolved_order=True)
    assert result["con_fuente"] is True and result["advertencias"] == []
