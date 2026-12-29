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
    # Recuperación de contraseña por email. Sin SMTP configurado el enlace se
    # escribe en el log (útil en desarrollo) y no se envía nada.
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    # 465 usa TLS desde el primer byte; 587 empieza en claro y negocia STARTTLS.
    smtp_ssl: bool = False
    # Base pública para armar los enlaces de los correos. Tiene que ser la URL
    # que abre el probador, no la interna del contenedor.
    public_base_url: str = "http://127.0.0.1:8080"



@lru_cache
def get_settings() -> Settings:
    """Se parsea el entorno una sola vez por proceso."""
    return Settings()
