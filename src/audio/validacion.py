"""Validación básica de un archivo de audio recibido (tamaño y formato por firma binaria)."""


class AudioInvalido(ValueError):
    pass


def detectar_formato(d: bytes):
    if d[:4] == b"RIFF" and d[8:12] == b"WAVE":
        return "wav"
    if d[:3] == b"ID3" or (len(d) > 1 and d[0] == 0xFF and (d[1] & 0xE0) == 0xE0):
        return "mp3"
    if d[:4] == b"OggS":
        return "ogg"
    if d[:4] == b"fLaC":
        return "flac"
    if d[4:8] == b"ftyp":
        return "m4a/mp4"
    if d[:4] == bytes([0x1A, 0x45, 0xDF, 0xA3]):
        return "webm"
    return None


def validar_audio(datos: bytes, max_bytes: int, min_bytes: int = 1024) -> str:
    if not isinstance(datos, (bytes, bytearray)) or len(datos) < min_bytes:
        raise AudioInvalido("El archivo de audio está vacío o es demasiado corto")
    if len(datos) > max_bytes:
        raise AudioInvalido(f"El audio supera el tamaño máximo permitido ({max_bytes // (1024 * 1024)} MB)")
    fmt = detectar_formato(bytes(datos[:16]))
    if fmt is None:
        raise AudioInvalido("Formato de audio no reconocido (se aceptan wav, mp3, ogg, flac, m4a y webm)")
    return fmt
