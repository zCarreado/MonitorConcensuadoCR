"""Lógica de negocio de la aplicación (independiente del framework web, por eso es probable con pruebas).

Reglas que este módulo hace cumplir:
  - sin consentimiento activo no se procesa ningún texto;
  - el texto original se guarda CIFRADO y solo lo ve el clasificador local (el redactor recibe la estructura mínima);
  - ningún mensaje llega a una persona de confianza sin pasar el verificador y la revisión humana (si está activa);
  - la auditoría nunca guarda texto libre;
  - revocar el consentimiento borra los textos, predicciones, avisos, envíos y contactos de la persona.
"""
import heapq
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from app import reglas
from app.seguridad import generar_codigo_acceso, hash_secreto, verificar_secreto
from src.audio.asr_assemblyai import ErrorASR
from src.audio.validacion import AudioInvalido, validar_audio
from src.chat.cargar import cargar_exportacion
from src.chat.modelos import ErrorExportacion, normalizar_nombre
from src.redactor import rutas as modulo_rutas
from src.redactor.verificador import verificar

log = logging.getLogger('monitor_riesgo')
COLUMNAS_TRABAJO = {'estado', 'procesados', 'audios_hechos', 'audios_omitidos', 'marcados', 'aviso_id', 'error', 'terminado_en'}
_DET_OK = re.compile(r"^[A-Za-z0-9_\-:. ]{0,40}$")


class ErrorServicio(Exception):
    pass


class SinConsentimiento(ErrorServicio):
    pass


class CredencialesInvalidas(ErrorServicio):
    pass


class NoPermitido(ErrorServicio):
    pass


class SinConsentimientoAudio(ErrorServicio):
    pass


class SinConsentimientoChat(ErrorServicio):
    pass


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _detalle(d: dict) -> str:
    """Solo números, booleanos y etiquetas cortas: imposible colar texto libre en la auditoría."""
    for k, v in d.items():
        if isinstance(v, (bool, int, float)):
            continue
        if isinstance(v, str) and _DET_OK.match(v):
            continue
        raise ValueError(f"Detalle de auditoría no permitido en '{k}' (solo etiquetas cortas y números)")
    return json.dumps(d, sort_keys=True)


