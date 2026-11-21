"""Seudonimización básica de un CSV crudo (columnas: autor, texto, ...).

- autor -> hash salado (la sal se lee de la variable de entorno SAL_ANON; guárdala aparte y no la subas al repo)
- elimina URLs, correos, teléfonos y @usuarios del texto

Limitación: las expresiones regulares NO detectan nombres propios. Para eso conviene un paso de
reconocimiento de entidades (p. ej. spaCy es_core_news) más revisión humana de una muestra.
"""
import argparse
import hashlib
import os
import re

import pandas as pd

PATRONES = [
    (re.compile(r"https?://\S+|www\.\S+"), "[URL]"),
    (re.compile(r"[\w\.-]+@[\w\.-]+\.\w+"), "[CORREO]"),
    (re.compile(r"@\w+"), "[USUARIO]"),
    (re.compile(r"(?<!\d)(\+?\d[\d\s\-]{7,}\d)(?!\d)"), "[TELEFONO]"),
]


def limpiar_texto(t: str) -> str:
    for pat, rep in PATRONES:
        t = pat.sub(rep, t)
    return re.sub(r"\s+", " ", t).strip()


def hash_autor(valor: str, sal: str) -> str:
    return hashlib.sha256((sal + str(valor)).encode("utf-8")).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--col_autor", default="autor")
    ap.add_argument("--col_texto", default="texto")
    args = ap.parse_args()
    sal = os.environ.get("SAL_ANON")
    if not sal:
        raise SystemExit("Define la variable de entorno SAL_ANON con una cadena secreta larga.")
    df = pd.read_csv(args.entrada)
    df["autor_id"] = df[args.col_autor].map(lambda v: hash_autor(v, sal))
    df["texto"] = df[args.col_texto].astype(str).map(limpiar_texto)
    if args.col_autor != "autor_id":
        df = df.drop(columns=[args.col_autor])
    df.to_csv(args.salida, index=False)
    print(f"{len(df)} filas -> {args.salida}")


if __name__ == "__main__":
    main()
