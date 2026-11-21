"""Estructura mínima que recibe el redactor: es la ÚNICA información que el LLM puede ver.

Cualquier campo adicional (por ejemplo, el texto de la persona) se rechaza: es la barrera técnica
del principio de minimización de datos.
"""
import json
import re

CAMPOS = ("nivel_banda", "categoria_general", "confianza_banda", "destinatario_rol", "canal")
VALORES = {
    "nivel_banda": {"atencion", "prioritario"},
    "confianza_banda": {"baja", "media", "alta"},
    "destinatario_rol": {"persona_confianza", "equipo"},
}
_ETIQUETA = re.compile(r"^[a-z_]{1,30}$")


class EstructuraInvalida(ValueError):
    pass


def validar_estructura(d, categorias_permitidas=None, canales_permitidos=None) -> dict:
    if not isinstance(d, dict):
        raise EstructuraInvalida("La estructura debe ser un objeto JSON")
    extra = set(d) - set(CAMPOS)
    falta = set(CAMPOS) - set(d)
    if extra:
        raise EstructuraInvalida(f"Campos no permitidos (minimización de datos): {sorted(extra)}")
    if falta:
        raise EstructuraInvalida(f"Faltan campos: {sorted(falta)}")
    for campo, permitidos in VALORES.items():
        if d[campo] not in permitidos:
            raise EstructuraInvalida(f"Valor inválido en '{campo}': {d[campo]!r}; permitidos: {sorted(permitidos)}")
    for campo in ("categoria_general", "canal"):
        if not isinstance(d[campo], str) or not _ETIQUETA.match(d[campo]):
            raise EstructuraInvalida(f"'{campo}' debe ser una etiqueta corta en minúsculas (a-z y guion bajo)")
    if categorias_permitidas is not None and d["categoria_general"] not in categorias_permitidas:
        raise EstructuraInvalida(f"Categoría no permitida: {d['categoria_general']!r}")
    if canales_permitidos is not None and d["canal"] not in canales_permitidos:
        raise EstructuraInvalida(f"Canal no permitido: {d['canal']!r}")
    return {k: d[k] for k in CAMPOS}


def a_json(d: dict) -> str:
    return json.dumps(d, sort_keys=True, ensure_ascii=False)
