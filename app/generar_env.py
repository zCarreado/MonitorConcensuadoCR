"""Crea un archivo .env con claves nuevas (no sobrescribe uno existente).   Uso: python -m app.generar_env"""
import secrets

from cryptography.fernet import Fernet

from src import config as C

RUTA = C.ROOT / ".env"

PLANTILLA = """# Generado por app.generar_env. NO subas este archivo a ningún repositorio.
# MODO_DEMO=1 usa valores de juguete donde falte configuración. En producción, quítalo o ponlo en 0.
MODO_DEMO=1
DATABASE_URL=sqlite:///datos/app.db
CLAVE_CIFRADO={cifrado}
CLAVE_SESION={sesion}
REDACTOR_BACKEND=respaldo
# REDACTOR_MODELO_BASE=[COMPLETAR: id del modelo base usado en afinar_lora]
# REDACTOR_ADAPTER=salidas/redactor/adapter
# --- Audio (solo si config/audio.json -> habilitado = true) ---
# ASSEMBLYAI_API_KEY=[COMPLETAR: clave de la cuenta de AssemblyAI]
# --- Correo (solo si canal_envio = correo) ---
# SMTP_HOST=[COMPLETAR]
# SMTP_PORT=[COMPLETAR]
# SMTP_USUARIO=[COMPLETAR]
# SMTP_CLAVE=[COMPLETAR]
# SMTP_REMITENTE=[COMPLETAR]
# ASUNTO_CORREO=[COMPLETAR]
"""


def main():
    if RUTA.exists():
        print(f"{RUTA} ya existe: no se modifica.")
        return
    RUTA.write_text(PLANTILLA.format(cifrado=Fernet.generate_key().decode(), sesion=secrets.token_urlsafe(48)),
                    encoding="utf-8")
    print(f"Creado {RUTA} con claves nuevas. Guarda una copia de CLAVE_CIFRADO: sin ella no se pueden leer los datos.")


if __name__ == "__main__":
    main()
