"""Fase 13: buscar_manual filtra solo por el modelo de un código de alarma (y lo dice)."""

import sqlite3

from app.agent.tools.manual import alarm_model, resolve_filter
from tests.fake_agent import reply, text, tool
from tests.test_agent import ask
from tests.test_search import HX90_PAGES, add_manual


def test_codigo_de_un_solo_modelo_filtra(example_plant):
    chosen = resolve_filter(example_plant, "E-150 high discharge temperature", None)
    assert chosen.model == "HC-55"
    assert chosen.note == "filtrado por HC-55 por la alarma E-150"
    # Minúsculas y varios códigos del mismo modelo también cuentan.
    assert alarm_model(example_plant, "e-214 y E-305") == ("HX-90", ["E-214", "E-305"])


def test_codigos_de_varios_modelos_no_filtran(example_plant):
    chosen = resolve_filter(example_plant, "E-214 or E-150", None)
    assert chosen.model is None and chosen.note is None
    # Sin código (o con un código de equipo, que no es de alarma) tampoco.
    assert resolve_filter(example_plant, "bearing lubrication EX-03", None).model is None
    assert resolve_filter(example_plant, "E-999 unknown", None).model is None


def test_equipo_modelo_explicito_tiene_prioridad(example_plant):
    chosen = resolve_filter(example_plant, "E-150 high discharge temperature", "EX-03")
    assert chosen.model == "HX-90"  # EX-03 se traduce a su modelo y manda sobre la alarma
    assert chosen.note is None  # lo pidió el agente: no hay nada que avisar


def test_base_sin_catalogo_no_hace_nada(tmp_path):
    path = tmp_path / "subida.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("create table ventas (id integer)")
    chosen = resolve_filter(path, "E-150 high discharge temperature", None)
    assert chosen.model is None and chosen.note is None


def test_el_filtro_automatico_se_ve_en_el_resultado(
    agent_client, agent_llm, manual_repo, fragment_repo, embedder
):
    add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES)
    agent_llm.messages.script = [
        reply(tool("buscar_manual", {"consulta": "E-214 bearing"})),
        reply(text("Listo.")),
    ]

    events = ask(agent_client, "¿qué reviso con la E-214?")

    note = "filtrado por HX-90 por la alarma E-214"
    assert [d for n, d in events if n == "filtro_manual"] == [{"nota": note}]
    result = [d for n, d in events if n == "resultado"][0]
    assert result["resumen"].startswith(f"(F{note[1:]}.)")
    # Regla de la API (400 si no): con un search_result, todos los bloques deben serlo.
    sent = agent_llm.messages.calls[1]["messages"][-1]["content"][0]["content"]
    assert sent and {b["type"] for b in sent} == {"search_result"}


def test_sin_manual_del_modelo_busca_en_todos(
    agent_client, agent_llm, manual_repo, fragment_repo, embedder
):
    # E-150 es de HC-55, pero solo está cargado el manual de HX-90: no responde vacío.
    add_manual(manual_repo, fragment_repo, embedder, "HX-90", HX90_PAGES)
    agent_llm.messages.script = [
        reply(tool("buscar_manual", {"consulta": "E-150 bearing vibration"})),
        reply(text("Listo.")),
    ]

    events = ask(agent_client, "¿qué reviso con la E-150?")

    note = "sin manual de HC-55: búsqueda en todos los manuales"
    assert [d for n, d in events if n == "filtro_manual"] == [{"nota": note}]
    result = [d for n, d in events if n == "resultado"][0]
    assert "HX-90 p." in result["resumen"]
