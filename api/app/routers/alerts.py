"""Endpoints de alertas geolocalizadas."""

import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy.orm import Session

from .. import limits
from ..database import get_session
from ..dependencies import get_current_user
from ..models.user import User
from ..schemas.alert import (
    RADIO_MAXIMO_M,
    RADIO_MINIMO_M,
    AlertCreate,
    AlertDetailResponse,
    AlertMineResponse,
    AlertNearbyResponse,
    AlertReportCreate,
    AlertResponse,
    AlertUpdate,
    EstadoAlerta,
)
from ..services import alerts as alerts_service
from ..services import push as push_service

router = APIRouter(prefix="/alerts", tags=["alertas"])


def _campos(ubicada: alerts_service.AlertaUbicada) -> dict:
    alerta = ubicada.alerta
    return {
        "id": alerta.id,
        "kind": alerta.kind,
        "description": alerta.description,
        "latitude": ubicada.latitude,
        "longitude": ubicada.longitude,
        "radius_m": alerta.radius_m,
        "created_at": alerta.created_at,
        "expires_at": alerta.expires_at,
        "status": alerts_service.estado_de(alerta),
        "confirmations_count": ubicada.confirmations_count,
        "last_confirmed_at": ubicada.last_confirmed_at,
    }


def _a_respuesta(ubicada: alerts_service.AlertaUbicada) -> AlertResponse:
    return AlertResponse(**_campos(ubicada))


def _a_detalle(ubicada: alerts_service.AlertaUbicada) -> AlertDetailResponse:
    return AlertDetailResponse(
        **_campos(ubicada),
        is_confirmed_by_me=ubicada.is_confirmed_by_me,
    )


def _a_propia(ubicada: alerts_service.AlertaUbicada) -> AlertMineResponse:
    return AlertMineResponse(
        **_campos(ubicada),
        reports_count=ubicada.reports_count,
        reports_by_reason=ubicada.reports_by_reason,
    )


def _verificar_publicacion(
    payload: AlertCreate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> limits.ResultadoCupo:
    """Bloquea, deduplica y cobra cupo, en ese orden.

    El advisory lock serializa las publicaciones del mismo usuario hasta el
    commit: dos peticiones idénticas simultáneas no pueden pasar ambas el
    chequeo de duplicado. El cupo se cobra después para que un doble toque
    no gaste una de las diez alertas por hora.

    La consulta de duplicado necesita el contexto RLS que fija
    `get_current_user` en esta misma transacción.
    """
    alerts_service.bloquear_publicaciones(session, usuario.id)

    if alerts_service.existe_similar(
        session,
        usuario.id,
        payload.kind,
        payload.latitude,
        payload.longitude,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una alerta similar reciente",
        )

    cupo = limits.consumir_publicacion(usuario.id)
    if not cupo.permitido:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiadas alertas",
            headers={"Retry-After": str(cupo.espera_s)},
        )
    return cupo


@router.post(
    "",
    response_model=AlertResponse,
    status_code=status.HTTP_201_CREATED,
)
def crear_alerta(
    payload: AlertCreate,
    background: BackgroundTasks,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
    cupo: limits.ResultadoCupo = Depends(_verificar_publicacion),
) -> AlertResponse:
    try:
        ubicada = alerts_service.crear_alerta(session, usuario.id, payload)
    except Exception:
        # El cupo se cobra antes del `INSERT`; si este falla, se devuelve.
        # El advisory lock lo libera el cierre de la sesión al propagar.
        limits.devolver_publicacion(usuario.id, cupo.miembro)
        raise
    # La notificación sale después de responder: el push no demora el alta.
    background.add_task(
        push_service.enviar_aviso,
        push_service.Aviso(
            alert_id=ubicada.alerta.id,
            owner_id=usuario.id,
            kind=ubicada.alerta.kind,
            description=ubicada.alerta.description,
            latitude=ubicada.latitude,
            longitude=ubicada.longitude,
        ),
    )
    return _a_respuesta(ubicada)


@router.get("/nearby", response_model=list[AlertNearbyResponse])
def alertas_cercanas(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius_m: int = Query(500, ge=RADIO_MINIMO_M, le=RADIO_MAXIMO_M),
    limit: int = Query(50, ge=1, le=100),
    _usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[AlertNearbyResponse]:
    cercanas = alerts_service.buscar_cercanas(
        session, lat, lon, radius_m, limit
    )
    return [
        AlertNearbyResponse(
            **_campos(ubicada),
            distance_m=ubicada.distance_m,
        )
        for ubicada in cercanas
    ]


@router.get("/mine", response_model=list[AlertMineResponse])
def mis_alertas(
    estado: EstadoAlerta | None = Query(None, alias="status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[AlertMineResponse]:
    """Historial propio: incluye alertas vencidas y cerradas."""
    propias = alerts_service.listar_propias(
        session, usuario.id, estado, limit, offset
    )
    return [_a_propia(ubicada) for ubicada in propias]


@router.get("/{alerta_id}", response_model=AlertDetailResponse)
def detalle_alerta(
    alerta_id: uuid.UUID,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AlertDetailResponse:
    ubicada = alerts_service.obtener_visible(session, alerta_id, usuario.id)
    if ubicada is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada",
        )
    return _a_detalle(ubicada)


@router.patch("/{alerta_id}", response_model=AlertResponse)
def actualizar_alerta(
    alerta_id: uuid.UUID,
    payload: AlertUpdate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AlertResponse:
    """El dueño extiende la vigencia o cierra una alerta activa."""
    try:
        ubicada = alerts_service.actualizar_alerta(
            session,
            alerta_id,
            usuario.id,
            expires_at=payload.expires_at,
            cerrar=payload.is_active is False,
        )
    except alerts_service.AlertaNoActivaError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La alerta ya no está activa",
        ) from None

    if ubicada is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada",
        )
    return _a_respuesta(ubicada)


@router.post(
    "/{alerta_id}/confirmations",
    status_code=status.HTTP_204_NO_CONTENT,
)
def confirmar_alerta(
    alerta_id: uuid.UUID,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Confirma que una alerta de otro usuario sigue vigente."""
    try:
        visible = alerts_service.confirmar_alerta(
            session, alerta_id, usuario.id
        )
    except alerts_service.AlertaNoConfirmableError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede confirmar esta alerta",
        ) from None

    if not visible:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{alerta_id}/confirmations",
    status_code=status.HTTP_204_NO_CONTENT,
)
def retirar_confirmacion(
    alerta_id: uuid.UUID,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Retira la confirmación propia; repetir la petición no falla."""
    alerts_service.retirar_confirmacion(session, alerta_id, usuario.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{alerta_id}/reports",
    status_code=status.HTTP_204_NO_CONTENT,
)
def reportar_alerta(
    alerta_id: uuid.UUID,
    payload: AlertReportCreate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Reporta una alerta ajena; el reporte es privado para el dueño."""
    try:
        visible = alerts_service.reportar_alerta(
            session,
            alerta_id,
            usuario.id,
            payload.reason,
            payload.comment,
        )
    except alerts_service.AlertaNoReportableError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede reportar esta alerta",
        ) from None

    if not visible:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{alerta_id}/reports",
    status_code=status.HTTP_204_NO_CONTENT,
)
def retirar_reporte(
    alerta_id: uuid.UUID,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Retira el reporte propio; repetir la petición no falla."""
    alerts_service.retirar_reporte(session, alerta_id, usuario.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{alerta_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_alerta(
    alerta_id: uuid.UUID,
    _usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    if not alerts_service.eliminar_alerta(session, alerta_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
