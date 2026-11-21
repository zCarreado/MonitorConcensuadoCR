"""Acuerdo entre anotadores (kappa de Cohen) y lista de desacuerdos para adjudicación.

Uso:
    python -m src.agreement --entrada datos/doble_anotacion.csv --a anot_1 --b anot_2
El CSV debe tener la columna 'id' y los niveles asignados por cada anotador.
"""
import argparse

import pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix

from src import config as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--a", default="anot_1")
    ap.add_argument("--b", default="anot_2")
    ap.add_argument("--salida", default=str(C.REPORTES / "desacuerdos.csv"))
    args = ap.parse_args()

    df = pd.read_csv(args.entrada).dropna(subset=[args.a, args.b])
    a, b = df[args.a].astype(int), df[args.b].astype(int)
    k = cohen_kappa_score(a, b)
    kw = cohen_kappa_score(a, b, weights="quadratic")  # penaliza más los desacuerdos lejanos
    cm = confusion_matrix(a, b, labels=C.CLASES)

    print(f"Ejemplos con doble anotación: {len(df)}")
    print(f"Kappa de Cohen: {k:.3f}   Kappa cuadrático ponderado: {kw:.3f}")
    print("Matriz (filas=anotador A, columnas=anotador B):")
    print(pd.DataFrame(cm, index=C.NOMBRES, columns=C.NOMBRES))

    C.REPORTES.mkdir(parents=True, exist_ok=True)
    des = df[a != b].copy()
    des["diferencia"] = (a - b).abs()
    des.sort_values("diferencia", ascending=False).to_csv(args.salida, index=False)
    print(f"{len(des)} desacuerdos -> {args.salida} (para adjudicación por un tercer profesional)")


if __name__ == "__main__":
    main()
