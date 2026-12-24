"""Notificaciones Web Push del piloto.

El envío ocurre fuera de la petición (tarea en segundo plano) para no sumar
la latencia de los servicios de push al publicar una alerta. La lectura de
suscripciones recorre a cada usuario y fija su contexto RLS, igual que el job
de retención: la API nunca ve filas ajenas sin pasar por su política.
"""

import json
import logging
import math
import uuid
from collections.abc import Collection
from dataclasses import dataclass

from pywebpush import WebPushException, webpush
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal
from ..models.push_subscription import PushSubscription
from ..models.user import User
from ..schemas.push import PushSubscriptionCreate
from . import events as events_service

logger = logging.getLogger(__name__)

ETIQUETAS = {
    "accidente": "Accidente",
    "obra": "Obra",
    "cierre": "Cierre",
}

_RADIO_TIERRA_M = 6_371_000.0

# Códigos con los que el servicio de push avisa que la suscripción murió
# (dispositivo reinstalado, permiso revocado o endpoint vencido).
_EXPIRADAS = {404, 410}


@dataclass(frozen=True)
class Aviso:
    """Datos mínimos para armar la notificación de una alerta."""

    alert_id: uuid.UUID
    owner_id: uuid.UUID
    kind: str
    description: str
    latitude: float
    longitude: float


def configurado() -> bool:
    settings = get_settings()
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def guardar_suscripcion(
    session: Session,
    usuario_id: uuid.UUID,
    datos: PushSubscriptionCreate,
) -> None:
    """Alta idempotente: el mismo endpoint actualiza claves y ubicación."""
    actualizacion = {
        "p256dh": datos.keys.p256dh,
        "auth": datos.keys.auth,
        "last_seen_at": func.now(),
    }
    # Una sincronización sin ubicación no debe borrar la zona ya conocida.
    if datos.latitude is not None and datos.longitude is not None:
        actualizacion["latitude"] = datos.latitude
        actualizacion["longitude"] = datos.longitude

    existente = session.scalar(
        select(PushSubscription.id).where(
            PushSubscription.user_id == usuario_id,
            PushSubscription.endpoint == datos.endpoint,
        )
    )
    session.execute(
        pg_insert(PushSubscription)
        .values(
            user_id=usuario_id,
            endpoint=datos.endpoint,
            p256dh=datos.keys.p256dh,
            auth=datos.keys.auth,
            latitude=datos.latitude,
            longitude=datos.longitude,
            last_seen_at=func.now(),
        )
        .on_conflict_do_update(
            constraint="uq_push_subscriptions_user_endpoint",
            set_=actualizacion,
        )
    )
    # Solo el alta de una suscripción nueva es una señal de activación; la
    # resincronización de la zona que hace la app al abrir no suma eventos.
    if existente is None:
        events_service.registrar_evento(session, usuario_id, "push_subscribe")
    session.commit()


def eliminar_suscripcion(
    session: Session,
    usuario_id: uuid.UUID,
    endpoint: str,
) -> None:
    """Baja idempotente del dispositivo actual."""
    session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == usuario_id,
            PushSubscription.endpoint == endpoint,
        )
    )
    session.commit()


