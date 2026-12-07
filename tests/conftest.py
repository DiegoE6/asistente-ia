"""Fixtures compartidos: carpeta de datos temporal y repositorios en memoria (sin Postgres)."""

import os

# Las pruebas nunca escriben la bitácora en Postgres (salvo las que la prueban a propósito).
# Va antes de importar la app porque Settings lee las variables de entorno.
os.environ["BITACORA_ACTIVA"] = "false"

import shutil  # noqa: E402
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.config import Settings, get_settings
from app.dependencies import (
    get_agent_store_factory,
    get_conversation_repository,
    get_draft_repository,
    get_fragment_repository,
    get_graph_resources_factory,
    get_manual_repository,
    get_source_repository,
)
from app.examples import EXAMPLE_PLANT
from app.graph.stream import GraphResources
from app.integrations.access import get_key_lookup, get_rate_limiter
from app.integrations.rate_limit import AllowAllRateLimiter
from app.llm.client import get_llm_client
from app.main import app
from app.rag.embeddings import get_embedder_loader, get_reranker
from scripts.generar_planta_ejemplo import generate
from tests.fake_agent import FakeAgentClient, FakeStore
from tests.fake_graph import FakeGraphClient
from tests.fake_llm import FakeAnthropic
from tests.fake_rag import FakeEmbedder, FakeFragmentRepository, FakeReranker
from tests.fakes import FakeManualRepository, FakeSourceRepository


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # _env_file=None: las pruebas nunca leen el .env real, así que nunca usan la clave real.
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        max_upload_mb=1,
        anthropic_api_key="sk-ant-prueba",
    )


@pytest.fixture
def source_repo() -> FakeSourceRepository:
    return FakeSourceRepository()


@pytest.fixture
def manual_repo() -> FakeManualRepository:
    return FakeManualRepository()


@pytest.fixture
def llm() -> FakeAnthropic:
    return FakeAnthropic()


@pytest.fixture
def fragment_repo(manual_repo) -> FakeFragmentRepository:
    return FakeFragmentRepository(manual_repo)


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def reranker() -> FakeReranker:
    return FakeReranker()


@pytest.fixture
def client(settings, source_repo, manual_repo, fragment_repo, embedder, reranker, llm):
    """TestClient sin `with`: no corre el lifespan, así que no intenta conectarse a Postgres.

    El cliente de Claude, el embedder y el reranker se reemplazan por falsos: ninguna prueba
    normal llama a la API ni descarga modelos.
    """
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_source_repository] = lambda: source_repo
    app.dependency_overrides[get_manual_repository] = lambda: manual_repo
    app.dependency_overrides[get_fragment_repository] = lambda: fragment_repo
    app.dependency_overrides[get_embedder_loader] = lambda: lambda: embedder
    app.dependency_overrides[get_reranker] = lambda: lambda: reranker
    app.dependency_overrides[get_llm_client] = lambda: llm
    # Fase 10: sin Postgres para el rate limit ni las API keys (las pruebas de eso los cambian).
    app.dependency_overrides[get_rate_limiter] = lambda: AllowAllRateLimiter()
    app.dependency_overrides[get_key_lookup] = lambda: lambda _key: None
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def example_plant(tmp_path_factory) -> Path:
    """La planta de ejemplo generada en una carpeta temporal (no depende del archivo del repo)."""
    path = tmp_path_factory.mktemp("ejemplo") / "planta.sqlite"
    generate(path)
    return path


def make_pdf(pages: list[str | None]) -> bytes:
    """PDF de prueba: cada texto es una página; None es una página que solo tiene una imagen."""
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text is None:
            pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
            pixmap.clear_with(200)
            page.insert_image(pymupdf.Rect(72, 72, 300, 300), pixmap=pixmap)
        else:
            page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


@pytest.fixture
def agent_llm() -> FakeAgentClient:
    return FakeAgentClient()


@pytest.fixture
def store(fragment_repo) -> FakeStore:
    return FakeStore(fragment_repo)


@pytest.fixture
def plant_source(settings, source_repo, example_plant):
    """La planta de ejemplo registrada como fuente, igual que al arrancar la app."""
    dest = settings.data_dir / EXAMPLE_PLANT
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(example_plant, dest)
    return source_repo.create(
        source_id=uuid4(),
        nombre="Planta de ejemplo",
        tipo="ejemplo",
        formato_original="sqlite",
        ruta_archivo=EXAMPLE_PLANT,
        tamano_bytes=dest.stat().st_size,
        num_tablas=6,
    )


@pytest.fixture
def agent_client(client, agent_llm, store, plant_source):
    """`client` con el agente conectado a fakes: Claude con guion y memoria en memoria."""
    app.dependency_overrides[get_llm_client] = lambda: agent_llm
    app.dependency_overrides[get_agent_store_factory] = lambda: lambda: store
    app.dependency_overrides[get_conversation_repository] = lambda: store.conversations
    app.dependency_overrides[get_draft_repository] = lambda: store.drafts
    return client


@pytest.fixture
def graph_llm() -> FakeGraphClient:
    return FakeGraphClient()


@pytest.fixture
def checkpointer() -> InMemorySaver:
    """Checkpointer en memoria: el mismo en todas las peticiones de una prueba (para reanudar)."""
    return InMemorySaver()


@pytest.fixture
def graph_client(client, graph_llm, store, checkpointer, plant_source):
    """`client` con /v2/agente conectado a fakes: Claude con guion por agente, repositorios en
    memoria y checkpointer en memoria."""
    app.dependency_overrides[get_llm_client] = lambda: graph_llm
    app.dependency_overrides[get_graph_resources_factory] = lambda: (
        lambda: GraphResources(
            store=store, checkpointer=checkpointer, try_lock=lambda _id: True, close=store.close
        )
    )
    app.dependency_overrides[get_conversation_repository] = lambda: store.conversations
    app.dependency_overrides[get_draft_repository] = lambda: store.drafts
    return client
