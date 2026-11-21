"""Tasa de error de palabras (WER) del reconocimiento de voz frente a transcripciones humanas.

Uso:
    python -m src.audio.evaluar_wer --referencias refs/ --hipotesis transcripciones/
Empareja archivos .txt por nombre. Reporta el WER por archivo y el global (errores totales / palabras de referencia).
Conviene medirlo por región, acento y tipo de audio, porque un WER bajo en promedio puede ocultar fallos en ciertos grupos.
"""
import argparse
import re
import unicodedata
from pathlib import Path


def normalizar(t: str) -> list:
    t = unicodedata.normalize("NFC", t.lower())
    t = re.sub(r"[^\w\s]", " ", t)            # quita puntuación, conserva letras con tilde y ñ
    return t.split()


def errores(ref: list, hip: list):
    """Distancia de edición entre listas de palabras: (total, sustituciones, borrados, inserciones)."""
    n, m = len(ref), len(hip)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            costo = 0 if ref[i - 1] == hip[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + costo)
    i, j, s, b, ins = n, m, 0, 0, 0
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hip[j - 1] else 1):
            s += 0 if ref[i - 1] == hip[j - 1] else 1
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            b += 1
            i -= 1
        else:
            ins += 1
            j -= 1
    return d[n][m], s, b, ins


def wer(referencia: str, hipotesis: str) -> dict:
    r, h = normalizar(referencia), normalizar(hipotesis)
    tot, s, b, i = errores(r, h)
    return {"wer": tot / max(len(r), 1), "errores": tot, "palabras_ref": len(r), "sustituciones": s,
            "borrados": b, "inserciones": i}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--referencias", required=True)
    ap.add_argument("--hipotesis", required=True)
    args = ap.parse_args()
    tot_err = tot_pal = 0
    for ref in sorted(Path(args.referencias).glob("*.txt")):
        hip = Path(args.hipotesis) / ref.name
        if not hip.exists():
            print(f"{ref.name}: falta la transcripción automática")
            continue
        r = wer(ref.read_text(encoding="utf-8"), hip.read_text(encoding="utf-8"))
        tot_err += r["errores"]; tot_pal += r["palabras_ref"]
        print(f"{ref.name}: WER={r['wer']:.3f} (S={r['sustituciones']} B={r['borrados']} I={r['inserciones']})")
    if tot_pal:
        print(f"\nWER global: {tot_err / tot_pal:.3f} sobre {tot_pal} palabras de referencia")


if __name__ == "__main__":
    main()
