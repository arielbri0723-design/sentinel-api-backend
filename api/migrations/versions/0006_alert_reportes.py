"""Crea los reportes de alertas y sus políticas RLS.

Un reporte es una señal privada del usuario hacia el dueño: no oculta la
alerta. Solo puede reportar otro usuario y solo mientras la alerta esté
activa; el dueño ve los reportes de sus alertas en `/alerts/mine`.

Revision ID: 0006_alert_reportes
Revises: 0005_alert_confirmaciones
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_alert_reportes"
down_revision: str | None = "0005_alert_confirmaciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)

_MOTIVOS = "'falsa', 'duplicada', 'peligrosa', 'spam', 'otro'"


def upgrade() -> None:
    op.create_table(
        "alert_reports",
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"reason IN ({_MOTIVOS})",
            name="ck_alert_reports_reason",
        ),
        sa.ForeignKeyConstraint(
            ["alert_id"],
            ["alerts.id"],
            name="fk_alert_reports_alert_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_alert_reports_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "alert_id",
            "user_id",
            name="pk_alert_reports",
        ),
    )
    # La PK ya indexa por `alert_id`; este índice cubre el borrado por usuario.
    op.create_index("ix_alert_reports_user_id", "alert_reports", ["user_id"])

    op.execute("GRANT SELECT, INSERT ON TABLE alert_reports TO sentinel_app")
    op.execute("ALTER TABLE alert_reports ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alert_reports FORCE ROW LEVEL SECURITY")
    # El reportero ve los suyos; el dueño ve los de sus alertas, en cualquier
    # estado. Nadie más ve reportes.
    op.execute(
        "CREATE POLICY alert_reports_select "
        "ON alert_reports FOR SELECT TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL} OR EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.id = alert_id "
        f"AND a.user_id = {_USUARIO_ACTUAL}))"
    )
    op.execute(
        "CREATE POLICY alert_reports_insert "
        "ON alert_reports FOR INSERT TO sentinel_app "
        f"WITH CHECK (user_id = {_USUARIO_ACTUAL} AND EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.id = alert_id "
        "AND a.is_active AND a.expires_at > now() "
        f"AND a.user_id <> {_USUARIO_ACTUAL}))"
    )


def downgrade() -> None:
    op.drop_table("alert_reports")
