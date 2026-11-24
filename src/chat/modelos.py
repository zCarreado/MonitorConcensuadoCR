"""Modelos comunes para chats exportados desde otras aplicaciones."""
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional


class ErrorExportacion(ValueError):
    """El archivo exportado no se pudo leer (mensaje apto para mostrar a la persona)."""


@dataclass
class Mensaje:
    autor: str
    texto: str = ""
    audio: Optional[str] = None      # nombre o ruta del audio dentro del paquete (nota de voz adjunta)
    omitido: Optional[str] = None    # "audio" o "multimedia" si la exportación no incluyó el archivo


def normalizar_nombre(s: str) -> str:
    """Compara nombres sin importar mayúsculas, espacios ni caracteres invisibles (WhatsApp los inserta)."""
    s = unicodedata.normalize("NFKC", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Cf")
    return " ".join(s.split()).casefold()


@dataclass
class Exportacion:
    origen: str                      # "whatsapp" o "telegram"
    mensajes: list = field(default_factory=list)

    def autores(self) -> Counter:
        c = Counter()
        nombres = {}
        for m in self.mensajes:
            k = normalizar_nombre(m.autor)
            nombres.setdefault(k, m.autor)
            c[k] += 1
        return Counter({nombres[k]: v for k, v in c.items()})

    def propios(self, nombre: str) -> list:
        k = normalizar_nombre(nombre)
        return [m for m in self.mensajes if normalizar_nombre(m.autor) == k]
