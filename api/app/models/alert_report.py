"""Reporte privado de una alerta falsa o riesgosa."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

MOTIVOS_REPORTE = ("falsa", "duplicada", "peligrosa", "spam", "otro")
COMENTARIO_MAXIMO = 500


class AlertReport(Base):
    """Un reporte por usuario y alerta.

    La clave primaria compuesta hace que un segundo `INSERT` del mismo par
    choque contra la PK; el servicio lo trata como idempotente.
    """

    __tablename__ = "alert_reports"
    __table_args__ = (
        CheckConstraint(
            "reason IN ("
            + ", ".join(f"'{motivo}'" for motivo in MOTIVOS_REPORTE)
            + ")",
            name="ck_alert_reports_reason",
        ),
        Index("ix_alert_reports_user_id", "user_id"),
    )

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "alerts.id",
            ondelete="CASCADE",
            name="fk_alert_reports_alert_id",
        ),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
            name="fk_alert_reports_user_id",
        ),
        primary_key=True,
    )
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    comment: Mapped[str | None] = mapped_column(
        String(COMENTARIO_MAXIMO),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
