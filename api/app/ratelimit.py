"""Límite de peticiones por IP y ruta, en memoria o compartido en Redis."""

import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import ClassVar, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .cache import get_redis
from .config import get_settings

logger = logging.getLogger(__name__)

# Ventana deslizante atómica: poda, cuenta y agrega en un solo viaje.
# `TIME` de Redis evita depender del reloj de cada proceso.
_LUA = """
local clave = KEYS[1]
local ventana = tonumber(ARGV[1])
local maximo = tonumber(ARGV[2])
local miembro = ARGV[3]
local t = redis.call('TIME')
local ahora = tonumber(t[1]) + tonumber(t[2]) / 1000000
redis.call('ZREMRANGEBYSCORE', clave, '-inf', ahora - ventana)
local total = redis.call('ZCARD', clave)
if total >= maximo then
  local primero = redis.call('ZRANGE', clave, 0, 0, 'WITHSCORES')
  local espera = math.ceil(primero[2] + ventana - ahora)
  if espera < 1 then espera = 1 end
  return {0, espera}
end
redis.call('ZADD', clave, ahora, miembro)
redis.call('PEXPIRE', clave, ventana * 1000)
return {1, 0}
"""

# Registro global para poder vacuumiar el estado desde los tests.
_limiters: list["RateLimitMiddleware"] = []

# Corta el intento contra Redis mientras está caído, para no sumar la espera
# del socket a cada petición.
_CORTACIRCUITO_S = 5.0

# A partir de esta cantidad de claves se descartan las ventanas vencidas.
_MAX_CLAVES = 1000


class Store(Protocol):
    """Contador de ventana deslizante compartido por las peticiones."""

    def hit(
        self, key: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, int]:
        """Registra una petición; devuelve (permitida, segundos de espera)."""
        ...

    def reset(self) -> None:
        """Borra el estado. Solo se usa en los tests."""
        ...


def reset_rate_limits() -> None:
    """Borra el historial de peticiones. Solo se usa en los tests."""
    if get_settings().rate_limit_backend == "redis":
        # Un solo barrido alcanza: todas las instancias comparten las claves.
        _limpiar_redis()
        return
    for limiter in _limiters:
        limiter.store.reset()


def _limpiar_redis() -> None:
    cliente = get_redis()
    for clave in cliente.scan_iter("ratelimit:*"):
        cliente.delete(clave)


class MemoryStore:
    """Ventana deslizante por proceso: tests y despliegues de un solo worker."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(
        self, key: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, int]:
        ahora = time.monotonic()
        with self._lock:
            historia = self._hits[key]
            while historia and ahora - historia[0] >= window_seconds:
                historia.popleft()
            if len(historia) >= max_requests:
                espera = max(1, int(window_seconds - (ahora - historia[0])))
                return False, espera
            historia.append(ahora)
            if len(self._hits) > _MAX_CLAVES:
                self._podar()
            return True, 0

    def _podar(self) -> None:
        # Podar con la ventana más larga nunca descarta entradas válidas.
        ventana = max(
            window for _, window in RateLimitMiddleware.LIMITS.values()
        )
        ahora = time.monotonic()
        for key, historia in list(self._hits.items()):
            while historia and ahora - historia[0] >= ventana:
                historia.popleft()
            if not historia:
                del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisStore:
    """Ventana deslizante compartida: vale para varios workers y réplicas."""

    def __init__(self) -> None:
        self._script = get_redis().register_script(_LUA)
        self._caido_hasta = 0.0

    def hit(
        self, key: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, int]:
        ahora = time.monotonic()
        if ahora < self._caido_hasta:
            return True, 0
        try:
            permitido, espera = self._script(
                keys=[f"ratelimit:{key}"],
                args=[window_seconds, max_requests, uuid.uuid4().hex],
            )
        except Exception:
            # Sin Redis no se puede compartir el límite. Se permite la
            # petición y se deja de intentar unos segundos: las sesiones
            # también viven en Redis, así que la autenticación ya fallaría.
            logger.warning(
                "Rate limit sin Redis; se permite la petición", exc_info=True
            )
            self._caido_hasta = ahora + _CORTACIRCUITO_S
            return True, 0
        return bool(int(permitido)), int(espera)

    def reset(self) -> None:
        _limpiar_redis()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Ventana deslizante por (IP, ruta): /ready y /auth/login son estrictos."""

    LIMITS: ClassVar[dict[str, tuple[int, int]]] = {
        "/ready": (30, 60),
        # El piloto se difundió por un noticiero y muchas personas llegan
        # desde redes móviles que comparten IP (CGNAT). Con 5 cada 15 min
        # quedaban bloqueadas de a grupos; el lockout por cuenta sigue
        # protegiendo contra fuerza bruta.
        "/auth/login": (60, 900),
        "/auth/register": (60, 900),
        # La recuperación manda correos: un cupo por IP más bajo que el login.
        "/auth/forgot-password": (10, 900),
        "/auth/reset-password": (20, 900),
        "/push/test": (5, 60),
    }
    DEFAULT: ClassVar[tuple[int, int]] = (120, 60)

    def __init__(self, app, store: Store | None = None):
        super().__init__(app)
        self.store = store or _crear_store()
        _limiters.append(self)

    async def dispatch(self, request: Request, call_next):
        # La ruta real del scope: request.url.path puede envenenarse con un Host
        # manipulado (CVE-2026-48710) y esquivar el límite de /auth/login.
        ruta = request.scope["path"]
        max_requests, window_seconds = self.LIMITS.get(ruta, self.DEFAULT)

        ip = request.client.host if request.client else "unknown"
        permitido, espera = await run_in_threadpool(
            self.store.hit, f"{ruta}:{ip}", max_requests, window_seconds
        )
        if not permitido:
            return JSONResponse(
                {"detail": "Demasiadas peticiones"},
                status_code=429,
                headers={"Retry-After": str(espera)},
            )
        return await call_next(request)


def _crear_store() -> Store:
    if get_settings().rate_limit_backend == "redis":
        return RedisStore()
    return MemoryStore()
