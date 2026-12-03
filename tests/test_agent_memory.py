"""Historial que se manda a Claude: turnos completos, pares de herramientas y thinking."""

from app.agent.memory import build_history, estimate_tokens, split_turns, strip_all_thinking


def user(text: str) -> dict:
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def assistant(*blocks: dict) -> dict:
    return {"role": "assistant", "content": list(blocks)}


THINK = {"type": "thinking", "thinking": "...", "signature": "s"}
CALL = {"type": "tool_use", "id": "t1", "name": "describir_historial", "input": {}}
RESULT = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x"}]}


def turn(text: str, size: int = 10) -> list[dict]:
    """Un turno con herramienta: pregunta, tool_use, tool_result y respuesta."""
    return [
        user(text),
        assistant(THINK, CALL),
        RESULT,
        assistant(THINK, {"type": "text", "text": "r" * size}),
    ]


def test_split_turns_no_separa_herramientas():
    messages = turn("a") + turn("b")
    turns = split_turns(messages)
    assert [len(t) for t in turns] == [4, 4]
    assert turns[1][0] == user("b")


def test_quita_thinking_de_turnos_anteriores():
    history, dropped = build_history(turn("a"), user("nuevo"), 30_000)
    assert dropped == 0
    assert all(b["type"] != "thinking" for m in history for b in m["content"])
    assert history[1]["content"] == [CALL]  # el tool_use se queda
    assert history[-1] == user("nuevo")


def test_recorta_turnos_completos_desde_el_mas_viejo():
    previous = turn("viejo", 4000) + turn("medio", 4000) + turn("reciente", 4000)
    one_turn = sum(estimate_tokens(m) for m in turn("x", 4000))

    history, dropped = build_history(previous, user("nuevo"), int(one_turn * 2.5))

    assert dropped == 1
    assert history[0] == user("medio")
    # Ningún tool_use queda sin su tool_result.
    for current, following in zip(history, history[1:], strict=False):
        if any(b["type"] == "tool_use" for b in current["content"]):
            assert following["content"][0]["type"] == "tool_result"


def test_sin_espacio_solo_queda_el_mensaje_nuevo():
    history, dropped = build_history(turn("a", 10_000), user("nuevo"), 100)
    assert history == [user("nuevo")]
    assert dropped == 1


def test_plan_b_quita_todo_el_thinking():
    messages = turn("a")
    stripped = strip_all_thinking(messages)
    assert all(b["type"] != "thinking" for m in stripped for b in m["content"])
    assert assistant(THINK)["content"] == [THINK]  # no modifica el original
    only_thinking = strip_all_thinking([assistant(THINK)])
    assert only_thinking[0]["content"] == [{"type": "text", "text": "(sin texto)"}]
