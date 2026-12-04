"""Retención de alertas vencidas.

Borra las alertas que vencieron hace más de `ALERT_RETENTION_DAYS` días. El
job usa el rol de la API y fija el contexto RLS de cada dueño antes de borrar,
así que nunca puede eliminar alertas ajenas sin pasar por su política. Las
confirmaciones y los reportes asociados se van con el `ON DELETE CASCADE`.

Uso:
    python -m app.jobs.retention            # una pasada (cron, systemd timer)
    python -m app.jobs.retention --loop     # una pasada cada N horas
"""

import argparse
import logging
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal
from ..models.alert import Alert
from ..models.user import User

logger = logging.getLogger(__name__)


def purgar_vencidas(
    session: Session,
    *,
    days: int,
    usuario_ids: Sequence[uuid.UUID] | None = None,
    ahora: datetime | None = None,
) -> int:
    """Borra las alertas vencidas fuera de la gracia y devuelve el total.

    `usuario_ids` limita la purga a usuarios concretos; el job periódico no lo
    usa y recorre todos. La opción existe para mantenimiento dirigido y para
    que las pruebas no toquen datos de otros usuarios.
    """
    if days < 0:
        raise ValueError("days no puede ser negativo")
    limite = (ahora or datetime.now(UTC)) - timedelta(days=days)

    consulta = select(User.id)
    if usuario_ids is not None:
        consulta = consulta.where(User.id.in_(usuario_ids))
    usuarios = session.execute(consulta).scalars().all()

    total = 0
    for usuario_id in usuarios:
        # Contexto RLS del dueño: la política `alerts_delete` solo deja borrar
        # sus propias filas. Se reutiliza la transacción para toda la pasada.
        session.execute(
            select(
                func.set_config(
                    "app.current_user_id",
                    str(usuario_id),
                    True,
                )
            )
        )
        resultado = session.execute(
            delete(Alert).where(
                Alert.user_id == usuario_id,
                Alert.expires_at < limite,
            )
        )
        total += resultado.rowcount

    session.commit()
    return total


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Borra alertas vencidas fuera del período de gracia.",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="repite la pasada cada RETENTION_INTERVAL_HOURS horas",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()

    while True:
        with SessionLocal() as session:
            total = purgar_vencidas(
                session,
                days=settings.alert_retention_days,
            )
        logger.info(
            "Retención: %s alertas borradas (vencidas hace más de %s días)",
            total,
            settings.alert_retention_days,
        )
        if not args.loop:
            return
        time.sleep(settings.retention_interval_hours * 3600)


if __name__ == "__main__":
    main()
