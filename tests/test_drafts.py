"""Órdenes en borrador: listar, confirmar y descartar (acción humana)."""

from uuid import uuid4

import pytest


@pytest.fixture
def draft(store):
    return store.drafts.create(
        conversacion_id=None,
        fuente_id=None,
        equipo_codigo="EX-03",
        equipo_verificado=True,
        tipo="correctiva",
        descripcion="Revisar rodamiento",
        prioridad="alta",
        codigo_alarma="E-214",
        justificacion="Pedido por el técnico",
    )


def test_listar_y_filtrar(agent_client, draft):
    assert [d["id"] for d in agent_client.get("/v1/ordenes-borrador").json()] == [str(draft.id)]
    pending = agent_client.get("/v1/ordenes-borrador", params={"estado": "borrador"}).json()
    assert len(pending) == 1
    assert agent_client.get("/v1/ordenes-borrador", params={"estado": "confirmada"}).json() == []


def test_confirmar(agent_client, draft):
    response = agent_client.post(
        f"/v1/ordenes-borrador/{draft.id}/confirmar", json={"resuelto_por": "Ana"}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["estado"] == "confirmada"
    assert body["resuelto_por"] == "Ana" and body["resuelto_en"] is not None


def test_descartar_y_no_se_puede_dos_veces(agent_client, draft):
    url = f"/v1/ordenes-borrador/{draft.id}"
    assert (
        agent_client.post(f"{url}/descartar", json={"resuelto_por": "Ana"}).json()["estado"]
        == "descartada"
    )
    again = agent_client.post(f"{url}/confirmar", json={"resuelto_por": "Luis"})
    assert again.status_code == 409


def test_borrador_inexistente_404(agent_client):
    response = agent_client.post(
        f"/v1/ordenes-borrador/{uuid4()}/confirmar", json={"resuelto_por": "Ana"}
    )
    assert response.status_code == 404


def test_resuelto_por_obligatorio(agent_client, draft):
    response = agent_client.post(f"/v1/ordenes-borrador/{draft.id}/confirmar", json={})
    assert response.status_code == 422


def test_origen_por_defecto_es_el_agente(agent_client, draft):
    (listed,) = agent_client.get("/v1/ordenes-borrador").json()
    assert listed["origen"] == "agente"
    assert listed["evento_id"] is None and listed["alarma"] is None
