"""Tests de integración de la recuperación de contraseña.

Usan Postgres y Redis reales (DB 15). El envío de correo se reemplaza por una
función que guarda el token, así no hace falta SMTP.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import password_reset

pytestmark = pytest.mark.integration

PASSWORD = "clave-de-prueba-123"
PASSWORD_NUEVA = "clave-nueva-456789"


def _email() -> str:
    return f"auth-test-{uuid.uuid4().hex}@ejemplo.com"


@pytest.fixture
def cliente(entorno_auth) -> TestClient:
    return TestClient(app)


@pytest.fixture
def correos(monkeypatch) -> list[tuple[str, str]]:
    """Reemplaza el SMTP y devuelve los (destinatario, token) enviados."""
    enviados: list[tuple[str, str]] = []

    def falso(destinatario: str, token: str) -> bool:
        enviados.append((destinatario, token))
        return True

    monkeypatch.setattr(password_reset, "enviar_correo", falso)
    return enviados


def _registrar(cliente: TestClient, email: str, password: str = PASSWORD):
    return cliente.post(
        "/auth/register",
        json={"email": email, "password": password},
    )


def _login(cliente: TestClient, email: str, password: str = PASSWORD):
    return cliente.post(
        "/auth/login",
        json={"email": email, "password": password},
    )


def _pedir_enlace(cliente: TestClient, email: str):
    return cliente.post("/auth/forgot-password", json={"email": email})


def test_pedido_manda_un_enlace(cliente: TestClient, correos):
    email = _email()
    assert _registrar(cliente, email).status_code == 201

    respuesta = _pedir_enlace(cliente, email)

    assert respuesta.status_code == 204
    assert len(correos) == 1
    destinatario, token = correos[0]
    assert destinatario == email
    assert len(token) >= 16


def test_email_inexistente_no_revela_nada(cliente: TestClient, correos):
    respuesta = _pedir_enlace(cliente, "auth-test-nadie@ejemplo.com")

    assert respuesta.status_code == 204
    assert correos == []


def test_email_mayusculas_encuentra_la_cuenta(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)

    assert _pedir_enlace(cliente, email.upper()).status_code == 204
    assert [destinatario for destinatario, _ in correos] == [email]


def test_reset_cambia_la_clave_y_la_vieja_deja_de_servir(
    cliente: TestClient, correos
):
    email = _email()
    _registrar(cliente, email)
    _pedir_enlace(cliente, email)
    _, token = correos[0]

    respuesta = cliente.post(
        "/auth/reset-password",
        json={"token": token, "password": PASSWORD_NUEVA},
    )
    assert respuesta.status_code == 204

    assert _login(cliente, email, PASSWORD_NUEVA).status_code == 200
    assert _login(cliente, email, PASSWORD).status_code == 401


def test_token_sirve_una_sola_vez(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)
    _pedir_enlace(cliente, email)
    _, token = correos[0]

    assert (
        cliente.post(
            "/auth/reset-password",
            json={"token": token, "password": PASSWORD_NUEVA},
        ).status_code
        == 204
    )
    respuesta = cliente.post(
        "/auth/reset-password",
        json={"token": token, "password": "otra-clave-123456"},
    )

    assert respuesta.status_code == 400


def test_token_invalido_devuelve_400(cliente: TestClient):
    respuesta = cliente.post(
        "/auth/reset-password",
        json={"token": "x" * 32, "password": PASSWORD_NUEVA},
    )

    assert respuesta.status_code == 400
    assert "no es válido" in respuesta.json()["detail"]


def test_reset_cierra_las_sesiones_abiertas(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)
    sesion = _login(cliente, email)
    assert sesion.status_code == 200
    token_sesion = sesion.json()["access_token"]

    _pedir_enlace(cliente, email)
    _, token = correos[0]
    assert (
        cliente.post(
            "/auth/reset-password",
            json={"token": token, "password": PASSWORD_NUEVA},
        ).status_code
        == 204
    )

    respuesta = cliente.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token_sesion}"},
    )

    assert respuesta.status_code == 401


def test_reset_libera_el_bloqueo_por_intentos(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)

    # Cinco fallos dejan la cuenta bloqueada 15 minutos.
    for _ in range(5):
        assert _login(cliente, email, "clave-equivocada-1").status_code == 401
    assert _login(cliente, email, PASSWORD).status_code == 429

    _pedir_enlace(cliente, email)
    _, token = correos[0]
    assert (
        cliente.post(
            "/auth/reset-password",
            json={"token": token, "password": PASSWORD_NUEVA},
        ).status_code
        == 204
    )

    assert _login(cliente, email, PASSWORD_NUEVA).status_code == 200


def test_pedidos_limitados_por_email(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)

    for _ in range(password_reset.MAX_PEDIDOS_POR_EMAIL):
        assert _pedir_enlace(cliente, email).status_code == 204

    assert len(correos) == password_reset.MAX_PEDIDOS_POR_EMAIL
    # El cuarto pedido responde igual, pero no manda otro correo.
    assert _pedir_enlace(cliente, email).status_code == 204
    assert len(correos) == password_reset.MAX_PEDIDOS_POR_EMAIL


def test_clave_corta_no_gasta_el_token(cliente: TestClient, correos):
    email = _email()
    _registrar(cliente, email)
    _pedir_enlace(cliente, email)
    _, token = correos[0]

    respuesta = cliente.post(
        "/auth/reset-password",
        json={"token": token, "password": "corta"},
    )
    assert respuesta.status_code == 422

    # El token sigue vivo y sirve con una clave válida.
    assert (
        cliente.post(
            "/auth/reset-password",
            json={"token": token, "password": PASSWORD_NUEVA},
        ).status_code
        == 204
    )
