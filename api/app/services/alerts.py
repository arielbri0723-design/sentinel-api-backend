"""Reglas de negocio de alertas geolocalizadas.

RLS controla autenticación y ownership. El estado de la alerta (activa y
vigente) se filtra en la consulta: si estuviera en la política `SELECT`,
Postgres rechazaría el `UPDATE` que la vence o la desactiva.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from geoalchemy2 import Geography, Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import cast, delete, func, select
from sqlalchemy.orm import Session

from ..models.alert import Alert
from ..schemas.alert import AlertCreate

DEDUP_RADIO_M = 100
DEDUP_VENTANA_MIN = 30


@dataclass(frozen=True)
class AlertaUbicada:
    """Alerta con sus coordenadas ya decodificadas de PostGIS."""

    alerta: Alert
    latitude: float
    longitude: float
    distance_m: float | None = None


def _tipo_geografia() -> Geography:
    return Geography(geometry_type="POINT", srid=4326, spatial_index=False)


def _tipo_geometria() -> Geometry:
    return Geometry(geometry_type="POINT", srid=4326)


def _punto(latitude: float, longitude: float) -> object:
    """Punto geográfico parametrizado: nunca se interpola texto en el SQL."""
    return cast(
        func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326),
        _tipo_geografia(),
    )


def bloquear_publicaciones(session: Session, usuario_id: uuid.UUID) -> None:
    """Serializa las publicaciones del usuario hasta el fin de la transacción.

    Sin esto, dos peticiones simultáneas pueden consultar el duplicado antes
    de que ninguna haya hecho commit y publicar la misma alerta dos veces.
    El lock es por usuario (no global) y se libera al commit o al rollback.
    """
    session.execute(
        select(
            func.pg_advisory_xact_lock(func.hashtext(f"alerts:{usuario_id}"))
        )
    )


def crear_alerta(
    session: Session,
    usuario_id: uuid.UUID,
    datos: AlertCreate,
) -> AlertaUbicada:
    alerta = Alert(
        user_id=usuario_id,
        kind=datos.kind,
        description=datos.description,
        location=WKTElement(
            # Punto fijo: `str(float)` puede emitir notación científica
            # (`1e-05`), que no forma parte del estándar WKT. Nueve decimales
            # son ~0,1 mm en el ecuador.
            f"POINT({datos.longitude:.9f} {datos.latitude:.9f})",
            srid=4326,
        ),
        radius_m=datos.radius_m,
        expires_at=datos.expires_at,
    )
    session.add(alerta)
    # flush trae id y created_at generados por la base sin salir de la
    # transacción donde RLS tiene el usuario fijado.
    session.flush()
    session.commit()
    return AlertaUbicada(alerta, datos.latitude, datos.longitude)


def buscar_cercanas(
    session: Session,
    latitude: float,
    longitude: float,
    radius_m: int,
    limit: int,
) -> list[AlertaUbicada]:
    punto = _punto(latitude, longitude)
    distancia = func.ST_Distance(Alert.location, punto)
    geometria = cast(Alert.location, _tipo_geometria())

    filas = session.execute(
        select(
            Alert,
            func.ST_Y(geometria).label("latitude"),
            func.ST_X(geometria).label("longitude"),
            distancia.label("distance_m"),
        )
        .where(
            Alert.is_active.is_(True),
            Alert.expires_at > func.now(),
            func.ST_DWithin(Alert.location, punto, radius_m),
        )
        .order_by(distancia, Alert.created_at.desc())
        .limit(limit)
    ).all()

    return [
        AlertaUbicada(alerta, lat, lon, distance)
        for alerta, lat, lon, distance in filas
    ]


def eliminar_alerta(session: Session, alerta_id: uuid.UUID) -> bool:
    """Borra solo si RLS la deja visible para el usuario de la sesión."""
    resultado = session.execute(delete(Alert).where(Alert.id == alerta_id))
    session.commit()
    return resultado.rowcount > 0


def existe_similar(
    session: Session,
    usuario_id: uuid.UUID,
    kind: str,
    latitude: float,
    longitude: float,
    radio_m: int = DEDUP_RADIO_M,
    ventana_min: int = DEDUP_VENTANA_MIN,
) -> bool:
    """True si el mismo usuario publicó esa categoría cerca, hace poco.

    No filtra por `is_active` a propósito: si lo hiciera, desactivar una
    alerta y volver a publicarla sería el bypass más obvio. La contra es que
    una alerta vencida hace cinco minutos todavía bloquea un duplicado
    durante el resto de la ventana.
    """
    desde = datetime.now(UTC) - timedelta(minutes=ventana_min)
    fila = session.execute(
        select(Alert.id)
        .where(
            Alert.user_id == usuario_id,
            Alert.kind == kind,
            Alert.created_at > desde,
            func.ST_DWithin(
                Alert.location,
                _punto(latitude, longitude),
                radio_m,
            ),
        )
        .limit(1)
    ).first()
    return fila is not None
