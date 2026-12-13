"""Esquemas de las notificaciones Web Push."""

from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

# Solo servicios de notificaciones conocidos. El endpoint lo provee el
# navegador, pero lo envía el cliente: sin esta lista un usuario podría hacer
# que el servidor mande POSTs a una dirección interna (SSRF).
SERVICIOS_PUSH = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "notify.windows.com",
    "web.push.apple.com",
)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=40, max_length=255)
    auth: str = Field(min_length=8, max_length=255)


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2048)
    keys: PushKeys
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("endpoint")
    @classmethod
    def _endpoint_de_confianza(cls, valor: str) -> str:
        partes = urlsplit(valor)
        host = (partes.hostname or "").lower()
        if partes.scheme != "https" or not host:
            raise ValueError("El endpoint debe ser una URL HTTPS")
        if not any(
            host == servicio or host.endswith(f".{servicio}")
            for servicio in SERVICIOS_PUSH
        ):
            raise ValueError("Servicio de notificaciones no admitido")
        return valor

    @model_validator(mode="after")
    def _ubicacion_completa(self) -> "PushSubscriptionCreate":
        # Una coordenada sin la otra no sirve para filtrar por zona: se
        # descartan ambas y la suscripción recibe todos los avisos.
        if (self.latitude is None) != (self.longitude is None):
            self.latitude = None
            self.longitude = None
        return self


class PushSubscriptionDelete(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2048)


class PushConfigResponse(BaseModel):
    enabled: bool
    public_key: str = ""


class PushTestResponse(BaseModel):
    sent: int = Field(ge=0)
