# asistente-ia

> 🚧 En construcción — fase 0 de 8. Plan completo en [docs/00-plan-general.md](docs/00-plan-general.md).

Sube la base de datos de tu negocio (SQLite, CSV o Excel) y hazle preguntas en español:
*"¿qué producto se vendió más en octubre?"*, *"¿cuántos clientes no han comprado en 3 meses?"*.
Un agente con **Claude** revisa el esquema, escribe una consulta SQL **de solo lectura**, la
ejecuta y te explica el resultado mostrando la consulta que usó.

## Stack

Python 3.12 · FastAPI · Anthropic SDK (Claude) · Postgres + pgvector · Docker · pytest · ruff · GitHub Actions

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
