"""Evaluación sobre el conjunto de prueba, con desglose por región y registro.

Uso:
    python -m src.evaluate --modelos baseline beto roberta
Escribe reportes/<modelo>_resumen.md y reportes/comparacion.md (ignora modelos sin salidas).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

from src import config as C
from src.calibrate import ece
from src.thresholds import metricas_binarias, p_alto


def evaluar(nombre):
    d = Path(C.SALIDAS) / nombre
    pt = np.load(d / "test_probs_cal.npy")
    y = np.load(d / "test_y.npy")
    y_idx = np.array([C.CLASES.index(int(v)) for v in y])
    pred = pt.argmax(1)
    test = pd.read_csv(C.SPLITS / "test.csv")
    assert len(test) == len(y), "El orden/tamaño de test.csv no coincide con las predicciones"

    p, r, f, s = precision_recall_fscore_support(y_idx, pred, labels=list(range(len(C.CLASES))), zero_division=0)
    por_clase = pd.DataFrame({"clase": C.NOMBRES, "precision": p, "recall": r, "f1": f, "soporte": s})
    cm = pd.DataFrame(confusion_matrix(y_idx, pred, labels=list(range(len(C.CLASES)))),
                      index=[f"real_{n}" for n in C.NOMBRES], columns=[f"pred_{n}" for n in C.NOMBRES])

    umbrales = json.loads((d / "umbrales.json").read_text()) if (d / "umbrales.json").exists() else None
    umbral = umbrales["val"]["umbral"] if umbrales else None
    yb = (y >= C.NIVEL_ALTO_MIN).astype(int)
    alto = metricas_binarias(yb, p_alto(pt), umbral) if umbral is not None else None

    grupos = []
    for col in ["region", "registro", "fuente"]:
        if col in test.columns:
            for val, idx in test.groupby(col).groups.items():
                idx = np.array(list(idx))
                row = {"variable": col, "grupo": val, "n": len(idx),
                       "f1_macro": f1_score(y_idx[idx], pred[idx], average="macro",
                                            labels=list(range(len(C.CLASES))), zero_division=0)}
                if umbral is not None and yb[idx].sum() > 0:
                    row["recall_alto"] = metricas_binarias(yb[idx], p_alto(pt[idx]), umbral)["recall"]
                    row["n_alto"] = int(yb[idx].sum())
                grupos.append(row)

    resumen = {
        "modelo": nombre,
        "f1_macro": float(f.mean()),
        "f1_micro": float(f1_score(y_idx, pred, average="micro")),
        "ece": ece(pt, y_idx),
        "recall_alto": alto["recall"] if alto else np.nan,
        "precision_alto": alto["precision"] if alto else np.nan,
    }
    return resumen, por_clase, cm, pd.DataFrame(grupos), alto


def md(df):
    return df.round(3).to_markdown(index=False) if hasattr(df, "to_markdown") else df.round(3).to_string(index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelos", nargs="+", default=["baseline", "beto", "roberta"])
    args = ap.parse_args()
    C.REPORTES.mkdir(parents=True, exist_ok=True)
    filas = []
    for m in args.modelos:
        if not (Path(C.SALIDAS) / m / "test_probs_cal.npy").exists():
            print(f"(se omite {m}: no hay salidas calibradas)")
            continue
        res, por_clase, cm, grupos, alto = evaluar(m)
        filas.append(res)
        txt = [f"# Evaluación en prueba: {m}\n", "## Por clase\n", por_clase.round(3).to_string(index=False),
               "\n\n## Matriz de confusión\n", cm.to_string(),
               "\n\n## Nivel alto (umbral fijado en validación)\n", json.dumps(alto, indent=2) if alto else "sin umbrales",
               "\n\n## Por región, registro y fuente\n", grupos.round(3).to_string(index=False) if len(grupos) else "sin columnas region/registro"]
        (C.REPORTES / f"{m}_resumen.md").write_text("\n".join(txt), encoding="utf-8")
        print(f"[{m}] F1 macro={res['f1_macro']:.3f}  ECE={res['ece']:.3f}  recall_alto={res['recall_alto']:.3f}")
    if filas:
        comp = pd.DataFrame(filas)
        (C.REPORTES / "comparacion.md").write_text("# Comparación de modelos (prueba)\n\n" + comp.round(3).to_string(index=False),
                                                   encoding="utf-8")
        print("\n" + comp.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
