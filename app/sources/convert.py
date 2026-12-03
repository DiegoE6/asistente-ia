"""Convierte una base subida (SQLite, CSV o Excel) en un archivo SQLite propio de la app.

- SQLite: se valida el encabezado y que se pueda abrir; se copia tal cual.
- CSV: se detecta separador (`,` o `;`) y codificación (UTF-8 y, si falla, latin-1); una tabla.
- Excel (.xlsx): cada hoja con datos es una tabla.

En CSV y Excel los nombres se normalizan a snake_case sin acentos y se infiere el tipo de
cada columna: INTEGER, REAL o TEXT. Las fechas se guardan como texto ISO (`2025-03-18`).
"""

import csv
import io
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import openpyxl
from fastapi import status

from app.sources.naming import to_snake_case, unique_names
from app.sources.readonly import count_tables, open_readonly, quote_identifier
from app.uploads import UploadError

SQLITE_HEADER = b"SQLite format 3\x00"

# Extensión del archivo subido -> formato_original
FORMATS = {".sqlite": "sqlite", ".db": "sqlite", ".csv": "csv", ".xlsx": "xlsx"}

INT_RE = re.compile(r"-?\d+")
REAL_RE = re.compile(r"-?\d+\.\d+|-?\.\d+")
REAL_COMMA_RE = re.compile(r"-?\d+,\d+")
DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%Y",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y",
)


@dataclass
class Table:
    """Una tabla lista para escribirse: nombres normalizados, tipos y valores convertidos."""

    name: str
    columns: list[tuple[str, str]]  # (nombre, tipo SQLite)
    rows: list[list[Any]]


