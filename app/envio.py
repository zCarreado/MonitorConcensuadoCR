"""Envío de mensajes aprobados. El canal real lo decide el equipo (config/politicas.json -> canal_envio)."""
import os
import smtplib
from email.message import EmailMessage

from src.pendientes import PendienteError


class EnviadorDemo:
    """No envía nada: solo devuelve 'simulado'. Para pruebas y demostraciones."""

    def enviar(self, canal, contacto, mensaje) -> str:
        return "simulado"


class EnviadorCorreoSMTP:
    """Esqueleto SMTP (sin probar contra un servidor real). Variables de entorno:
    SMTP_HOST, SMTP_PORT, SMTP_USUARIO, SMTP_CLAVE, SMTP_REMITENTE, ASUNTO_CORREO."""

    def __init__(self):
        req = ["SMTP_HOST", "SMTP_PORT", "SMTP_USUARIO", "SMTP_CLAVE", "SMTP_REMITENTE", "ASUNTO_CORREO"]
        faltan = [r for r in req if not os.environ.get(r)]
        if faltan:
            raise PendienteError(f"[COMPLETAR: variables de entorno del correo: {faltan}]")
        self.e = {r: os.environ[r] for r in req}

    def enviar(self, canal, contacto, mensaje) -> str:
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = self.e["SMTP_REMITENTE"], contacto, self.e["ASUNTO_CORREO"]
        m.set_content(mensaje)
        with smtplib.SMTP(self.e["SMTP_HOST"], int(self.e["SMTP_PORT"])) as s:
            s.starttls()
            s.login(self.e["SMTP_USUARIO"], self.e["SMTP_CLAVE"])
            s.send_message(m)
        return "enviado"


def crear_enviador(canal: str):
    if canal == "demo":
        return EnviadorDemo()
    if canal == "correo":
        return EnviadorCorreoSMTP()
    raise PendienteError(f"[COMPLETAR: integrar el canal de envío '{canal}' en app/envio.py (SMS u otro proveedor)]")
