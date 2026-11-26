"""Lista lo que el equipo aún debe completar antes de usar el sistema con personas reales.

Uso:
    python -m src.verificar_pendientes              # termina con código 1 si falta algo
    python -m src.verificar_pendientes --solo-informar
"""
import argparse
import csv
import sys

from src import config as C
from src.pendientes import escanear_proyecto, es_pendiente


def resumen_pares():
    ruta = C.DATOS_REDACTOR / "pares.csv"
    if not ruta.exists():
        ruta = C.DATOS_REDACTOR / "pares_plantilla.csv"
    if not ruta.exists():
        return None, 0, 0
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    aprobadas = [r for r in filas if r.get("estado") == "aprobado" and not es_pendiente(r.get("mensaje_referencia", ""))]
    return ruta.name, len(aprobadas), len(filas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo-informar", action="store_true")
    args = ap.parse_args()

    res = escanear_proyecto()
    total = sum(len(v) for v in res.values())
    for archivo, items in res.items():
        print(f"\n{archivo}  ({len(items)} pendientes)")
        for donde, texto in items:
            print(f"  - {donde}: {texto[:110]}")
    nombre, ok, n = resumen_pares()
    if nombre is None:
        print("\ndatos/redactor/pares.csv: no existe pares.csv ni pares_plantilla.csv; no se pudo evaluar el redactor")
    else:
        print(f"\ndatos/redactor/{nombre}: {ok} pares aprobados de {n} filas "
              f"(se recomiendan al menos 200; ver docs/COMPLETAR.md)")
    print(f"\nTotal de datos de configuración pendientes: {total}")
    if total and not args.solo_informar:
        sys.exit(1)


if __name__ == "__main__":
    main()
