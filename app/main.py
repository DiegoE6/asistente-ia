from fastapi import FastAPI

from app.routers import health

app = FastAPI(
    title="asistente-ia",
    description="Pregúntale a tu base de datos en español.",
    version="0.1.0",
)

app.include_router(health.router)
