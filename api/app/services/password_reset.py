"""Recuperación de contraseña: token de un solo uso y correo con el enlace.

El token viaja en el enlace y en Redis solo queda su SHA-256. Vive 30 minutos,
se consume una sola vez y, al usarse, cierra todas las sesiones de la cuenta.

El pedido está limitado por email y por IP para que nadie use el formulario
como generador de correo. La respuesta del endpoint es siempre la misma, exista
o no la cuenta, para no revelar qué emails están registrados.
"""

import hashlib
import logging
import uuid

from redis import Redis

from ..cache import get_redis
from ..config import get_settings
from ..security import generate_token, hash_token
from . import email

logger = logging.getLogger(__name__)

RESET_TTL_SECONDS = 30 * 60
MAX_PEDIDOS_POR_EMAIL = 3
MAX_PEDIDOS_POR_IP = 10
VENTANA_PEDIDOS_SECONDS = 60 * 60


def _cliente() -> Redis:
    return get_redis()


def _clave_token(token: str) -> str:
    return f"reset:{hash_token(token)}"


def _clave_pedidos(tipo: str, valor: str) -> str:
    digest = hashlib.sha256(valor.encode("utf-8")).hexdigest()
    return f"reset:pedidos:{tipo}:{digest}"


def _contar(clave: str) -> int:
    cliente = _cliente()
    total = int(cliente.incr(clave))
    if total == 1:
        cliente.expire(clave, VENTANA_PEDIDOS_SECONDS)
    return total


def permitir_pedido(email_destino: str, ip: str) -> bool:
    """False si esa cuenta o esa IP ya pidieron demasiados enlaces."""
    if _contar(_clave_pedidos("email", email_destino)) > MAX_PEDIDOS_POR_EMAIL:
        return False
    return _contar(_clave_pedidos("ip", ip)) <= MAX_PEDIDOS_POR_IP


def crear_token(usuario_id: uuid.UUID) -> str:
    token = generate_token()
    _cliente().set(
        _clave_token(token),
        str(usuario_id),
        ex=RESET_TTL_SECONDS,
    )
    return token


def consumir_token(token: str) -> uuid.UUID | None:
    """Devuelve el usuario y borra el token: no se puede reusar."""
    valor = _cliente().getdel(_clave_token(token))
    if valor is None:
        return None
    texto = valor.decode("utf-8") if isinstance(valor, bytes) else str(valor)
    try:
        return uuid.UUID(texto)
    except ValueError:
        return None


def enlace_de_recuperacion(token: str) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/restablecer?token={token}"


def enviar_correo(destinatario: str, token: str) -> bool:
    enlace = enlace_de_recuperacion(token)
    texto = (
        "Pediste cambiar tu contraseña de Sentinel.\n\n"
        f"Abrí este enlace dentro de los próximos 30 minutos:\n{enlace}\n\n"
        "El enlace sirve una sola vez y vence en 30 minutos. "
        "Si no fuiste vos, ignorá este mensaje: tu contraseña no cambia."
    )
    html = (
        "<p>Pediste cambiar tu contraseña de <strong>Sentinel</strong>.</p>"
        f'<p><a href="{enlace}">Crear una contraseña nueva</a></p>'
        "<p>El enlace sirve una sola vez y vence en 30 minutos. "
        "Si no fuiste vos, ignorá este mensaje.</p>"
        "<p>Sentinel no es un servicio de emergencia.</p>"
    )
    return email.enviar(
        destinatario,
        "Sentinel: restablecer contraseña",
        texto,
        html,
    )
