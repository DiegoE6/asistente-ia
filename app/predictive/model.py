"""Guardar y cargar el modelo de riesgo con seguridad (fase 12).

joblib guarda objetos de Python con pickle, y **cargar un pickle puede ejecutar código** (el
archivo trae instrucciones para reconstruir objetos). Por eso:
1. Solo se carga el archivo propio del repo, en una ruta fija dentro del paquete (nunca una
   ruta que venga del usuario o de una petición).
2. Antes de cargarlo se calcula su SHA-256 y se compara con el de los metadatos (JSON, que no
   ejecuta nada). Si no coincide, no se carga.
3. Si la versión de scikit-learn instalada no es la misma con la que se entrenó, falla con un
   mensaje claro (un modelo de otra versión puede cargar "bien" y predecir mal).

Además, si la tabla `lecturas_sensores` cambió desde el entrenamiento (su hash no coincide),
se deja un aviso en el log: el modelo sigue sirviendo, pero hay que revisar si reentrenarlo.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import sklearn

logger = logging.getLogger(__name__)

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artefactos"
MODEL_VERSION = "riesgo_v1"


class ModelIntegrityError(RuntimeError):
    """El modelo no se puede cargar con seguridad (hash o versión distintos, o falta)."""


@dataclass(frozen=True)
class LoadedModel:
    estimator: Any
    metadata: dict[str, Any]

    @property
    def version(self) -> str:
        return self.metadata["version"]

    @property
    def columns(self) -> list[str]:
        return self.metadata["variables"]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sensors_sha256(conn: sqlite3.Connection) -> str:
    """Huella de `lecturas_sensores` (filas en orden fijo): dice si los datos cambiaron."""
    digest = hashlib.sha256()
    for row in conn.execute("select * from lecturas_sensores order by equipo, fecha"):
        digest.update(repr(row).encode())
    return digest.hexdigest()


def paths(version: str = MODEL_VERSION, folder: Path = ARTIFACTS_DIR) -> tuple[Path, Path]:
    return folder / f"{version}.joblib", folder / f"{version}.json"


def save(estimator: Any, metadata: dict[str, Any], folder: Path = ARTIFACTS_DIR) -> Path:
    import joblib

    model_path, meta_path = paths(metadata["version"], folder)
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, model_path, compress=3)
    metadata = {
        **metadata,
        "sha256": file_sha256(model_path),
        "sklearn_version": sklearn.__version__,
    }
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return model_path


def read_metadata(version: str = MODEL_VERSION, folder: Path = ARTIFACTS_DIR) -> dict[str, Any]:
    _, meta_path = paths(version, folder)
    if not meta_path.exists():
        raise ModelIntegrityError(
            f"No existe {meta_path.name}: entrena con scripts.entrenar_riesgo."
        )
    return json.loads(meta_path.read_text("utf-8"))


def load_verified(version: str = MODEL_VERSION, folder: Path = ARTIFACTS_DIR) -> LoadedModel:
    """Verifica hash y versión de scikit-learn ANTES de deserializar."""
    import joblib

    metadata = read_metadata(version, folder)
    model_path, _ = paths(version, folder)
    if not model_path.exists():
        raise ModelIntegrityError(f"No existe {model_path.name}.")
    if metadata.get("sklearn_version") != sklearn.__version__:
        raise ModelIntegrityError(
            f"El modelo {version} se entrenó con scikit-learn {metadata.get('sklearn_version')} y "
            f"está instalada la {sklearn.__version__}: reentrena (scripts.entrenar_riesgo) o "
            "instala la misma versión."
        )
    actual = file_sha256(model_path)
    if actual != metadata.get("sha256"):
        raise ModelIntegrityError(
            f"El archivo {model_path.name} no coincide con su SHA-256 registrado: no se carga."
        )
    return LoadedModel(estimator=joblib.load(model_path), metadata=metadata)


@lru_cache(maxsize=1)
def get_model() -> LoadedModel:
    """El modelo del repo, cargado una sola vez por proceso."""
    return load_verified(MODEL_VERSION, ARTIFACTS_DIR)


def warn_if_data_changed(model: LoadedModel, conn: sqlite3.Connection) -> bool:
    """Aviso en el log si `lecturas_sensores` no es la misma con la que se entrenó."""
    expected = model.metadata.get("datos", {}).get("lecturas_sha256")
    if expected and sensors_sha256(conn) != expected:
        logger.warning(
            "lecturas_sensores cambió desde el entrenamiento de %s: revisa si hay que reentrenar",
            model.version,
        )
        return True
    return False
