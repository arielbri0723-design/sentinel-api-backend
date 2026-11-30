"""Crea la tabla de alertas geolocalizadas y sus políticas RLS.

Revision ID: 0002_alertas
Revises: 0001_usuarios
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography
from sqlalchemy.dialects import postgresql

revision: str = "0002_alertas"
down_revision: str | None = "0001_usuarios"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TIPOS = "'accidente', 'obra', 'cierre', 'clima', 'otro'"
# `nullif` evita que un GUC vacío (el valor que deja Postgres al cerrar la
# transacción) rompa el cast a uuid: queda NULL y la política niega el acceso.
_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column(
            "location",
            Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column(
            "radius_m",
            sa.Integer(),
            server_default=sa.text("500"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.CheckConstraint(f"kind IN ({_TIPOS})", name="ck_alerts_kind"),
        sa.CheckConstraint(
            "radius_m BETWEEN 50 AND 5000",
            name="ck_alerts_radius",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_alerts_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_alerts"),
    )
    op.create_index("ix_alerts_user_id", "alerts", ["user_id"])
    op.create_index(
        "ix_alerts_activa_expira",
        "alerts",
        ["is_active", "expires_at"],
    )
    op.create_index(
        "ix_alerts_location",
        "alerts",
        ["location"],
        postgresql_using="gist",
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE alerts TO sentinel_app"
    )
    op.execute("ALTER TABLE alerts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alerts FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY alerts_select ON alerts FOR SELECT TO sentinel_app "
        f"USING (is_active AND expires_at > now() AND {_USUARIO_ACTUAL} IS NOT NULL)"
    )
    op.execute(
        "CREATE POLICY alerts_insert ON alerts FOR INSERT TO sentinel_app "
        f"WITH CHECK (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY alerts_update ON alerts FOR UPDATE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL}) "
        f"WITH CHECK (user_id = {_USUARIO_ACTUAL})"
    )
    op.execute(
        "CREATE POLICY alerts_delete ON alerts FOR DELETE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL} AND is_active AND expires_at > now())"
    )


def downgrade() -> None:
    op.drop_table("alerts")
