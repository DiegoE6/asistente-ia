"""Fixtures compartidos: carpeta de datos temporal y repositorios en memoria (sin Postgres)."""

from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dependencies import (
    get_fragment_repository,
    get_manual_repository,
    get_source_repository,
)
from app.llm.client import get_llm_client
from app.main import app
from app.rag.embeddings import get_embedder_loader, get_reranker
from scripts.generar_planta_ejemplo import generate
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
