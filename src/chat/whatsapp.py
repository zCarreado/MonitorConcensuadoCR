"""Lector de chats exportados de WhatsApp (.txt), formatos Android e iOS.

Android:  12/03/24, 14:35 - Nombre: mensaje          (también con puntos, 12 h con "p. m.", etc.)
iOS:      [12/03/24, 14:35:10] Nombre: mensaje
Los mensajes de varias líneas continúan en líneas sin fecha. Las líneas del sistema (sin "Nombre: ") se descartan.
Notas de voz: "PTT-20240312-WA0001.opus (archivo adjunto)" (Android) o "<adjunto: 00000012-AUDIO-....opus>" (iOS).
Si se exportó sin multimedia aparece "<Multimedia omitido>" y no hay archivo que analizar.

LIMITACIÓN: el idioma y el formato de fecha cambian según el teléfono; el lector es tolerante pero no infalible.
Las fechas NO se conservan (no hacen falta para el análisis).
"""
import re

from src.chat.modelos import ErrorExportacion, Mensaje

_INVISIBLES = "\ufeff\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
_FECHA = r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}"
_HORA = r"\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[aApP]\.?\s?[mM]\.?)?"
_ANDROID = re.compile(rf"^(?P<f>{_FECHA}),?\s+(?P<h>{_HORA})\s+[-\u2013]\s+(?P<resto>.*)$")
_IOS = re.compile(rf"^\[(?P<f>{_FECHA}),?\s+(?P<h>{_HORA})\]\s+(?P<resto>.*)$")
_AUTOR = re.compile(r"^(?P<autor>[^:]{1,80}?):\s(?P<texto>.*)$", re.S)

_AUDIO_EXT = {"opus", "ogg", "oga", "m4a", "mp3", "aac", "amr", "wav", "flac", "webm"}
_ADJ_ANDROID = re.compile(
    r"^(?P<f>[^\n<>]+?\.(?P<ext>[A-Za-z0-9]{2,5}))\s*\((?:archivo adjunto|file attached|fichier joint|arquivo anexado|datei angeh\u00e4ngt)\)\s*(?P<resto>.*)$",
    re.S | re.I)
_ADJ_IOS = re.compile(
    r"^<(?:adjunto|attached|pi\u00e8ce jointe|anexado|angeh\u00e4ngt)\s*:\s*(?P<f>[^>]+?\.(?P<ext>[A-Za-z0-9]{2,5}))\s*>\s*(?P<resto>.*)$",
    re.S | re.I)
_OMITIDO = re.compile(
    r"^<?(?P<t>multimedia omitido|media omitted|audio omitido|audio omitted|\u00e1udio omitido|imagen omitida|video omitido|"
    r"sticker omitido|gif omitido|documento omitido|m\u00eddia omitida)>?\.?$", re.I)
_BORRADOS = {"se eliminó este mensaje", "eliminaste este mensaje", "this message was deleted", "you deleted this message",
             "mensaje eliminado", "esperando este mensaje. esto puede tardar.", "waiting for this message"}
_EDITADO = re.compile(r"\s*<(?:se edit\u00f3 este mensaje|este mensaje fue editado|this message was edited)>\s*$", re.I)


def _sin_invisibles(s: str) -> str:
    return "".join(c for c in s if c not in _INVISIBLES)


def _interpretar(m: Mensaje):
    t = _EDITADO.sub("", _sin_invisibles(m.texto).strip())
    a = _ADJ_ANDROID.match(t) or _ADJ_IOS.match(t)
    if a:
        if a.group("ext").lower() in _AUDIO_EXT:
            m.audio = a.group("f").strip()
        m.texto = a.group("resto").strip()          # imagen/video/documento: solo queda el pie de foto
        return
    o = _OMITIDO.match(t)
    if o:
        m.omitido = "audio" if "udio" in o.group("t").lower() else "multimedia"
        m.texto = ""
        return
    m.texto = "" if t.lower() in _BORRADOS else t


def analizar_whatsapp(texto: str) -> list:
    mensajes, actual = [], None
    for linea in texto.splitlines():
        limpia = linea.lstrip(_INVISIBLES)
        h = _ANDROID.match(limpia) or _IOS.match(limpia)
        if h:
            actual = None
            a = _AUTOR.match(h.group("resto"))
            if a and len(a.group("autor").split()) <= 6:       # más palabras: casi seguro un aviso del sistema
                actual = Mensaje(autor=_sin_invisibles(a.group("autor")).strip(), texto=a.group("texto"))
                mensajes.append(actual)
        elif actual is not None:
            actual.texto += "\n" + linea
    for m in mensajes:
        _interpretar(m)
    if not mensajes:
        raise ErrorExportacion("No se encontraron mensajes. ¿Es una exportación de WhatsApp (.txt o .zip)?")
    return mensajes
