"""Punto de entrada: detecta el tipo de exportación y devuelve los mensajes y el paquete (para leer audios)."""
from src.chat.modelos import Exportacion
from src.chat.paquete import MB, Paquete
from src.chat.telegram import analizar_telegram
from src.chat.whatsapp import analizar_whatsapp


def cargar_exportacion(datos: bytes, max_miembros=5000, max_descomprimido_mb=500, max_texto_mb=100):
    paq = Paquete(datos, max_miembros=max_miembros, max_descomprimido=int(max_descomprimido_mb * MB),
                  max_texto=int(max_texto_mb * MB))
    tipo, contenido = paq.contenido_chat()
    mensajes = analizar_telegram(contenido) if tipo == "telegram" else analizar_whatsapp(contenido)
    return Exportacion(tipo, mensajes), paq
