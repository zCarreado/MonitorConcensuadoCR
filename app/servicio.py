"""Lógica de negocio de la aplicación (independiente del framework web, por eso es probable con pruebas).

Reglas que este módulo hace cumplir:
  - sin consentimiento activo no se procesa ningún texto;
  - el texto original se guarda CIFRADO y solo lo ve el clasificador local (el redactor recibe la estructura mínima);
  - ningún mensaje llega a una persona de confianza sin pasar el verificador y la revisión humana (si está activa);
  - la auditoría nunca guarda texto libre;
  - revocar el consentimiento borra los textos, predicciones, avisos, envíos y contactos de la persona.
"""
import json
import re
from datetime import datetime, timedelta, timezone

from app import reglas
from app.seguridad import generar_codigo_acceso, hash_secreto, verificar_secreto
from src.audio.asr_assemblyai import ErrorASR
from src.audio.validacion import AudioInvalido, validar_audio
from src.redactor import rutas as modulo_rutas
from src.redactor.verificador import verificar

MAX_TEXTO = 5000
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
    def enviar_aporte(self, persona_id: int, texto: str) -> dict:
        texto = (texto or "").strip()
        if not texto or len(texto) > MAX_TEXTO:
            raise ErrorServicio(f"El texto debe tener entre 1 y {MAX_TEXTO} caracteres")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo: no se procesa ningún texto")

        c = self.clf.clasificar(texto)                    # local: el texto no sale de este proceso
        decision = reglas.decidir(c, float(self.aj.d("umbral_prioritario")), self.aj.d("umbral_atencion"))
        res = {"aviso_generado": False, "aviso_id": None, "mostrar_rutas": False, "rutas_texto": None, "vista_previa": None}

        with self.db.tx() as t:
            aid = t.insertar("INSERT INTO aportes (persona_id, texto_cif, creado_en) VALUES (?,?,?)",
                             (persona_id, self.cripto.cifrar(texto), ahora()))
            t.insertar("INSERT INTO predicciones (aporte_id, modelo, probs_json, p_alto, nivel_pred) VALUES (?,?,?,?,?)",
                       (aid, c["modelo"], json.dumps(c["probs"]), c["p_alto"], c["nivel_pred"]))
            self._audit(t, f"persona:{persona_id}", "aporte_clasificado", f"aporte:{aid}",
                        nivel_pred=c["nivel_pred"], aviso=bool(decision))
            if decision:
                est = reglas.construir_estructura(
                    decision, canal=str(self.aj.p("canal_envio")),
                    baja_max=float(self.aj.d("confianza_baja_max")), media_max=float(self.aj.d("confianza_media_max")),
                    categorias_permitidas=self.aj.decision.get("categorias_permitidas"))
                out = self.redactor.redactar(est)          # el redactor recibe SOLO la estructura mínima
                vid = t.insertar(
                    "INSERT INTO avisos (persona_id, aporte_id, banda, confianza_banda, estructura_json, mensaje, "
                    "origen_mensaje, estado, creado_en) VALUES (?,?,?,?,?,?,?,?,?)",
                    (persona_id, aid, est["nivel_banda"], est["confianza_banda"], json.dumps(est, sort_keys=True),
                     out["mensaje"], out["origen"], "pendiente_revision", ahora()))
                self._audit(t, "sistema", "aviso_generado", f"aviso:{vid}", banda=est["nivel_banda"], origen=out["origen"])
                res.update(aviso_generado=True, aviso_id=vid)
                if est["nivel_banda"] == "prioritario" and self.aj.p("mostrar_rutas_a_persona_si_prioritario") is True:
                    bloque = modulo_rutas.formatear(self.rutas, "prioritario")
                    res.update(mostrar_rutas=bool(bloque), rutas_texto=bloque or None)
                if self.aj.p("mostrar_vista_previa_a_persona") is True:
                    try:
                        res["vista_previa"] = modulo_rutas.insertar(out["mensaje"], self.rutas, est["nivel_banda"])
                    except modulo_rutas.SinRutas:
                        res["vista_previa"] = None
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

    def enviar_audio(self, persona_id: int, datos: bytes) -> dict:
        """Transcribe el audio con el proveedor externo y sigue el MISMO flujo que un texto escrito.
        El audio se procesa en memoria: no se guarda en disco ni en la base de datos."""
        if not self.audio_habilitado():
            raise ErrorServicio("El reconocimiento de audio no está habilitado")
        if not self.consentimiento_activo(persona_id):
            raise SinConsentimiento("Sin consentimiento activo: no se procesa ningún audio")
        if not self.consentimiento_audio_activo(persona_id):
            raise SinConsentimientoAudio("Falta el consentimiento específico para enviar audio")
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
        res = self.enviar_aporte(persona_id, texto)          # mismo clasificador local y mismas reglas
        res["origen"] = "audio"
        return res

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
