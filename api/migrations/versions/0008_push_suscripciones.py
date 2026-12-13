"""Crea las suscripciones Web Push y sus políticas RLS.

Cada fila es un dispositivo suscripto a las notificaciones. La política deja
ver y modificar solo las suscripciones del usuario fijado en la transacción;
el reparto de avisos recorre a los usuarios y fija su contexto, igual que el
job de retención.

Revision ID: 0008_push_suscripciones
Revises: 0007_retirar_reportes
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_push_suscripciones"
down_revision: str | None = "0007_retirar_reportes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.create_table(
        "push_subscriptions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=255), nullable=False),
        sa.Column("auth", sa.String(length=255), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_push_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_push_subscriptions"),
        sa.UniqueConstraint(
            "user_id",
            "endpoint",
            name="uq_push_subscriptions_user_endpoint",
        ),
    )
    op.create_index(
        "ix_push_subscriptions_user_id",
        "push_subscriptions",
        ["user_id"],
    )

    op.execute("ALTER TABLE push_subscriptions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE push_subscriptions FORCE ROW LEVEL SECURITY")

    op.execute(
        "CREATE POLICY push_select ON push_subscriptions "
        f"FOR SELECT TO sentinel_app USING (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY push_insert ON push_subscriptions "
        f"FOR INSERT TO sentinel_app WITH CHECK (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY push_update ON push_subscriptions "
        f"FOR UPDATE TO sentinel_app USING (user_id = {_USUARIO_ACTUAL}) "
        f"WITH CHECK (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY push_delete ON push_subscriptions "
        f"FOR DELETE TO sentinel_app USING (user_id = {_USUARIO_ACTUAL})"
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE push_subscriptions "
        "TO sentinel_app"
    )


def downgrade() -> None:
    op.drop_table("push_subscriptions")
