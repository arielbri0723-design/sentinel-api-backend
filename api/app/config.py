from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Vienen del entorno (docker-compose las inyecta desde el archivo .env).
    database_url: str
    redis_url: str
    # `memory` no necesita infraestructura (tests y un solo worker);
    # `redis` comparte el límite entre procesos y réplicas.
    rate_limit_backend: Literal["memory", "redis"] = "memory"
    # El job de retención borra alertas vencidas hace más de estos días.
    alert_retention_days: int = Field(default=30, ge=0)
    retention_interval_hours: int = Field(default=24, ge=1)
    # Web Push. Sin las dos claves el envío queda apagado y la PWA esconde el
    # botón; `sub` es el contacto que exige el protocolo VAPID.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:sentinel@example.com"
    # Los avisos llegan a suscriptores dentro de este radio. Una suscripción
    # sin ubicación recibe todos (el piloto cubre una sola zona).
    push_radius_m: int = Field(default=15000, ge=100, le=100_000)


@lru_cache
def get_settings() -> Settings:
    """Se parsea el entorno una sola vez por proceso."""
    return Settings()
