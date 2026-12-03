# asistente-ia

> 🚧 En construcción — fase 5 de 13. Plan completo en [docs/00-plan-general.md](docs/00-plan-general.md).

**Copiloto de mantenimiento industrial con IA.** Un técnico pregunta *"la extrusora EX-03 marca
la alarma E-214, ¿qué reviso?"* y el asistente responde citando el manual del equipo y la
página, revisa el historial de fallas de esa máquina y puede dejar lista una orden de trabajo
para que una persona la confirme.

- **RAG** sobre manuales técnicos (en inglés) con respuestas en español y cita a la página.
- **Agentes con tool calling** y orquestación multi-agente con **LangGraph**.
- **Text-to-SQL de solo lectura** sobre el historial de la planta (tu base o la de ejemplo).
- **Evals**, **observabilidad**, servidor **MCP** y **webhooks** para alarmas.

## Stack

Python 3.12 · FastAPI · Anthropic SDK (Claude) · LangGraph · Postgres + pgvector · Docker · pytest · ruff · GitHub Actions · Next.js (frontend)

## Cómo correrlo

Requisitos: [uv](https://docs.astral.sh/uv/) y Docker Desktop.

```bash
cp .env.example .env            # en Windows: copy .env.example .env
uv sync
docker compose up -d db
uv run fastapi dev app/main.py
```

Abre http://localhost:8000/health y la documentación interactiva en http://localhost:8000/docs.

Pruebas:

```bash
uv run pytest
```
