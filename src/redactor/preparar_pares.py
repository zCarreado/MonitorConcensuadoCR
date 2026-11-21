"""Prepara los pares (estructura mínima -> mensaje de referencia) para el ajuste supervisado.

Entrada : datos/redactor/pares.csv  (copia de pares_plantilla.csv completada por los psicólogos)
Salida  : datos/redactor/{train,val,test}.jsonl
Solo entran filas con estado == "aprobado", estructura válida y mensaje que pase el verificador.

Uso:
    python -m src.redactor.preparar_pares [--entrada datos/redactor/pares.csv] [--demo]
"""
import argparse
import json
import random
from collections import defaultdict

import pandas as pd

from src import config as C
from src.pendientes import es_pendiente
from src.redactor.esquema import CAMPOS, EstructuraInvalida, validar_estructura
from src.redactor.reglas import cargar_reglas
from src.redactor.verificador import verificar


def preparar(df: pd.DataFrame, reglas: dict, semilla=C.SEMILLA, frac=(0.7, 0.15, 0.15), categorias=None):
    aceptados, rechazados = [], []
    vistos = set()
    for _, fila in df.iterrows():
        fid = fila.get("id")
        if str(fila.get("estado", "")).strip() != "aprobado":
            rechazados.append((fid, "estado distinto de 'aprobado'"))
            continue
        msg = str(fila.get("mensaje_referencia", "")).strip()
        if es_pendiente(msg) or not msg:
            rechazados.append((fid, "mensaje pendiente de redactar"))
            continue
        try:
            est = validar_estructura({k: fila[k] for k in CAMPOS}, categorias_permitidas=categorias)
        except EstructuraInvalida as e:
            rechazados.append((fid, f"estructura inválida: {e}"))
            continue
        viol = verificar(msg, est["nivel_banda"], reglas)
        if viol:
            rechazados.append((fid, f"el mensaje no pasa el verificador: {viol}"))
            continue
        clave = (json.dumps(est, sort_keys=True), msg)
        if clave in vistos:
            rechazados.append((fid, "par duplicado"))
            continue
        vistos.add(clave)
        aceptados.append({"id": int(fid), "estructura": est, "mensaje": msg})

    # partición estratificada por banda
    rng = random.Random(semilla)
    por_banda = defaultdict(list)
    for a in aceptados:
        por_banda[a["estructura"]["nivel_banda"]].append(a)
    parts = {"train": [], "val": [], "test": []}
    for banda, items in por_banda.items():
        rng.shuffle(items)
        n = len(items)
        n_val, n_test = max(1, round(n * frac[1])), max(1, round(n * frac[2]))
        if n < 5:
            parts["train"] += items            # muy pocos: todo a entrenamiento (se avisa luego)
            continue
        parts["test"] += items[:n_test]
        parts["val"] += items[n_test:n_test + n_val]
        parts["train"] += items[n_test + n_val:]
    return parts, rechazados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", default=str(C.DATOS_REDACTOR / "pares.csv"))
    ap.add_argument("--demo", action="store_true", help="tolera listas de reglas sin completar")
    args = ap.parse_args()
    df = pd.read_csv(args.entrada, dtype=str, keep_default_na=False)
    parts, rech = preparar(df, cargar_reglas(demo=args.demo))
    for nombre, items in parts.items():
        with open(C.DATOS_REDACTOR / f"{nombre}.jsonl", "w", encoding="utf-8") as f:
            for it in items:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print({k: len(v) for k, v in parts.items()}, f"| rechazadas: {len(rech)}")
    for fid, motivo in rech[:20]:
        print(f"  fila id={fid}: {motivo}")
    total = sum(len(v) for v in parts.values())
    if total < 200:
        print(f"AVISO: {total} pares aprobados; se recomiendan al menos 200 para un ajuste útil.")


if __name__ == "__main__":
    main()
