"""Validación de los datos de suscripción Web Push (sin infraestructura)."""

import pytest
from pydantic import ValidationError

from app.schemas.push import PushSubscriptionCreate

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
KEYS = {"p256dh": "B" * 87, "auth": "a" * 22}


def _datos(**cambios) -> dict:
    datos = {"endpoint": ENDPOINT, "keys": KEYS}
    datos.update(cambios)
    return datos


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc123",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
        "https://web.push.apple.com/QGxhbWU",
    ],
)
def test_acepta_los_servicios_de_push_conocidos(endpoint: str) -> None:
    datos = PushSubscriptionCreate(**_datos(endpoint=endpoint))
    assert datos.endpoint == endpoint


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/abc123",
        "https://127.0.0.1/push",
        "https://localhost/push",
        "https://fcm.googleapis.com.evil.example/push",
        "https://example.com/push",
    ],
)
def test_rechaza_endpoints_que_no_son_de_un_servicio_conocido(
    endpoint: str,
) -> None:
    # Sin lista blanca, el endpoint sería un SSRF: el servidor haría POSTs a
    # cualquier URL que eligiera el cliente.
    with pytest.raises(ValidationError):
        PushSubscriptionCreate(**_datos(endpoint=endpoint))


def test_exige_claves_y_coordenadas_validas() -> None:
    with pytest.raises(ValidationError):
        PushSubscriptionCreate(**_datos(keys={"p256dh": "corta", "auth": "a" * 22}))

    with pytest.raises(ValidationError):
        PushSubscriptionCreate(**_datos(latitude=100, longitude=0))

    with pytest.raises(ValidationError):
        PushSubscriptionCreate(**_datos(longitude=200))


def test_una_coordenada_sola_se_descarta() -> None:
    datos = PushSubscriptionCreate(**_datos(latitude=-25.17))
    assert datos.latitude is None
    assert datos.longitude is None
