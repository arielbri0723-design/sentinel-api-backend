"""Permite al dueño borrar sus alertas sin importar el estado.

La política `DELETE` anterior exigía `is_active AND expires_at > now()`, así
que una alerta vencida o desactivada quedaba en la tabla para siempre. RLS
sigue limitando el borrado al dueño: nadie puede borrar alertas ajenas.

Revision ID: 0004_alertas_borrado
Revises: 0003_alertas_visibilidad
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_alertas_borrado"
down_revision: str | None = "0003_alertas_visibilidad"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.execute("DROP POLICY alerts_delete ON alerts")
    op.execute(
        "CREATE POLICY alerts_delete ON alerts FOR DELETE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY alerts_delete ON alerts")
    op.execute(
        "CREATE POLICY alerts_delete ON alerts FOR DELETE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL} AND is_active "
        "AND expires_at > now())"
    )
