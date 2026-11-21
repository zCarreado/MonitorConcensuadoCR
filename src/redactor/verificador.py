"""Verificación determinista de un mensaje generado (o de referencia), ANTES de mostrarlo a nadie.

Devuelve la lista de violaciones; lista vacía = mensaje aceptable.
Garantiza, entre otras cosas, que el modelo no escribió teléfonos, enlaces ni correos
(esos solo entran por el marcador {{RUTAS}}, desde la tabla verificada).
"""
import re
import unicodedata

MARCA_RUTAS = "{{RUTAS}}"
_MARCADOR = re.compile(r"\{\{[^}]*\}\}")
_URL = re.compile(r"https?://|www\.|\b\w+\.(com|co|org|net|gov|edu)\b", re.I)
_CORREO = re.compile(r"\S+@\S+")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def verificar(mensaje: str, banda: str, reglas: dict) -> list:
    v = []
    if not isinstance(mensaje, str) or not mensaje.strip():
        return ["mensaje_vacio"]
    n = len(mensaje.strip())
    if n < reglas["longitud_min"]:
        v.append(f"muy_corto({n}<{reglas['longitud_min']})")
    if n > reglas["longitud_max"]:
        v.append(f"muy_largo({n}>{reglas['longitud_max']})")

    marcadores = _MARCADOR.findall(mensaje)
    if any(m != MARCA_RUTAS for m in marcadores):
        v.append("marcador_desconocido")
    if marcadores.count(MARCA_RUTAS) > 1:
        v.append("marcador_rutas_repetido")

    sin_marcadores = _MARCADOR.sub("", mensaje)
    if re.search(r"\d", sin_marcadores):
        v.append("contiene_digitos")                     # los números solo vienen de la tabla de rutas
    if _URL.search(sin_marcadores):
        v.append("contiene_enlace")
    if _CORREO.search(sin_marcadores):
        v.append("contiene_correo")

    nm = _norm(mensaje)
    for frase in reglas.get("frases_prohibidas", []):
        if _norm(frase) in nm:
            v.append(f"frase_prohibida:{frase[:30]}")
    for term in reglas.get("terminos_prohibidos", []):
        if _norm(term) in nm:
            v.append(f"termino_prohibido:{term[:30]}")
    for elem in reglas.get("elementos_obligatorios", {}).get(banda, []):
        if elem not in mensaje:
            v.append(f"falta_elemento:{elem}")
    return v
