"""Calibración por escalado de temperatura (Guo et al., 2017), ajustada SOLO en validación.

Uso:
    python -m src.calibrate --modelo baseline
Lee salidas/<modelo>/{val,test}_logits.npy y escribe {val,test}_probs_cal.npy y calibracion.json.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import log_softmax, softmax

from src import config as C


def nll(T, logits, y_idx):
    return -log_softmax(logits / T, axis=1)[np.arange(len(y_idx)), y_idx].mean()


def ajustar_temperatura(logits, y_idx):
    r = minimize_scalar(nll, bounds=(0.05, 10.0), args=(logits, y_idx), method="bounded")
    return float(r.x)


def ece(probs, y_idx, bins=15):
    """Error de calibración esperado sobre la confianza máxima."""
    conf = probs.max(1)
    acierto = (probs.argmax(1) == y_idx).astype(float)
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs(acierto[m].mean() - conf[m].mean())
    return float(total)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    args = ap.parse_args()
    d = Path(C.SALIDAS) / args.modelo
    lv, lt = np.load(d / "val_logits.npy"), np.load(d / "test_logits.npy")
    yv = np.array([C.CLASES.index(int(v)) for v in np.load(d / "val_y.npy")])
    yt = np.array([C.CLASES.index(int(v)) for v in np.load(d / "test_y.npy")])

    T = ajustar_temperatura(lv, yv)
    pv, pt = softmax(lv / T, axis=1), softmax(lt / T, axis=1)
    res = {
        "temperatura": T,
        "ece_test_antes": ece(softmax(lt, axis=1), yt),
        "ece_test_despues": ece(pt, yt),
        "nll_test_antes": float(nll(1.0, lt, yt)),
        "nll_test_despues": float(nll(T, lt, yt)),
    }
    np.save(d / "val_probs_cal.npy", pv)
    np.save(d / "test_probs_cal.npy", pt)
    (d / "calibracion.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
