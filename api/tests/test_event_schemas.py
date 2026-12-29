"""Validación de los eventos del piloto medido (sin infraestructura)."""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.events import PilotEventCreate


@pytest.mark.parametrize("tipo", ["app_open", "push_click"])
def test_acepta_eventos_de_cliente_sin_alerta(tipo: str) -> None:
    evento = PilotEventCreate(type=tipo)
    assert evento.alert_id is None


def test_alert_view_exige_alerta() -> None:
    alerta_id = uuid.uuid4()
    evento = PilotEventCreate(type="alert_view", alert_id=str(alerta_id))
    assert evento.alert_id == alerta_id

    with pytest.raises(ValidationError):
        PilotEventCreate(type="alert_view")


@pytest.mark.parametrize("tipo", ["app_open", "push_click"])
def test_solo_alert_view_lleva_alert_id(tipo: str) -> None:
    with pytest.raises(ValidationError):
        PilotEventCreate(type=tipo, alert_id=uuid.uuid4())


@pytest.mark.parametrize(
    "tipo",
    ["alert_publish", "confirm", "report", "push_subscribe", "otro", ""],
)
def test_no_acepta_eventos_de_servidor_ni_desconocidos(tipo: str) -> None:
    # El cliente no puede inventar eventos que la API registra sola.
    with pytest.raises(ValidationError):
        PilotEventCreate(type=tipo)