class Servicio:
    def __init__(self, db, cripto, clasificador, redactor, ajustes, rutas, enviador, asr=None):
        self.db, self.cripto, self.clf, self.redactor = db, cripto, clasificador, redactor
        self.aj, self.rutas, self.enviador, self.asr = ajustes, rutas, enviador, asr
        self._ejecutor = ThreadPoolExecutor(max_workers=2)       # análisis de chats en segundo plano

    # ------------------------------------------------------------ auditoría
    @staticmethod
    def _audit(t, actor, accion, objeto=None, **detalle):
        t.ejecutar("INSERT INTO auditoria (ts, actor, accion, objeto, detalle) VALUES (?,?,?,?,?)",
                   (ahora(), actor, accion, objeto, _detalle(detalle)))

    # ------------------------------------------------------------ personas
    def registrar_persona(self, version_consentimiento: str):
        with self.db.tx() as t:
            pid = t.insertar("INSERT INTO personas (codigo_hash, creado_en, activa) VALUES (?,?,1)", ("", ahora()))
            codigo = generar_codigo_acceso(pid)
            secreto = codigo.split("-", 1)[1]
            t.ejecutar("UPDATE personas SET codigo_hash=? WHERE id=?", (hash_secreto(secreto), pid))
            t.ejecutar("INSERT INTO consentimientos (persona_id, version_texto, aceptado_en) VALUES (?,?,?)",
                       (pid, version_consentimiento, ahora()))
            self._audit(t, f"persona:{pid}", "consentimiento_aceptado", f"persona:{pid}", version=version_consentimiento)
        return pid, codigo          # el código se muestra una sola vez; solo se guarda su hash

    def iniciar_sesion_persona(self, codigo: str) -> int:
        try:
            pid_txt, secreto = codigo.strip().split("-", 1)
            pid = int(pid_txt)
        except ValueError:
            raise CredencialesInvalidas("Código inválido")
        with self.db.tx() as t:
            p = t.uno("SELECT * FROM personas WHERE id=?", (pid,))
        if not p or not p["activa"] or not verificar_secreto(secreto, p["codigo_hash"]):
            raise CredencialesInvalidas("Código inválido")
        return pid

    def consentimiento_activo(self, persona_id: int) -> bool:
        with self.db.tx() as t:
            r = t.uno("SELECT c.id FROM consentimientos c JOIN personas p ON p.id=c.persona_id "
                      "WHERE c.persona_id=? AND c.revocado_en IS NULL AND p.activa=1", (persona_id,))
        return r is not None

    def agregar_persona_confianza(self, persona_id: int, nombre: str, contacto: str) -> int:
        nombre, contacto = nombre.strip(), contacto.strip()
        if not (1 <= len(nombre) <= 80 and 3 <= len(contacto) <= 120):
            raise ErrorServicio("Nombre o contacto con longitud inválida")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo")
        with self.db.tx() as t:
            n = t.uno("SELECT COUNT(*) AS n FROM personas_confianza WHERE persona_id=?", (persona_id,))["n"]
            if n >= int(self.aj.p("max_destinatarios_por_persona")):
                raise ErrorServicio("Se alcanzó el máximo de personas de confianza")
            cid = t.insertar("INSERT INTO personas_confianza (persona_id, nombre_cif, contacto_cif, creado_en) VALUES (?,?,?,?)",
                             (persona_id, self.cripto.cifrar(nombre), self.cripto.cifrar(contacto), ahora()))
            self._audit(t, f"persona:{persona_id}", "confianza_agregada", f"confianza:{cid}")
        return cid

    def listar_personas_confianza(self, persona_id: int) -> list:
        with self.db.tx() as t:
            filas = t.todos("SELECT id, nombre_cif FROM personas_confianza WHERE persona_id=?", (persona_id,))
        return [{"id": f["id"], "nombre": self.cripto.descifrar(f["nombre_cif"])} for f in filas]

    # ------------------------------------------------------------ aportes
    @staticmethod
    def _resultado_vacio() -> dict:
        return {"aviso_generado": False, "aviso_id": None, "mostrar_rutas": False, "rutas_texto": None, "vista_previa": None}

    def _clasificar(self, texto: str) -> dict:
        return self.clf.clasificar_largo(texto, ventana=int(self.aj.n("ventana_palabras")),
                                         max_ventanas=int(self.aj.n("max_ventanas_por_texto")))

    def _generar_aviso(self, t, persona_id: int, aporte_id, decision: dict):
        est = reglas.construir_estructura(
            decision, canal=str(self.aj.p("canal_envio")),
            baja_max=float(self.aj.d("confianza_baja_max")), media_max=float(self.aj.d("confianza_media_max")),
            categorias_permitidas=self.aj.decision.get("categorias_permitidas"))
        out = self.redactor.redactar(est)                  # el redactor recibe SOLO la estructura mínima
        vid = t.insertar(
            "INSERT INTO avisos (persona_id, aporte_id, banda, confianza_banda, estructura_json, mensaje, "
            "origen_mensaje, estado, creado_en) VALUES (?,?,?,?,?,?,?,?,?)",
            (persona_id, aporte_id, est["nivel_banda"], est["confianza_banda"], json.dumps(est, sort_keys=True),
             out["mensaje"], out["origen"], "pendiente_revision", ahora()))
        self._audit(t, "sistema", "aviso_generado", f"aviso:{vid}", banda=est["nivel_banda"], origen=out["origen"])
        return vid, est, out

    def _resultado_persona(self, vid: int, est: dict, mensaje: str) -> dict:
        res = self._resultado_vacio()
        res.update(aviso_generado=True, aviso_id=vid)
        if est["nivel_banda"] == "prioritario" and self.aj.p("mostrar_rutas_a_persona_si_prioritario") is True:
            bloque = modulo_rutas.formatear(self.rutas, "prioritario")
            res.update(mostrar_rutas=bool(bloque), rutas_texto=bloque or None)
        if self.aj.p("mostrar_vista_previa_a_persona") is True:
            try:
                res["vista_previa"] = modulo_rutas.insertar(mensaje, self.rutas, est["nivel_banda"])
            except modulo_rutas.SinRutas:
                res["vista_previa"] = None
        return res

    def enviar_aporte(self, persona_id: int, texto: str) -> dict:
        texto = (texto or "").strip()
        mx = int(self.aj.n("max_caracteres_texto"))
        if not texto or len(texto) > mx:
            raise ErrorServicio(f"El texto debe tener entre 1 y {mx} caracteres")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo: no se procesa ningún texto")

        c = self._clasificar(texto)                       # local: el texto no sale de este proceso
        decision = reglas.decidir(c, float(self.aj.d("umbral_prioritario")), self.aj.d("umbral_atencion"))
        res = self._resultado_vacio()

        with self.db.tx() as t:
            aid = t.insertar("INSERT INTO aportes (persona_id, texto_cif, creado_en) VALUES (?,?,?)",
                             (persona_id, self.cripto.cifrar(texto), ahora()))
            t.insertar("INSERT INTO predicciones (aporte_id, modelo, probs_json, p_alto, nivel_pred) VALUES (?,?,?,?,?)",
                       (aid, c["modelo"], json.dumps(c["probs"]), c["p_alto"], c["nivel_pred"]))
            self._audit(t, f"persona:{persona_id}", "aporte_clasificado", f"aporte:{aid}",
                        nivel_pred=c["nivel_pred"], aviso=bool(decision))
            if decision:
                vid, est, out = self._generar_aviso(t, persona_id, aid, decision)
                res = self._resultado_persona(vid, est, out["mensaje"])
        if res["aviso_generado"] and not self.aj.revision_obligatoria:
            self.decidir_aviso(res["aviso_id"], None, aprobar=True)
        return res

    # ------------------------------------------------------------ audio (AssemblyAI)
    def audio_habilitado(self) -> bool:
        return self.aj.audio_habilitado and self.asr is not None

    def max_bytes_audio(self) -> int:
        return int(float(self.aj.audio.get("tamano_max_mb", 25)) * 1024 * 1024)

    def consentimiento_audio_activo(self, persona_id: int) -> bool:
        with self.db.tx() as t:
            r = t.uno("SELECT id FROM consentimientos_audio WHERE persona_id=? AND revocado_en IS NULL", (persona_id,))
        return r is not None

    def aceptar_consentimiento_audio(self, persona_id: int, version: str):
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo")
        if self.consentimiento_audio_activo(persona_id):
            return
        with self.db.tx() as t:
            t.ejecutar("INSERT INTO consentimientos_audio (persona_id, version_texto, aceptado_en) VALUES (?,?,?)",
                       (persona_id, version, ahora()))
            self._audit(t, f"persona:{persona_id}", "consentimiento_audio_aceptado", f"persona:{persona_id}", version=version)

    def _transcribir_audio(self, persona_id: int, datos: bytes) -> str:
        """Valida, transcribe con el proveedor y audita. Devuelve el texto; lanza ErrorServicio si no se pudo."""
        try:
            formato = validar_audio(datos, self.max_bytes_audio())
        except AudioInvalido as e:
            raise ErrorServicio(str(e))
        try:
            r = self.asr.transcribir(datos)
        except ErrorASR:
            with self.db.tx() as t:
                self._audit(t, f"persona:{persona_id}", "asr_fallo", None, formato=formato.replace("/", "_"))
            raise ErrorServicio("No se pudo transcribir el audio. Inténtalo de nuevo o escribe el texto.")
        with self.db.tx() as t:
            self._audit(t, f"persona:{persona_id}", "asr_ok", None, formato=formato.replace("/", "_"),
                        duracion_s=float(r.get("duracion_s") or 0), borrado_proveedor=bool(r.get("eliminado_proveedor")))
            if self.aj.audio.get("eliminar_en_proveedor", True) and not r.get("eliminado_proveedor"):
                self._audit(t, "sistema", "asr_borrado_pendiente", None, transcript_id=str(r.get("id", ""))[:40])
        dur_max = float(self.aj.a("duracion_max_segundos"))
        if r.get("duracion_s") and float(r["duracion_s"]) > dur_max:
            raise ErrorServicio(f"El audio supera la duración máxima permitida ({int(dur_max)} segundos)")
        texto = (r.get("texto") or "").strip()
        if not texto:
            raise ErrorServicio("No se detectó voz en el audio. Inténtalo de nuevo o escribe el texto.")
        return texto

    def enviar_audio(self, persona_id: int, datos: bytes) -> dict:
        """Transcribe el audio con el proveedor externo y sigue el MISMO flujo que un texto escrito.
        El sistema no guarda el audio (ni en la base ni en archivos propios): lo procesa en memoria."""
        if not self.audio_habilitado():
            raise ErrorServicio("El reconocimiento de audio no está habilitado")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo: no se procesa ningún audio")
        if not self.consentimiento_audio_activo(persona_id):
            raise SinConsentimientoAudio("Falta el consentimiento específico para enviar audio")
        texto = self._transcribir_audio(persona_id, datos)
        res = self.enviar_aporte(persona_id, texto)          # mismo clasificador local y mismas reglas
        res["origen"] = "audio"
        return res

    def enviar(self, persona_id: int, texto=None, audio=None, acepto_audio: bool = False) -> dict:
        """Punto de entrada único de la pantalla de envío: texto escrito O audio (no ambos).
        Si es audio y aún no hay consentimiento de audio, se registra solo si la persona marcó que lo acepta."""
        texto = (texto or "").strip() or None
        audio = audio or None
        if texto and audio:
            raise ErrorServicio("Envía solo texto o solo audio, no ambos a la vez")
        if audio:
            if not self.audio_habilitado():
                raise ErrorServicio("El reconocimiento de audio no está habilitado")
            if not self.consentimiento_audio_activo(persona_id):
                if not acepto_audio:
                    raise SinConsentimientoAudio("Para enviar audio debes aceptar el consentimiento específico de audio")
                self.aceptar_consentimiento_audio(persona_id, str(self.aj.a("version_consentimiento_audio")))
            return self.enviar_audio(persona_id, audio)
        if texto:
            return self.enviar_aporte(persona_id, texto)
        raise ErrorServicio("Escribe un texto o adjunta un audio")

    # ------------------------------------------------------------ chats exportados (WhatsApp, Telegram)
    def chat_habilitado(self) -> bool:
        return self.aj.chat_habilitado

    def max_bytes_exportacion(self) -> int:
        return int(float(self.aj.n("max_tamano_exportacion_mb")) * 1024 * 1024)

    def consentimiento_chat_activo(self, persona_id: int) -> bool:
        with self.db.tx() as t:
            r = t.uno("SELECT id FROM consentimientos_chat WHERE persona_id=? AND revocado_en IS NULL", (persona_id,))
        return r is not None

    def aceptar_consentimiento_chat(self, persona_id: int, version: str):
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo")
        if self.consentimiento_chat_activo(persona_id):
            return
        with self.db.tx() as t:
            t.ejecutar("INSERT INTO consentimientos_chat (persona_id, version_texto, aceptado_en) VALUES (?,?,?)",
                       (persona_id, version, ahora()))
            self._audit(t, f"persona:{persona_id}", "consentimiento_chat_aceptado", f"persona:{persona_id}", version=version)

    def _actualizar_trabajo(self, tid: int, **campos):
        assert set(campos) <= COLUMNAS_TRABAJO
        sets = ", ".join(f"{k}=?" for k in campos)
        with self.db.tx() as t:
            t.ejecutar(f"UPDATE trabajos SET {sets} WHERE id=?", (*campos.values(), tid))

    def iniciar_analisis_chat(self, persona_id: int, datos: bytes, nombre_propio: str, acepto_chat: bool = False,
                              acepto_audio: bool = False, en_segundo_plano: bool = True) -> int:
        """Lee un chat exportado y analiza SOLO los mensajes (y notas de voz) de quien lo sube.
        Los mensajes de las demás personas se descartan al leer el archivo: no se clasifican, no se guardan y sus
        audios nunca se envían a ningún tercero. Devuelve el id del trabajo (el análisis corre en segundo plano)."""
        if not self.chat_habilitado():
            raise ErrorServicio("El análisis de chats exportados no está habilitado")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo: no se procesa ningún chat")
        if not self.consentimiento_chat_activo(persona_id):
            if not acepto_chat:
                raise SinConsentimientoChat("Debes aceptar el consentimiento para analizar un chat exportado")
            self.aceptar_consentimiento_chat(persona_id, str(self.aj.n("version_consentimiento_chat")))
        nombre = (nombre_propio or "").strip()
        if not datos:
            raise ErrorServicio("Adjunta el archivo exportado del chat (.txt, .zip o .json)")
        if len(datos) > self.max_bytes_exportacion():
            raise ErrorServicio(f"El archivo supera el tamaño máximo permitido ({int(self.aj.n('max_tamano_exportacion_mb'))} MB)")
        if not nombre:
            raise ErrorServicio("Escribe tu nombre tal como aparece en el chat")
        try:
            exp, paq = cargar_exportacion(datos, max_miembros=int(self.aj.n("max_archivos_zip")),
                                          max_descomprimido_mb=float(self.aj.n("max_descomprimido_mb")))
        except ErrorExportacion as e:
            raise ErrorServicio(str(e))
        propios = [m for m in exp.propios(nombre) if m.texto or m.audio or m.omitido == "audio"]
        if not propios:
            vistos = ", ".join(f"«{n[:30]}»" for n, _ in exp.autores().most_common(8))
            raise ErrorServicio(f"No encontré mensajes con ese nombre. Nombres detectados en el chat: {vistos}")
        origen = exp.origen
        exp.mensajes = None                                  # el resto de los mensajes (de otras personas) se descarta aquí
        if len(propios) > int(self.aj.n("max_mensajes_exportacion")):
            raise ErrorServicio(f"El chat tiene demasiados mensajes tuyos ({len(propios)}); el máximo es {int(self.aj.n('max_mensajes_exportacion'))}")

        con_audio = [m for m in propios if m.audio]
        usar_audio = False
        if con_audio and self.audio_habilitado():
            if self.consentimiento_audio_activo(persona_id):
                usar_audio = True
            elif acepto_audio:
                self.aceptar_consentimiento_audio(persona_id, str(self.aj.a("version_consentimiento_audio")))
                usar_audio = True
        omitidos_inicial = sum(1 for m in propios if m.omitido == "audio")
        with self.db.tx() as t:
            tid = t.insertar(
                "INSERT INTO trabajos (persona_id, origen, estado, mensajes_texto, audios_total, audios_omitidos, creado_en) "
                "VALUES (?,?,?,?,?,?,?)",
                (persona_id, origen, "en_cola", sum(1 for m in propios if m.texto), len(con_audio), omitidos_inicial, ahora()))
            self._audit(t, f"persona:{persona_id}", "chat_cargado", f"trabajo:{tid}", origen=origen,
                        mensajes=len(propios), audios=len(con_audio), con_audio=usar_audio)
        args = (tid, persona_id, propios, paq, usar_audio, omitidos_inicial)
        if en_segundo_plano:
            self._ejecutor.submit(self._analizar_seguro, *args)
        else:
            self._analizar_seguro(*args)
        return tid

    def _analizar_seguro(self, *args):
        try:
            self._analizar(*args)
        except Exception as e:                     # no se registra el mensaje: podría contener fragmentos de texto
            log.error("fallo el análisis del chat: %s", type(e).__name__)
            try:
                self._actualizar_trabajo(args[0], estado="error", error="error_interno", terminado_en=ahora())
            except Exception:
                pass

    def _analizar(self, tid, persona_id, propios, paq, usar_audio, omitidos_inicial):
        aj = self.aj
        umbral, umbral_at = float(aj.d("umbral_prioritario")), aj.d("umbral_atencion")
        umbral_at = None if umbral_at is None else float(umbral_at)
        bloque_n = int(aj.n("bloque_mensajes"))
        minimo, max_guard = int(aj.n("minimo_marcados_prioritario")), int(aj.n("max_unidades_guardadas"))
        max_msg, max_audios = int(aj.n("max_caracteres_por_mensaje")), int(aj.n("max_audios_por_exportacion"))
        st = dict(procesados=0, audios_hechos=0, audios_omitidos=omitidos_inicial, marcados=0, vistos=0, fallos=0, n=0)
        mx = {"alto": 0.0, "algo": 0.0}
        guardados, bloque = [], []                  # heap de los fragmentos más riesgosos y bloque de contexto
        self._actualizar_trabajo(tid, estado="procesando")

        def evaluar(texto):
            r = self._clasificar(texto)
            mx["alto"], mx["algo"] = max(mx["alto"], r["p_alto"]), max(mx["algo"], r["p_algo"])
            marca = r["p_alto"] >= umbral
            st["marcados"] += int(marca)
            if marca or (umbral_at is not None and r["p_algo"] >= umbral_at):
                st["n"] += 1
                item = (r["p_alto"], st["n"], texto, r)
                if len(guardados) < max_guard:
                    heapq.heappush(guardados, item)
                elif max_guard > 0 and item > guardados[0]:
                    heapq.heapreplace(guardados, item)

        for i, m in enumerate(propios):
            texto = (m.texto or "").strip()
            if m.audio:
                if usar_audio and st["vistos"] < max_audios:
                    st["vistos"] += 1
                    datos = paq.leer(m.audio, max_bytes=self.max_bytes_audio())
                    if datos is None:
                        st["audios_omitidos"] += 1
                    else:
                        try:
                            transcrito = self._transcribir_audio(persona_id, datos)
                            st["audios_hechos"] += 1
                            st["fallos"] = 0
                            texto = (texto + "\n" + transcrito).strip()
                        except ErrorServicio:
                            st["audios_omitidos"] += 1
                            st["fallos"] += 1
                            if st["fallos"] >= 3:       # el proveedor falla seguido: no se insiste
                                usar_audio = False
                else:
                    st["audios_omitidos"] += 1
            if texto:
                texto = texto[:max_msg]
                evaluar(texto)
                st["procesados"] += 1
                if bloque_n > 1:                        # contexto: la señal puede repartirse en mensajes seguidos
                    bloque.append(texto)
                    if len(bloque) >= bloque_n:
                        evaluar("\n".join(bloque))
                        bloque = []
            if i % 25 == 0 or m.audio:
                if not self.consentimiento_activo(persona_id):
                    return                              # consentimiento revocado: se detiene sin guardar nada
                self._actualizar_trabajo(tid, procesados=st["procesados"], audios_hechos=st["audios_hechos"],
                                         audios_omitidos=st["audios_omitidos"], marcados=st["marcados"])
        if bloque_n > 1 and len(bloque) > 1:
            evaluar("\n".join(bloque))

        c = {"p_alto": mx["alto"] if st["marcados"] >= minimo else 0.0, "p_algo": mx["algo"]}
        decision = reglas.decidir(c, umbral, umbral_at)
        with self.db.tx() as t:
            vivo = t.uno("SELECT p.id FROM personas p JOIN consentimientos c ON c.persona_id=p.id "
                         "WHERE p.id=? AND p.activa=1 AND c.revocado_en IS NULL", (persona_id,))
            if not vivo:
                return
            primero = None
            for p_alto, _, texto, r in sorted(guardados, reverse=True):       # solo los fragmentos marcados, cifrados
                aid = t.insertar("INSERT INTO aportes (persona_id, texto_cif, creado_en) VALUES (?,?,?)",
                                 (persona_id, self.cripto.cifrar(texto), ahora()))
                t.insertar("INSERT INTO predicciones (aporte_id, modelo, probs_json, p_alto, nivel_pred) VALUES (?,?,?,?,?)",
                           (aid, r["modelo"], json.dumps(r["probs"]), r["p_alto"], r["nivel_pred"]))
                primero = primero or aid
            vid = None
            if decision:
                vid, _, _ = self._generar_aviso(t, persona_id, primero, decision)
            t.ejecutar("UPDATE trabajos SET estado='completado', procesados=?, audios_hechos=?, audios_omitidos=?, marcados=?, "
                       "aviso_id=?, terminado_en=? WHERE id=?",
                       (st["procesados"], st["audios_hechos"], st["audios_omitidos"], st["marcados"], vid, ahora(), tid))
            self._audit(t, "sistema", "chat_analizado", f"trabajo:{tid}", procesados=st["procesados"],
                        marcados=st["marcados"], guardados=len(guardados), aviso=bool(vid))
        if vid and not self.aj.revision_obligatoria:
            self.decidir_aviso(vid, None, aprobar=True)

    def obtener_trabajo(self, persona_id: int, trabajo_id: int):
        """Estado de un análisis (solo para la persona dueña). No incluye texto ni nombres."""
        with self.db.tx() as t:
            tr = t.uno("SELECT * FROM trabajos WHERE id=? AND persona_id=?", (trabajo_id, persona_id))
        if not tr:
            return None
        tr["resultado"] = None
        if tr["aviso_id"]:
            try:
                a = self.detalle_aviso(tr["aviso_id"])
                tr["resultado"] = self._resultado_persona(a["id"], a["estructura"], a["mensaje"])
            except ErrorServicio:
                pass
        return tr

    # ------------------------------------------------------------ revocación y retención
    def revocar(self, persona_id: int) -> dict:
        cuenta = {}
        with self.db.tx() as t:
            avisos = [r["id"] for r in t.todos("SELECT id FROM avisos WHERE persona_id=?", (persona_id,))]
            aportes = [r["id"] for r in t.todos("SELECT id FROM aportes WHERE persona_id=?", (persona_id,))]
            for a in avisos:
                t.ejecutar("DELETE FROM envios WHERE aviso_id=?", (a,))
            t.ejecutar("DELETE FROM avisos WHERE persona_id=?", (persona_id,))
            for a in aportes:
                t.ejecutar("DELETE FROM predicciones WHERE aporte_id=?", (a,))
            t.ejecutar("DELETE FROM aportes WHERE persona_id=?", (persona_id,))
            t.ejecutar("DELETE FROM personas_confianza WHERE persona_id=?", (persona_id,))
            t.ejecutar("UPDATE consentimientos SET revocado_en=? WHERE persona_id=? AND revocado_en IS NULL",
                       (ahora(), persona_id))
            t.ejecutar("UPDATE consentimientos_audio SET revocado_en=? WHERE persona_id=? AND revocado_en IS NULL",
                       (ahora(), persona_id))
            t.ejecutar("UPDATE consentimientos_chat SET revocado_en=? WHERE persona_id=? AND revocado_en IS NULL",
                       (ahora(), persona_id))
            t.ejecutar("DELETE FROM trabajos WHERE persona_id=?", (persona_id,))
            t.ejecutar("UPDATE personas SET activa=0, codigo_hash='' WHERE id=?", (persona_id,))
            cuenta = {"aportes": len(aportes), "avisos": len(avisos)}
            self._audit(t, f"persona:{persona_id}", "consentimiento_revocado", f"persona:{persona_id}", **cuenta)
        return cuenta

    def purgar_vencidos(self) -> dict:
        dias = int(self.aj.p("retencion_aportes_dias"))
        corte = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat(timespec="seconds")
        with self.db.tx() as t:
            viejos = [r["id"] for r in t.todos("SELECT id FROM aportes WHERE creado_en < ?", (corte,))]
            avisos = [r["id"] for r in t.todos("SELECT id FROM avisos WHERE creado_en < ?", (corte,))]
            for a in avisos:
                t.ejecutar("DELETE FROM envios WHERE aviso_id=?", (a,))
                t.ejecutar("DELETE FROM avisos WHERE id=?", (a,))
            for a in viejos:
                t.ejecutar("DELETE FROM predicciones WHERE aporte_id=?", (a,))
                t.ejecutar("UPDATE avisos SET aporte_id=NULL WHERE aporte_id=?", (a,))
                t.ejecutar("DELETE FROM aportes WHERE id=?", (a,))
            t.ejecutar("DELETE FROM trabajos WHERE creado_en < ?", (corte,))
            self._audit(t, "sistema", "purga_retencion", None, aportes=len(viejos), avisos=len(avisos), dias=dias)
        return {"aportes": len(viejos), "avisos": len(avisos)}

    # ------------------------------------------------------------ revisores
    def crear_revisor(self, usuario: str, clave: str) -> int:
        if len(clave) < 12:
            raise ErrorServicio("La clave del revisor debe tener al menos 12 caracteres")
        with self.db.tx() as t:
            rid = t.insertar("INSERT INTO revisores (usuario, clave_hash, creado_en) VALUES (?,?,?)",
                             (usuario, hash_secreto(clave), ahora()))
            self._audit(t, "sistema", "revisor_creado", f"revisor:{rid}")
        return rid

    def autenticar_revisor(self, usuario: str, clave: str) -> int:
        with self.db.tx() as t:
            r = t.uno("SELECT * FROM revisores WHERE usuario=?", (usuario,))
            ok = bool(r) and verificar_secreto(clave, r["clave_hash"])
            self._audit(t, "anonimo", "login_revisor_ok" if ok else "login_revisor_fallido", None)
        if not ok:
            raise CredencialesInvalidas("Usuario o clave incorrectos")
        return r["id"]

    def listar_avisos(self, estado="pendiente_revision") -> list:
        with self.db.tx() as t:
            return t.todos("SELECT id, banda, confianza_banda, estado, origen_mensaje, creado_en FROM avisos "
                           "WHERE estado=? ORDER BY CASE banda WHEN 'prioritario' THEN 0 ELSE 1 END, creado_en", (estado,))

    def detalle_aviso(self, aviso_id: int) -> dict:
        with self.db.tx() as t:
            a = t.uno("SELECT * FROM avisos WHERE id=?", (aviso_id,))
        if not a:
            raise ErrorServicio("Aviso no encontrado")
        a["estructura"] = json.loads(a["estructura_json"])
        try:
            a["mensaje_final"] = modulo_rutas.insertar(a["mensaje"], self.rutas, a["banda"])
            a["rutas_ok"] = True
        except modulo_rutas.SinRutas:
            a["mensaje_final"], a["rutas_ok"] = a["mensaje"], False
        return a

    def ver_texto_original(self, aviso_id: int, revisor_id: int) -> str:
        if self.aj.p("revisor_ve_texto_original") is not True:
            raise NoPermitido("La política vigente no permite que el equipo revisor vea el texto original")
        with self.db.tx() as t:
            a = t.uno("SELECT aporte_id FROM avisos WHERE id=?", (aviso_id,))
            if not a or a["aporte_id"] is None:
                raise ErrorServicio("El texto ya no está disponible")
            ap = t.uno("SELECT texto_cif FROM aportes WHERE id=?", (a["aporte_id"],))
            self._audit(t, f"revisor:{revisor_id}", "ver_texto_original", f"aviso:{aviso_id}")
        return self.cripto.descifrar(ap["texto_cif"])

    def editar_mensaje(self, aviso_id: int, revisor_id: int, mensaje: str):
        a = self.detalle_aviso(aviso_id)
        if a["estado"] != "pendiente_revision":
            raise ErrorServicio("Solo se editan avisos pendientes")
        viol = verificar(mensaje, a["banda"], self.redactor.reglas)
        if viol:
            raise ErrorServicio(f"El mensaje no pasa el verificador: {viol}")
        with self.db.tx() as t:
            t.ejecutar("UPDATE avisos SET mensaje=?, origen_mensaje='editado' WHERE id=?", (mensaje.strip(), aviso_id))
            self._audit(t, f"revisor:{revisor_id}", "mensaje_editado", f"aviso:{aviso_id}")

    def decidir_aviso(self, aviso_id: int, revisor_id, aprobar: bool) -> str:
        a = self.detalle_aviso(aviso_id)
        actor = f"revisor:{revisor_id}" if revisor_id else "sistema"
        if a["estado"] != "pendiente_revision":
            raise ErrorServicio("El aviso ya fue decidido")
        if not aprobar:
            with self.db.tx() as t:
                t.ejecutar("UPDATE avisos SET estado='rechazado', revisor_id=?, revisado_en=? WHERE id=?",
                           (revisor_id, ahora(), aviso_id))
                self._audit(t, actor, "aviso_rechazado", f"aviso:{aviso_id}")
            return "rechazado"
        if not a["rutas_ok"]:
            raise ErrorServicio("No hay rutas de atención verificadas para este aviso: no se puede enviar")
        viol = verificar(a["mensaje"], a["banda"], self.redactor.reglas)
        if viol:
            raise ErrorServicio(f"El mensaje no pasa el verificador: {viol}")

        canal = str(self.aj.p("canal_envio"))
        maxd = int(self.aj.p("max_destinatarios_por_persona"))
        with self.db.tx() as t:
            dest = t.todos("SELECT id, contacto_cif FROM personas_confianza WHERE persona_id=? ORDER BY id LIMIT ?",
                           (a["persona_id"], maxd))
        if not dest:
            estado = "aprobado_sin_destinatario"      # el equipo sigue el protocolo definido en politicas.json
        else:
            for d in dest:
                resultado = self.enviador.enviar(canal, self.cripto.descifrar(d["contacto_cif"]), a["mensaje_final"])
                with self.db.tx() as t:
                    t.insertar("INSERT INTO envios (aviso_id, destinatario_id, canal, estado, mensaje, creado_en) VALUES (?,?,?,?,?,?)",
                               (aviso_id, d["id"], canal, resultado, a["mensaje_final"], ahora()))
            estado = "enviado"
        with self.db.tx() as t:
            t.ejecutar("UPDATE avisos SET estado=?, revisor_id=?, revisado_en=? WHERE id=?",
                       (estado, revisor_id, ahora(), aviso_id))
            self._audit(t, actor, "aviso_aprobado", f"aviso:{aviso_id}", estado=estado, destinatarios=len(dest))
        return estado
