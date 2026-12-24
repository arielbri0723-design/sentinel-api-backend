"""Endpoint de eventos del piloto medido (solo los que genera el cliente)."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import get_current_user
from ..models.user import User
from ..schemas.events import PilotEventCreate
from ..services import alerts as alerts_service
from ..services import events as events_service

router = APIRouter(prefix="/events", tags=["eventos"])


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def registrar_evento(
    payload: PilotEventCreate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Registra una apertura, la vista de una alerta o el toque de un push."""
    alerta_id = None
    if payload.type == "alert_view":
        if payload.alert_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Alerta no encontrada",
            )
        visible = alerts_service.obtener_visible(
            session, payload.alert_id, usuario.id
        )
        if visible is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Alerta no encontrada",
            )
        alerta_id = payload.alert_id
    events_service.registrar_evento(
        session, usuario.id, payload.type, alerta_id
    )
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
