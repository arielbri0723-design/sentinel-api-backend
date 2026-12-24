"""Eventos del piloto medido con PostGIS y RLS reales."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.database import SessionLocal
from app.main import app
from app.models.pilot_event import PilotEvent
from app.models.user import User

pytestmark = pytest.mark.integration

PASSWORD = "clave-de-prueba-123"
LATITUD = -25.1729
LONGITUD = -57.4778


@pytest.fixture
def cliente(entorno_auth) -> TestClient:
    return TestClient(app)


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
    """Sesión de la API con el mismo contexto RLS que fija get_current_user."""
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def _eventos(usuario_id: uuid.UUID) -> list[PilotEvent]:
    with _con_contexto(usuario_id) as session:
        return list(
            session.execute(
                select(PilotEvent)
                .where(PilotEvent.user_id == usuario_id)
                .order_by(PilotEvent.id)
            ).scalars()
        )


def _tipos(usuario_id: uuid.UUID) -> list[str]:
    return [evento.event_type for evento in _eventos(usuario_id)]


def _crear_alerta(cliente: TestClient, cabecera: dict[str, str], **cambios):
    datos = {
        "kind": "accidente",
        "description": "Choque en la avenida",
        "latitude": LATITUD,
        "longitude": LONGITUD,
    }
    datos.update(cambios)
    return cliente.post("/alerts", json=datos, headers=cabecera)


def _evento(cliente: TestClient, cabecera: dict[str, str], **cuerpo):
    return cliente.post("/events", json=cuerpo, headers=cabecera)


def test_app_open_registra_evento_y_ultima_actividad(cliente):
    usuario_id, cabecera = _crear_usuario(cliente)

    with SessionLocal() as session:
        usuario = session.get(User, usuario_id)
        assert usuario.is_internal is False
        assert usuario.last_seen_at is None

    respuesta = _evento(cliente, cabecera, type="app_open")
    assert respuesta.status_code == 204, respuesta.text

    eventos = _eventos(usuario_id)
    assert [evento.event_type for evento in eventos] == ["app_open"]
    assert eventos[0].alert_id is None
    assert eventos[0].created_at is not None

    with SessionLocal() as session:
        session.expire_all()
        assert session.get(User, usuario_id).last_seen_at is not None


def test_alert_view_valida_que_la_alerta_sea_visible(cliente):
    _, cabecera_a = _crear_usuario(cliente)
    usuario_b, cabecera_b = _crear_usuario(cliente)
    alerta = _crear_alerta(cliente, cabecera_a).json()

    assert _evento(
        cliente, cabecera_b, type="alert_view", alert_id=alerta["id"]
    ).status_code == 204
    vistas = [
        evento
        for evento in _eventos(usuario_b)
        if evento.event_type == "alert_view"
    ]
    assert len(vistas) == 1
    assert str(vistas[0].alert_id) == alerta["id"]

    # Un UUID inexistente no deja evento huérfano.
    assert _evento(
        cliente, cabecera_b, type="alert_view", alert_id=str(uuid.uuid4())
    ).status_code == 404
    assert _tipos(usuario_b) == ["alert_view"]

    # El dueño puede ver su propia alerta aunque ya esté cerrada.
    assert cliente.patch(
        f"/alerts/{alerta['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200
    assert _evento(
        cliente, cabecera_a, type="alert_view", alert_id=alerta["id"]
    ).status_code == 204

    # Otro usuario ya no ve la alerta cerrada y no se registra la vista.
    assert _evento(
        cliente, cabecera_b, type="alert_view", alert_id=alerta["id"]
    ).status_code == 404
    assert _tipos(usuario_b) == ["alert_view"]


def test_eventos_son_privados_entre_usuarios(cliente):
    usuario_a, cabecera_a = _crear_usuario(cliente)
    usuario_b, cabecera_b = _crear_usuario(cliente)

    assert _evento(cliente, cabecera_a, type="app_open").status_code == 204
    assert _evento(cliente, cabecera_b, type="app_open").status_code == 204

    with _con_contexto(usuario_a) as session:
        visibles = session.execute(select(PilotEvent)).scalars().all()
        assert {evento.user_id for evento in visibles} == {usuario_a}

    with _con_contexto(usuario_b) as session:
        visibles = session.execute(select(PilotEvent)).scalars().all()
        assert {evento.user_id for evento in visibles} == {usuario_b}


def test_rls_impide_insertar_eventos_de_otro_usuario(cliente):
    usuario_a, _ = _crear_usuario(cliente)
    usuario_b, _ = _crear_usuario(cliente)

    with _con_contexto(usuario_a) as session:
        session.add(PilotEvent(user_id=usuario_b, event_type="app_open"))
        with pytest.raises(DBAPIError):
            session.commit()
        session.rollback()

    assert _eventos(usuario_b) == []


def test_la_api_no_puede_modificar_ni_borrar_eventos(cliente):
    usuario_id, cabecera = _crear_usuario(cliente)
    assert _evento(cliente, cabecera, type="app_open").status_code == 204

    with _con_contexto(usuario_id) as session:
        with pytest.raises(ProgrammingError):
            session.execute(
                update(PilotEvent).values(event_type="push_click")
            )
        session.rollback()

    with _con_contexto(usuario_id) as session:
        with pytest.raises(ProgrammingError):
            session.execute(delete(PilotEvent))
        session.rollback()

    assert _tipos(usuario_id) == ["app_open"]


def test_servidor_registra_un_solo_evento_por_accion_real(cliente):
    usuario_a, cabecera_a = _crear_usuario(cliente)
    usuario_b, cabecera_b = _crear_usuario(cliente)
    usuario_c, cabecera_c = _crear_usuario(cliente)

    alerta = _crear_alerta(cliente, cabecera_a).json()
    assert _tipos(usuario_a) == ["alert_publish"]

    # Confirmar dos veces es idempotente: la segunda no suma evento.
    for _ in range(2):
        assert cliente.post(
            f"/alerts/{alerta['id']}/confirmations", headers=cabecera_b
        ).status_code == 204
    # Reportar dos veces tampoco (prevalece el primero).
    for _ in range(2):
        assert cliente.post(
            f"/alerts/{alerta['id']}/reports",
            json={"reason": "falsa"},
            headers=cabecera_c,
        ).status_code == 204
    # Suscribir dos veces el mismo endpoint actualiza, no duplica el evento.
    endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"
    for latitud in (LATITUD, -25.20):
        assert cliente.post(
            "/push/subscriptions",
            json={
                "endpoint": endpoint,
                "keys": {"p256dh": "B" * 87, "auth": "a" * 22},
                "latitude": latitud,
                "longitude": LONGITUD,
            },
            headers=cabecera_b,
        ).status_code == 204

    assert _tipos(usuario_b) == ["confirm", "push_subscribe"]
    assert _tipos(usuario_c) == ["report"]
    for usuario_id in (usuario_a, usuario_b, usuario_c):
        for evento in _eventos(usuario_id):
            assert evento.alert_id is None
        with SessionLocal() as session:
            session.expire_all()
            assert session.get(User, usuario_id).last_seen_at is not None


def test_borrar_la_alerta_conserva_los_eventos(cliente):
    usuario_a, cabecera_a = _crear_usuario(cliente)
    usuario_b, cabecera_b = _crear_usuario(cliente)
    alerta = _crear_alerta(cliente, cabecera_a).json()

    assert _evento(
        cliente, cabecera_b, type="alert_view", alert_id=alerta["id"]
    ).status_code == 204
    assert cliente.delete(
        f"/alerts/{alerta['id']}", headers=cabecera_a
    ).status_code == 204

    vista = [
        evento
        for evento in _eventos(usuario_b)
        if evento.event_type == "alert_view"
    ]
    assert len(vista) == 1
    assert vista[0].alert_id is None

    publicacion = [
        evento
        for evento in _eventos(usuario_a)
        if evento.event_type == "alert_publish"
    ]
    assert len(publicacion) == 1
    assert publicacion[0].alert_id is None