def _distancia_m(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Distancia haversine; alcanza para decidir si un aviso es de la zona."""
    rad = math.radians
    dlat = rad(lat2 - lat1)
    dlon = rad(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 2 * _RADIO_TIERRA_M * math.asin(math.sqrt(a))


def _es_de_la_zona(
    lat: float | None,
    lon: float | None,
    aviso: Aviso,
) -> bool:
    if lat is None or lon is None:
        return True
    return (
        _distancia_m(lat, lon, aviso.latitude, aviso.longitude)
        <= get_settings().push_radius_m
    )


def _suscripciones_de_todos(
    session: Session,
    usuario_ids: Collection[uuid.UUID] | None = None,
) -> list[tuple[uuid.UUID, str, str, str, float | None, float | None]]:
    """Lee las suscripciones fijando el contexto RLS de cada dueño.

    Son pocas filas en el piloto. Si la base crece, esto debería pasar a un
    proceso con un rol de solo lectura que pueda ver la tabla completa.
    `usuario_ids` acota la lectura; los tests lo usan para no tocar cuentas
    reales que compartan la base.
    """
    filas: list[
        tuple[uuid.UUID, str, str, str, float | None, float | None]
    ] = []
    consulta = select(User.id)
    if usuario_ids is not None:
        consulta = consulta.where(User.id.in_(usuario_ids))
    usuarios = session.execute(consulta).scalars().all()
    for usuario_id in usuarios:
        session.execute(
            select(
                func.set_config(
                    "app.current_user_id",
                    str(usuario_id),
                    True,
                )
            )
        )
        suscripciones = session.execute(
            select(PushSubscription).where(
                PushSubscription.user_id == usuario_id
            )
        ).scalars()
        for suscripcion in suscripciones:
            filas.append(
                (
                    usuario_id,
                    suscripcion.endpoint,
                    suscripcion.p256dh,
                    suscripcion.auth,
                    suscripcion.latitude,
                    suscripcion.longitude,
                )
            )
    return filas


def _enviar(
    endpoint: str,
    p256dh: str,
    auth: str,
    payload: dict,
) -> None:
    settings = get_settings()
    webpush(
        subscription_info={
            "endpoint": endpoint,
            "keys": {"p256dh": p256dh, "auth": auth},
        },
        data=json.dumps(payload, ensure_ascii=False),
        vapid_private_key=settings.vapid_private_key,
        vapid_claims={"sub": settings.vapid_subject},
        timeout=10,
    )


def _status_de(error: WebPushException) -> int | None:
    respuesta = getattr(error, "response", None)
    return getattr(respuesta, "status_code", None)


def _borrar_expiradas(
    pares: list[tuple[uuid.UUID, str]],
) -> None:
    """Limpia endpoints que el servicio de push dio de baja."""
    if not pares:
        return
    try:
        with SessionLocal() as session:
            for usuario_id, endpoint in pares:
                session.execute(
                    select(
                        func.set_config(
                            "app.current_user_id",
                            str(usuario_id),
                            True,
                        )
                    )
                )
                session.execute(
                    delete(PushSubscription).where(
                        PushSubscription.user_id == usuario_id,
                        PushSubscription.endpoint == endpoint,
                    )
                )
            session.commit()
    except Exception:
        logger.warning(
            "No se pudieron limpiar suscripciones vencidas", exc_info=True
        )


def enviar_aviso(
    aviso: Aviso,
    usuario_ids: Collection[uuid.UUID] | None = None,
) -> int:
    """Manda una alerta a los dispositivos de la zona; devuelve enviados."""
    if not configurado():
        return 0

    with SessionLocal() as session:
        filas = _suscripciones_de_todos(session, usuario_ids)

    payload = {
        "title": f"{ETIQUETAS.get(aviso.kind, 'Alerta')} en tu zona",
        "body": aviso.description[:140],
        "url": f"/a/{aviso.alert_id}",
        "tag": f"alerta-{aviso.alert_id}",
    }

    enviados = 0
    expiradas: list[tuple[uuid.UUID, str]] = []
    for usuario_id, endpoint, p256dh, auth, lat, lon in filas:
        if usuario_id == aviso.owner_id:
            continue
        if not _es_de_la_zona(lat, lon, aviso):
            continue
        try:
            _enviar(endpoint, p256dh, auth, payload)
            enviados += 1
        except WebPushException as error:
            if _status_de(error) in _EXPIRADAS:
                expiradas.append((usuario_id, endpoint))
            else:
                logger.warning(
                    "Falló una notificación push (%s)", _status_de(error),
                    exc_info=True,
                )
        except Exception:
            logger.warning("Falló una notificación push", exc_info=True)

    _borrar_expiradas(expiradas)
    logger.info(
        "Push de la alerta %s: %s enviados, %s expiradas",
        aviso.alert_id,
        enviados,
        len(expiradas),
    )
    return enviados


def enviar_prueba(session: Session, usuario_id: uuid.UUID) -> int:
    """Envía una notificación de prueba a los dispositivos del usuario."""
    if not configurado():
        return 0

    suscripciones = session.execute(
        select(PushSubscription).where(
            PushSubscription.user_id == usuario_id
        )
    ).scalars().all()
    session.commit()

    payload = {
        "title": "Sentinel",
        "body": "Las notificaciones están activas. Así vas a recibir las alertas de tu zona.",
        "url": "/",
        "tag": "sentinel-prueba",
    }

    enviados = 0
    for suscripcion in suscripciones:
        try:
            _enviar(
                suscripcion.endpoint,
                suscripcion.p256dh,
                suscripcion.auth,
                payload,
            )
            enviados += 1
        except WebPushException:
            logger.warning("Falló la notificación de prueba", exc_info=True)
        except Exception:
            logger.warning("Falló la notificación de prueba", exc_info=True)
    return enviados
