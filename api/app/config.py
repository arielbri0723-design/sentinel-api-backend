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


@lru_cache
def get_settings() -> Settings:
    """Se parsea el entorno una sola vez por proceso."""
    return Settings()
