"""Lector de exportaciones de Telegram Desktop (result.json) de un chat o de toda la cuenta."""
import json

from src.chat.modelos import ErrorExportacion, Mensaje


def _aplanar(texto) -> str:
    if isinstance(texto, str):
        return texto
    if isinstance(texto, list):       # texto con formato: mezcla de cadenas y {"type", "text"}
        return "".join(p if isinstance(p, str) else str(p.get("text", "")) for p in texto if isinstance(p, (str, dict)))
    return ""


def analizar_telegram(contenido: str) -> list:
    try:
        data = json.loads(contenido)
    except ValueError:
        raise ErrorExportacion("El archivo JSON no es válido")
    if isinstance(data, dict) and isinstance(data.get("messages"), list):
        listas = [data["messages"]]
    elif isinstance(data, dict) and isinstance(data.get("chats"), dict):
        listas = [c.get("messages", []) for c in data["chats"].get("list", []) if isinstance(c, dict)]
    else:
        raise ErrorExportacion("No se reconoce el formato de la exportación de Telegram")
    out = []
    for lista in listas:
        for m in lista:
            if not isinstance(m, dict) or m.get("type") != "message" or not m.get("from"):
                continue
            msg = Mensaje(autor=str(m["from"]), texto=_aplanar(m.get("text", "")).strip())
            if m.get("media_type") == "voice_message":
                f = m.get("file")
                if isinstance(f, str) and f and not f.startswith("("):
                    msg.audio = f
                else:
                    msg.omitido = "audio"
            out.append(msg)
    if not out:
        raise ErrorExportacion("No se encontraron mensajes en la exportación de Telegram")
    return out
