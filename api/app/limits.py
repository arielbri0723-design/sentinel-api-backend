"""Cuotas de publicación de alertas, por cuenta y en Redis.

El middleware de `ratelimit.py` limita por IP y vive en memoria: se reinicia
con cada proceso y no distingue cuentas. Esta capa limita por usuario y
comparte estado entre workers, igual que el lockout de `sessions.py`.

La ventana es deslizante: cada publicación es un miembro de un sorted set
puntuado con el reloj de Redis. Así un usuario no puede publicar el cupo del
minuto al final de un minuto y otra vez al principio del siguiente.
"""

import uuid
from dataclasses import dataclass

from redis import Redis

from .cache import get_redis

VENTANA_CORTA_S = 60
VENTANA_LARGA_S = 60 * 60
LIMITE_CORTO = 3
LIMITE_LARGO = 10


@dataclass(frozen=True)
class ResultadoCupo:
    """Resultado de consumir una publicación.

    `miembro` identifica la publicación dentro de las dos ventanas y permite
    devolver el cupo si el `INSERT` no llega a persistir.
    """

    permitido: bool
    espera_s: int
    miembro: str


def clave_corta(
    usuario_id: uuid.UUID, ventana_s: int = VENTANA_CORTA_S
) -> str:
    return f"alerts:rate:{ventana_s}:{usuario_id}"


def clave_larga(
    usuario_id: uuid.UUID, ventana_s: int = VENTANA_LARGA_S
) -> str:
    return f"alerts:rate:{ventana_s}:{usuario_id}"


# Poda, evalúa y agrega en un solo viaje atómico. `TIME` de Redis evita
# depender del reloj de cada proceso. Si no hay cupo no se agrega a ninguna
# ventana: un rechazo no consume, y el `Retry-After` sale del miembro más
# viejo de la ventana que bloqueó.
_SCRIPT = """
local t = redis.call('TIME')
local ahora = tonumber(t[1]) + tonumber(t[2]) / 1000000
local function evaluar(clave, ventana, limite)
  redis.call('ZREMRANGEBYSCORE', clave, '-inf', ahora - ventana)
  local total = redis.call('ZCARD', clave)
  if total >= limite then
    local primero = redis.call('ZRANGE', clave, 0, 0, 'WITHSCORES')
    local espera = math.ceil(tonumber(primero[2]) + ventana - ahora)
    if espera < 1 then espera = 1 end
    return espera
  end
  return 0
end
local espera_corta = evaluar(KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[3]))
if espera_corta > 0 then return {0, espera_corta} end
local espera_larga = evaluar(KEYS[2], tonumber(ARGV[2]), tonumber(ARGV[4]))
if espera_larga > 0 then return {0, espera_larga} end
redis.call('ZADD', KEYS[1], ahora, ARGV[5])
redis.call('ZADD', KEYS[2], ahora, ARGV[5])
redis.call('PEXPIRE', KEYS[1], tonumber(ARGV[1]) * 1000)
redis.call('PEXPIRE', KEYS[2], tonumber(ARGV[2]) * 1000)
return {1, 0}
"""

# Quita el miembro exacto de ambas ventanas. Se usa solo si el `INSERT` falla
# después de haber cobrado el cupo.
_DEVOLVER = """
redis.call('ZREM', KEYS[1], ARGV[1])
redis.call('ZREM', KEYS[2], ARGV[1])
return 1
"""


def _cliente() -> Redis:
    return get_redis()


def consumir_publicacion(
    usuario_id: uuid.UUID,
    *,
    ventana_corta_s: int = VENTANA_CORTA_S,
    ventana_larga_s: int = VENTANA_LARGA_S,
    limite_corto: int = LIMITE_CORTO,
    limite_largo: int = LIMITE_LARGO,
) -> ResultadoCupo:
    """Consume una publicación de la cuota.

    Devuelve el cupo consumido o, si no hay lugar, los segundos de espera que
    alimentan el `Retry-After` de la respuesta 429. Los parámetros existen
    para poder probar la ventana con segundos en vez de minutos.
    """
    miembro = uuid.uuid4().hex
    permitido, espera = _cliente().eval(
        _SCRIPT,
        2,
        clave_corta(usuario_id, ventana_corta_s),
        clave_larga(usuario_id, ventana_larga_s),
        ventana_corta_s,
        ventana_larga_s,
        limite_corto,
        limite_largo,
        miembro,
    )
    return ResultadoCupo(bool(int(permitido)), int(espera), miembro)


def devolver_publicacion(usuario_id: uuid.UUID, miembro: str) -> None:
    """Devuelve el cupo de una publicación que no llegó a persistir."""
    _cliente().eval(
        _DEVOLVER,
        2,
        clave_corta(usuario_id),
        clave_larga(usuario_id),
        miembro,
    )
