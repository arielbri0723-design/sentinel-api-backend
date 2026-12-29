"""Envío de correo por SMTP.

Se usa la biblioteca estándar a propósito: el piloto manda un solo tipo de
mensaje y no hace falta una dependencia más. Si no hay SMTP configurado, el
envío se registra en el log y devuelve False; así el flujo de recuperación se
puede probar y usar en desarrollo sin credenciales.

Nunca se registra el enlace en producción: el token es de un solo uso y vive
30 minutos, pero igual es una credencial.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from ..config import get_settings

logger = logging.getLogger(__name__)


def configurado() -> bool:
    settings = get_settings()
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password)


def enviar(
    destinatario: str,
    asunto: str,
    texto: str,
    html: str | None = None,
) -> bool:
    """Manda un correo y devuelve True si el servidor lo aceptó."""
    settings = get_settings()
    if not configurado():
        logger.warning(
            "SMTP sin configurar: no se envió el correo a %s (%s)",
            destinatario,
            asunto,
        )
        return False

    remitente = settings.smtp_from or settings.smtp_user
    mensaje = EmailMessage()
    mensaje["From"] = remitente
    mensaje["To"] = destinatario
    mensaje["Subject"] = asunto
    mensaje.set_content(texto)
    if html:
        mensaje.add_alternative(html, subtype="html")

    contexto = ssl.create_default_context()
    try:
        if settings.smtp_ssl:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=20,
                context=contexto,
            ) as servidor:
                servidor.login(settings.smtp_user, settings.smtp_password)
                servidor.send_message(mensaje)
        else:
            with smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=20,
            ) as servidor:
                servidor.starttls(context=contexto)
                servidor.login(settings.smtp_user, settings.smtp_password)
                servidor.send_message(mensaje)
    except Exception:
        logger.exception("No se pudo enviar el correo a %s", destinatario)
        return False

    logger.info("Correo enviado a %s (%s)", destinatario, asunto)
    return True
