"""Confirmación de que una alerta sigue vigente."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class AlertConfirmation(Base):
    """Una confirmación por usuario y alerta.

    La clave primaria compuesta hace que la idempotencia la garantice la base:
    un segundo `INSERT` del mismo par choca contra la PK.
    """

    __tablename__ = "alert_confirmations"
    __table_args__ = (Index("ix_alert_confirmations_user_id", "user_id"),)

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "alerts.id",
            ondelete="CASCADE",
            name="fk_alert_confirmations_alert_id",
        ),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
            name="fk_alert_confirmations_user_id",
        ),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
