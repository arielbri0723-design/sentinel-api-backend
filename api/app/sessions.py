"""Sesiones opacas y bloqueo de cuentas, guardados en Redis.

En Redis se guarda el SHA-256 del token, nunca el token en claro. El bloqueo
por cuenta se aplica a todos los emails, existan o no, para no revelar si una
cuenta está registrada.

La sesión se renueva con el uso: la PWA la abre casi todos los días, así que
30 días desde el último uso alcanzan para que nadie tenga que volver a escribir
la contraseña. Para poder cerrar todas las sesiones de una cuenta (cambio de
contraseña) se mantiene un índice por usuario con los hashes de sus tokens.
"""

import contextlib
import hashlib
import uuid

from redis import Redis

from .cache import get_redis
from .security import generate_token, hash_token

SESSION_TTL_SECONDS = 60 * 60 * 24 * 30
# Renovar en cada petición sería un viaje a Redis por request; alcanza con
# estirar la sesión una vez por hora.
SESSION_RENOVAR_CADA_SECONDS = 60 * 60
LOCKOUT_MAX_INTENTOS = 5
LOCKOUT_TTL_SECONDS = 15 * 60


def _clave_sesion_hash(digest: str) -> str:
    return f"session:{digest}"


def _clave_sesion(token: str) -> str:
    return _clave_sesion_hash(hash_token(token))


def _clave_sesiones(usuario_id: uuid.UUID) -> str:
    """Set con los hashes de los tokens vivos de un usuario."""
    return f"sessions:{usuario_id}"


def _clave_fallos(email: str) -> str:
    # El email ya viene normalizado; se hashea para no guardar datos personales.
    digest = hashlib.sha256(email.encode("utf-8")).hexdigest()
    return f"login:fail:{digest}"


def _cliente() -> Redis:
    return get_redis()


def crear_sesion(usuario_id: uuid.UUID) -> str:
    """Crea una sesión y devuelve el token que recibe el cliente."""
    token = generate_token()
    digest = hash_token(token)
    cliente = _cliente()
    pipe = cliente.pipeline()
    pipe.set(_clave_sesion_hash(digest), str(usuario_id), ex=SESSION_TTL_SECONDS)
    pipe.sadd(_clave_sesiones(usuario_id), digest)
    pipe.expire(_clave_sesiones(usuario_id), SESSION_TTL_SECONDS)
    pipe.execute()
    return token


def obtener_usuario_de_sesion(token: str) -> uuid.UUID | None:
    """Devuelve el UUID del usuario dueño del token, o None si no existe.

    De paso renueva la sesión: el vencimiento corre desde el último uso y no
    desde el login.
    """
    clave = _clave_sesion(token)
    valor = _cliente().get(clave)
    if valor is None:
        return None
    texto = valor.decode("utf-8") if isinstance(valor, bytes) else str(valor)
    try:
        usuario_id = uuid.UUID(texto)
    except ValueError:
        return None

    renovar_sesion(clave, _clave_sesiones(usuario_id))
    return usuario_id


def renovar_sesion(clave_sesion: str, clave_sesiones: str) -> None:
    """Estira el vencimiento si pasó más de una hora desde la última vez."""
    cliente = _cliente()
    try:
        restante = cliente.ttl(clave_sesion)
    except Exception:
        # Redis caído: la autenticación ya va a fallar en la próxima lectura.
        return
    if restante == -2 or restante > SESSION_TTL_SECONDS - SESSION_RENOVAR_CADA_SECONDS:
        return
    pipe = cliente.pipeline()
    pipe.expire(clave_sesion, SESSION_TTL_SECONDS)
    pipe.expire(clave_sesiones, SESSION_TTL_SECONDS)
    pipe.execute()


def revocar_sesion(token: str) -> None:
    clave = _clave_sesion(token)
    cliente = _cliente()
    valor = cliente.get(clave)
    cliente.delete(clave)
    if valor is None:
        return
    texto = valor.decode("utf-8") if isinstance(valor, bytes) else str(valor)
    with contextlib.suppress(ValueError):
        cliente.srem(_clave_sesiones(uuid.UUID(texto)), hash_token(token))


def revocar_todas_las_sesiones(usuario_id: uuid.UUID) -> None:
    """Cierra todas las sesiones abiertas de una cuenta."""
    cliente = _cliente()
    clave = _clave_sesiones(usuario_id)
    digests = cliente.smembers(clave)
    if digests:
        pipe = cliente.pipeline()
        for digest in digests:
            pipe.delete(_clave_sesion_hash(digest.decode("utf-8")))
        pipe.execute()
    cliente.delete(clave)


def registrar_fallo(email: str) -> int:
    """Suma un intento fallido y devuelve el total de la ventana."""
    cliente = _cliente()
    clave = _clave_fallos(email)
    intentos = int(cliente.incr(clave))
    if intentos == 1:
        cliente.expire(clave, LOCKOUT_TTL_SECONDS)
    return intentos


def esta_bloqueada(email: str) -> bool:
    valor = _cliente().get(_clave_fallos(email))
    if valor is None:
        return False
    texto = valor.decode("utf-8") if isinstance(valor, bytes) else str(valor)
    return int(texto) >= LOCKOUT_MAX_INTENTOS


def limpiar_fallos(email: str) -> None:
    _cliente().delete(_clave_fallos(email))
