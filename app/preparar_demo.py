"""Deja la demostración lista: .env, modelo de juguete, base de datos limpia y cuenta de revisor de demo.

Uso:  python -m app.preparar_demo [--reiniciar]
SOLO funciona en modo demo (MODO_DEMO=1): crea una cuenta con una clave conocida, algo que jamás debe existir en producción.
"""
import argparse
import subprocess
import sys

from app import generar_env
from app.ajustes import Ajustes
from app.fabrica import construir_servicio
from src import config as C

USUARIO_DEMO = "demo"
CLAVE_DEMO = "clave-demo-12345"
PASOS_MODELO = [
    ["-m", "src.make_synthetic"],
    ["-m", "src.data_utils", "--entrada", "datos/dataset.csv"],
    ["-m", "src.baseline_tfidf"],
    ["-m", "src.calibrate", "--modelo", "baseline"],
    ["-m", "src.thresholds", "--modelo", "baseline"],
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reiniciar", action="store_true", help="borra la base de datos de la demo y empieza de cero")
    args = ap.parse_args()

    generar_env.main()                                   # crea .env si no existe (no lo sobrescribe)
    aj = Ajustes()
    if not aj.demo:
        sys.exit("Este script solo funciona con MODO_DEMO=1 en el archivo .env. No lo uses en producción.")

    if not (C.SALIDAS / "baseline" / "modelo.joblib").exists():
        print("Entrenando el modelo de juguete con datos sintéticos (unos segundos)...")
        for paso in PASOS_MODELO:
            r = subprocess.run([sys.executable] + paso, cwd=str(C.ROOT), capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit(f"Falló el paso {' '.join(paso)}:\n{r.stderr[-800:]}")
    else:
        print("Modelo de juguete ya disponible.")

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
3. Texto SIN aviso:  ruido_001 ruido_002 ruido_003 ruido_004
   Texto CON aviso:  ruido_001 senal_3_1 senal_3_2 senal_3_0 ruido_020
4. Chat de ejemplo para la sección «Analizar un chat exportado»:  ejemplos/chat_whatsapp_demo.txt
   (tu nombre en el chat: Ana Demo; también hay uno de Telegram: ejemplos/chat_telegram_demo.json)
   El modelo es de juguete: frases reales NO dispararán avisos. Es lo esperado.
5. Guion completo en docs/guion_demostracion.md
====================================================""")


if __name__ == "__main__":
    main()
