"""Pruebas de /v1/fuentes: subir bases en SQLite, CSV y Excel, esquema y borrado."""

import io
import shutil
import sqlite3
from datetime import datetime
from uuid import uuid4

import openpyxl

from app.sources.readonly import read_schema


def _upload(client, filename: str, content: bytes):
    return client.post("/v1/fuentes", files={"file": (filename, content)})


def _schema(client, source_id: str) -> dict:
    response = client.get(f"/v1/fuentes/{source_id}/esquema")
    assert response.status_code == 200
    return {table["nombre"]: table for table in response.json()["tablas"]}


def _sqlite_bytes(tmp_path) -> bytes:
    path = tmp_path / "origen.db"
    conn = sqlite3.connect(path)
    conn.execute("create table maquinas (id integer primary key, nombre text)")
    conn.executemany("insert into maquinas (nombre) values (?)", [("Extrusora",), ("Molino",)])
    conn.commit()
    conn.close()
    return path.read_bytes()


def test_subir_sqlite(client, settings, tmp_path):
    response = _upload(client, "mi planta.db", _sqlite_bytes(tmp_path))

    assert response.status_code == 201
    body = response.json()
    assert body["formato_original"] == "sqlite"
    assert body["tipo"] == "subida"
    assert body["num_tablas"] == 1
    assert "ruta_archivo" not in body  # la ruta interna no sale en la API
    # Se guarda con el uuid como nombre, nunca con el nombre original.
    assert (settings.data_dir / "fuentes" / f"{body['id']}.sqlite").exists()

    tables = _schema(client, body["id"])
    assert tables["maquinas"]["num_filas"] == 2
    assert tables["maquinas"]["muestra"][0] == {"id": 1, "nombre": "Extrusora"}


def test_subir_csv_con_coma(client):
    content = b"Equipo,Horas Paro,Fecha\nEX-01,3,2025-01-05\nEX-02,4.5,2025-01-06\n"

    response = _upload(client, "Órdenes Enero.csv", content)

    assert response.status_code == 201
    table = _schema(client, response.json()["id"])["ordenes_enero"]
    assert [(c["nombre"], c["tipo"]) for c in table["columnas"]] == [
        ("equipo", "TEXT"),
        ("horas_paro", "REAL"),
        ("fecha", "TEXT"),
    ]
    assert table["muestra"][1] == {"equipo": "EX-02", "horas_paro": 4.5, "fecha": "2025-01-06"}


def test_subir_csv_con_punto_y_coma_acentos_y_latin1(client):
    content = "Técnico;Año;Costo Unitario;Fecha Cierre\nRosa Peña;2025;12,5;18/03/2025\n"

    response = _upload(client, "refacciones.csv", content.encode("latin-1"))

    assert response.status_code == 201
    table = _schema(client, response.json()["id"])["refacciones"]
    assert [(c["nombre"], c["tipo"]) for c in table["columnas"]] == [
        ("tecnico", "TEXT"),
        ("ano", "INTEGER"),
        ("costo_unitario", "REAL"),
        ("fecha_cierre", "TEXT"),
    ]
    assert table["muestra"][0] == {
        "tecnico": "Rosa Peña",  # el texto conserva sus acentos; solo los nombres se normalizan
        "ano": 2025,
        "costo_unitario": 12.5,
        "fecha_cierre": "2025-03-18",
    }


def test_csv_conserva_ceros_a_la_izquierda(client):
    response = _upload(client, "codigos.csv", b"codigo,cantidad\n007,1\n120,2\n")

    table = _schema(client, response.json()["id"])["codigos"]
    assert table["columnas"][0] == {"nombre": "codigo", "tipo": "TEXT"}
    assert table["muestra"][0]["codigo"] == "007"


def test_subir_excel_con_dos_hojas(client):
    workbook = openpyxl.Workbook()
    equipos = workbook.active
    equipos.title = "Equipos"
    equipos.append(["Código", "Criticidad"])
    equipos.append(["EX-01", "A"])
    ordenes = workbook.create_sheet("Órdenes de Trabajo")
    ordenes.append(["Folio", "Horas", "Apertura"])
    ordenes.append([1, 2.5, datetime(2025, 7, 1, 8, 30)])
    ordenes.append([2, 3, datetime(2025, 7, 2)])
    workbook.create_sheet("Vacía")
    buffer = io.BytesIO()
    workbook.save(buffer)

    response = _upload(client, "planta.xlsx", buffer.getvalue())

    assert response.status_code == 201
    assert response.json()["num_tablas"] == 2  # la hoja vacía no cuenta
    tables = _schema(client, response.json()["id"])
    assert tables["equipos"]["muestra"] == [{"codigo": "EX-01", "criticidad": "A"}]
    ordenes_table = tables["ordenes_de_trabajo"]
    assert [c["tipo"] for c in ordenes_table["columnas"]] == ["INTEGER", "REAL", "TEXT"]
    assert ordenes_table["muestra"][0]["apertura"] == "2025-07-01 08:30:00"
    assert ordenes_table["muestra"][1]["apertura"] == "2025-07-02"


