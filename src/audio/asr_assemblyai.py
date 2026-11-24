"""Cliente mínimo de AssemblyAI (transcripción de audio pregrabado) con la biblioteca estándar.

Flujo (API REST v2, verificado en la documentación de AssemblyAI):
  1. POST /v2/upload            cuerpo = bytes del audio  -> {"upload_url": ...}
  2. POST /v2/transcript        {"audio_url", "language_code", "speech_models"} -> {"id": ...}
  3. GET  /v2/transcript/{id}   hasta status == "completed" (o "error")
  4. DELETE /v2/transcript/{id} elimina la transcripción y el audio subido, de inmediato

PRIVACIDAD: este es el ÚNICO componente que envía datos fuera del entorno controlado. Por eso:
  - se usa solo si config/audio.json -> habilitado = true y la persona dio un consentimiento específico;
  - el sistema procesa el audio en memoria y no lo guarda (ni en la base ni en archivos propios);
  - la transcripción y el audio se eliminan en el proveedor apenas se obtiene el texto;
  - la clave de API nunca se escribe en mensajes de error ni en registros.
Si falla la carga (paso 1) o la creación (paso 2), no hay id para borrar: el audio subido queda en el proveedor
hasta que venza su plazo de retención (por defecto 3 días, según la documentación del proveedor).

NOTA: este módulo se probó con un transporte simulado; NO se ha ejecutado contra la API real (sin red ni clave).
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

URL_REGIONES = {"us": "https://api.assemblyai.com", "eu": "https://api.eu.assemblyai.com"}


class ErrorASR(RuntimeError):
    """Fallo del reconocimiento de voz (sin datos sensibles ni claves en el mensaje)."""


def base_url_region(region: str) -> str:
    try:
        return URL_REGIONES[region.strip().lower()]
    except KeyError:
        raise ValueError(f"Región desconocida: {region!r}; usa 'us' o 'eu'")


class TransporteUrllib:
    def solicitar(self, metodo, url, headers, cuerpo=None, timeout=60):
        req = urllib.request.Request(url, data=cuerpo, headers=headers, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ErrorASR("no hay conexión con el proveedor de reconocimiento de voz") from None
        try:
            return status, (json.loads(raw.decode("utf-8")) if raw else None)
        except ValueError:
            return status, None


class ClienteAssemblyAI:
    def __init__(self, api_key, base_url="https://api.assemblyai.com", idioma="es",
                 modelos=("universal-3-5-pro", "universal-2"), intervalo_s=3.0, espera_max_s=300.0,
                 eliminar=True, transporte=None, dormir=time.sleep, reloj=time.monotonic):
        if not api_key:
            raise ValueError("Falta la clave de API (variable de entorno ASSEMBLYAI_API_KEY)")
        self._key = api_key
        self.base_url = base_url.rstrip("/")
        self.idioma, self.modelos = idioma, list(modelos)
        self.intervalo_s, self.espera_max_s, self.eliminar = intervalo_s, espera_max_s, eliminar
        self._t = transporte or TransporteUrllib()
        self._dormir, self._reloj = dormir, reloj

    # ---------------------------------------------------------------- HTTP
    def _peticion(self, metodo, ruta, json_body=None, cuerpo=None):
        headers = {"authorization": self._key}          # sin prefijo "Bearer", como indica el proveedor
        if json_body is not None:
            cuerpo = json.dumps(json_body).encode("utf-8")
            headers["content-type"] = "application/json"
        elif cuerpo is not None:
            headers["content-type"] = "application/octet-stream"
        return self._t.solicitar(metodo, self.base_url + ruta, headers, cuerpo, 120)

    @staticmethod
    def _exigir_ok(status, js):
        if status == 200:
            return js or {}
        if status in (401, 403):
            raise ErrorASR("el proveedor rechazó las credenciales")
        if status == 429:
            raise ErrorASR("se alcanzó el límite de uso del proveedor")
        if status >= 500:
            raise ErrorASR("el servicio del proveedor no está disponible")
        detalle = str((js or {}).get("error", ""))[:200]
        raise ErrorASR(f"respuesta inesperada del proveedor ({status}){': ' + detalle if detalle else ''}")

    # ---------------------------------------------------------------- API pública
    def eliminar_transcripcion(self, transcript_id: str) -> bool:
        """Elimina transcripción y audio subido. Devuelve True si el proveedor confirmó (200)."""
        try:
            status, _ = self._peticion("DELETE", f"/v2/transcript/{transcript_id}")
        except ErrorASR:
            return False
        return status == 200

    def transcribir(self, audio: bytes) -> dict:
        """Devuelve {'texto', 'id', 'duracion_s', 'idioma', 'eliminado_proveedor'}."""
        up = self._exigir_ok(*self._peticion("POST", "/v2/upload", cuerpo=audio))
        if not up.get("upload_url"):
            raise ErrorASR("el proveedor no devolvió la URL de carga")
        creado = self._exigir_ok(*self._peticion("POST", "/v2/transcript", json_body={
            "audio_url": up["upload_url"], "language_code": self.idioma, "speech_models": self.modelos}))
        tid = creado.get("id")
        if not tid:
            raise ErrorASR("el proveedor no devolvió el id de la transcripción")
        resultado, eliminado = None, None
        try:
            inicio = self._reloj()
            while True:
                js = self._exigir_ok(*self._peticion("GET", f"/v2/transcript/{tid}"))
                estado = js.get("status")
                if estado == "completed":
                    resultado = js
                    break
                if estado == "error":
                    raise ErrorASR(f"el proveedor no pudo transcribir: {str(js.get('error', ''))[:200]}")
                if self._reloj() - inicio > self.espera_max_s:
                    raise ErrorASR("se agotó el tiempo de espera de la transcripción")
                self._dormir(self.intervalo_s)
        finally:
            if self.eliminar:
                eliminado = self.eliminar_transcripcion(tid)
        return {"texto": (resultado.get("text") or "").strip(), "id": tid,
                "duracion_s": resultado.get("audio_duration"), "idioma": resultado.get("language_code"),
                "eliminado_proveedor": eliminado}


def main():
    """Transcribe una carpeta de audios para EVALUAR el reconocimiento (solo grabaciones con consentimiento).
    Uso: python -m src.audio.asr_assemblyai --entrada audios/ --salida transcripciones/ [--region us|eu]"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--entrada", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--region", default="us")
    args = ap.parse_args()
    cli = ClienteAssemblyAI(os.environ.get("ASSEMBLYAI_API_KEY", ""), base_url=base_url_region(args.region))
    Path(args.salida).mkdir(parents=True, exist_ok=True)
    for f in sorted(Path(args.entrada).iterdir()):
        if f.is_file():
            r = cli.transcribir(f.read_bytes())
            (Path(args.salida) / f"{f.stem}.txt").write_text(r["texto"], encoding="utf-8")
            print(f"{f.name}: {len(r['texto'])} caracteres | eliminado en el proveedor: {r['eliminado_proveedor']}")


if __name__ == "__main__":
    main()
