"""Endpoints de notificaciones Web Push."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_session
from ..dependencies import get_current_user
from ..models.user import User
from ..schemas.push import (
    PushConfigResponse,
    PushSubscriptionCreate,
    PushSubscriptionDelete,
    PushTestResponse,
)
from ..services import push as push_service

router = APIRouter(prefix="/push", tags=["push"])


@router.get("/config", response_model=PushConfigResponse)
def configuracion(
    _usuario: User = Depends(get_current_user),
) -> PushConfigResponse:
    """Clave pública VAPID para que el navegador cree la suscripción."""
    settings = get_settings()
    habilitado = push_service.configurado()
    return PushConfigResponse(
        enabled=habilitado,
        public_key=settings.vapid_public_key if habilitado else "",
    )


@router.post(
    "/subscriptions",
    status_code=status.HTTP_204_NO_CONTENT,
)
def suscribir(
    payload: PushSubscriptionCreate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Alta o actualización del dispositivo actual; es idempotente."""
    push_service.guardar_suscripcion(session, usuario.id, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/subscriptions",
    status_code=status.HTTP_204_NO_CONTENT,
)
def desuscribir(
    payload: PushSubscriptionDelete,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Baja del dispositivo actual; repetir la petición no falla."""
    push_service.eliminar_suscripcion(session, usuario.id, payload.endpoint)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/test", response_model=PushTestResponse)
def probar(
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PushTestResponse:
    """Manda una notificación de prueba a los dispositivos del usuario."""
    if not push_service.configurado():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Las notificaciones no están configuradas",
        )
    enviados = push_service.enviar_prueba(session, usuario.id)
    if not enviados:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No hay dispositivos suscriptos",
        )
    return PushTestResponse(sent=enviados)
