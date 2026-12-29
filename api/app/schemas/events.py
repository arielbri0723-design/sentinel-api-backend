"""Schemas de los eventos que genera el cliente del piloto medido."""

import uuid
from typing import Literal, Self

from pydantic import BaseModel, model_validator

TipoEventoCliente = Literal["app_open", "alert_view", "push_click"]


class PilotEventCreate(BaseModel):
    """Solo eventos de cliente: los de servidor los registra la propia API."""

    type: TipoEventoCliente
    alert_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _alert_id_solo_en_vistas(self) -> Self:
        if self.type == "alert_view" and self.alert_id is None:
            raise ValueError("alert_view requiere alert_id")
        if self.type != "alert_view" and self.alert_id is not None:
            raise ValueError("alert_id solo se admite en alert_view")
        return self
