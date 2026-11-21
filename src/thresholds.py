"""Umbral de "atención prioritaria" (nivel >= NIVEL_ALTO_MIN) fijado en validación.

Criterio: el umbral MÁS ALTO que aún alcance la exhaustividad objetivo en validación
(es decir, la mayor precisión posible sin perder exhaustividad). Se reporta en test.

Uso:
    python -m src.thresholds --modelo baseline
"""
import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import precision_recall_curve

from src import config as C


def p_alto(probs):
    cols = [i for i, k in enumerate(C.CLASES) if k >= C.NIVEL_ALTO_MIN]
    return probs[:, cols].sum(1)


def elegir_umbral(y_bin, score, recall_obj):
    prec, rec, thr = precision_recall_curve(y_bin, score)
    ok = np.where(rec[:-1] >= recall_obj)[0]
    if len(ok) == 0:
        return float(thr[np.argmax(rec[:-1])]), False   # no se alcanza el objetivo
    return float(thr[ok[-1]]), True


def metricas_binarias(y_bin, score, umbral):
    pred = score >= umbral
    tp = int((pred & (y_bin == 1)).sum()); fp = int((pred & (y_bin == 0)).sum())
    fn = int((~pred & (y_bin == 1)).sum()); tn = int((~pred & (y_bin == 0)).sum())
    return {
        "umbral": umbral, "TP": tp, "FP": fp, "FN": fn, "TN": tn,
        "recall": tp / max(tp + fn, 1), "precision": tp / max(tp + fp, 1),
        "fraccion_marcada": float(pred.mean()),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--recall", type=float, default=C.RECALL_OBJETIVO)
    args = ap.parse_args()
    d = Path(C.SALIDAS) / args.modelo
    pv, pt = np.load(d / "val_probs_cal.npy"), np.load(d / "test_probs_cal.npy")
    yv = (np.load(d / "val_y.npy") >= C.NIVEL_ALTO_MIN).astype(int)
    yt = (np.load(d / "test_y.npy") >= C.NIVEL_ALTO_MIN).astype(int)
    print(f"Positivos (nivel>={C.NIVEL_ALTO_MIN}) -> val: {yv.sum()} / {len(yv)}, test: {yt.sum()} / {len(yt)}")
    if yv.sum() < 30:
        print("AVISO: pocos positivos en validación; el umbral y la exhaustividad estimada son muy inestables.")

    umbral, alcanzado = elegir_umbral(yv, p_alto(pv), args.recall)
    res = {
        "recall_objetivo": args.recall,
        "objetivo_alcanzado_en_val": alcanzado,
        "val": metricas_binarias(yv, p_alto(pv), umbral),
        "test": metricas_binarias(yt, p_alto(pt), umbral),
    }
    (d / "umbrales.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
