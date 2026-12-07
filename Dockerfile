# Imagen de producción de la API (fase 11). Dos etapas:
#   1. build: uv instala solo las dependencias de producción en /app/.venv.
#   2. final: Python slim + ese .venv + el código. Sin uv, sin compiladores, sin pruebas.
# Los modelos de embeddings NO van aquí: se descargan la primera vez al volumen
# EMBEDDINGS_CACHE_DIR (~1.4 GB), así la imagen pesa menos y se actualiza más rápido.

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# Primero solo las dependencias: Docker reutiliza esta capa mientras no cambie uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim
# Parches de seguridad de Debian publicados después de la imagen base (Trivy los marcaba).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
# Usuario sin privilegios con uid fijo (el mismo en cualquier máquina, para los volúmenes).
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
COPY migrations ./migrations
# Solo los scripts de operación (crear/revocar API keys y retención); los demás son de desarrollo.
COPY scripts/__init__.py scripts/api_keys.py scripts/retencion.py ./scripts/
# La planta y los manuales de ejemplo: un volumen nuevo en /app/data se llena con esto.
COPY data/ejemplo ./data/ejemplo
RUN mkdir -p /app/.cache/modelos && chown -R app:app /app/data /app/.cache

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/app/data \
    EMBEDDINGS_CACHE_DIR=/app/.cache/modelos \
    HF_HOME=/app/.cache/modelos/hf
USER app
EXPOSE 8000

# /health responde 200 aunque Postgres falle (lo dice en el cuerpo): esto revisa que el proceso
# viva. start-period largo: la primera vez se descargan los modelos antes de abrir el puerto.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10m --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# Un solo proceso (el hilo de integraciones y la bitácora son únicos por proceso). Uvicorn recibe
# SIGTERM directo (forma exec, PID 1) y corre el apagado del lifespan: detiene el hilo de
# integraciones, vacía la bitácora y manda las trazas. Sin access log: lo escribe el proxy.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--timeout-graceful-shutdown", "20", "--no-access-log"]
