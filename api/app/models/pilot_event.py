"""Evento mínimo para medir el uso del piloto.

No guarda IP, user-agent, ubicación ni texto libre: usuario, tipo, alerta
opcional (solo en `alert_view`) y hora. La API solo inserta sus propios
eventos y no puede modificarlos ni borrarlos.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class PilotEvent(Base):
    __tablename__ = "pilot_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('app_open', 'alert_view', 'push_click', "
            "'alert_publish', 'confirm', 'report', 'push_subscribe')",
            name="ck_pilot_events_type",
        ),
        Index("ix_pilot_events_user_created", "user_id", "created_at"),
        Index("ix_pilot_events_type_created", "event_type", "created_at"),
        Index("ix_pilot_events_created_at", "created_at"),
        Index("ix_pilot_events_alert_id", "alert_id"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=False),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
            name="fk_pilot_events_user_id",
        ),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "alerts.id",
            ondelete="SET NULL",
            name="fk_pilot_events_alert_id",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
