"""Carga de ajustes: variables de entorno (.env) + config/*.json.

Modo demostración (MODO_DEMO=1): los datos ficticios se usan solo para probar el flujo y se muestra un aviso.
Sin modo demo, la aplicación NO arranca mientras quede configuración ficticia o incompleta.
"""
import os
import secrets
import warnings
from pathlib import Path

from cryptography.fernet import Fernet

from src import config as C
from src.pendientes import PendienteError, cargar_json, es_pendiente, pendientes_en

DEMO_DEFAULTS = {
    "decision": {"modelo_clasificador": "baseline", "umbral_prioritario": 0.5, "umbral_atencion": None,
                 "confianza_baja_max": 0.6, "confianza_media_max": 0.85},
    "politicas": {"version_politica": "demo", "responsable_tratamiento": "demo", "retencion_aportes_dias": 30,
                  "revisor_ve_texto_original": False, "mostrar_vista_previa_a_persona": True,
                  "canal_envio": "demo", "max_destinatarios_por_persona": 3, "protocolo_sin_destinatario": "demo"},
}
DEMO_AUDIO = {"region_proveedor": "us", "contrato_proveedor_firmado": True, "version_consentimiento_audio": "demo",
              "duracion_max_segundos": 120}
DEFAULTS_ANALISIS = {
    "chat_habilitado": True, "version_consentimiento_chat": "demo", "max_caracteres_texto": 50000,
    "max_caracteres_por_mensaje": 10000, "max_mensajes_exportacion": 50000, "max_tamano_exportacion_mb": 100,
    "max_descomprimido_mb": 500, "max_archivos_zip": 5000, "max_audios_por_exportacion": 50, "bloque_mensajes": 5,
    "minimo_marcados_prioritario": 1, "max_unidades_guardadas": 20, "ventana_palabras": 120, "max_ventanas_por_texto": 400,
}
CLAVES_OBLIGATORIAS_PRODUCCION = ["CLAVE_CIFRADO", "CLAVE_SESION", "DATABASE_URL"]


def cargar_env(ruta=None):
    ruta = Path(ruta or (C.ROOT / ".env"))
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class Ajustes:
    def __init__(self, modo_demo=None, dir_config=None):
        cargar_env()
        self.demo = modo_demo if modo_demo is not None else os.environ.get("MODO_DEMO") == "1"
        d = Path(dir_config or C.CONFIG)
        self.dir_config = d
        self.decision = cargar_json(d / "reglas_decision.json")
        self.politicas = cargar_json(d / "politicas.json")
        self.texto_consentimiento = (d / "consentimiento_v1.md").read_text(encoding="utf-8")
        self.analisis = cargar_json(d / "analisis.json")
        self.texto_consentimiento_chat = (d / "consentimiento_chat_v1.md").read_text(encoding="utf-8")
        self.audio = cargar_json(d / "audio.json")
        self.texto_consentimiento_audio = (d / "consentimiento_audio_v1.md").read_text(encoding="utf-8")
        self.api_key_asr = os.environ.get("ASSEMBLYAI_API_KEY", "")
        self.database_url = os.environ.get("DATABASE_URL", f"sqlite:///{C.DATOS / 'app.db'}")
        claves = os.environ.get("CLAVE_CIFRADO", "")
        self.claves_cifrado = [k.strip() for k in claves.split(",") if k.strip()]
        self.clave_sesion = os.environ.get("CLAVE_SESION", "")
        self.redactor_backend = os.environ.get("REDACTOR_BACKEND", "respaldo")
        self.redactor_modelo_base = os.environ.get("REDACTOR_MODELO_BASE")
        self.redactor_adapter = os.environ.get("REDACTOR_ADAPTER")
        if self.demo:
            if not self.claves_cifrado:
                self.claves_cifrado = [Fernet.generate_key().decode()]
                warnings.warn("MODO DEMO: clave de cifrado efímera (los datos no se podrán leer tras reiniciar)")
            if not self.clave_sesion:
                self.clave_sesion = secrets.token_urlsafe(32)

    # ---- valores con respaldo de demostración ----
    def _valor(self, seccion, clave):
        v = getattr(self, seccion)[clave]
        if es_pendiente(v):
            if not self.demo:
                raise PendienteError(f"config/{'reglas_decision' if seccion == 'decision' else 'politicas'}.json: falta '{clave}'")
            return DEMO_DEFAULTS[seccion][clave]
        return v

    def d(self, clave):
        return self._valor("decision", clave)

    def p(self, clave):
        return self._valor("politicas", clave)

    @property
    def audio_habilitado(self) -> bool:
        return self.audio.get("habilitado") is True

    @property
    def chat_habilitado(self) -> bool:
        return self.analisis.get("chat_habilitado", True) is True

    def n(self, clave):
        """Parámetro de análisis (límites, ventanas...) con valor por defecto si falta en config/analisis.json."""
        v = self.analisis.get(clave, DEFAULTS_ANALISIS[clave])
        if es_pendiente(v):
            if not self.demo:
                raise PendienteError(f"config/analisis.json: falta '{clave}'")
            return DEFAULTS_ANALISIS[clave]
        return v

    def a(self, clave):
        v = self.audio[clave]
        if es_pendiente(v):
            if not self.demo:
                raise PendienteError(f"config/audio.json: falta '{clave}'")
            return DEMO_AUDIO[clave]
        return v

    @property
    def revision_obligatoria(self) -> bool:
        return bool(self.decision.get("revision_humana_obligatoria", True))

    def validar_arranque(self):
        faltan = [f"config/reglas_decision.json: {r}" for r, _ in pendientes_en(self.decision)]
        faltan += [f"config/politicas.json: {r}" for r, _ in pendientes_en(self.politicas)]
        if self.politicas.get("_solo_demostracion") is True:
            faltan.append("config/politicas.json: la configuración contiene valores ficticios; no usar con personas reales")
        if es_pendiente(self.texto_consentimiento) or "[COMPLETAR" in self.texto_consentimiento:
            faltan.append("config/consentimiento_v1.md: texto del consentimiento")
        if self.chat_habilitado:
            faltan += [f"config/analisis.json: {r}" for r, _ in pendientes_en(self.analisis)]
            if "[COMPLETAR" in self.texto_consentimiento_chat:
                faltan.append("config/consentimiento_chat_v1.md: texto del consentimiento de chat")
        if self.audio_habilitado:
            faltan += [f"config/audio.json: {r}" for r, _ in pendientes_en(self.audio)]
            if "[COMPLETAR" in self.texto_consentimiento_audio:
                faltan.append("config/consentimiento_audio_v1.md: texto del consentimiento de audio")
            if not self.demo:
                if self.audio.get("contrato_proveedor_firmado") is not True:
                    faltan.append("config/audio.json: contrato_proveedor_firmado debe ser true (revisión jurídica)")
                if not self.api_key_asr:
                    faltan.append("variable de entorno ASSEMBLYAI_API_KEY")
        if not self.demo:
            for c in CLAVES_OBLIGATORIAS_PRODUCCION:
                if not os.environ.get(c):
                    faltan.append(f"variable de entorno {c}")
            if faltan:
                raise PendienteError("La aplicación no arranca: faltan datos por completar:\n  - " + "\n  - ".join(faltan))
        elif faltan:
            warnings.warn(
                f"MODO DEMO: {len(faltan)} validaciones pendientes por configuración ficticia o incompleta "
                "(python -m src.verificar_pendientes)"
            )
