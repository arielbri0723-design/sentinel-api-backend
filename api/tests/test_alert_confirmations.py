"""Tests de integración de las confirmaciones de alertas."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.main import app
from app.models.alert import Alert
from app.models.alert_confirmation import AlertConfirmation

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


def _confirmar(cliente: TestClient, cabecera: dict[str, str], alerta_id):
    return cliente.post(
        f"/alerts/{alerta_id}/confirmations", headers=cabecera
    )


def _retirar(cliente: TestClient, cabecera: dict[str, str], alerta_id):
    return cliente.delete(
        f"/alerts/{alerta_id}/confirmations", headers=cabecera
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


def test_confirmar_alerta_ajena_actualiza_contadores(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    respuesta = _confirmar(cliente, cabecera_b, creada["id"])

    assert respuesta.status_code == 204, respuesta.text

    detalle_b = _detalle(cliente, cabecera_b, creada["id"])
    assert detalle_b.status_code == 200
    cuerpo_b = detalle_b.json()
    assert cuerpo_b["confirmations_count"] == 1
    assert cuerpo_b["last_confirmed_at"] is not None
    assert cuerpo_b["is_confirmed_by_me"] is True

    detalle_a = _detalle(cliente, cabecera_a, creada["id"]).json()
    assert detalle_a["confirmations_count"] == 1
    assert detalle_a["is_confirmed_by_me"] is False


def test_confirmar_dos_veces_no_duplica(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204

    assert (
        _detalle(cliente, cabecera_b, creada["id"]).json()[
            "confirmations_count"
        ]
        == 1
    )


def test_no_se_puede_confirmar_la_propia_alerta(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    respuesta = _confirmar(cliente, cabecera, creada["id"])

    assert respuesta.status_code == 409
    assert (
        _detalle(cliente, cabecera, creada["id"]).json()[
            "confirmations_count"
        ]
        == 0
    )


def test_confirmar_alerta_vencida_ajena_da_404(cliente, usuario_a):
    usuario_id, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    _vencer(usuario_id, uuid.UUID(creada["id"]))

    respuesta = _confirmar(cliente, cabecera_b, creada["id"])

    assert respuesta.status_code == 404


def test_confirmar_alerta_cerrada_ajena_da_404(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200

    respuesta = _confirmar(cliente, cabecera_b, creada["id"])

    assert respuesta.status_code == 404


def test_confirmar_inexistente_da_404(cliente, usuario_a):
    _, cabecera = usuario_a

    assert _confirmar(cliente, cabecera, uuid.uuid4()).status_code == 404


def test_retirar_confirmacion_es_idempotente(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204

    assert _retirar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert _retirar(cliente, cabecera_b, creada["id"]).status_code == 204

    detalle = _detalle(cliente, cabecera_b, creada["id"]).json()
    assert detalle["confirmations_count"] == 0
    assert detalle["last_confirmed_at"] is None
    assert detalle["is_confirmed_by_me"] is False


def test_retirar_solo_borra_la_confirmacion_propia(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    _, cabecera_c = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert _confirmar(cliente, cabecera_c, creada["id"]).status_code == 204

    assert _retirar(cliente, cabecera_b, creada["id"]).status_code == 204

    assert (
        _detalle(cliente, cabecera_a, creada["id"]).json()[
            "confirmations_count"
        ]
        == 1
    )
    assert (
        _detalle(cliente, cabecera_c, creada["id"]).json()[
            "is_confirmed_by_me"
        ]
        is True
    )


def test_las_confirmaciones_aparecen_en_nearby_y_mine(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204

    cercana = _cercanas(cliente, cabecera_a).json()[0]
    propia = _propias(cliente, cabecera_a).json()[0]

    assert cercana["confirmations_count"] == 1
    assert cercana["last_confirmed_at"] is not None
    assert propia["confirmations_count"] == 1
    assert propia["last_confirmed_at"] is not None


def test_el_contador_no_mezcla_alertas(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    confirmada = _crear_alerta(
        cliente, cabecera_a, kind="accidente"
    ).json()
    sin_confirmar = _crear_alerta(
        cliente, cabecera_a, kind="obra"
    ).json()
    assert _confirmar(cliente, cabecera_b, confirmada["id"]).status_code == 204

    detalle = _detalle(cliente, cabecera_a, sin_confirmar["id"]).json()

    assert detalle["confirmations_count"] == 0
    assert detalle["last_confirmed_at"] is None


def test_dos_confirmaciones_simultaneas_no_duplican(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    def confirmar(_: int) -> int:
        with TestClient(app) as hilo:
            return hilo.post(
                f"/alerts/{creada['id']}/confirmations",
                headers=cabecera_b,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        estados = list(pool.map(confirmar, range(2)))

    assert estados == [204, 204]
    assert (
        _detalle(cliente, cabecera_b, creada["id"]).json()[
            "confirmations_count"
        ]
        == 1
    )


def test_no_se_puede_insertar_una_confirmacion_a_nombre_de_otro(
    cliente, usuario_a
):
    usuario_a_id, cabecera_a = usuario_a
    usuario_b_id, _ = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    with _con_contexto(usuario_a_id) as session:
        session.add(
            AlertConfirmation(
                alert_id=uuid.UUID(creada["id"]),
                user_id=usuario_b_id,
            )
        )
        with pytest.raises(DBAPIError):
            session.flush()
        session.rollback()


def test_retirar_funciona_aunque_la_alerta_ya_no_sea_visible(
    cliente, usuario_a
):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    assert _confirmar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert cliente.patch(
        f"/alerts/{creada['id']}",
        json={"is_active": False},
        headers=cabecera_a,
    ).status_code == 200

    assert _retirar(cliente, cabecera_b, creada["id"]).status_code == 204
    assert (
        _propias(cliente, cabecera_a).json()[0]["confirmations_count"] == 0
    )


def test_sin_token_no_se_puede_confirmar(cliente):
    alerta_id = uuid.uuid4()

    assert cliente.post(
        f"/alerts/{alerta_id}/confirmations"
    ).status_code == 401
    assert cliente.delete(
        f"/alerts/{alerta_id}/confirmations"
    ).status_code == 401
