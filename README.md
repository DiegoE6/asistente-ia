# asistente-ia

> 🚧 En construcción — fase 12 de 13 terminada. Plan completo en [docs/00-plan-general.md](docs/00-plan-general.md).
>
> **No está desplegado en internet** (decisión de costo y seguridad). Está listo para producción y
> probado en local con `docker-compose.prod.yml` (HTTPS, candado y API keys); las imágenes se
> publican en GHCR y el Terraform de AWS está validado pero **no aplicado**. Ver
> [docs/fase-11-produccion.md](docs/fase-11-produccion.md) y [docs/operacion.md](docs/operacion.md).

**Copiloto de mantenimiento industrial con IA.** Un técnico pregunta *"la extrusora EX-03 marca
la alarma E-214, ¿qué reviso?"* y el asistente responde citando el manual del equipo y la
página, revisa el historial de fallas de esa máquina y puede dejar lista una orden de trabajo
para que una persona la confirme.

- **RAG** sobre manuales técnicos (en inglés) con respuestas en español y cita a la página.
- **Agentes con tool calling** y orquestación multi-agente con **LangGraph**.
- **Text-to-SQL de solo lectura** sobre el historial de la planta (tu base o la de ejemplo).
- **Evals**, **observabilidad**, servidor **MCP** y **webhooks** para alarmas.
- **Mantenimiento predictivo** con Pandas y Scikit-learn: riesgo de falla a 14 días por equipo
  (datos de sensores **simulados**), evaluado contra líneas base. Ver
  [docs/modelo-riesgo.md](docs/modelo-riesgo.md).

## Stack

Python 3.12 · FastAPI · Anthropic SDK (Claude) · LangGraph · Pandas · Scikit-learn · Postgres + pgvector · Docker · pytest · ruff · GitHub Actions · Next.js (frontend)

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

### Interfaz web

Requisito: Node.js 22. Con la API corriendo en el puerto 8000:

```bash
cd web
npm install
npm run dev            # http://localhost:3000
```

O todo en Docker: `docker compose --profile web up --build`. Detalles en
[docs/fase-6-frontend.md](docs/fase-6-frontend.md).

### Modo producción (local)

Caddy con HTTPS como única entrada, contraseña para la interfaz, API keys obligatorias y
Postgres en una red interna:

```bash
cp .env.prod.example .env.prod   # llénalo: docs/operacion.md
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

Abre https://asistente.localhost. Respaldos, rotación de secretos y qué revisar si algo falla:
[docs/operacion.md](docs/operacion.md). Infraestructura de AWS (no aplicada):
[infra/terraform/README.md](infra/terraform/README.md).

![Chat con el recorrido del agente](docs/img/fase6-chat-recorrido.webp)
