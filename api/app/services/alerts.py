"""Reglas de negocio de alertas geolocalizadas.

RLS controla autenticación y ownership. El estado de la alerta (activa y
vigente) se filtra en la consulta: si estuviera en la política `SELECT`,
Postgres rechazaría el `UPDATE` que la vence o la desactiva. Las lecturas del
dueño (`/alerts/mine` y el detalle propio) son la excepción deliberada: ven
también las alertas vencidas y cerradas.
"""

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from geoalchemy2 import Geography, Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import and_, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ..models.alert import Alert
from ..models.alert_confirmation import AlertConfirmation
from ..models.alert_report import AlertReport
from ..schemas.alert import AlertCreate, EstadoAlerta
from . import events as events_service

DEDUP_RADIO_M = 100
DEDUP_VENTANA_MIN = 30


class AlertaNoActivaError(Exception):
    """La alerta existe, es del usuario, pero ya venció o está cerrada."""


class AlertaNoConfirmableError(Exception):
    """La alerta es propia o dejó de estar activa durante la petición."""


class AlertaNoReportableError(Exception):
    """La alerta es propia o dejó de estar activa durante la petición."""


@dataclass(frozen=True)
class AlertaUbicada:
    """Alerta con sus coordenadas ya decodificadas de PostGIS."""

    alerta: Alert
    latitude: float
    longitude: float
    distance_m: float | None = None
    confirmations_count: int = 0
    last_confirmed_at: datetime | None = None
    is_confirmed_by_me: bool = False
    reports_count: int = 0
    reports_by_reason: dict[str, int] = field(default_factory=dict)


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


def estado_de(alerta: Alert) -> EstadoAlerta:
    """Estado derivado; una alerta cerrada manda sobre una vencida."""
    if not alerta.is_active:
        return "closed"
    if alerta.expires_at <= datetime.now(UTC):
        return "expired"
    return "active"


def _columnas_confirmaciones():
    """Agregados por alerta; se calculan al leer, no se denormalizan."""
    conteo = (
        select(func.count())
        .select_from(AlertConfirmation)
        .where(AlertConfirmation.alert_id == Alert.id)
        .scalar_subquery()
        .label("confirmations_count")
    )
    ultima = (
        select(func.max(AlertConfirmation.created_at))
        .where(AlertConfirmation.alert_id == Alert.id)
        .scalar_subquery()
        .label("last_confirmed_at")
    )
    return conteo, ultima


def _consulta_ubicada():
    """Filas de alerta con coordenadas y contadores de confirmaciones."""
    geometria = cast(Alert.location, _tipo_geometria())
    conteo, ultima = _columnas_confirmaciones()
    return select(
        Alert,
        func.ST_Y(geometria).label("latitude"),
        func.ST_X(geometria).label("longitude"),
        conteo,
        ultima,
    )


