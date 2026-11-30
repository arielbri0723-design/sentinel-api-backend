"""Schemas de creación y consulta de alertas."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TipoAlerta = Literal["accidente", "obra", "cierre", "clima", "otro"]

RADIO_POR_DEFECTO_M = 500
RADIO_MINIMO_M = 50
RADIO_MAXIMO_M = 5000
VIGENCIA_POR_DEFECTO = timedelta(hours=24)
VIGENCIA_MAXIMA = timedelta(days=7)


def _expira_por_defecto() -> datetime:
    return datetime.now(timezone.utc) + VIGENCIA_POR_DEFECTO


class AlertCreate(BaseModel):
    kind: TipoAlerta
    description: str = Field(min_length=5, max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: int = Field(
        default=RADIO_POR_DEFECTO_M,
        ge=RADIO_MINIMO_M,
        le=RADIO_MAXIMO_M,
    )
    expires_at: datetime = Field(default_factory=_expira_por_defecto)

    @field_validator("description", mode="before")
    @classmethod
    def _quitar_espacios(cls, valor: object) -> object:
        return valor.strip() if isinstance(valor, str) else valor

    @field_validator("expires_at")
    @classmethod
    def _validar_vigencia(cls, valor: datetime) -> datetime:
        if valor.tzinfo is None or valor.utcoffset() is None:
            raise ValueError("expires_at debe incluir zona horaria")

        ahora = datetime.now(timezone.utc)
        if valor <= ahora:
            raise ValueError("expires_at debe estar en el futuro")
        if valor > ahora + VIGENCIA_MAXIMA:
            raise ValueError("expires_at no puede superar los 7 días")
        return valor


class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: TipoAlerta
    description: str
    latitude: float
    longitude: float
    radius_m: int
    created_at: datetime
    expires_at: datetime


class AlertNearbyResponse(AlertResponse):
    distance_m: float
