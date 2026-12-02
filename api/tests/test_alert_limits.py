"""Tests de integración de la cuota y la deduplicación de alertas."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import limits
from app.cache import get_redis
from app.database import SessionLocal
from app.main import app
from app.models.alert import Alert
from app.services import alerts as alerts_service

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


def _con_contexto(usuario_id: uuid.UUID):
    """Sesión de la API con el mismo contexto RLS que fija get_current_user."""
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def test_cuarta_alerta_en_el_mismo_minuto_devuelve_429(cliente, usuario_a):
    _, cabecera = usuario_a

    for kind in ("accidente", "obra", "cierre"):
        assert _crear_alerta(cliente, cabecera, kind=kind).status_code == 201

    cuarta = _crear_alerta(cliente, cabecera, kind="clima")

    assert cuarta.status_code == 429
    assert int(cuarta.headers["Retry-After"]) > 0


def test_el_cupo_por_hora_tambien_corta(cliente, usuario_a):
    usuario_id, cabecera = usuario_a

    for kind in ("accidente", "obra", "cierre"):
        assert _crear_alerta(cliente, cabecera, kind=kind).status_code == 201

    # Se llena la ventana larga con publicaciones directas (sin pasar por la
    # corta) y se vacía la corta: así la siguiente petición solo puede ser
    # rechazada por el límite por hora.
    for _ in range(limits.LIMITE_LARGO - limits.LIMITE_CORTO):
        assert limits.consumir_publicacion(
            usuario_id, limite_corto=limits.LIMITE_LARGO
        ).permitido
    get_redis().delete(limits.clave_corta(usuario_id))

    bloqueada = _crear_alerta(cliente, cabecera, kind="clima")

    assert bloqueada.status_code == 429
    assert int(bloqueada.headers["Retry-After"]) > 0


def test_dos_usuarios_no_comparten_cupo(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)

    for kind in ("accidente", "obra", "cierre"):
        assert _crear_alerta(cliente, cabecera_a, kind=kind).status_code == 201

    assert _crear_alerta(cliente, cabecera_a, kind="clima").status_code == 429
    assert _crear_alerta(cliente, cabecera_b, kind="clima").status_code == 201


def test_el_cupo_se_repone_al_borrar_la_ventana(cliente, usuario_a):
    usuario_id, cabecera = usuario_a

    for kind in ("accidente", "obra", "cierre"):
        assert _crear_alerta(cliente, cabecera, kind=kind).status_code == 201
    assert _crear_alerta(cliente, cabecera, kind="clima").status_code == 429

    get_redis().delete(limits.clave_corta(usuario_id))

    assert _crear_alerta(cliente, cabecera, kind="clima").status_code == 201


def test_la_ventana_deslizante_no_permite_dos_rafagas(entorno_auth):
    usuario_id = uuid.uuid4()
    opciones = {
        "ventana_corta_s": 3,
        "ventana_larga_s": 60,
        "limite_corto": 2,
        "limite_largo": 10,
    }

    assert limits.consumir_publicacion(usuario_id, **opciones).permitido
    sleep(1.5)
    assert limits.consumir_publicacion(usuario_id, **opciones).permitido
    assert limits.consumir_publicacion(usuario_id, **opciones).permitido is False

    # A la primera publicación ya se le venció la ventana; la segunda sigue
    # contando. Con una ventana fija el contador se habría reiniciado entero.
    sleep(1.8)
    assert limits.consumir_publicacion(usuario_id, **opciones).permitido
    assert limits.consumir_publicacion(usuario_id, **opciones).permitido is False


def test_si_falla_el_insert_se_devuelve_el_cupo(
    cliente, usuario_a, monkeypatch
):
    usuario_id, cabecera = usuario_a

    def _falla(*_args, **_kwargs):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(alerts_service, "crear_alerta", _falla)
    with TestClient(app, raise_server_exceptions=False) as fallando:
        respuesta = fallando.post(
            "/alerts", json=_datos_alerta(), headers=cabecera
        )

    assert respuesta.status_code == 500
    cliente_redis = get_redis()
    assert cliente_redis.zcard(limits.clave_corta(usuario_id)) == 0
    assert cliente_redis.zcard(limits.clave_larga(usuario_id)) == 0


def test_dos_publicaciones_simultaneas_no_duplican(cliente, usuario_a):
    _, cabecera = usuario_a
    datos = _datos_alerta()

    def publicar(_: int) -> int:
        with TestClient(app) as hilo:
            return hilo.post(
                "/alerts", json=datos, headers=cabecera
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        estados = list(pool.map(publicar, range(2)))

    assert sorted(estados) == [201, 409]


def test_duplicado_cercano_devuelve_409(cliente, usuario_a):
    _, cabecera = usuario_a
    assert _crear_alerta(cliente, cabecera).status_code == 201

    repetida = _crear_alerta(cliente, cabecera)

    assert repetida.status_code == 409
    assert "similar" in repetida.json()["detail"]


def test_misma_categoria_lejos_no_es_duplicado(cliente, usuario_a):
    _, cabecera = usuario_a
    assert _crear_alerta(cliente, cabecera).status_code == 201

    # 0.002 grados de latitud son ~222 m: fuera del radio de 100 m.
    lejos = _crear_alerta(cliente, cabecera, latitude=LATITUD + 0.002)

    assert lejos.status_code == 201


def test_otra_categoria_en_el_mismo_punto_no_es_duplicado(cliente, usuario_a):
    _, cabecera = usuario_a
    assert _crear_alerta(cliente, cabecera, kind="accidente").status_code == 201

    assert _crear_alerta(cliente, cabecera, kind="obra").status_code == 201


def test_duplicado_fuera_de_la_ventana_no_bloquea(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    with _con_contexto(usuario_id) as session:
        session.execute(
            update(Alert)
            .where(Alert.id == uuid.UUID(creada["id"]))
            .values(
                created_at=datetime.now(UTC) - timedelta(minutes=31)
            )
        )
        session.commit()

    assert _crear_alerta(cliente, cabecera).status_code == 201


def test_un_duplicado_no_consume_cupo(cliente, usuario_a):
    _, cabecera = usuario_a
    assert _crear_alerta(cliente, cabecera).status_code == 201

    assert _crear_alerta(cliente, cabecera).status_code == 409
    assert _crear_alerta(cliente, cabecera).status_code == 409

    # Si los duplicados hubieran consumido cupo, estas dos ya darían 429.
    for kind in ("obra", "cierre"):
        assert _crear_alerta(cliente, cabecera, kind=kind).status_code == 201

    assert _crear_alerta(cliente, cabecera, kind="clima").status_code == 429


def test_consultar_y_borrar_no_consumen_cupo(cliente, usuario_a):
    _, cabecera = usuario_a
    primera = _crear_alerta(cliente, cabecera, kind="accidente").json()
    assert _crear_alerta(cliente, cabecera, kind="obra").status_code == 201

    for _ in range(5):
        assert cliente.get(
            "/alerts/nearby",
            params={"lat": LATITUD, "lon": LONGITUD},
            headers=cabecera,
        ).status_code == 200

    assert cliente.delete(
        f"/alerts/{primera['id']}", headers=cabecera
    ).status_code == 204

    assert _crear_alerta(cliente, cabecera, kind="cierre").status_code == 201


def test_sin_token_no_se_consume_cupo(cliente, usuario_a):
    usuario_id, _ = usuario_a

    assert cliente.post("/alerts", json=_datos_alerta()).status_code == 401
    assert get_redis().exists(limits.clave_corta(usuario_id)) == 0
