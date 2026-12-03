"""Validación de los schemas de alertas, sin base de datos."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.alert import (
    COMENTARIO_MAXIMO,
    VIGENCIA_POR_DEFECTO,
    AlertCreate,
    AlertReportCreate,
    AlertUpdate,
)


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
    faltante = alerta.expires_at - datetime.now(UTC)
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
    pasado = datetime.now(UTC) - timedelta(minutes=1)

    with pytest.raises(ValidationError):
        AlertCreate(**_datos(expires_at=pasado))


def test_rechaza_expires_at_demasiado_lejano():
    lejano = datetime.now(UTC) + timedelta(days=8)

    with pytest.raises(ValidationError):
        AlertCreate(**_datos(expires_at=lejano))


def test_update_permite_cerrar():
    cambio = AlertUpdate(is_active=False)

    assert cambio.is_active is False
    assert cambio.expires_at is None


def test_update_permite_extender():
    nueva = datetime.now(UTC) + timedelta(hours=1)

    cambio = AlertUpdate(expires_at=nueva)

    assert cambio.expires_at == nueva


@pytest.mark.parametrize(
    "datos",
    [
        {},
        {"is_active": True},
        {
            "is_active": False,
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
        {"expires_at": datetime.now(UTC) - timedelta(minutes=1)},
        {"expires_at": datetime.now(UTC) + timedelta(days=8)},
        {"expires_at": datetime.now()},
    ],
)
def test_update_rechaza_combinaciones_invalidas(datos):
    with pytest.raises(ValidationError):
        AlertUpdate(**datos)


def test_reporte_sin_comentario():
    reporte = AlertReportCreate(reason="spam")

    assert reporte.comment is None


def test_reporte_quita_espacios_del_comentario():
    reporte = AlertReportCreate(reason="otro", comment="  auto mal estacionado  ")

    assert reporte.comment == "auto mal estacionado"


@pytest.mark.parametrize("comentario", ["", "   ", "\n\t "])
def test_reporte_convierte_comentario_vacio_en_null(comentario: str):
    reporte = AlertReportCreate(reason="otro", comment=comentario)

    assert reporte.comment is None


def test_reporte_acepta_comentario_en_el_limite():
    comentario = "x" * COMENTARIO_MAXIMO

    reporte = AlertReportCreate(reason="otro", comment=comentario)

    assert reporte.comment == comentario


def test_reporte_rechaza_comentario_demasiado_largo():
    with pytest.raises(ValidationError):
        AlertReportCreate(
            reason="otro", comment="x" * (COMENTARIO_MAXIMO + 1)
        )


def test_reporte_rechaza_motivo_invalido():
    with pytest.raises(ValidationError):
        AlertReportCreate(reason="mentira")
