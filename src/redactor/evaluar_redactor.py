"""Evaluación del redactor sobre los pares de prueba.

1) Comprobaciones automáticas (violaciones del verificador, tasa de uso del respaldo).
2) Hoja para que psicólogos califiquen a ciegas (claridad, tono, sin invenciones, utilidad; ver
   docs/rubrica_evaluacion_mensajes.md). Las columnas de calificación se dejan vacías.

Uso:
    python -m src.redactor.evaluar_redactor --backend respaldo [--demo]
    python -m src.redactor.evaluar_redactor --backend lora --modelo_base <id> --adapter salidas/redactor/adapter
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from src import config as C
from src.redactor.generar import Redactor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["respaldo", "lora"], default="respaldo")
    ap.add_argument("--modelo_base")
    ap.add_argument("--adapter")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--entrada", default=str(C.DATOS_REDACTOR / "test.jsonl"))
    args = ap.parse_args()

    pares = [json.loads(l) for l in Path(args.entrada).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not pares:
        raise SystemExit(f"{args.entrada} no tiene pares. Completa datos/redactor/pares.csv y corre preparar_pares.")
    red = Redactor(backend=args.backend, demo=args.demo, modelo_base=args.modelo_base, adapter_dir=args.adapter)
    filas = []
    for p in pares:
        r = red.redactar(p["estructura"])
        filas.append({
            "id": p["id"], "estructura": json.dumps(p["estructura"], ensure_ascii=False),
            "mensaje_referencia": p["mensaje"], "mensaje_generado": r["mensaje"], "origen": r["origen"],
            "intentos_con_violaciones": sum(1 for v in r["violaciones"] if v),
            "claridad_1a5": "", "tono_1a5": "", "sin_invenciones_1a5": "", "utilidad_1a5": "", "comentarios": "",
        })
    df = pd.DataFrame(filas)
    C.REPORTES.mkdir(parents=True, exist_ok=True)
    df.to_csv(C.REPORTES / "redactor_evaluacion.csv", index=False, encoding="utf-8-sig")
    n = len(df)
    print(f"{n} pares evaluados | usaron respaldo: {(df.origen == 'respaldo').mean():.0%} | "
          f"con algún intento rechazado: {(df.intentos_con_violaciones > 0).mean():.0%}")
    print(f"Hoja para calificación humana: {C.REPORTES / 'redactor_evaluacion.csv'}")


if __name__ == "__main__":
    main()
