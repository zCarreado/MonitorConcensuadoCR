"""Genera un conjunto SINTÉTICO de juguete solo para probar que el pipeline funciona.

No contiene lenguaje real: cada texto es una mezcla de palabras inventadas ("ruido_017") y
de "señales" por clase ("senal_2_1"). Las cifras obtenidas con estos datos NO miden nada
sobre el problema real; solo verifican que las particiones, el entrenamiento, la
calibración, los umbrales y la evaluación se ejecutan de punta a punta.
"""
import argparse

import numpy as np
import pandas as pd

from src import config as C


def generar(n_autores=400, seed=C.SEMILLA):
    rng = np.random.default_rng(seed)
    regiones = ["caribe", "andina", "pacifica", "llanos"]
    registros = ["formal", "coloquial", "juvenil"]
    prop_clases = [0.60, 0.25, 0.10, 0.05]
    filas, n = [], 0
    for a in range(n_autores):
        base = rng.choice(C.CLASES, p=prop_clases)
        region, registro = rng.choice(regiones), rng.choice(registros)
        for _ in range(rng.integers(3, 7)):
            nivel = int(base if rng.random() < 0.7 else max(0, base - 1))
            n_tok = rng.integers(12, 30)
            toks = [f"ruido_{rng.integers(0, 150):03d}" for _ in range(n_tok)]
            if nivel > 0:
                for _ in range(rng.integers(1, 4)):             # señales de la clase
                    toks.append(f"senal_{nivel}_{rng.integers(0, 4)}")
            if rng.random() < 0.12:                              # ruido: señal de otra clase
                toks.append(f"senal_{rng.choice(C.CLASES[1:])}_{rng.integers(0, 4)}")
            if registro == "juvenil":
                toks.append(f"jerga_{rng.integers(0, 8)}")
            rng.shuffle(toks)
            filas.append({"id": n, "autor_id": f"a{a:04d}", "fuente": "sintetico",
                          "texto": "[SINTETICO] " + " ".join(toks), "nivel": nivel,
                          "region": region, "registro": registro})
            n += 1
    return pd.DataFrame(filas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(C.DATOS / "dataset.csv"))
    ap.add_argument("--n_autores", type=int, default=400)
    args = ap.parse_args()
    df = generar(args.n_autores)
    df.to_csv(args.salida, index=False)
    print(f"{len(df)} textos sintéticos -> {args.salida}")
    print(df["nivel"].value_counts().sort_index().to_string())
