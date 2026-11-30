"""Cuotas de publicación de alertas, por cuenta y en Redis.

El middleware de `ratelimit.py` limita por IP y vive en memoria: se reinicia
con cada proceso y no distingue cuentas. Esta capa limita por usuario y
comparte estado entre workers, igual que el lockout de `sessions.py`.

La ventana es fija, no deslizante: un usuario puede publicar el cupo del
minuto al final de un minuto y otra vez al principio del siguiente. Para
3 por minuto es aceptable y el límite por hora lo contiene.
"""

import uuid

from redis import Redis

from .cache import get_redis

VENTANA_CORTA_S = 60
VENTANA_LARGA_S = 60 * 60
LIMITE_CORTO = 3
LIMITE_LARGO = 10


def clave_corta(usuario_id: uuid.UUID) -> str:
    return f"alerts:rate:{VENTANA_CORTA_S}:{usuario_id}"


def clave_larga(usuario_id: uuid.UUID) -> str:
    return f"alerts:rate:{VENTANA_LARGA_S}:{usuario_id}"


# Un solo viaje a Redis: los dos contadores se incrementan y se evalúan
# juntos, así un rechazo no deja un contador consumido a medias.
# El EXPIRE solo se aplica cuando el contador vale 1, de modo que un rechazo
# no extiende la ventana: el que insiste sigue viendo 429 hasta que se cierra.
_SCRIPT = """
local corto = redis.call('INCR', KEYS[1])
if corto == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
local largo = redis.call('INCR', KEYS[2])
if largo == 1 then redis.call('EXPIRE', KEYS[2], ARGV[2]) end
if corto > tonumber(ARGV[3]) then
  return {0, redis.call('TTL', KEYS[1])}
end
if largo > tonumber(ARGV[4]) then
  return {0, redis.call('TTL', KEYS[2])}
end
return {1, 0}
"""


def _cliente() -> Redis:
    return get_redis()


def consumir_publicacion(usuario_id: uuid.UUID) -> tuple[bool, int]:
    """Consume una publicación de la cuota.

    Devuelve (permitido, segundos_de_espera). Si no hay cupo, el segundo
    valor alimenta el `Retry-After` de la respuesta 429.
    """
    permitido, espera = _cliente().eval(
        _SCRIPT,
        2,
        clave_corta(usuario_id),
        clave_larga(usuario_id),
        VENTANA_CORTA_S,
        VENTANA_LARGA_S,
        LIMITE_CORTO,
        LIMITE_LARGO,
    )
    segundos = int(espera)
    if segundos <= 0:
        # No debería pasar: el EXPIRE se aplica al crear el contador. Si una
        # clave quedara sin TTL, se informa la ventana corta en vez de 0.
        segundos = VENTANA_CORTA_S
    return bool(int(permitido)), segundos
