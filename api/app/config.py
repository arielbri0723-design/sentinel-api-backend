from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Vienen del entorno (docker-compose las inyecta desde el archivo .env).
    database_url: str
    redis_url: str
    # `memory` no necesita infraestructura (tests y un solo worker);
    # `redis` comparte el límite entre procesos y réplicas.
    rate_limit_backend: Literal["memory", "redis"] = "memory"


@lru_cache
def get_settings() -> Settings:
    """Se parsea el entorno una sola vez por proceso."""
    return Settings()
