"""Carga, validación y partición por autor del conjunto de datos.

Uso:
    python -m src.data_utils --entrada datos/dataset.csv
Genera datos/splits/{train,val,test}.csv sin autores repetidos entre particiones.
"""
import argparse
import warnings

import pandas as pd
from sklearn.model_selection import train_test_split

from src import config as C


def cargar_dataset(ruta) -> pd.DataFrame:
    df = pd.read_csv(ruta)
    faltan = [c for c in C.COLS_OBLIGATORIAS if c not in df.columns]
    if faltan:
        raise ValueError(f"Faltan columnas obligatorias: {faltan}")
    for c in [C.COL_TEXTO, C.COL_NIVEL, C.COL_AUTOR, C.COL_ID]:
        if df[c].isna().any():
            raise ValueError(f"La columna '{c}' tiene valores vacíos")
    df[C.COL_NIVEL] = df[C.COL_NIVEL].astype(int)
    if not df[C.COL_NIVEL].isin(C.CLASES).all():
        raise ValueError(f"'{C.COL_NIVEL}' debe estar en {C.CLASES}")
    if df[C.COL_ID].duplicated().any():
        raise ValueError("Hay ids duplicados")
    df[C.COL_TEXTO] = df[C.COL_TEXTO].astype(str).str.strip()
    if (df[C.COL_TEXTO] == "").any():
        raise ValueError("Hay textos vacíos")
    n_dup = df.duplicated(subset=[C.COL_TEXTO]).sum()
    if n_dup:
        warnings.warn(f"{n_dup} textos duplicados: revisa si deben eliminarse (riesgo de fuga entre particiones)")
    return df.reset_index(drop=True)


def _dividir_autores(autores: pd.DataFrame, frac: float, semilla: int):
    """Divide autores estratificando por su nivel máximo, si hay suficientes por clase."""
    conteo = autores["nivel_max"].value_counts()
    estratificar = autores["nivel_max"] if conteo.min() >= 2 else None
    if estratificar is None:
        warnings.warn("Alguna clase tiene <2 autores: la partición no se estratifica")
    a, b = train_test_split(autores, test_size=frac, random_state=semilla, stratify=estratificar)
    return a, b


def particion_por_autor(df: pd.DataFrame, frac_val=C.FRAC_VAL, frac_test=C.FRAC_TEST, semilla=C.SEMILLA):
    """Train/val/test sin autores compartidos; estratificada por el nivel máximo de cada autor."""
    autores = df.groupby(C.COL_AUTOR)[C.COL_NIVEL].max().rename("nivel_max").reset_index()
    resto, test_a = _dividir_autores(autores, frac_test, semilla)
    train_a, val_a = _dividir_autores(resto, frac_val / (1 - frac_test), semilla)
    parts = {}
    for nombre, a in [("train", train_a), ("val", val_a), ("test", test_a)]:
        parts[nombre] = df[df[C.COL_AUTOR].isin(a[C.COL_AUTOR])].reset_index(drop=True)
    # Control de fuga: ningún autor en dos particiones
    for x, y in [("train", "val"), ("train", "test"), ("val", "test")]:
        comunes = set(parts[x][C.COL_AUTOR]) & set(parts[y][C.COL_AUTOR])
        assert not comunes, f"Autores repetidos entre {x} y {y}: {len(comunes)}"
    return parts


def resumen(parts: dict) -> str:
    filas = []
    for nombre, d in parts.items():
        dist = d[C.COL_NIVEL].value_counts().reindex(C.CLASES, fill_value=0)
        filas.append(
            f"{nombre:5s} | textos={len(d):5d} | autores={d[C.COL_AUTOR].nunique():4d} | "
            + " ".join(f"{n}={int(dist[k])}" for k, n in zip(C.CLASES, C.NOMBRES))
        )
    return "\n".join(filas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", default=str(C.DATOS / "dataset.csv"))
    ap.add_argument("--semilla", type=int, default=C.SEMILLA)
    args = ap.parse_args()
    df = cargar_dataset(args.entrada)
    parts = particion_por_autor(df, semilla=args.semilla)
    C.SPLITS.mkdir(parents=True, exist_ok=True)
    for nombre, d in parts.items():
        d.to_csv(C.SPLITS / f"{nombre}.csv", index=False)
    print(resumen(parts))
    print(f"Particiones guardadas en {C.SPLITS}")


if __name__ == "__main__":
    main()
