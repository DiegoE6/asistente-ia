# Fase 0 — Arranque

## Qué se hizo

- `CLAUDE.md` con las reglas del proyecto y `docs/00-plan-general.md` con las 8 fases.
- Proyecto Python manejado con **uv** (`pyproject.toml` + `uv.lock`).
- App **FastAPI** con un endpoint `GET /health` que dice si la API está viva y si alcanza Postgres.
- Configuración con **pydantic-settings** (`app/config.py`): lee `.env` y valida tipos al arrancar.
  La API key de Anthropic se guarda como `SecretStr` para que no salga en logs.
- **Docker Compose** con dos servicios: `db` (Postgres 17 con pgvector) y `api`.
- **ruff** (lint y formato), **pytest** con 2 pruebas de `/health`, y **GitHub Actions** que corre
  las tres cosas en cada push y PR.
- Configuración de VS Code: extensiones recomendadas y formato al guardar.

## Decisiones

- **uv** en lugar de pip + venv: un comando crea el entorno e instala todo, y el `uv.lock`
  asegura que tu máquina, Docker y el CI usen exactamente las mismas versiones.
- **`/health` responde 200 aunque no haya base**: la API está viva; el campo `database` dice qué
  falla. Así se distingue "la app se cayó" de "Postgres no responde".
- **`package = false`** en `pyproject.toml`: el proyecto es una app, no una librería que se
  publique, así que uv solo instala dependencias.
- En las pruebas se reemplaza `check_database` con `monkeypatch` para que no necesiten Postgres.

## Cómo probarlo

1. Instala **uv** (https://docs.astral.sh/uv/) y **Docker Desktop**.
2. Copia `.env.example` como `.env`.
3. `uv sync` para crear `.venv` e instalar dependencias.
4. `docker compose up -d db` para levantar Postgres.
5. `uv run fastapi dev app/main.py` y abre http://localhost:8000/health. Debe responder:
   `{"status": "ok", "app": "asistente-ia", "database": "ok"}`.
6. Si apagas la base (`docker compose stop db`), `/health` responde `"degradado"` y
   `"sin conexión"`.
7. `uv run pytest` debe pasar 2 pruebas.

## Pendientes

- Ninguno. Siguiente: fase 1 (carga de datos).
