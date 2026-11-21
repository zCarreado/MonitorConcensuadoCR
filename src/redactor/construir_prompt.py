"""Construcción del prompt (entrenamiento y generación usan EXACTAMENTE el mismo formato)."""
from src import config as C
from src.redactor.esquema import a_json


def cargar_instruccion(ruta=None) -> str:
    return (ruta or (C.CONFIG / "instruccion_sistema.txt")).read_text(encoding="utf-8").strip()


def construir_prompt(instruccion: str, estructura: dict) -> str:
    return f"{instruccion}\n\n### Estructura\n{a_json(estructura)}\n\n### Mensaje\n"
