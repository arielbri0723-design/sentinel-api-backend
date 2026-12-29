import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class PushSubscription(Base):
    """Suscripción Web Push de un dispositivo.

    La clave primaria es propia y no compuesta porque un mismo usuario puede
    tener varios dispositivos. La unicidad `(user_id, endpoint)` permite
    actualizar la misma suscripción sin duplicarla. RLS limita cada fila a su
    dueño; el reparto de avisos recorre a los usuarios fijando su contexto.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "endpoint",
            name="uq_push_subscriptions_user_endpoint",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_push_user"),
        nullable=False,
        index=True,
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    p256dh: Mapped[str] = mapped_column(String(255), nullable=False)
    auth: Mapped[str] = mapped_column(String(255), nullable=False)
    # Ubicación aproximada al activar las notificaciones: se usa solo para
    # elegir qué avisos son de la zona. Es opcional.
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
