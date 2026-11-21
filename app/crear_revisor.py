"""Crea una cuenta del equipo revisor.   Uso: python -m app.crear_revisor <usuario>"""
import getpass
import sys

from app.ajustes import Ajustes
from app.fabrica import construir_servicio


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python -m app.crear_revisor <usuario>")
    clave = getpass.getpass("Clave (mínimo 12 caracteres): ")
    if clave != getpass.getpass("Repite la clave: "):
        raise SystemExit("Las claves no coinciden")
    sv = construir_servicio(Ajustes(), solo_db=True)
    print("Revisor creado con id", sv.crear_revisor(sys.argv[1], clave))


if __name__ == "__main__":
    main()
