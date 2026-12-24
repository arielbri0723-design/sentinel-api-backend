"""Marca cuentas internas, agrega `last_seen_at` y crea `pilot_events`.

Las cuentas internas (equipo, pruebas, demo y siembra) se excluyen de las
métricas del piloto. `last_seen_at` guarda la última actividad registrada.
`pilot_events` es append-only: la API solo puede leer e insertar sus propios
eventos (RLS por usuario) y nunca guarda IP, user-agent ni ubicación.

Revision ID: 0009_piloto_instrumentado
Revises: 0008_push_suscripciones
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_piloto_instrumentado"
down_revision: str | None = "0008_push_suscripciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_internal",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Las cuentas ya existentes de demo, siembra y diagnóstico son internas.
    op.execute(
        "UPDATE users SET is_internal = true "
        "WHERE email LIKE '%@example.com' OR email LIKE '%@ejemplo.com'"
    )

    op.create_table(
        "pilot_events",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=False),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column(
            "alert_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('app_open', 'alert_view', 'push_click', "
            "'alert_publish', 'confirm', 'report', 'push_subscribe')",
            name="ck_pilot_events_type",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_pilot_events_user_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"],
            ["alerts.id"],
            name="fk_pilot_events_alert_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_pilot_events"),
    )
    op.create_index(
        "ix_pilot_events_user_created",
        "pilot_events",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_pilot_events_type_created",
        "pilot_events",
        ["event_type", "created_at"],
    )
    op.create_index(
        "ix_pilot_events_created_at",
        "pilot_events",
        ["created_at"],
    )
    op.create_index(
        "ix_pilot_events_alert_id",
        "pilot_events",
        ["alert_id"],
    )

    op.execute("ALTER TABLE pilot_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pilot_events FORCE ROW LEVEL SECURITY")

    op.execute(
        "CREATE POLICY pilot_events_select ON pilot_events "
        f"FOR SELECT TO sentinel_app USING (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY pilot_events_insert ON pilot_events "
        f"FOR INSERT TO sentinel_app WITH CHECK (user_id = {_USUARIO_ACTUAL})"
    )

    # Append-only para la API: sin UPDATE ni DELETE. El borrado en cascada de
    # una cuenta ocurre por la FK, no por un permiso de la aplicación.
    op.execute("GRANT SELECT, INSERT ON TABLE pilot_events TO sentinel_app")
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE pilot_events_id_seq TO sentinel_app"
    )


def downgrade() -> None:
    op.drop_table("pilot_events")
    op.drop_column("users", "last_seen_at")
    op.drop_column("users", "is_internal")