def _a_ubicada(fila) -> AlertaUbicada:
    alerta, latitude, longitude, conteo, ultima = fila
    return AlertaUbicada(
        alerta,
        latitude,
        longitude,
        confirmations_count=conteo,
        last_confirmed_at=ultima,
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
    events_service.registrar_evento(session, usuario_id, "alert_publish")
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

    filas = session.execute(
        _consulta_ubicada()
        .add_columns(distancia.label("distance_m"))
        .where(
            Alert.is_active.is_(True),
            Alert.expires_at > func.now(),
            func.ST_DWithin(Alert.location, punto, radius_m),
        )
        .order_by(distancia, Alert.created_at.desc())
        .limit(limit)
    ).all()

    return [
        AlertaUbicada(
            alerta,
            lat,
            lon,
            distance,
            conteo,
            ultima,
        )
        for alerta, lat, lon, conteo, ultima, distance in filas
    ]


def _consulta_detalle(usuario_id: uuid.UUID):
    """Detalle con el contador y si el usuario actual confirmó la alerta."""
    confirmada = (
        select(func.count())
        .select_from(AlertConfirmation)
        .where(
            AlertConfirmation.alert_id == Alert.id,
            AlertConfirmation.user_id == usuario_id,
        )
        .scalar_subquery()
        .label("is_confirmed_by_me")
    )
    return _consulta_ubicada().add_columns(confirmada)


def obtener_visible(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
) -> AlertaUbicada | None:
    """Detalle: el dueño ve cualquier estado; el resto, solo activa y vigente."""
    fila = session.execute(
        _consulta_detalle(usuario_id).where(
            Alert.id == alerta_id,
            or_(
                Alert.user_id == usuario_id,
                and_(
                    Alert.is_active.is_(True),
                    Alert.expires_at > func.now(),
                ),
            ),
        )
    ).first()
    if fila is None:
        return None

    alerta, latitude, longitude, conteo, ultima, confirmada = fila
    return AlertaUbicada(
        alerta,
        latitude,
        longitude,
        confirmations_count=conteo,
        last_confirmed_at=ultima,
        is_confirmed_by_me=bool(confirmada),
    )


def listar_propias(
    session: Session,
    usuario_id: uuid.UUID,
    estado: EstadoAlerta | None,
    limit: int,
    offset: int,
) -> list[AlertaUbicada]:
    """Historial del dueño: incluye vencidas y cerradas, con filtro opcional."""
    consulta = _consulta_ubicada().where(Alert.user_id == usuario_id)

    if estado == "closed":
        consulta = consulta.where(Alert.is_active.is_(False))
    elif estado == "expired":
        consulta = consulta.where(
            Alert.is_active.is_(True),
            Alert.expires_at <= func.now(),
        )
    elif estado == "active":
        consulta = consulta.where(
            Alert.is_active.is_(True),
            Alert.expires_at > func.now(),
        )

    filas = session.execute(
        consulta.order_by(
            Alert.created_at.desc(),
            Alert.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    ubicadas = [_a_ubicada(fila) for fila in filas]
    resumen = _resumen_reportes(session, [u.alerta.id for u in ubicadas])
    return [
        replace(
            ubicada,
            reports_count=sum(
                resumen.get(ubicada.alerta.id, {}).values()
            ),
            reports_by_reason=resumen.get(ubicada.alerta.id, {}),
        )
        for ubicada in ubicadas
    ]


def _resumen_reportes(
    session: Session,
    alerta_ids: list[uuid.UUID],
) -> dict[uuid.UUID, dict[str, int]]:
    """Conteo de reportes por alerta y motivo, en una sola consulta.

    RLS deja ver al dueño los reportes de sus alertas y al reportero los
    propios; el filtro por `alerta_ids` no relaja esa visibilidad.
    """
    if not alerta_ids:
        return {}

    filas = session.execute(
        select(AlertReport.alert_id, AlertReport.reason, func.count())
        .where(AlertReport.alert_id.in_(alerta_ids))
        .group_by(AlertReport.alert_id, AlertReport.reason)
    ).all()
    resumen: dict[uuid.UUID, dict[str, int]] = {}
    for alerta_id, motivo, total in filas:
        resumen.setdefault(alerta_id, {})[motivo] = total
    return resumen


def actualizar_alerta(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
    *,
    expires_at: datetime | None = None,
    cerrar: bool = False,
) -> AlertaUbicada | None:
    """Extiende o cierra una alerta activa del usuario.

    La fila se bloquea hasta el commit para que dos cambios simultáneos no se
    pisen: el segundo espera y ve el estado que dejó el primero. Devuelve None
    si la alerta no existe o es ajena; lanza `AlertaNoActivaError` si ya venció
    o está cerrada.
    """
    fila = session.execute(
        _consulta_ubicada()
        .where(Alert.id == alerta_id, Alert.user_id == usuario_id)
        .with_for_update()
    ).first()
    if fila is None:
        return None

    alerta = fila[0]
    if not alerta.is_active or alerta.expires_at <= datetime.now(UTC):
        raise AlertaNoActivaError

    if cerrar:
        alerta.is_active = False
    elif expires_at is not None:
        alerta.expires_at = expires_at
    else:
        raise ValueError("Falta expires_at para extender la alerta")

    session.commit()
    return _a_ubicada(fila)


def confirmar_alerta(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
) -> bool:
    """Confirma una alerta activa de otro usuario; es idempotente.

    Devuelve False si la alerta no existe o no es visible para el usuario.
    Lanza `AlertaNoConfirmableError` si es propia o dejó de estar activa.
    """
    alerta = session.get(Alert, alerta_id)
    if alerta is None:
        return False
    if alerta.user_id == usuario_id:
        raise AlertaNoConfirmableError
    if estado_de(alerta) != "active":
        return False

    try:
        resultado = session.execute(
            pg_insert(AlertConfirmation)
            .values(alert_id=alerta_id, user_id=usuario_id)
            .on_conflict_do_nothing(
                index_elements=[
                    AlertConfirmation.alert_id,
                    AlertConfirmation.user_id,
                ]
            )
            .returning(AlertConfirmation.alert_id)
        )
        # Repetir la confirmación es idempotente y no es una nueva señal:
        # solo se mide el alta real (RETURNING vacío si ya existía).
        if resultado.first() is not None:
            events_service.registrar_evento(session, usuario_id, "confirm")
        session.commit()
    except DBAPIError:
        # La alerta pudo vencer o cerrarse entre la lectura y el INSERT:
        # la política RLS rechaza la fila nueva.
        session.rollback()
        raise AlertaNoConfirmableError from None
    return True


def retirar_confirmacion(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
) -> None:
    """Borra la confirmación propia; repetir la petición no falla."""
    session.execute(
        delete(AlertConfirmation).where(
            AlertConfirmation.alert_id == alerta_id,
            AlertConfirmation.user_id == usuario_id,
        )
    )
    session.commit()


def reportar_alerta(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
    motivo: str,
    comentario: str | None,
) -> bool:
    """Registra un reporte privado sobre una alerta activa ajena.

    Devuelve False si la alerta no existe o no está activa. Lanza
    `AlertaNoReportableError` si es propia o dejó de estar activa durante la
    petición. Repetir el reporte no lo duplica: prevalece el primero.
    """
    alerta = session.get(Alert, alerta_id)
    if alerta is None:
        return False
    if alerta.user_id == usuario_id:
        raise AlertaNoReportableError
    if estado_de(alerta) != "active":
        return False

    try:
        resultado = session.execute(
            pg_insert(AlertReport)
            .values(
                alert_id=alerta_id,
                user_id=usuario_id,
                reason=motivo,
                comment=comentario,
            )
            .on_conflict_do_nothing(
                index_elements=[AlertReport.alert_id, AlertReport.user_id]
            )
            .returning(AlertReport.alert_id)
        )
        # Repetir el reporte no lo duplica ni suma otro evento.
        if resultado.first() is not None:
            events_service.registrar_evento(session, usuario_id, "report")
        session.commit()
    except DBAPIError:
        # La alerta pudo vencer o cerrarse entre la lectura y el INSERT:
        # la política RLS rechaza la fila nueva.
        session.rollback()
        raise AlertaNoReportableError from None
    return True


def retirar_reporte(
    session: Session,
    alerta_id: uuid.UUID,
    usuario_id: uuid.UUID,
) -> None:
    """Borra el reporte propio; repetir la petición no falla."""
    session.execute(
        delete(AlertReport).where(
            AlertReport.alert_id == alerta_id,
            AlertReport.user_id == usuario_id,
        )
    )
    session.commit()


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
