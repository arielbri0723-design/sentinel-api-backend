"""Tests de integración del job de retención de alertas vencidas."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.database import SessionLocal
from app.jobs.retention import purgar_vencidas
from app.main import app
from app.models.alert import Alert
from app.models.alert_confirmation import AlertConfirmation
from app.models.alert_report import AlertReport

pytestmark = pytest.mark.integration

PASSWORD = "clave-de-prueba-123"
LATITUD = -34.6037
LONGITUD = -58.3816
DIAS_RETENCION = 30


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


@pytest.fixture
def usuario_a(cliente: TestClient) -> tuple[uuid.UUID, dict[str, str]]:
    return _crear_usuario(cliente)


def _crear_alerta(
    cliente: TestClient,
    cabecera: dict[str, str],
    **cambios,
):
    datos = {
        "kind": "accidente",
        "description": "Choque en la avenida",
        "latitude": LATITUD,
        "longitude": LONGITUD,
    }
    datos.update(cambios)
    return cliente.post("/alerts", json=datos, headers=cabecera)


def _con_contexto(usuario_id: uuid.UUID):
    """Sesión de la API con el mismo contexto RLS que fija get_current_user."""
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def _envejecer(
    usuario_id: uuid.UUID,
    alerta_id: uuid.UUID,
    dias: int,
) -> None:
    with _con_contexto(usuario_id) as session:
        resultado = session.execute(
            update(Alert)
            .where(Alert.id == alerta_id)
            .values(expires_at=datetime.now(UTC) - timedelta(days=dias))
        )
        assert resultado.rowcount == 1
        session.commit()


def _purgar(
    usuario_ids: list[uuid.UUID],
    *,
    days: int = DIAS_RETENCION,
) -> int:
    with SessionLocal() as session:
        return purgar_vencidas(
            session,
            days=days,
            usuario_ids=usuario_ids,
        )


def test_purga_solo_las_vencidas_fuera_de_gracia(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    vieja = _crear_alerta(cliente, cabecera, kind="accidente").json()
    reciente = _crear_alerta(cliente, cabecera, kind="obra").json()
    activa = _crear_alerta(cliente, cabecera, kind="cierre").json()
    _envejecer(usuario_id, uuid.UUID(vieja["id"]), DIAS_RETENCION + 1)
    _envejecer(usuario_id, uuid.UUID(reciente["id"]), DIAS_RETENCION - 1)

    assert _purgar([usuario_id]) == 1

    ids = {
        alerta["id"]
        for alerta in cliente.get("/alerts/mine", headers=cabecera).json()
    }
    assert vieja["id"] not in ids
    assert reciente["id"] in ids
    assert activa["id"] in ids


def test_purga_varios_usuarios_y_arrastra_confirmaciones_y_reportes(
    cliente, usuario_a
):
    usuario_a_id, cabecera_a = usuario_a
    usuario_b_id, cabecera_b = _crear_usuario(cliente)
    usuario_c_id, cabecera_c = _crear_usuario(cliente)
    alerta_a = _crear_alerta(cliente, cabecera_a, kind="accidente").json()
    alerta_b = _crear_alerta(cliente, cabecera_b, kind="obra").json()

    assert cliente.post(
        f"/alerts/{alerta_a['id']}/confirmations",
        headers=cabecera_c,
    ).status_code == 204
    assert cliente.post(
        f"/alerts/{alerta_a['id']}/reports",
        json={"reason": "spam"},
        headers=cabecera_c,
    ).status_code == 204

    _envejecer(usuario_a_id, uuid.UUID(alerta_a["id"]), DIAS_RETENCION + 1)
    _envejecer(usuario_b_id, uuid.UUID(alerta_b["id"]), DIAS_RETENCION + 1)

    assert _purgar([usuario_a_id, usuario_b_id]) == 2

    assert cliente.get("/alerts/mine", headers=cabecera_a).json() == []
    assert cliente.get("/alerts/mine", headers=cabecera_b).json() == []

    with _con_contexto(usuario_c_id) as session:
        confirmaciones = session.execute(
            select(func.count())
            .select_from(AlertConfirmation)
            .where(AlertConfirmation.alert_id == uuid.UUID(alerta_a["id"]))
        ).scalar_one()
        reportes = session.execute(
            select(func.count())
            .select_from(AlertReport)
            .where(AlertReport.alert_id == uuid.UUID(alerta_a["id"]))
        ).scalar_one()

    assert confirmaciones == 0
    assert reportes == 0


def test_la_purga_dirigida_no_toca_a_otros_usuarios(cliente, usuario_a):
    usuario_a_id, cabecera_a = usuario_a
    usuario_b_id, cabecera_b = _crear_usuario(cliente)
    alerta_a = _crear_alerta(cliente, cabecera_a, kind="accidente").json()
    alerta_b = _crear_alerta(cliente, cabecera_b, kind="obra").json()
    _envejecer(usuario_a_id, uuid.UUID(alerta_a["id"]), DIAS_RETENCION + 1)
    _envejecer(usuario_b_id, uuid.UUID(alerta_b["id"]), DIAS_RETENCION + 1)

    assert _purgar([usuario_a_id]) == 1

    propias_b = cliente.get("/alerts/mine", headers=cabecera_b).json()
    assert [alerta["id"] for alerta in propias_b] == [alerta_b["id"]]


def test_una_alerta_cerrada_pero_no_vencida_se_conserva(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera,
    ).status_code == 200

    assert _purgar([usuario_id]) == 0

    ids = {
        alerta["id"]
        for alerta in cliente.get("/alerts/mine", headers=cabecera).json()
    }
    assert creada["id"] in ids


def test_dias_cero_borra_toda_alerta_vencida(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()
    _envejecer(usuario_id, uuid.UUID(creada["id"]), 0)

    assert _purgar([usuario_id], days=0) == 1

    assert cliente.get("/alerts/mine", headers=cabecera).json() == []
