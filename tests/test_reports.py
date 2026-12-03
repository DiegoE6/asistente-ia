"""Pruebas de /v1/reportes/estructurar (salida estructurada) con el cliente falso."""

import json

import anthropic
import pytest

from app.llm.reports import mentioned_in
from tests.fake_llm import api_error, make_message

TEXTO = "la EX-03 empezó a vibrar fuerte y se botó con E-214 a las 3am, olía a quemado"


def report_json(**overrides) -> str:
    data = {
        "equipo_codigo": "EX-03",
        "codigo_alarma": "E-214",
        "sintomas": ["vibración fuerte", "paro por alarma", "olor a quemado"],
        "severidad": "critica",
        "categoria": "mecanica",
        "requiere_paro": True,
        "resumen": "La EX-03 se detuvo con E-214 por vibración fuerte y olor a quemado.",
    }
    return json.dumps({**data, **overrides})


def test_reporte_valido(client, llm):
    llm.messages.responses.append(make_message(report_json(), input_tokens=900, output_tokens=150))

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 200
    body = response.json()
    assert body["reporte"]["equipo_codigo"] == "EX-03"
    assert body["reporte"]["severidad"] == "critica"
    assert body["advertencias"] == []
    assert body["prompt_version"] == "reporte_falla_v1"
    assert body["uso"]["tokens_entrada"] == 900
    # Se pidió salida estructurada con el esquema del modelo Pydantic.
    output_config = llm.messages.calls[0]["output_config"]
    assert output_config["format"]["type"] == "json_schema"
    assert "requiere_paro" in output_config["format"]["schema"]["required"]


def test_campos_no_mencionados_quedan_en_null(client, llm):
    llm.messages.responses.append(
        make_message(report_json(equipo_codigo=None, codigo_alarma=None, requiere_paro=None))
    )

    body = client.post("/v1/reportes/estructurar", json={"texto": "algo huele raro"}).json()

    assert body["reporte"]["equipo_codigo"] is None
    assert body["reporte"]["requiere_paro"] is None
    assert body["advertencias"] == []


def test_codigos_se_comparan_normalizados(client, llm):
    """'ex03' y 'e 214' en el texto cuentan como EX-03 y E-214."""
    llm.messages.responses.append(make_message(report_json()))

    body = client.post(
        "/v1/reportes/estructurar", json={"texto": "la ex03 se paró con la alarma e 214"}
    ).json()

    assert body["reporte"]["equipo_codigo"] == "EX-03"
    assert body["reporte"]["codigo_alarma"] == "E-214"
    assert body["advertencias"] == []


def test_codigo_inventado_se_descarta_con_advertencia(client, llm):
    """Claude propone EX-03 y E-214, pero el texto solo dice 'la extrusora 3'."""
    llm.messages.responses.append(make_message(report_json()))

    response = client.post(
        "/v1/reportes/estructurar", json={"texto": "la extrusora 3 vibra mucho y se paró"}
    )

    assert response.status_code == 200  # no es 422: se corrige y se avisa
    body = response.json()
    assert body["reporte"]["equipo_codigo"] is None
    assert body["reporte"]["codigo_alarma"] is None
    assert len(body["advertencias"]) == 2
    assert "EX-03" in body["advertencias"][0]
    assert "E-214" in body["advertencias"][1]


def test_reintento_cuando_el_json_viene_mal(client, llm):
    llm.messages.responses += [
        make_message('{"equipo_codigo": "EX-03", "severidad": "rarisima"'),  # cortado e inválido
        make_message(report_json(), input_tokens=1200, output_tokens=150),
    ]

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 200
    assert len(llm.messages.calls) == 2
    retry_messages = llm.messages.calls[1]["messages"]
    assert retry_messages[1]["role"] == "assistant"
    assert "no pasó la validación" in retry_messages[2]["content"]
    # El costo suma los dos intentos.
    assert response.json()["uso"]["tokens_entrada"] == 1000 + 1200


def test_codigo_con_formato_invalido_se_reintenta(client, llm):
    llm.messages.responses += [
        make_message(report_json(equipo_codigo="la extrusora tres")),
        make_message(report_json()),
    ]

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 200
    assert "equipo_codigo" in llm.messages.calls[1]["messages"][2]["content"]


def test_si_falla_dos_veces_responde_422(client, llm):
    llm.messages.responses += [make_message("no es json"), make_message("tampoco")]

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 422
    assert "reintento" in response.json()["detail"]


def test_rechazo_de_claude_responde_422(client, llm):
    llm.messages.responses.append(make_message("", stop_reason="refusal"))

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 422
    assert "no quiso responder" in response.json()["detail"]


def test_sin_creditos_responde_503(client, llm):
    llm.messages.responses.append(api_error(anthropic.PaymentRequiredError, 402, "billing_error"))

    response = client.post("/v1/reportes/estructurar", json={"texto": TEXTO})

    assert response.status_code == 503
    assert "créditos" in response.json()["detail"]


@pytest.mark.parametrize(
    ("code", "text", "expected"),
    [
        ("EX-03", "la ex03 vibra", True),
        ("EX-03", "la EX 03 vibra", True),
        ("EX-03", "la Ex-03 vibra", True),
        ("EX-03", "la EX-031 vibra", False),
        ("EX-03", "la extrusora 3", False),
        ("E-214", "se botó con E214", True),
    ],
)
def test_mentioned_in(code, text, expected):
    assert mentioned_in(code, text) is expected
