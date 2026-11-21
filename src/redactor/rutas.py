"""Tabla verificada de rutas de atención. El modelo NO escribe teléfonos: el sistema los inserta aquí."""
import csv

from src import config as C
from src.pendientes import es_pendiente
from src.redactor.verificador import MARCA_RUTAS


class SinRutas(RuntimeError):
    """El mensaje pide {{RUTAS}} pero no hay rutas verificadas para esa banda."""


def cargar_rutas(ruta=None) -> list:
    """Solo las filas completas y verificadas (sin marcas pendientes)."""
    with open(ruta or (C.CONFIG / "rutas_atencion.csv"), encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    obligatorias = ["nombre", "telefono", "horario", "fecha_verificacion", "verificado_por", "fuente_oficial"]
    ok = []
    for r in filas:
        if all(r.get(c, "").strip() and not es_pendiente(r[c]) for c in obligatorias):
            r["bandas"] = {b.strip() for b in r.get("aplica_a_bandas", "").split(";") if b.strip()}
            ok.append(r)
    return ok


def formatear(rutas: list, banda: str) -> str:
    lineas = []
    for r in rutas:
        if banda in r["bandas"]:
            extra = f" ({r['horario']})" if r.get("horario") else ""
            url = f" - {r['url']}" if r.get("url") and not es_pendiente(r["url"]) else ""
            lineas.append(f"- {r['nombre']}: {r['telefono']}{extra}{url}")
    return "\n".join(lineas)


def insertar(mensaje: str, rutas: list, banda: str) -> str:
    if MARCA_RUTAS not in mensaje:
        return mensaje
    bloque = formatear(rutas, banda)
    if not bloque:
        raise SinRutas(f"No hay rutas verificadas para la banda '{banda}' (config/rutas_atencion.csv)")
    return mensaje.replace(MARCA_RUTAS, "\n" + bloque + "\n")
