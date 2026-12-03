"""Schemas de creación y consulta de alertas."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TipoAlerta = Literal["accidente", "obra", "cierre", "clima", "otro"]
EstadoAlerta = Literal["active", "expired", "closed"]
MotivoReporte = Literal["falsa", "duplicada", "peligrosa", "spam", "otro"]

RADIO_POR_DEFECTO_M = 500
RADIO_MINIMO_M = 50
RADIO_MAXIMO_M = 5000
COMENTARIO_MAXIMO = 500
VIGENCIA_POR_DEFECTO = timedelta(hours=24)
VIGENCIA_MAXIMA = timedelta(days=7)


def _expira_por_defecto() -> datetime:
    return datetime.now(UTC) + VIGENCIA_POR_DEFECTO


def validar_vigencia(valor: datetime) -> datetime:
    """Regla única para crear y extender: futuro y como máximo siete días."""
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise ValueError("expires_at debe incluir zona horaria")

    ahora = datetime.now(UTC)
    if valor <= ahora:
        raise ValueError("expires_at debe estar en el futuro")
    if valor > ahora + VIGENCIA_MAXIMA:
        raise ValueError("expires_at no puede superar los 7 días")
    return valor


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
        return validar_vigencia(valor)


class AlertUpdate(BaseModel):
    """Cambios del dueño sobre una alerta activa.

    `expires_at` extiende la vigencia y `is_active=false` la cierra. No se
    admite reabrir ni combinar ambos cambios en la misma petición.
    """

    expires_at: datetime | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _validar_cambio(self) -> Self:
        if (self.expires_at is None) == (self.is_active is None):
            raise ValueError("Debe enviar expires_at o is_active, pero no ambos")
        if self.is_active is True:
            raise ValueError("Solo se puede cerrar la alerta (is_active=false)")
        if self.expires_at is not None:
            validar_vigencia(self.expires_at)
        return self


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
    status: EstadoAlerta
    confirmations_count: int = 0
    last_confirmed_at: datetime | None = None


class AlertNearbyResponse(AlertResponse):
    distance_m: float


class AlertDetailResponse(AlertResponse):
    is_confirmed_by_me: bool = False


class AlertMineResponse(AlertResponse):
    """Vista del dueño: agrega el resumen privado de reportes."""

    reports_count: int = 0
    reports_by_reason: dict[MotivoReporte, int] = Field(default_factory=dict)


class AlertReportCreate(BaseModel):
    reason: MotivoReporte
    comment: str | None = Field(default=None, max_length=COMENTARIO_MAXIMO)

    @field_validator("comment", mode="before")
    @classmethod
    def _limpiar_comentario(cls, valor: object) -> object:
        if isinstance(valor, str):
            return valor.strip() or None
        return valor
