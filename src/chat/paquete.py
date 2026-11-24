"""Lectura segura de una exportación (.txt, .json o .zip), SIEMPRE en memoria: nada se extrae a disco.

Protecciones: tope de miembros y de tamaño descomprimido (zip bombs), sin rutas de archivo reales
(no hay extracción, así que no hay path traversal) y sin soporte para zips con contraseña.
"""
import io
import re
import zipfile

from src.chat.modelos import ErrorExportacion

MB = 1024 * 1024


class Paquete:
    def __init__(self, datos: bytes, max_miembros: int = 5000, max_descomprimido: int = 500 * MB,
                 max_texto: int = 100 * MB):
        self.max_texto = max_texto
        self._zf = None
        self._indice = {}
        if datos[:4] == b"PK\x03\x04":
            try:
                self._zf = zipfile.ZipFile(io.BytesIO(datos))
            except zipfile.BadZipFile:
                raise ErrorExportacion("El archivo .zip está dañado o no es un .zip válido")
            infos = [i for i in self._zf.infolist() if not i.is_dir()]
            if len(infos) > max_miembros:
                raise ErrorExportacion(f"El .zip tiene demasiados archivos (máximo {max_miembros})")
            if sum(i.file_size for i in infos) > max_descomprimido:
                raise ErrorExportacion("El contenido del .zip es demasiado grande al descomprimirlo")
            if any(i.flag_bits & 0x1 for i in infos):
                raise ErrorExportacion("Los .zip con contraseña no están soportados")
            self._indice = {i.filename.replace("\\", "/"): i for i in infos}
        else:
            self._datos = datos

    @property
    def es_zip(self) -> bool:
        return self._zf is not None

    def miembros(self) -> list:
        return list(self._indice)

    def leer(self, nombre: str, max_bytes: int = None):
        """Bytes de un archivo del .zip por ruta exacta o, si no, por nombre base (sin distinguir mayúsculas).
        Devuelve None si no existe o supera max_bytes."""
        if not self._zf or not nombre:
            return None
        nombre = nombre.replace("\\", "/")
        info = self._indice.get(nombre)
        if info is None:
            base = nombre.rsplit("/", 1)[-1].lower()
            for k, i in self._indice.items():
                if k.rsplit("/", 1)[-1].lower() == base:
                    info = i
                    break
        if info is None or (max_bytes is not None and info.file_size > max_bytes):
            return None
        return self._zf.read(info)

    def _decodificar(self, datos: bytes) -> str:
        return datos.decode("utf-8-sig", errors="replace")

    def contenido_chat(self):
        """Devuelve (tipo, texto) con tipo 'whatsapp' o 'telegram'."""
        if not self._zf:
            if len(self._datos) > self.max_texto:
                raise ErrorExportacion("El archivo de texto es demasiado grande")
            texto = self._decodificar(self._datos)
            return ("telegram" if texto.lstrip().startswith("{") else "whatsapp"), texto
        nombres = [k for k in self._indice if "__MACOSX/" not in k and not k.rsplit("/", 1)[-1].startswith("._")]
        js = [k for k in nombres if k.lower().endswith("result.json")]
        if js:
            return "telegram", self._leer_texto(js[0])
        txt = [k for k in nombres if k.lower().endswith(".txt")]
        if not txt:
            raise ErrorExportacion("No encontré el archivo del chat en el .zip (se esperaba un .txt de WhatsApp o result.json de Telegram)")
        mejor = max(txt, key=lambda k: self._indice[k].file_size)    # el chat es el .txt más grande
        return "whatsapp", self._leer_texto(mejor)

    def _leer_texto(self, nombre: str) -> str:
        info = self._indice[nombre]
        if info.file_size > self.max_texto:
            raise ErrorExportacion("El archivo del chat es demasiado grande")
        return self._decodificar(self._zf.read(info))
