"""Utilidades comunes para archivos subidos (bases y manuales)."""

from fastapi import HTTPException, UploadFile, status


class UploadError(Exception):
    """Error de un archivo subido, con mensaje en español para el usuario y su código HTTP."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def read_upload(file: UploadFile, max_mb: int) -> bytes:
    """Lee el archivo subido completo, o responde 413 si pasa de `max_mb` megabytes.

    Se lee un byte más que el límite: si llega ese byte, el archivo es demasiado grande,
    sin tener que cargar en memoria todo lo que sobre.
    """
    limit = max_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"El archivo pasa del límite de {max_mb} MB.",
        )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo está vacío."
        )
    return data
