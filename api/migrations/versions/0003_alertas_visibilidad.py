"""Desacopla la visibilidad de las alertas de su estado.

La política `SELECT` anterior exigía `is_active AND expires_at > now()`.
Eso impedía vencer o desactivar una alerta con un `UPDATE`: Postgres evalúa
la fila nueva contra la política de `SELECT` y la rechaza. Ahora RLS solo
controla autenticación y ownership; el estado se filtra en la consulta.

Revision ID: 0003_alertas_visibilidad
Revises: 0002_alertas
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_alertas_visibilidad"
down_revision: str | None = "0002_alertas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.execute("DROP POLICY alerts_select ON alerts")
    op.execute(
        "CREATE POLICY alerts_select ON alerts FOR SELECT TO sentinel_app "
        f"USING ({_USUARIO_ACTUAL} IS NOT NULL)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY alerts_select ON alerts")
    op.execute(
        "CREATE POLICY alerts_select ON alerts FOR SELECT TO sentinel_app "
        "USING (is_active AND expires_at > now() "
        f"AND {_USUARIO_ACTUAL} IS NOT NULL)"
    )