def test_formato_no_soportado(client):
    response = _upload(client, "datos.txt", b"hola")

    assert response.status_code == 415
    assert "Formato no soportado" in response.json()["detail"]


def test_sqlite_invalido(client):
    response = _upload(client, "falsa.sqlite", b"esto no es una base de datos")

    assert response.status_code == 400
    assert "SQLite" in response.json()["detail"]


def test_excel_corrupto(client):
    response = _upload(client, "roto.xlsx", b"PK\x03\x04 no es un excel")

    assert response.status_code == 400
    assert "Excel" in response.json()["detail"]


def test_archivo_vacio(client):
    response = _upload(client, "vacio.csv", b"")

    assert response.status_code == 400
    assert response.json()["detail"] == "El archivo está vacío."


def test_archivo_demasiado_grande(client):
    big = b"a,b\n" + b"1,2\n" * 300_000  # ~1.2 MB; el límite en las pruebas es 1 MB

    response = _upload(client, "grande.csv", big)

    assert response.status_code == 413


def test_listar_y_borrar_fuente_subida(client, settings, tmp_path):
    source_id = _upload(client, "base.db", _sqlite_bytes(tmp_path)).json()["id"]
    path = settings.data_dir / "fuentes" / f"{source_id}.sqlite"

    assert [s["id"] for s in client.get("/v1/fuentes").json()] == [source_id]
    assert client.delete(f"/v1/fuentes/{source_id}").status_code == 204
    assert not path.exists()
    assert client.get("/v1/fuentes").json() == []
    assert client.get(f"/v1/fuentes/{source_id}/esquema").status_code == 404


def _register_example(source_repo, settings, example_plant):
    dest = settings.data_dir / "ejemplo" / "planta.sqlite"
    dest.parent.mkdir(parents=True)
    shutil.copy(example_plant, dest)
    return source_repo.create(
        source_id=uuid4(),
        nombre="Planta de ejemplo",
        tipo="ejemplo",
        formato_original="sqlite",
        ruta_archivo="ejemplo/planta.sqlite",
        tamano_bytes=dest.stat().st_size,
        num_tablas=6,
    )


def test_borrar_fuente_de_ejemplo_devuelve_409(client, source_repo, settings, example_plant):
    source = _register_example(source_repo, settings, example_plant)

    response = client.delete(f"/v1/fuentes/{source.id}")

    assert response.status_code == 409
    assert (settings.data_dir / "ejemplo" / "planta.sqlite").exists()


def test_esquema_de_la_planta_de_ejemplo(client, source_repo, settings, example_plant):
    source = _register_example(source_repo, settings, example_plant)

    tables = _schema(client, str(source.id))

    assert set(tables) == {
        "catalogo_alarmas",
        "consumo_refacciones",
        "equipos",
        "ordenes_trabajo",
        "refacciones",
        "tecnicos",
    }
    assert tables["equipos"]["num_filas"] == 15
    assert len(tables["ordenes_trabajo"]["muestra"]) == 5
    assert tables["equipos"]["muestra"][0]["codigo"] == "EX-01"
    columnas = {c["nombre"] for c in tables["ordenes_trabajo"]["columnas"]}
    assert {"folio", "equipo", "codigo_alarma", "horas_paro", "causa_raiz"} <= columnas


def test_read_schema_limita_la_muestra(example_plant):
    tables = {t.nombre: t for t in read_schema(example_plant, sample_rows=2)}

    assert len(tables["ordenes_trabajo"].muestra) == 2
    assert tables["ordenes_trabajo"].num_filas > 500


def test_equipo_de_la_planta_para_el_chip(client, plant_source):
    response = client.get(f"/v1/fuentes/{plant_source.id}/equipos/ex-03")

    assert response.status_code == 200
    assert response.json() == {
        "codigo": "EX-03",
        "nombre": "Extrusora de película 3",
        "tipo": "Extrusora",
        "modelo": "HX-90",
        "linea": "Línea 2",
        "area": "Extrusión",
    }
    assert client.get(f"/v1/fuentes/{plant_source.id}/equipos/XX-99").status_code == 404


def test_equipo_en_base_sin_tabla_equipos(client):
    source_id = _upload(client, "paros.csv", b"Equipo,Horas\nEX-01,3\n").json()["id"]

    response = client.get(f"/v1/fuentes/{source_id}/equipos/EX-01")

    assert response.status_code == 404
