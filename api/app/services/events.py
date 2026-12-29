"""Eventos del piloto medido.

Registro append-only con el mínimo dato: usuario, tipo, alerta opcional y hora.
La API solo inserta los eventos del usuario autenticado (RLS) y no los expone
por HTTP: las métricas se consultan desde operación con el rol de la base.
"""

import uuid

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from ..models.pilot_event import PilotEvent
from ..models.user import User

EVENTOS_CLIENTE = frozenset({"app_open", "alert_view", "push_click"})
EVENTOS_SERVIDOR = frozenset(
    {"alert_publish", "confirm", "report", "push_subscribe"}
)
EVENTOS_VALIDOS = EVENTOS_CLIENTE | EVENTOS_SERVIDOR


def registrar_evento(
    session: Session,
    usuario_id: uuid.UUID,
    evento: str,
    alerta_id: uuid.UUID | None = None,
) -> None:
    """Agrega el evento y actualiza `last_seen_at` en la transacción en curso.

    No hace commit: el llamador lo hace junto con la acción que se mide, así
    un fallo de la acción no deja un evento huérfano. La política RLS del
    INSERT exige que `app.current_user_id` sea el del usuario.
    """
    if evento not in EVENTOS_VALIDOS:
        raise ValueError(f"Evento de piloto desconocido: {evento}")
    if evento != "alert_view" and alerta_id is not None:
        raise ValueError("Solo alert_view lleva alert_id")
    session.add(
        PilotEvent(user_id=usuario_id, event_type=evento, alert_id=alerta_id)
    )
    session.execute(
        update(User)
        .where(User.id == usuario_id)
        .values(last_seen_at=func.now())
        .execution_options(synchronize_session=False)
    )
