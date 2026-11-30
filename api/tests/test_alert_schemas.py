"""Validación de los schemas de alertas, sin base de datos."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas.alert import AlertCreate, VIGENCIA_POR_DEFECTO


def _datos(**cambios) -> dict:
    base = {
        "kind": "accidente",
        "description": "Choque en la avenida",
        "latitude": -34.6037,
        "longitude": -58.3816,
    }
    base.update(cambios)
    return base


def test_valores_por_defecto():
    alerta = AlertCreate(**_datos())

    assert alerta.radius_m == 500
    faltante = alerta.expires_at - datetime.now(timezone.utc)
    assert VIGENCIA_POR_DEFECTO - timedelta(minutes=1) < faltante
    assert faltante <= VIGENCIA_POR_DEFECTO


def test_descripcion_quita_espacios():
    alerta = AlertCreate(**_datos(description="  choque leve  "))

    assert alerta.description == "choque leve"


def test_acepta_los_limites_de_coordenadas():
    alerta = AlertCreate(**_datos(latitude=-90, longitude=180))
    assert alerta.latitude == -90
    assert alerta.longitude == 180


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("kind", "incendio"),
        ("latitude", -90.1),
        ("latitude", 90.1),
        ("longitude", -180.1),
        ("longitude", 180.1),
        ("radius_m", 49),
        ("radius_m", 5001),
        ("description", "abc"),
    ],
)
def test_rechaza_valores_invalidos(campo: str, valor):
    with pytest.raises(ValidationError):
        AlertCreate(**_datos(**{campo: valor}))


def test_rechaza_descripcion_solo_con_espacios():
    with pytest.raises(ValidationError):
        AlertCreate(**_datos(description="       "))


def test_rechaza_expires_at_sin_zona_horaria():
    with pytest.raises(ValidationError):
        AlertCreate(**_datos(expires_at=datetime.now()))


def test_rechaza_expires_at_en_el_pasado():
    pasado = datetime.now(timezone.utc) - timedelta(minutes=1)

    with pytest.raises(ValidationError):
        AlertCreate(**_datos(expires_at=pasado))


def test_rechaza_expires_at_demasiado_lejano():
    lejano = datetime.now(timezone.utc) + timedelta(days=8)

    with pytest.raises(ValidationError):
        AlertCreate(**_datos(expires_at=lejano))
