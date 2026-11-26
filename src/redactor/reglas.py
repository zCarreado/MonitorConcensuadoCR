"""Reglas de verificación de mensajes, cargadas desde config/reglas_mensaje.json."""
import warnings

from src import config as C
from src.pendientes import PendienteError, cargar_json, es_pendiente

DEMO = {"longitud_max_caracteres": 700}


def cargar_reglas(demo: bool = False, ruta=None) -> dict:
    cfg = cargar_json(ruta or (C.CONFIG / "reglas_mensaje.json"))
    if cfg.get("_solo_demostracion") is True and not demo:
        raise PendienteError("config/reglas_mensaje.json: reglas ficticias, solo para demostración")
    reglas = {
        "longitud_min": int(cfg["longitud_min_caracteres"]),
        "elementos_obligatorios": cfg.get("elementos_obligatorios", {}),
    }
    mx = cfg["longitud_max_caracteres"]
    if es_pendiente(mx):
        if not demo:
            raise PendienteError("config/reglas_mensaje.json: falta 'longitud_max_caracteres'")
        mx = DEMO["longitud_max_caracteres"]
    reglas["longitud_max"] = int(mx)
    incompletas = False
    for clave, destino in [("frases_prohibidas", "frases_prohibidas"),
                           ("terminos_diagnosticos_prohibidos", "terminos_prohibidos")]:
        validas = [x for x in cfg.get(clave, []) if not es_pendiente(x)]
        if len(validas) < len(cfg.get(clave, [])):
            incompletas = True
        reglas[destino] = validas
    if incompletas:
        if not demo:
            raise PendienteError("config/reglas_mensaje.json: las listas de frases/términos prohibidos están sin completar")
        warnings.warn("Listas de frases/términos prohibidos sin completar (modo demo): el verificador es más débil")
    return reglas
