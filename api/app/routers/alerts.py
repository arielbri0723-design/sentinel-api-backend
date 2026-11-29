"""Endpoints de alertas geolocalizadas."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import get_current_user
from ..models.user import User
from ..schemas.alert import (
    RADIO_MAXIMO_M,
    RADIO_MINIMO_M,
    AlertCreate,
    AlertNearbyResponse,
    AlertResponse,
)
from ..services import alerts as alerts_service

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
    }


def _a_respuesta(ubicada: alerts_service.AlertaUbicada) -> AlertResponse:
    return AlertResponse(**_campos(ubicada))


@router.post(
    "",
    response_model=AlertResponse,
    status_code=status.HTTP_201_CREATED,
)
def crear_alerta(
    payload: AlertCreate,
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AlertResponse:
    return _a_respuesta(
        alerts_service.crear_alerta(session, usuario.id, payload)
    )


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
