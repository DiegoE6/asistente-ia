"""Costo por llamada, traducción de errores, prompts versionados y 503 sin clave."""

import anthropic
import pytest
from anthropic.types import Usage

from app.config import Settings, get_settings
from app.llm.client import get_llm_client
from app.llm.costs import add_usage, calculate_usage
from app.llm.errors import translate
from app.llm.prompts import CHAT_PROMPT, OCR_PROMPT, REPORT_PROMPT, load_prompt
from app.main import app
from tests.fake_llm import api_error, timeout_error


def test_costo_haiku(settings):
    usage = Usage(input_tokens=2_000_000, output_tokens=1_000_000)

    uso = calculate_usage(settings, "claude-haiku-5-5", usage, "prueba")

    # 2 M entrada x $0.10 + 1 M salida x $0.50
    assert uso.costo_usd == pytest.approx(0.70)
    assert (uso.tokens_entrada, uso.tokens_salida) == (2_000_000, 1_000_000)


def test_costo_sonnet_y_suma(settings):
    usage = Usage(input_tokens=1000, output_tokens=500)

    uso = calculate_usage(settings, "claude-sonnet-5-5", usage, "prueba")
    total = add_usage("claude-sonnet-5-5", [uso, uso])

    assert uso.costo_usd == pytest.approx((1000 * 2 + 500 * 10) / 1_000_000)
    assert total.tokens_entrada == 2000
    assert total.costo_usd == pytest.approx(2 * uso.costo_usd)


def test_costo_con_cache(settings):
    usage = Usage(
        input_tokens=100,
        output_tokens=0,
        cache_creation_input_tokens=1000,
        cache_read_input_tokens=10_000,
    )

    uso = calculate_usage(settings, "claude-haiku-5-5", usage, "prueba")

    assert uso.tokens_entrada == 11_100
    assert uso.costo_usd == pytest.approx((100 + 1000 * 1.25 + 10_000 * 0.1) * 0.10 / 1e6)


@pytest.mark.parametrize(
    ("error", "status", "codigo"),
    [
        (
            api_error(anthropic.AuthenticationError, 401, "authentication_error"),
            503,
            "clave_invalida",
        ),
        (
            api_error(anthropic.PermissionDeniedError, 403, "permission_error"),
            503,
            "clave_invalida",
        ),
        (api_error(anthropic.PaymentRequiredError, 402, "billing_error"), 503, "sin_creditos"),
        (api_error(anthropic.RateLimitError, 429, "rate_limit_error"), 429, "limite_de_uso"),
        (api_error(anthropic.OverloadedError, 529, "overloaded_error"), 503, "saturado"),
        (api_error(anthropic.ServiceUnavailableError, 503, "api_error"), 503, "saturado"),
        (
            api_error(anthropic.BadRequestError, 400, "invalid_request_error"),
            502,
            "peticion_invalida",
        ),
        # Error a la mitad de un stream: llega con status 200 y se clasifica por tipo.
        (api_error(anthropic.APIStatusError, 200, "overloaded_error"), 503, "saturado"),
        (timeout_error(), 504, "tiempo_agotado"),
    ],
)
def test_traduccion_de_errores(error, status, codigo):
    translated = translate(error)

    assert (translated.status_code, translated.codigo) == (status, codigo)
    assert translated.mensaje  # siempre hay un mensaje en español


def test_prompts_versionados():
    for version in (CHAT_PROMPT, REPORT_PROMPT, OCR_PROMPT):
        prompt = load_prompt(version)
        assert prompt.version == version
        assert len(prompt.texto) > 100
    assert "lockout/tagout" in load_prompt(CHAT_PROMPT).texto.lower()


def test_sin_clave_los_endpoints_de_ia_responden_503(tmp_path):
    from fastapi.testclient import TestClient

    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, data_dir=tmp_path)
    app.dependency_overrides.pop(get_llm_client, None)  # el cliente real, que revisa la clave
    try:
        client = TestClient(app)
        chat = client.post("/v1/chat", json={"mensajes": [{"rol": "user", "contenido": "hola"}]})
        report = client.post("/v1/reportes/estructurar", json={"texto": "la EX-03 vibra"})
    finally:
        app.dependency_overrides.clear()

    assert chat.status_code == 503
    assert "ANTHROPIC_API_KEY" in chat.json()["detail"]
    assert report.status_code == 503
