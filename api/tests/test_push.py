"""Suscripciones Web Push con PostGIS/RLS reales y envío simulado."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import SessionLocal
from app.main import app
from app.models.push_subscription import PushSubscription
from app.services import push as push_service

pytestmark = pytest.mark.integration

PASSWORD = "clave-de-prueba-123"
LATITUD = -25.1599
LONGITUD = -57.4750


def _crear_usuario(cliente: TestClient) -> tuple[uuid.UUID, dict[str, str]]:
    email = f"auth-test-{uuid.uuid4().hex}@ejemplo.com"
    registro = cliente.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert registro.status_code == 201, registro.text
    acceso = cliente.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert acceso.status_code == 200, acceso.text
    cabecera = {"Authorization": f"Bearer {acceso.json()['access_token']}"}
    return uuid.UUID(registro.json()["id"]), cabecera


def _con_contexto(usuario_id: uuid.UUID):
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def _cuerpo(endpoint: str, **cambios) -> dict:
    datos = {
        "endpoint": endpoint,
        "keys": {"p256dh": "B" * 87, "auth": "a" * 22},
        "latitude": LATITUD,
        "longitude": LONGITUD,
    }
    datos.update(cambios)
    return datos


def _suscribir(cliente, cabecera, endpoint: str, **cambios):
    return cliente.post(
        "/push/subscriptions",
        json=_cuerpo(endpoint, **cambios),
        headers=cabecera,
    )


@pytest.fixture
def cliente(entorno_auth) -> TestClient:
    return TestClient(app)


def test_suscripcion_propia_y_borrado(cliente):
    usuario_id, cabecera = _crear_usuario(cliente)
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"

    respuesta = _suscribir(cliente, cabecera, endpoint)
    assert respuesta.status_code == 204, respuesta.text

    with _con_contexto(usuario_id) as session:
        filas = session.execute(select(PushSubscription)).scalars().all()
        assert len(filas) == 1
        assert filas[0].endpoint == endpoint
        assert filas[0].latitude == pytest.approx(LATITUD)

    respuesta = cliente.request(
        "DELETE",
        "/push/subscriptions",
        json={"endpoint": endpoint},
        headers=cabecera,
    )
    assert respuesta.status_code == 204, respuesta.text

    with _con_contexto(usuario_id) as session:
        total = session.execute(
            select(func.count()).select_from(PushSubscription)
        ).scalar_one()
        assert total == 0


def test_rls_oculta_las_suscripciones_ajenas(cliente):
    usuario_a, cabecera_a = _crear_usuario(cliente)
    usuario_b, _ = _crear_usuario(cliente)
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"

    assert _suscribir(cliente, cabecera_a, endpoint).status_code == 204

    with _con_contexto(usuario_b) as session:
        total = session.execute(
            select(func.count()).select_from(PushSubscription)
        ).scalar_one()
    assert total == 0

    with _con_contexto(usuario_a) as session:
        total = session.execute(
            select(func.count()).select_from(PushSubscription)
        ).scalar_one()
    assert total == 1


def test_repetir_el_alta_actualiza_sin_duplicar(cliente):
    usuario_id, cabecera = _crear_usuario(cliente)
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"
    assert _suscribir(cliente, cabecera, endpoint).status_code == 204
    assert (
        _suscribir(
            cliente,
            cabecera,
            endpoint,
            latitude=-25.20,
            longitude=-57.50,
        ).status_code
        == 204
    )

    with _con_contexto(usuario_id) as session:
        filas = session.execute(select(PushSubscription)).scalars().all()
        assert len(filas) == 1
        assert filas[0].latitude == pytest.approx(-25.20)

    # Una sincronización sin coordenadas (por ejemplo al abrir la app sin
    # permiso de ubicación) no debe borrar la zona ya conocida.
    assert (
        _suscribir(
            cliente,
            cabecera,
            endpoint,
            latitude=None,
            longitude=None,
        ).status_code
        == 204
    )
    with _con_contexto(usuario_id) as session:
        fila = session.execute(select(PushSubscription)).scalar_one()
        assert fila.latitude == pytest.approx(-25.20)


def test_enviar_aviso_solo_a_los_dispositivos_de_la_zona(
    cliente,
    monkeypatch,
):
    dueno_id, _ = _crear_usuario(cliente)
    vecino_id, cabecera_vecino = _crear_usuario(cliente)
    lejos_id, cabecera_lejos = _crear_usuario(cliente)

    endpoint_vecino = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"
    endpoint_lejos = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"
    assert (
        _suscribir(cliente, cabecera_vecino, endpoint_vecino).status_code == 204
    )
    assert (
        _suscribir(
            cliente,
            cabecera_lejos,
            endpoint_lejos,
            latitude=0.0,
            longitude=0.0,
        ).status_code
        == 204
    )

    enviados: list[dict] = []

    def falso_webpush(**kwargs):
        enviados.append(kwargs)

    monkeypatch.setattr(push_service, "configurado", lambda: True)
    monkeypatch.setattr(push_service, "webpush", falso_webpush)

    alerta_id = uuid.uuid4()
    total = push_service.enviar_aviso(
        push_service.Aviso(
            alert_id=alerta_id,
            owner_id=dueno_id,
            kind="accidente",
            description="Árbol caído sobre la ruta",
            latitude=LATITUD,
            longitude=LONGITUD,
        ),
        # Acota el envío a las cuentas del test: la base local es la del
        # piloto y puede tener suscripciones reales.
        usuario_ids=[dueno_id, vecino_id, lejos_id],
    )

    assert total == 1
    assert len(enviados) == 1
    assert enviados[0]["subscription_info"]["endpoint"] == endpoint_vecino
    payload = json.loads(enviados[0]["data"])
    assert payload["url"] == f"/a/{alerta_id}"
    assert "Árbol caído" in payload["body"]


def test_la_prueba_llega_a_los_dispositivos_propios(
    cliente,
    monkeypatch,
):
    usuario_id, cabecera = _crear_usuario(cliente)
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"
    assert _suscribir(cliente, cabecera, endpoint).status_code == 204

    enviados: list[dict] = []
    monkeypatch.setattr(push_service, "configurado", lambda: True)
    monkeypatch.setattr(
        push_service,
        "webpush",
        lambda **kwargs: enviados.append(kwargs),
    )

    with _con_contexto(usuario_id) as session:
        total = push_service.enviar_prueba(session, usuario_id)

    assert total == 1
    assert enviados[0]["subscription_info"]["endpoint"] == endpoint
    payload = json.loads(enviados[0]["data"])
    assert payload["url"] == "/"
