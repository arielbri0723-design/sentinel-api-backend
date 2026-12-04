"""Permite al reportero retirar su propio reporte.

El reporte sigue siendo privado: la política `DELETE` solo deja borrar la fila
cuyo `user_id` coincide con el usuario fijado en la transacción. El dueño de la
alerta no puede retirar reportes ajenos, y el reportero no puede borrar el
reporte de otro.

Revision ID: 0007_retirar_reportes
Revises: 0006_alert_reportes
Create Date: 2026-12-04
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007_retirar_reportes"
down_revision: str | None = "0006_alert_reportes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_USUARIO_ACTUAL = (
    "(nullif(current_setting('app.current_user_id', true), ''))::uuid"
)


def upgrade() -> None:
    op.execute("GRANT DELETE ON TABLE alert_reports TO sentinel_app")
    # El DELETE necesita que la fila pase también la política SELECT; el
    # reportero ya ve sus propios reportes por `user_id = usuario`.
    op.execute(
        "CREATE POLICY alert_reports_delete "
        "ON alert_reports FOR DELETE TO sentinel_app "
        f"USING (user_id = {_USUARIO_ACTUAL})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY alert_reports_delete ON alert_reports")
    op.execute("REVOKE DELETE ON TABLE alert_reports FROM sentinel_app")
