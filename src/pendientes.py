"""Manejo de los datos que debe aportar el equipo (marcados con "[COMPLETAR ...]")."""
import csv
import json
from pathlib import Path

from src import config as C

MARCA = C.MARCA_PENDIENTE
ARCHIVOS_AUDIO = {"audio.json", "consentimiento_audio_v1.md"}
ARCHIVOS_CHAT = {"analisis.json", "consentimiento_chat_v1.md"}


class PendienteError(RuntimeError):
    """Falta un dato que debe aportar el equipo (ver COMPLETAR.md)."""


def es_pendiente(valor) -> bool:
    return isinstance(valor, str) and MARCA in valor


def cargar_json(ruta) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def pendientes_en(obj, ruta="") -> list:
    """Lista (ruta_dentro_del_json, texto) de cada valor pendiente, recorriendo dicts y listas."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("_"):          # claves "_nota": comentarios, no se revisan
                continue
            out += pendientes_en(v, f"{ruta}.{k}" if ruta else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += pendientes_en(v, f"{ruta}[{i}]")
    elif es_pendiente(obj):
        out.append((ruta, obj))
    return out


def pendientes_csv(ruta) -> list:
    out = []
    with open(ruta, encoding="utf-8", newline="") as f:
        for n, fila in enumerate(csv.DictReader(f), start=2):
            for col, val in fila.items():
                if es_pendiente(val):
                    out.append((f"fila {n}, columna '{col}'", val))
    return out


def pendientes_texto(ruta) -> list:
    out = []
    for n, linea in enumerate(Path(ruta).read_text(encoding="utf-8").splitlines(), start=1):
        if MARCA in linea:
            out.append((f"línea {n}", linea.strip()))
    return out


def escanear_proyecto(root=C.ROOT) -> dict:
    """{archivo relativo: [(dónde, descripción), ...]} para todo lo que está en config/."""
    res = {}
    audio_activo = cargar_json(Path(root, "config", "audio.json")).get("habilitado") is True
    chat_activo = cargar_json(Path(root, "config", "analisis.json")).get("chat_habilitado", True) is True
    politicas = cargar_json(Path(root, "config", "politicas.json"))
    for f in sorted(Path(root, "config").glob("*")):
        if not audio_activo and f.name in ARCHIVOS_AUDIO:      # solo se exigen si el audio está habilitado
            continue
        if not chat_activo and f.name in ARCHIVOS_CHAT:
            continue
        if f.suffix == ".json":
            p = pendientes_en(cargar_json(f))
        elif f.suffix == ".csv":
            p = pendientes_csv(f)
        elif f.suffix in (".md", ".txt"):
            p = pendientes_texto(f)
        else:
            continue
        if p:
            res[f.relative_to(root).as_posix()] = p
    if politicas.get("_solo_demostracion") is True:
        res.setdefault("config/politicas.json", []).append(
            ("solo_demostracion", "Valores ficticios: reemplazar y validar antes de usar con personas reales")
        )
    return res
