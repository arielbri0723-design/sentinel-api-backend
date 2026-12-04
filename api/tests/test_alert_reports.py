"""Tests de integración de los reportes privados de alertas."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.main import app
from app.models.alert import Alert
from app.models.alert_report import AlertReport

pytestmark = pytest.mark.integration

PASSWORD = "clave-de-prueba-123"
LATITUD = -34.6037
LONGITUD = -58.3816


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


def _datos_alerta(**cambios) -> dict:
    datos = {
        "kind": "accidente",
        "description": "Choque en la avenida",
        "latitude": LATITUD,
        "longitude": LONGITUD,
    }
    datos.update(cambios)
    return datos


def _crear_alerta(cliente: TestClient, cabecera: dict[str, str], **cambios):
    return cliente.post(
        "/alerts",
        json=_datos_alerta(**cambios),
        headers=cabecera,
    )


def _detalle(cliente: TestClient, cabecera: dict[str, str], alerta_id):
    return cliente.get(f"/alerts/{alerta_id}", headers=cabecera)


def _cercanas(cliente: TestClient, cabecera: dict[str, str]):
    return cliente.get(
        "/alerts/nearby",
        params={"lat": LATITUD, "lon": LONGITUD},
        headers=cabecera,
    )


def _propias(cliente: TestClient, cabecera: dict[str, str]):
    return cliente.get("/alerts/mine", headers=cabecera)


def _reportar(
    cliente: TestClient,
    cabecera: dict[str, str],
    alerta_id,
    motivo: str = "spam",
    comentario: str | None = None,
):
    cuerpo: dict = {"reason": motivo}
    if comentario is not None:
        cuerpo["comment"] = comentario
    return cliente.post(
        f"/alerts/{alerta_id}/reports",
        json=cuerpo,
        headers=cabecera,
    )


def _retirar_reporte(
    cliente: TestClient,
    cabecera: dict[str, str],
    alerta_id,
):
    return cliente.delete(
        f"/alerts/{alerta_id}/reports",
        headers=cabecera,
    )


def _con_contexto(usuario_id: uuid.UUID):
    """Sesión de la API con el mismo contexto RLS que fija get_current_user."""
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def _vencer(usuario_id: uuid.UUID, alerta_id: uuid.UUID) -> None:
    with _con_contexto(usuario_id) as session:
        resultado = session.execute(
            update(Alert)
            .where(Alert.id == alerta_id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        assert resultado.rowcount == 1
        session.commit()


def _propia(cliente: TestClient, cabecera: dict[str, str], alerta_id) -> dict:
    for alerta in _propias(cliente, cabecera).json():
        if alerta["id"] == str(alerta_id):
            return alerta
    raise AssertionError("La alerta no aparece en /alerts/mine")


def test_reportar_alerta_ajena_aparece_en_mine_del_dueno(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    respuesta = _reportar(
        cliente, cabecera_b, creada["id"], "peligrosa", "Auto en contramano"
    )

    assert respuesta.status_code == 204, respuesta.text
    propia = _propia(cliente, cabecera_a, creada["id"])
    assert propia["reports_count"] == 1
    assert propia["reports_by_reason"] == {"peligrosa": 1}


def test_el_reporte_es_privado_y_no_oculta_la_alerta(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    _, cabecera_c = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 204

    cercanas = _cercanas(cliente, cabecera_c)
    assert cercanas.status_code == 200
    assert any(alerta["id"] == creada["id"] for alerta in cercanas.json())

    detalle_c = _detalle(cliente, cabecera_c, creada["id"])
    assert detalle_c.status_code == 200
    assert "reports_count" not in detalle_c.json()
    assert "reports_by_reason" not in detalle_c.json()

    detalle_b = _detalle(cliente, cabecera_b, creada["id"])
    assert "reports_count" not in detalle_b.json()


def test_doble_reporte_no_duplica_y_prevalece_el_primero(
    cliente, usuario_a
):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    assert (
        _reportar(cliente, cabecera_b, creada["id"], "spam").status_code
        == 204
    )
    assert (
        _reportar(cliente, cabecera_b, creada["id"], "falsa").status_code
        == 204
    )

    propia = _propia(cliente, cabecera_a, creada["id"])
    assert propia["reports_count"] == 1
    assert propia["reports_by_reason"] == {"spam": 1}


def test_no_se_puede_reportar_la_propia_alerta(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    respuesta = _reportar(cliente, cabecera, creada["id"])

    assert respuesta.status_code == 409
    assert _propia(cliente, cabecera, creada["id"])["reports_count"] == 0


def test_reportar_alerta_vencida_ajena_da_404(cliente, usuario_a):
    usuario_id, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    _vencer(usuario_id, uuid.UUID(creada["id"]))

    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 404


def test_reportar_alerta_cerrada_ajena_da_404(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200

    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 404


def test_reportar_inexistente_da_404(cliente, usuario_a):
    _, cabecera = usuario_a

    assert _reportar(cliente, cabecera, uuid.uuid4()).status_code == 404


def test_motivo_invalido_da_422(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    respuesta = _reportar(cliente, cabecera_b, creada["id"], "mentira")

    assert respuesta.status_code == 422


def test_comentario_demasiado_largo_da_422(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    respuesta = _reportar(
        cliente, cabecera_b, creada["id"], "otro", "x" * 501
    )

    assert respuesta.status_code == 422


def test_el_desglose_agrupa_por_motivo(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    _, cabecera_c = _crear_usuario(cliente)
    _, cabecera_d = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    assert _reportar(cliente, cabecera_b, creada["id"], "spam").status_code == 204
    assert (
        _reportar(cliente, cabecera_c, creada["id"], "falsa").status_code
        == 204
    )
    assert _reportar(cliente, cabecera_d, creada["id"], "spam").status_code == 204

    propia = _propia(cliente, cabecera_a, creada["id"])
    assert propia["reports_count"] == 3
    assert propia["reports_by_reason"] == {"spam": 2, "falsa": 1}


def test_los_reportes_no_se_mezclan_entre_alertas(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    reportada = _crear_alerta(cliente, cabecera_a, kind="accidente").json()
    limpia = _crear_alerta(cliente, cabecera_a, kind="obra").json()
    assert _reportar(cliente, cabecera_b, reportada["id"]).status_code == 204

    assert _propia(cliente, cabecera_a, reportada["id"])["reports_count"] == 1
    assert _propia(cliente, cabecera_a, limpia["id"])["reports_count"] == 0
    assert _propia(cliente, cabecera_a, limpia["id"])["reports_by_reason"] == {}


def test_el_dueno_ve_reportes_aunque_la_alerta_este_cerrada(
    cliente, usuario_a
):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200

    propia = _propia(cliente, cabecera_a, creada["id"])
    assert propia["status"] == "closed"
    assert propia["reports_count"] == 1


def test_el_comentario_vacio_queda_en_null(cliente, usuario_a):
    usuario_id, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert (
        _reportar(
            cliente, cabecera_b, creada["id"], "otro", "   "
        ).status_code
        == 204
    )

    with _con_contexto(usuario_id) as session:
        comentario = session.execute(
            select(AlertReport.comment).where(
                AlertReport.alert_id == uuid.UUID(creada["id"])
            )
        ).scalar_one()

    assert comentario is None


def test_no_se_puede_insertar_un_reporte_a_nombre_de_otro(
    cliente, usuario_a
):
    _, cabecera_a = usuario_a
    usuario_b_id, _ = _crear_usuario(cliente)
    usuario_c_id, _ = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    with _con_contexto(usuario_b_id) as session:
        session.add(
            AlertReport(
                alert_id=uuid.UUID(creada["id"]),
                user_id=usuario_c_id,
                reason="spam",
            )
        )
        with pytest.raises(DBAPIError):
            session.flush()
        session.rollback()


def test_retirar_reporte_propio_actualiza_el_desglose(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert (
        _reportar(cliente, cabecera_b, creada["id"], "spam").status_code
        == 204
    )
    assert _propia(cliente, cabecera_a, creada["id"])["reports_count"] == 1

    assert _retirar_reporte(cliente, cabecera_b, creada["id"]).status_code == 204

    propia = _propia(cliente, cabecera_a, creada["id"])
    assert propia["reports_count"] == 0
    assert propia["reports_by_reason"] == {}


def test_retirar_reporte_es_idempotente(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 204

    assert _retirar_reporte(cliente, cabecera_b, creada["id"]).status_code == 204
    assert _retirar_reporte(cliente, cabecera_b, creada["id"]).status_code == 204


def test_no_se_puede_retirar_el_reporte_de_otro(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    _, cabecera_c = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 204

    # RLS filtra la fila ajena: la petición es idempotente y no borra nada.
    assert _retirar_reporte(cliente, cabecera_c, creada["id"]).status_code == 204
    # El dueño ve el reporte por la política SELECT, pero no puede borrarlo.
    assert _retirar_reporte(cliente, cabecera_a, creada["id"]).status_code == 204
    assert _propia(cliente, cabecera_a, creada["id"])["reports_count"] == 1


def test_el_reportero_puede_retirar_su_reporte_con_la_alerta_cerrada(
    cliente, usuario_a
):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _reportar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200

    assert _retirar_reporte(cliente, cabecera_b, creada["id"]).status_code == 204
    assert _propia(cliente, cabecera_a, creada["id"])["reports_count"] == 0


def test_sin_token_no_se_puede_retirar_un_reporte(cliente):
    alerta_id = uuid.uuid4()

    assert cliente.delete(f"/alerts/{alerta_id}/reports").status_code == 401


def test_sin_token_no_se_puede_reportar(cliente):
    alerta_id = uuid.uuid4()

    assert cliente.post(
        f"/alerts/{alerta_id}/reports", json={"reason": "spam"}
    ).status_code == 401
