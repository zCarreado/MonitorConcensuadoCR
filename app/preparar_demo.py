"""Deja la demostración lista: .env, modelo de juguete, base de datos limpia y cuenta de revisor de demo.

Uso:  python -m app.preparar_demo [--reiniciar]
SOLO funciona en modo demo (MODO_DEMO=1): crea una cuenta con una clave conocida, algo que jamás debe existir en producción.
"""
import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from app import generar_env
from app.ajustes import Ajustes
from app.fabrica import construir_servicio
from src import config as C
from src.make_synthetic import EJEMPLO_RIESGO_ALTO_ALTERNATIVO, VERSION_GENERADOR

USUARIO_DEMO = "demo"
CLAVE_DEMO = "clave-demo-12345"
MODELO_DEMO = C.SALIDAS / "baseline"
PASOS_MODELO = [
    ["-m", "src.make_synthetic"],
    ["-m", "src.data_utils", "--entrada", "datos/dataset.csv"],
    ["-m", "src.baseline_tfidf"],
    ["-m", "src.calibrate", "--modelo", "baseline"],
    ["-m", "src.thresholds", "--modelo", "baseline"],
]


def modelo_demo_actualizado(modelo_dir=MODELO_DEMO):
    modelo = Path(modelo_dir) / "modelo.joblib"
    marca = Path(modelo_dir) / "modelo_demo.version"
    if not modelo.is_file() or not marca.is_file():
        return False
    huella = hashlib.sha256(modelo.read_bytes()).hexdigest()
    return marca.read_text(encoding="utf-8").splitlines() == [VERSION_GENERADOR, huella]


def marcar_modelo_demo(modelo_dir=MODELO_DEMO):
    modelo_dir = Path(modelo_dir)
    modelo = modelo_dir / "modelo.joblib"
    if not modelo.is_file():
        raise FileNotFoundError(f"No se generó el modelo de demostración esperado: {modelo}")
    huella = hashlib.sha256(modelo.read_bytes()).hexdigest()
    (modelo_dir / "modelo_demo.version").write_text(
        f"{VERSION_GENERADOR}\n{huella}\n", encoding="utf-8"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reiniciar", action="store_true", help="borra la base de datos de la demo y empieza de cero")
    args = ap.parse_args()

    generar_env.main()                                   # crea .env si no existe (no lo sobrescribe)
    aj = Ajustes()
    if not aj.demo:
        sys.exit("Este script solo funciona con MODO_DEMO=1 en el archivo .env. No lo uses en producción.")

    if not modelo_demo_actualizado():
        print("Entrenando o actualizando el modelo de demostración...")
        marca = MODELO_DEMO / "modelo_demo.version"
        if marca.exists():
            marca.unlink()
        for paso in PASOS_MODELO:
            r = subprocess.run([sys.executable] + paso, cwd=str(C.ROOT), capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit(f"Falló el paso {' '.join(paso)}:\n{r.stderr[-800:]}")
        marcar_modelo_demo()
    else:
        print("Modelo de demostración actualizado.")

    if args.reiniciar and not aj.database_url.startswith("postgres"):
        ruta = C.ROOT / aj.database_url.replace("sqlite:///", "", 1)
        if ruta.exists():
            ruta.unlink()
            print("Base de datos de la demo reiniciada.")

    sv = construir_servicio(aj, solo_db=True)
    with sv.db.tx() as t:
        existe = t.uno("SELECT id FROM revisores WHERE usuario=?", (USUARIO_DEMO,))
    if not existe:
        sv.crear_revisor(USUARIO_DEMO, CLAVE_DEMO)

    print(f"""
==================== DEMO LISTA ====================
1. Inicia la aplicación:   iniciar_app_windows.bat   (http://127.0.0.1:8000)
2. Cuenta del equipo revisor (solo demo):  usuario = {USUARIO_DEMO}   clave = {CLAVE_DEMO}
3. Texto SIN aviso:  Hoy estoy tranquila y tengo planes de salir con mis amistades; me siento bien.
   Texto CON aviso:  Pienso hacerme daño hoy y temo no poder mantenerme a salvo. Necesito que alguien de confianza me acompañe y me ayude ahora.
   Otro ejemplo prioritario:  {EJEMPLO_RIESGO_ALTO_ALTERNATIVO}
4. Chat de ejemplo para la sección «Analizar un chat exportado»:  ejemplos/chat_whatsapp_demo.txt
   (tu nombre en el chat: Ana Demo; también hay uno de Telegram: ejemplos/chat_telegram_demo.json)
   Los ejemplos son ficticios; el modelo es de juguete y no detecta riesgo real.
5. Guion completo en docs/guion_demostracion.md
====================================================""")


if __name__ == "__main__":
    main()
