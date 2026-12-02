"""Tests de integración de alertas con PostGIS y RLS reales."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.main import app
from app.models.alert import Alert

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


def _cercanas(
    cliente: TestClient,
    cabecera: dict[str, str],
    *,
    lat: float = LATITUD,
    lon: float = LONGITUD,
    radius_m: int = 500,
    limit: int = 50,
):
    return cliente.get(
        "/alerts/nearby",
        params={
            "lat": lat,
            "lon": lon,
            "radius_m": radius_m,
            "limit": limit,
        },
        headers=cabecera,
    )


def _con_contexto(usuario_id: uuid.UUID):
    """Sesión de la API con el mismo contexto RLS que fija get_current_user."""
    session = SessionLocal()
    session.execute(
        select(func.set_config("app.current_user_id", str(usuario_id), True))
    )
    return session


def _detalle(cliente: TestClient, cabecera: dict[str, str], alerta_id):
    return cliente.get(f"/alerts/{alerta_id}", headers=cabecera)


def _propias(cliente: TestClient, cabecera: dict[str, str], **params):
    return cliente.get("/alerts/mine", params=params, headers=cabecera)


def _actualizar(
    cliente: TestClient,
    cabecera: dict[str, str],
    alerta_id,
    **cambios,
):
    return cliente.patch(
        f"/alerts/{alerta_id}", json=cambios, headers=cabecera
    )


def _vencer(usuario_id: uuid.UUID, alerta_id: uuid.UUID) -> None:
    with _con_contexto(usuario_id) as session:
        resultado = session.execute(
            update(Alert)
            .where(Alert.id == alerta_id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        assert resultado.rowcount == 1
        session.commit()


def test_crear_alerta_devuelve_las_coordenadas(cliente, usuario_a):
    _, cabecera = usuario_a

    respuesta = _crear_alerta(cliente, cabecera)

    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["kind"] == "accidente"
    assert cuerpo["latitude"] == pytest.approx(LATITUD)
    assert cuerpo["longitude"] == pytest.approx(LONGITUD)
    assert cuerpo["radius_m"] == 500
    assert "id" in cuerpo and "created_at" in cuerpo


def test_alerta_cercana_se_encuentra_y_lejana_no(cliente, usuario_a):
    _, cabecera = usuario_a
    _crear_alerta(cliente, cabecera)

    cerca = _cercanas(cliente, cabecera)
    lejos = _cercanas(cliente, cabecera, lat=LATITUD + 0.2, radius_m=5000)

    assert cerca.status_code == 200
    assert len(cerca.json()) == 1
    assert cerca.json()[0]["distance_m"] < 50
    assert lejos.status_code == 200
    assert lejos.json() == []


def test_alertas_ordenadas_por_distancia(cliente, usuario_a):
    _, cabecera = usuario_a
    # Otro `kind` evita que el test dependa de que DEDUP_RADIO_M quede por
    # debajo de la distancia entre ambas alertas.
    _crear_alerta(
        cliente,
        cabecera,
        description="Alerta lejana",
        kind="obra",
        latitude=LATITUD + 0.001,
    )
    _crear_alerta(cliente, cabecera, description="Alerta cercana")

    respuesta = _cercanas(cliente, cabecera, radius_m=5000)

    distancias = [alerta["distance_m"] for alerta in respuesta.json()]
    assert len(distancias) == 2
    assert distancias == sorted(distancias)
    assert distancias[0] < 1
    assert 100 < distancias[1] < 120


def test_alerta_vencida_desaparece_y_el_dueno_puede_borrarla(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    with _con_contexto(usuario_id) as session:
        resultado = session.execute(
            update(Alert)
            .where(Alert.id == uuid.UUID(creada["id"]))
            .values(
                expires_at=datetime.now(UTC) - timedelta(minutes=1)
            )
        )
        assert resultado.rowcount == 1
        session.commit()

    assert _cercanas(cliente, cabecera).json() == []
    borrado = cliente.delete(f"/alerts/{creada['id']}", headers=cabecera)
    assert borrado.status_code == 204


def test_alerta_desactivada_desaparece_y_el_dueno_puede_borrarla(
    cliente, usuario_a
):
    usuario_id, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    with _con_contexto(usuario_id) as session:
        resultado = session.execute(
            update(Alert)
            .where(Alert.id == uuid.UUID(creada["id"]))
            .values(is_active=False)
        )
        assert resultado.rowcount == 1
        session.commit()

    assert _cercanas(cliente, cabecera).json() == []

    borrado = cliente.delete(f"/alerts/{creada['id']}", headers=cabecera)
    assert borrado.status_code == 204


def test_otro_usuario_no_puede_borrar_una_alerta_ajena(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    intento = cliente.delete(f"/alerts/{creada['id']}", headers=cabecera_b)
    assert intento.status_code == 404

    # Sí puede verla: las alertas activas son públicas para usuarios logueados.
    assert len(_cercanas(cliente, cabecera_b).json()) == 1

    borrar_a = f"/alerts/{creada['id']}"
    assert cliente.delete(borrar_a, headers=cabecera_a).status_code == 204
    assert _cercanas(cliente, cabecera_a).json() == []
    assert cliente.delete(borrar_a, headers=cabecera_a).status_code == 404


def test_no_se_puede_insertar_una_alerta_a_nombre_de_otro(cliente, usuario_a):
    usuario_a_id, _ = usuario_a
    usuario_b_id, _ = _crear_usuario(cliente)

    with _con_contexto(usuario_a_id) as session:
        session.add(
            Alert(
                user_id=usuario_b_id,
                kind="obra",
                description="Intento de suplantación",
                location=WKTElement(f"POINT({LONGITUD} {LATITUD})", srid=4326),
                radius_m=500,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        with pytest.raises(DBAPIError):
            session.flush()
        session.rollback()


def test_sin_contexto_rls_no_ve_ninguna_fila(cliente, usuario_a):
    _, cabecera = usuario_a
    assert _crear_alerta(cliente, cabecera).status_code == 201

    with SessionLocal() as session:
        total = session.scalar(select(func.count()).select_from(Alert))

    assert total == 0


def test_sin_token_no_se_puede_usar_la_api(cliente):
    assert cliente.get("/alerts/nearby", params={"lat": 0, "lon": 0}).status_code == 401
    assert cliente.post("/alerts", json=_datos_alerta()).status_code == 401


@pytest.mark.parametrize(
    "cambios",
    [
        {"kind": "incendio"},
        {"latitude": 91},
        {"longitude": -181},
        {"radius_m": 10},
        {"description": "abc"},
    ],
)
def test_rechaza_datos_invalidos(cliente, usuario_a, cambios):
    _, cabecera = usuario_a

    respuesta = _crear_alerta(cliente, cabecera, **cambios)

    assert respuesta.status_code == 422


def test_detalle_muestra_una_alerta_activa(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    respuesta = _detalle(cliente, cabecera, creada["id"])

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["id"] == creada["id"]
    assert cuerpo["status"] == "active"


def test_detalle_de_alerta_vencida_solo_para_el_dueno(cliente, usuario_a):
    usuario_id, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    _vencer(usuario_id, uuid.UUID(creada["id"]))

    propia = _detalle(cliente, cabecera_a, creada["id"])
    ajena = _detalle(cliente, cabecera_b, creada["id"])

    assert propia.status_code == 200
    assert propia.json()["status"] == "expired"
    assert ajena.status_code == 404


def test_detalle_de_alerta_cerrada_solo_para_el_dueno(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()
    cerrada = _actualizar(cliente, cabecera_a, creada["id"], is_active=False)
    assert cerrada.status_code == 200

    propia = _detalle(cliente, cabecera_a, creada["id"])
    ajena = _detalle(cliente, cabecera_b, creada["id"])

    assert propia.status_code == 200
    assert propia.json()["status"] == "closed"
    assert ajena.status_code == 404


def test_detalle_inexistente_da_404(cliente, usuario_a):
    _, cabecera = usuario_a

    assert _detalle(cliente, cabecera, uuid.uuid4()).status_code == 404


def test_mine_devuelve_solo_las_alertas_propias(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    primera = _crear_alerta(cliente, cabecera_a, kind="accidente").json()
    segunda = _crear_alerta(cliente, cabecera_a, kind="obra").json()
    assert _crear_alerta(cliente, cabecera_b, kind="cierre").status_code == 201

    respuesta = _propias(cliente, cabecera_a)

    assert respuesta.status_code == 200, respuesta.text
    cuerpos = respuesta.json()
    assert {alerta["id"] for alerta in cuerpos} == {
        primera["id"],
        segunda["id"],
    }
    assert all(alerta["status"] == "active" for alerta in cuerpos)


def test_mine_incluye_vencidas_y_cerradas_y_filtra_por_estado(
    cliente, usuario_a
):
    usuario_id, cabecera = usuario_a
    activa = _crear_alerta(cliente, cabecera, kind="accidente").json()
    vencida = _crear_alerta(cliente, cabecera, kind="obra").json()
    cerrada = _crear_alerta(cliente, cabecera, kind="cierre").json()
    _vencer(usuario_id, uuid.UUID(vencida["id"]))
    assert _actualizar(
        cliente, cabecera, cerrada["id"], is_active=False
    ).status_code == 200

    todas = _propias(cliente, cabecera)

    assert todas.status_code == 200, todas.text
    estados = {
        alerta["id"]: alerta["status"] for alerta in todas.json()
    }
    assert estados == {
        activa["id"]: "active",
        vencida["id"]: "expired",
        cerrada["id"]: "closed",
    }

    filtradas = {
        estado: [
            alerta["id"]
            for alerta in _propias(cliente, cabecera, status=estado).json()
        ]
        for estado in ("active", "expired", "closed")
    }
    assert filtradas == {
        "active": [activa["id"]],
        "expired": [vencida["id"]],
        "closed": [cerrada["id"]],
    }


def test_mine_pagina_con_limit_y_offset(cliente, usuario_a):
    _, cabecera = usuario_a
    creadas = [
        _crear_alerta(cliente, cabecera, kind=kind).json()
        for kind in ("accidente", "obra", "cierre")
    ]

    primera_pagina = _propias(cliente, cabecera, limit=2).json()
    segunda_pagina = _propias(cliente, cabecera, limit=2, offset=2).json()

    assert len(primera_pagina) == 2
    assert len(segunda_pagina) == 1
    assert {
        alerta["id"] for alerta in primera_pagina + segunda_pagina
    } == {alerta["id"] for alerta in creadas}


def test_patch_extiende_la_vigencia(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()
    nueva = datetime.now(UTC) + timedelta(hours=2)

    respuesta = _actualizar(
        cliente, cabecera, creada["id"], expires_at=nueva.isoformat()
    )

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["status"] == "active"
    guardada = datetime.fromisoformat(cuerpo["expires_at"])
    assert abs((guardada - nueva).total_seconds()) < 1


def test_patch_cierra_y_saca_de_nearby(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    respuesta = _actualizar(
        cliente, cabecera, creada["id"], is_active=False
    )

    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["status"] == "closed"
    assert _cercanas(cliente, cabecera).json() == []
    assert _detalle(cliente, cabecera, creada["id"]).status_code == 200


def test_patch_rechaza_reabrir_combinar_o_no_enviar_cambios(
    cliente, usuario_a
):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()
    futuro = (datetime.now(UTC) + timedelta(hours=1)).isoformat()

    reabrir = _actualizar(cliente, cabecera, creada["id"], is_active=True)
    ambos = _actualizar(
        cliente,
        cabecera,
        creada["id"],
        is_active=False,
        expires_at=futuro,
    )
    vacio = _actualizar(cliente, cabecera, creada["id"])

    assert reabrir.status_code == 422
    assert ambos.status_code == 422
    assert vacio.status_code == 422


def test_patch_rechaza_vigencia_invalida(cliente, usuario_a):
    _, cabecera = usuario_a
    creada = _crear_alerta(cliente, cabecera).json()

    pasado = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    lejano = (datetime.now(UTC) + timedelta(days=8)).isoformat()
    sin_zona = datetime.now().isoformat()

    assert _actualizar(
        cliente, cabecera, creada["id"], expires_at=pasado
    ).status_code == 422
    assert _actualizar(
        cliente, cabecera, creada["id"], expires_at=lejano
    ).status_code == 422
    assert _actualizar(
        cliente, cabecera, creada["id"], expires_at=sin_zona
    ).status_code == 422


def test_patch_solo_el_dueno_puede_cambiar(cliente, usuario_a):
    _, cabecera_a = usuario_a
    _, cabecera_b = _crear_usuario(cliente)
    creada = _crear_alerta(cliente, cabecera_a).json()

    intento = _actualizar(
        cliente, cabecera_b, creada["id"], is_active=False
    )

    assert intento.status_code == 404
    assert (
        _detalle(cliente, cabecera_a, creada["id"]).json()["status"]
        == "active"
    )


def test_patch_no_toca_alertas_vencidas_ni_cerradas(cliente, usuario_a):
    usuario_id, cabecera = usuario_a
    vencida = _crear_alerta(cliente, cabecera, kind="accidente").json()
    cerrada = _crear_alerta(cliente, cabecera, kind="obra").json()
    _vencer(usuario_id, uuid.UUID(vencida["id"]))
    assert _actualizar(
        cliente, cabecera, cerrada["id"], is_active=False
    ).status_code == 200

    futuro = (datetime.now(UTC) + timedelta(hours=1)).isoformat()

    assert _actualizar(
        cliente, cabecera, vencida["id"], expires_at=futuro
    ).status_code == 409
    assert _actualizar(
        cliente, cabecera, cerrada["id"], expires_at=futuro
    ).status_code == 409


def test_patch_inexistente_da_404(cliente, usuario_a):
    _, cabecera = usuario_a

    respuesta = _actualizar(
        cliente, cabecera, uuid.uuid4(), is_active=False
    )

    assert respuesta.status_code == 404


def test_detalle_mine_y_patch_sin_token_dan_401(cliente):
    alerta_id = uuid.uuid4()

    assert cliente.get(f"/alerts/{alerta_id}").status_code == 401
    assert cliente.get("/alerts/mine").status_code == 401
    assert cliente.patch(
        f"/alerts/{alerta_id}", json={"is_active": False}
    ).status_code == 401
