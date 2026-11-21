"""Línea base: TF-IDF (palabras + caracteres) con regresión logística.

Uso:
    python -m src.baseline_tfidf
Ajusta C en validación (F1 macro) y guarda logits de val y test en salidas/baseline/.
"""
import argparse

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion

from src import config as C


def construir_vectorizador():
    return FeatureUnion([
        ("palabras", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("caracteres", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True)),
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(C.SALIDAS / "baseline"))
    ap.add_argument("--Cs", type=float, nargs="+", default=[0.1, 0.3, 1, 3, 10, 30])
    args = ap.parse_args()

    tr = pd.read_csv(C.SPLITS / "train.csv")
    va = pd.read_csv(C.SPLITS / "val.csv")
    te = pd.read_csv(C.SPLITS / "test.csv")

    vec = construir_vectorizador()          # se ajusta SOLO con entrenamiento
    X_tr = vec.fit_transform(tr[C.COL_TEXTO])
    X_va, X_te = vec.transform(va[C.COL_TEXTO]), vec.transform(te[C.COL_TEXTO])
    y_tr, y_va, y_te = (d[C.COL_NIVEL].values for d in (tr, va, te))

    mejor = (-1, None, None)
    for c in args.Cs:
        clf = LogisticRegression(C=c, class_weight="balanced", max_iter=3000)
        clf.fit(X_tr, y_tr)
        f1 = f1_score(y_va, clf.predict(X_va), average="macro", labels=C.CLASES, zero_division=0)
        print(f"C={c:<5} F1 macro (val) = {f1:.3f}")
        if f1 > mejor[0]:
            mejor = (f1, c, clf)
    f1, c, clf = mejor
    print(f"Mejor C = {c} (F1 macro val = {f1:.3f})")

    def logits(X):
        p = np.zeros((X.shape[0], len(C.CLASES)))
        p[:, [C.CLASES.index(k) for k in clf.classes_]] = clf.predict_proba(X)
        return np.log(np.clip(p, 1e-12, 1.0))   # softmax(log p) = p, sirve para calibrar

    from pathlib import Path
    out = Path(args.salida)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "val_logits.npy", logits(X_va)); np.save(out / "val_y.npy", y_va)
    np.save(out / "test_logits.npy", logits(X_te)); np.save(out / "test_y.npy", y_te)
    import joblib
    joblib.dump({"vec": vec, "clf": clf, "clases": C.CLASES}, out / "modelo.joblib")   # lo usa la app (fase 4)
    print(f"Salidas en {out}")


if __name__ == "__main__":
    main()
