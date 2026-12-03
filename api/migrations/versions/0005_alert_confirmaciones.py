"""Crea las confirmaciones de alertas y sus políticas RLS.

Una confirmación dice "esta alerta sigue vigente". Solo puede confirmar otro
usuario y solo mientras la alerta esté activa; la clave primaria compuesta
(alert_id, user_id) hace idempotente el `INSERT`.

Revision ID: 0005_alert_confirmaciones
Revises: 0004_alertas_borrado
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_alert_confirmaciones"
down_revision: str | None = "0004_alertas_borrado"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.create_table(
        "alert_confirmations",
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"],
            ["alerts.id"],
            name="fk_alert_confirmations_alert_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_alert_confirmations_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "alert_id",
            "user_id",
            name="pk_alert_confirmations",
        ),
    )
    # La PK ya indexa por `alert_id`; este índice cubre el borrado por usuario.
    op.create_index(
        "ix_alert_confirmations_user_id",
        "alert_confirmations",
        ["user_id"],
    )

    op.execute(
        "GRANT SELECT, INSERT, DELETE ON TABLE alert_confirmations "
        "TO sentinel_app"
    )
    op.execute("ALTER TABLE alert_confirmations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alert_confirmations FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY alert_confirmations_select "
        "ON alert_confirmations FOR SELECT TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL} OR EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.id = alert_id "
        f"AND (a.user_id = {_USUARIO_ACTUAL} "
        "OR (a.is_active AND a.expires_at > now()))))"
    )
    # El DELETE necesita que la fila pase también la política SELECT: sin la
    # rama `user_id = usuario`, retirar la confirmación de una alerta ya
    # cerrada borraría cero filas en silencio.
    op.execute(
        "CREATE POLICY alert_confirmations_insert "
        "ON alert_confirmations FOR INSERT TO sentinel_app "
        f"WITH CHECK (user_id = {_USUARIO_ACTUAL} AND EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.id = alert_id "
        "AND a.is_active AND a.expires_at > now() "
        f"AND a.user_id <> {_USUARIO_ACTUAL}))"
    )
    op.execute(
        "CREATE POLICY alert_confirmations_delete "
        "ON alert_confirmations FOR DELETE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL})"
    )


def downgrade() -> None:
    op.drop_table("alert_confirmations")
