"""Ensambla el servicio con los componentes reales (usado por la app web y por crear_revisor)."""
from pathlib import Path

from app.ajustes import Ajustes
from app.clasificador_local import ClasificadorLocal
from app.db import BaseDatos
from app.envio import crear_enviador
from app.seguridad import Cripto
from app.servicio import Servicio
from src import config as C
from src.pendientes import PendienteError
from src.redactor import rutas as modulo_rutas
from src.redactor.generar import Redactor

RUTAS_DEMO = [{"nombre": "SERVICIO DE DEMOSTRACIÓN (no es real)", "telefono": "000-DEMO", "horario": "siempre",
               "url": "", "bandas": {"prioritario", "atencion"}}]


def cargar_rutas_app(ajustes: Ajustes) -> list:
    r = modulo_rutas.cargar_rutas()
    if r:
        return r
    if ajustes.demo:
        return RUTAS_DEMO
    raise PendienteError("config/rutas_atencion.csv: no hay ninguna ruta de atención verificada y completa")


def construir_servicio(ajustes: Ajustes, solo_db: bool = False) -> Servicio:
    db = BaseDatos(ajustes.database_url)
    db.crear_esquema()
    cripto = Cripto(ajustes.claves_cifrado)
    if solo_db:
        return Servicio(db, cripto, None, None, ajustes, [], None)
    nombre_modelo = str(ajustes.d("modelo_clasificador"))
    clf = ClasificadorLocal(Path(C.SALIDAS) / nombre_modelo)
    rutas = cargar_rutas_app(ajustes)
    if not any("prioritario" in r["bandas"] for r in rutas):
        raise PendienteError("Ninguna ruta verificada aplica a la banda 'prioritario'")
    redactor = Redactor(backend=ajustes.redactor_backend, demo=ajustes.demo,
                        modelo_base=ajustes.redactor_modelo_base, adapter_dir=ajustes.redactor_adapter,
                        categorias=ajustes.decision.get("categorias_permitidas"))
    asr = None
    if ajustes.audio_habilitado:
        from src.audio.asr_assemblyai import ClienteAssemblyAI, base_url_region
        if not ajustes.api_key_asr:
            raise PendienteError("[COMPLETAR: variable de entorno ASSEMBLYAI_API_KEY]")
        asr = ClienteAssemblyAI(
            ajustes.api_key_asr, base_url=base_url_region(str(ajustes.a("region_proveedor"))),
            idioma=ajustes.audio.get("idioma", "es"), modelos=tuple(ajustes.audio.get("modelos_asr", [])) or
            ("universal-3-5-pro", "universal-2"), intervalo_s=float(ajustes.audio.get("intervalo_sondeo_segundos", 3)),
            espera_max_s=float(ajustes.audio.get("espera_max_segundos", 300)),
            eliminar=bool(ajustes.audio.get("eliminar_en_proveedor", True)))
    return Servicio(db, cripto, clf, redactor, ajustes, rutas, crear_enviador(str(ajustes.p("canal_envio"))), asr=asr)