def detect_format(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in FORMATS:
        raise UploadError(
            "Formato no soportado. Sube una base SQLite (.sqlite o .db), un CSV"
            " o un Excel (.xlsx).",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    return FORMATS[suffix]


def convert_to_sqlite(data: bytes, fmt: str, filename: str, dest: Path) -> int:
    """Escribe la base convertida en `dest` y devuelve cuántas tablas tiene.

    Primero se escribe un archivo temporal y solo al final se renombra a `dest`: si algo
    falla a la mitad, no queda un archivo incompleto.
    """
    if not data:
        raise UploadError("El archivo está vacío.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    try:
        if fmt == "sqlite":
            _write_sqlite_copy(data, tmp)
        else:
            tables = _read_csv(data, filename) if fmt == "csv" else _read_xlsx(data)
            _write_tables(tmp, tables)
        num_tables = count_tables(tmp)
        if num_tables == 0:
            raise UploadError("El archivo no contiene tablas con datos.")
        tmp.replace(dest)
        return num_tables
    finally:
        tmp.unlink(missing_ok=True)


# --- SQLite -------------------------------------------------------------------------------


def _write_sqlite_copy(data: bytes, tmp: Path) -> None:
    if not data.startswith(SQLITE_HEADER):
        raise UploadError("El archivo no es una base SQLite válida (encabezado incorrecto).")
    # Bytes 18 y 19 = 2 indican modo WAL, que no se puede abrir en solo lectura sin sus
    # archivos auxiliares. Se cambian a 1 (modo clásico) en NUESTRA copia; los datos no cambian.
    if data[18:20] == b"\x02\x02":
        data = data[:18] + b"\x01\x01" + data[20:]
    tmp.write_bytes(data)
    try:
        conn = open_readonly(tmp)
        try:
            result = conn.execute("pragma quick_check").fetchone()
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        raise UploadError("La base SQLite está dañada y no se puede abrir.") from exc
    if result is None or result[0] != "ok":
        raise UploadError("La base SQLite está dañada (falló la revisión de integridad).")


# --- CSV ----------------------------------------------------------------------------------


def _decode(data: bytes) -> str:
    """UTF-8 (con o sin BOM de Excel) y, si no se puede, latin-1, que acepta cualquier byte."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _read_csv(data: bytes, filename: str) -> list[Table]:
    text = _decode(data)
    header_line = text.split("\n", 1)[0]
    delimiter = ";" if header_line.count(";") > header_line.count(",") else ","
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error as exc:
        raise UploadError("El CSV está mal formado y no se puede leer.") from exc
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise UploadError("El CSV no tiene encabezado y al menos una fila de datos.")
    table_name = to_snake_case(Path(filename).stem) or "datos"
    return [_build_table(table_name, rows[0], rows[1:], decimal_comma=delimiter == ";")]


# --- Excel --------------------------------------------------------------------------------


def _read_xlsx(data: bytes) -> list[Table]:
    try:
        # read_only lee la hoja por partes; data_only devuelve el valor de las fórmulas.
        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lanza errores distintos según cómo esté dañado
        raise UploadError("El archivo Excel está dañado o no es un .xlsx válido.") from exc
    try:
        tables: list[Table] = []
        used_names: list[str] = []
        for sheet in workbook.worksheets:
            rows = [list(row) for row in sheet.iter_rows(values_only=True)]
            rows = [row for row in rows if any(_clean(value) is not None for value in row)]
            if len(rows) < 2:
                continue  # hoja vacía o solo con encabezado
            used_names.append(sheet.title)
            name = unique_names(used_names, "hoja")[-1]
            tables.append(_build_table(name, rows[0], rows[1:], decimal_comma=False))
        return tables
    finally:
        workbook.close()


# --- Inferencia de tipos ------------------------------------------------------------------


def _clean(value: Any) -> Any:
    """Quita espacios de los textos; texto vacío cuenta como valor nulo."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _build_table(name: str, header: list[Any], body: list[list[Any]], decimal_comma: bool) -> Table:
    width = len(header)
    body = [(row + [None] * width)[:width] for row in body]  # todas las filas del mismo ancho
    keep = [
        i
        for i in range(width)
        if _clean(header[i]) is not None or any(_clean(row[i]) is not None for row in body)
    ]
    names = unique_names(["" if header[i] is None else str(header[i]) for i in keep], "columna")
    columns: list[tuple[str, str]] = []
    converted: list[list[Any]] = []
    for column_name, i in zip(names, keep, strict=True):
        sql_type, values = _infer_column([row[i] for row in body], decimal_comma)
        columns.append((column_name, sql_type))
        converted.append(values)
    rows = [list(values) for values in zip(*converted, strict=True)]
    return Table(name=name, columns=columns, rows=rows)


def _is_int(value: Any) -> bool:
    if isinstance(value, int):  # incluye bool (VERDADERO/FALSO de Excel -> 1/0)
        return True
    if isinstance(value, str) and INT_RE.fullmatch(value):
        digits = value.lstrip("-")
        return not (len(digits) > 1 and digits.startswith("0"))  # '007' es un código, no 7
    return False


def _is_real(value: Any, decimal_comma: bool) -> bool:
    if isinstance(value, int | float):
        return True
    if isinstance(value, str):
        return bool(
            _is_int(value)  # un entero cabe en una columna REAL: '3' junto a '4.5'
            or REAL_RE.fullmatch(value)
            or (decimal_comma and REAL_COMMA_RE.fullmatch(value))
        )
    return False


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        return float(value.replace(",", "."))  # '12,5' con separador ';' -> 12.5
    return float(value)


def _parse_date(value: Any) -> str | None:
    """Devuelve la fecha en texto ISO, o None si `value` no es una fecha."""
    if isinstance(value, datetime):
        if value.time() == time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        for fmt in DATE_FORMATS:
            try:
                return _parse_date(datetime.strptime(value, fmt))
            except ValueError:
                continue
    return None


def _to_text(value: Any) -> str:
    iso = _parse_date(value) if isinstance(value, date | datetime) else None
    if iso is not None:
        return iso
    if isinstance(value, time):
        return value.isoformat()
    return str(value)


def _infer_column(values: list[Any], decimal_comma: bool) -> tuple[str, list[Any]]:
    """Elige el tipo más específico que acepta todos los valores no nulos de la columna."""
    cleaned = [_clean(value) for value in values]
    present = [value for value in cleaned if value is not None]
    if not present:
        return "TEXT", cleaned
    if all(_is_int(value) for value in present):
        return "INTEGER", [None if value is None else int(value) for value in cleaned]
    if all(_is_real(value, decimal_comma) for value in present):
        return "REAL", [_to_float(value) for value in cleaned]
    dates = [_parse_date(value) for value in present]
    if all(iso is not None for iso in dates):
        return "TEXT", [None if value is None else _parse_date(value) for value in cleaned]
    return "TEXT", [None if value is None else _to_text(value) for value in cleaned]


# --- Escritura ----------------------------------------------------------------------------


def _write_tables(path: Path, tables: list[Table]) -> None:
    """Crea las tablas en un SQLite nuevo. Es la única escritura y es sobre la copia de la app."""
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    try:
        for table in tables:
            name = quote_identifier(table.name)
            columns = ", ".join(f"{quote_identifier(col)} {kind}" for col, kind in table.columns)
            conn.execute(f"create table {name} ({columns})")
            placeholders = ", ".join("?" for _ in table.columns)
            conn.executemany(f"insert into {name} values ({placeholders})", table.rows)
        conn.commit()
    finally:
        conn.close()
