"""Pruebas de /v1/chat con streaming SSE y el cliente falso de Claude."""

import json

import anthropic
import pytest

from tests.fake_llm import StreamScript, api_error, make_message

HOLA = {"mensajes": [{"rol": "user", "contenido": "La EX-03 vibra, ¿qué reviso?"}]}


def parse_sse(body: str) -> list[tuple[str, dict]]:
    """Convierte el texto `event: x\\ndata: {...}\\n\\n` en una lista de (evento, datos)."""
    events = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_streaming_completo(client, llm):
    llm.messages.streams.append(
        StreamScript(
            fragments=["Primero aplica ", "lockout/tagout. ", "Luego revisa el rodamiento."],
            final=make_message("...", input_tokens=500, output_tokens=120),
        )
    )

    response = client.post("/v1/chat", json=HOLA)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    texts = [data["texto"] for name, data in events if name == "texto"]
    assert "".join(texts) == "Primero aplica lockout/tagout. Luego revisa el rodamiento."
    name, final = events[-1]
    assert name == "uso"
    assert final["prompt_version"] == "mantenimiento_v1"
    assert final["truncado"] is False
    assert final["uso"] == {
        "modelo": "claude-haiku-5-5",
        "tokens_entrada": 500,
        "tokens_salida": 120,
        "tokens_cache_escritura": 0,
        "tokens_cache_lectura": 0,
        "costo_usd": pytest.approx((500 * 0.10 + 120 * 0.50) / 1e6),
    }
    assert llm.messages.closed_streams == 1  # el stream de Anthropic se cerró


def test_manda_historial_prompt_y_limites(client, llm, settings):
    llm.messages.streams.append(StreamScript(fragments=["ok"]))
    body = {
        "mensajes": [
            {"rol": "user", "contenido": "hola"},
            {"rol": "assistant", "contenido": "¿En qué equipo?"},
            {"rol": "user", "contenido": "EX-03"},
        ],
        "modelo": "claude-sonnet-5-5",
    }

    client.post("/v1/chat", json=body)

    call = llm.messages.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["messages"][1] == {"role": "assistant", "content": "¿En qué equipo?"}
    # Prompt caching (fase 8): el system va como bloque con `cache_control`.
    [system_block] = call["system"]
    assert system_block["cache_control"] == {"type": "ephemeral"}
    assert "maintenance copilot" in system_block["text"]
    assert call["max_tokens"] == settings.chat_max_tokens
    assert call["output_config"] == {"effort": "low"}
    assert "temperature" not in call  # la versión de API actual la rechaza


def test_clave_invalida_responde_503_antes_del_stream(client, llm):
    error = api_error(anthropic.AuthenticationError, 401, "authentication_error")
    llm.messages.streams.append(StreamScript(error_on_open=error))

    response = client.post("/v1/chat", json=HOLA)

    assert response.status_code == 503
    assert "clave de Anthropic" in response.json()["detail"]


def test_limite_de_uso_responde_429(client, llm):
    error = api_error(anthropic.RateLimitError, 429, "rate_limit_error")
    llm.messages.streams.append(StreamScript(error_on_open=error))

    assert client.post("/v1/chat", json=HOLA).status_code == 429


def test_error_a_la_mitad_llega_como_evento(client, llm):
    error = api_error(anthropic.APIStatusError, 200, "overloaded_error")
    llm.messages.streams.append(
        StreamScript(fragments=["Primero ", "nunca llega"], error_after=1, error_mid=error)
    )

    response = client.post("/v1/chat", json=HOLA)

    assert response.status_code == 200
    events = parse_sse(response.text)
    assert events[0] == ("texto", {"texto": "Primero "})
    assert events[-1][0] == "error"
    assert events[-1][1]["codigo"] == "saturado"
    assert llm.messages.closed_streams == 1


def test_respuesta_cortada_por_max_tokens(client, llm):
    final = make_message("texto largo", stop_reason="max_tokens")
    llm.messages.streams.append(StreamScript(fragments=["texto largo"], final=final))

    events = parse_sse(client.post("/v1/chat", json=HOLA).text)

    assert events[-1][1]["truncado"] is True


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ({"mensajes": [{"rol": "assistant", "contenido": "hola"}]}, "rol 'user'"),
        ({"mensajes": [{"rol": "user", "contenido": "x" * 5000}]}, "caracteres"),
        ({"mensajes": [{"rol": "user", "contenido": "hola"}] * 21}, "máximo es 20"),
        ({"mensajes": [{"rol": "user", "contenido": "hola"}], "modelo": "gpt-x"}, "no permitido"),
    ],
)
def test_validaciones(client, llm, body, fragment):
    response = client.post("/v1/chat", json=body)

    assert response.status_code == 422
    assert fragment in response.json()["detail"]
    assert llm.messages.calls == []  # no se llamó a Claude
