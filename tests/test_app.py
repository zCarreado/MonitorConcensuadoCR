"""Pruebas de la fase 4 (lógica de la app, seguridad, plantillas). No requieren FastAPI ni GPU."""
import json
import tempfile
import time
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
from cryptography.fernet import Fernet
from sklearn.linear_model import LogisticRegression

from app import reglas
from app.ajustes import Ajustes
from app.clasificador_local import ClasificadorLocal
from app.db import BaseDatos
from app.envio import EnviadorDemo, crear_enviador
from app.fabrica import RUTAS_DEMO
from app.plantillas import crear_entorno
from app.seguridad import Cripto, Sesiones, hash_secreto, verificar_secreto
from app.servicio import (CredencialesInvalidas, ErrorServicio, NoPermitido, Servicio, SinConsentimiento, _detalle)
from app.preparar_demo import marcar_modelo_demo, modelo_demo_actualizado
from src import config as C
from src.baseline_tfidf import construir_vectorizador
from src.make_synthetic import EJEMPLO_RIESGO_ALTO_ALTERNATIVO, EJEMPLOS_DEMO, generar
from src.pendientes import PendienteError
from src.redactor.generar import Redactor

warnings.filterwarnings("ignore")
SECRETO = "zz_secreto_unico_xyz"
TEXTO_ALTO = f"{EJEMPLOS_DEMO[3]} {SECRETO}"
TEXTO_BAJO = f"{EJEMPLOS_DEMO[0]} {SECRETO}"


def entrenar_modelo_juguete(dir_modelo: Path):
    df = generar(n_autores=250)
    vec = construir_vectorizador()
    X = vec.fit_transform(df["texto"])
    clf = LogisticRegression(C=10, class_weight="balanced", max_iter=3000).fit(X, df["nivel"])
    dir_modelo.mkdir(parents=True, exist_ok=True)
    joblib.dump({"vec": vec, "clf": clf, "clases": C.CLASES}, dir_modelo / "modelo.joblib")


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        entrenar_modelo_juguete(cls.tmp / "baseline")
        cls.clf = ClasificadorLocal(cls.tmp / "baseline")

    def armar(self, **politicas):
        aj = Ajustes(modo_demo=True)
        aj.politicas = {**aj.politicas, **politicas}
        self.dbpath = Path(tempfile.mkdtemp()) / "t.db"
        db = BaseDatos(f"sqlite:///{self.dbpath}")
        db.crear_esquema()
        self.cripto = Cripto([Fernet.generate_key().decode()])
        self.sv = Servicio(db, self.cripto, self.clf, Redactor(backend="respaldo", demo=True), aj, RUTAS_DEMO, EnviadorDemo())
        return self.sv


class TestSeguridad(unittest.TestCase):
    def test_cripto(self):
        k1, k2 = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        c = Cripto([k1])
        tok = c.cifrar("hola ñandú")
        self.assertNotIn("hola", tok)
        self.assertEqual(c.descifrar(tok), "hola ñandú")
        with self.assertRaises(ValueError):
            Cripto([k2]).descifrar(tok)
        self.assertEqual(Cripto([k2, k1]).descifrar(tok), "hola ñandú")     # rotación de claves

    def test_hash(self):
        h = hash_secreto("clave-larga-123")
        self.assertTrue(verificar_secreto("clave-larga-123", h))
        self.assertFalse(verificar_secreto("otra", h))
        self.assertFalse(verificar_secreto("x", "basura"))

    def test_sesiones_y_csrf(self):
        s = Sesiones("una-clave-de-sesion-larga-123", max_edad=60)
        tok = s.firmar({"tipo": "persona", "id": 3, "nonce": "n1"})
        self.assertEqual(s.leer(tok)["id"], 3)
        self.assertIsNone(s.leer(tok + "x"))
        self.assertTrue(s.verificar_csrf("n1", s.csrf("n1")))
        self.assertFalse(s.verificar_csrf("n2", s.csrf("n1")))
        s.max_edad = -1
        self.assertIsNone(s.leer(tok))                                       # expirada
        with self.assertRaises(ValueError):
            Sesiones("corta")


class TestAjustes(unittest.TestCase):
    def test_sin_demo_no_arranca(self):
        aj = Ajustes(modo_demo=False)
        with self.assertRaises(PendienteError) as cm:
            aj.validar_arranque()
        self.assertIn("valores ficticios", str(cm.exception))
        self.assertTrue(aj.politicas["_solo_demostracion"])

    def test_demo_usa_valores_de_juguete(self):
        aj = Ajustes(modo_demo=True)
        self.assertEqual(aj.d("umbral_prioritario"), 0.5)
        self.assertEqual(aj.p("canal_envio"), "demo")

    def test_canal_real_pendiente(self):
        with self.assertRaises(PendienteError):
            crear_enviador("sms")
        self.assertIsInstance(crear_enviador("demo"), EnviadorDemo)


class TestModeloDemo(unittest.TestCase):
    def test_detecta_modelo_faltante_y_marca_modelo_vigente(self):
        with tempfile.TemporaryDirectory() as tmp:
            modelo = Path(tmp) / "modelo.joblib"
            self.assertFalse(modelo_demo_actualizado(tmp))
            modelo.write_bytes(b"modelo de prueba")
            self.assertFalse(modelo_demo_actualizado(tmp))
            marcar_modelo_demo(tmp)
            self.assertTrue(modelo_demo_actualizado(tmp))
            modelo.write_bytes(b"modelo reemplazado")
            self.assertFalse(modelo_demo_actualizado(tmp))


class TestReglas(unittest.TestCase):
    def test_decidir(self):
        c = {"p_alto": 0.9, "p_algo": 0.95}
        self.assertEqual(reglas.decidir(c, 0.5)["banda"], "prioritario")
        self.assertIsNone(reglas.decidir({"p_alto": 0.1, "p_algo": 0.4}, 0.5, None))
        self.assertEqual(reglas.decidir({"p_alto": 0.1, "p_algo": 0.4}, 0.5, 0.3)["banda"], "atencion")
        self.assertEqual(reglas.banda_confianza(0.5, 0.6, 0.85), "baja")
        self.assertEqual(reglas.banda_confianza(0.9, 0.6, 0.85), "alta")


class TestClasificador(Base):
    def test_clasifica(self):
        a, b = self.clf.clasificar(TEXTO_ALTO), self.clf.clasificar(TEXTO_BAJO)
        alternativo = self.clf.clasificar(EJEMPLO_RIESGO_ALTO_ALTERNATIVO)
        self.assertAlmostEqual(sum(a["probs"]), 1.0, places=6)
        self.assertGreater(a["p_alto"], 0.5)
        self.assertLess(b["p_alto"], 0.5)
        self.assertGreater(alternativo["p_alto"], 0.5)

    def test_ejemplos_sinteticos_legibles_y_sin_duplicados(self):
        df = generar(n_autores=40)
        self.assertEqual(set(df["nivel"]), set(C.CLASES))
        self.assertEqual(df["fuente"].unique().tolist(), ["ejemplo_sintetico"])
        self.assertFalse(df["texto"].str.contains(r"ruido_|senal_", regex=True).any())
        self.assertFalse(df["texto"].duplicated().any())

    def test_falta_modelo(self):
        with self.assertRaises(FileNotFoundError):
            ClasificadorLocal(self.tmp / "no_existe")


class TestFlujo(Base):
    def test_flujo_completo(self):
        sv = self.armar()
        pid, codigo = sv.registrar_persona("v-test")
        self.assertEqual(sv.iniciar_sesion_persona(codigo), pid)
        with self.assertRaises(CredencialesInvalidas):
            sv.iniciar_sesion_persona(f"{pid}-incorrecto")
        with self.assertRaises(CredencialesInvalidas):
            sv.iniciar_sesion_persona("basura")

        sv.agregar_persona_confianza(pid, "Persona de prueba", "contacto@prueba.test")
        # texto sin riesgo: no hay aviso
        r0 = sv.enviar_aporte(pid, TEXTO_BAJO)
        self.assertFalse(r0["aviso_generado"])
        # texto de riesgo: aviso pendiente, rutas visibles de inmediato, vista previa
        r1 = sv.enviar_aporte(pid, TEXTO_ALTO)
        self.assertTrue(r1["aviso_generado"])
        self.assertTrue(r1["mostrar_rutas"])
        self.assertIn("000-DEMO", r1["rutas_texto"])
        self.assertIn("000-DEMO", r1["vista_previa"])

        # privacidad: ni el texto en claro en la base, ni en estructuras, mensajes o auditoría
        self.assertNotIn(SECRETO.encode(), self.dbpath.read_bytes())
        av = sv.detalle_aviso(r1["aviso_id"])
        self.assertEqual(set(av["estructura"]), {"nivel_banda", "categoria_general", "confianza_banda", "destinatario_rol", "canal"})
        with sv.db.tx() as t:
            ap = t.uno("SELECT texto_cif FROM aportes ORDER BY id DESC")
            self.assertEqual(self.cripto.descifrar(ap["texto_cif"]), TEXTO_ALTO)

        # revisión: política por defecto NO permite ver el texto original
        rid = sv.crear_revisor("revisora", "clave-larga-de-prueba")
        with self.assertRaises(NoPermitido):
            sv.ver_texto_original(r1["aviso_id"], rid)
        self.assertEqual(len(sv.listar_avisos()), 1)
        with self.assertRaises(ErrorServicio):
            sv.editar_mensaje(r1["aviso_id"], rid, "llama al 3001234567 ya {{RUTAS}} " + "x" * 40)   # dígitos
        self.assertEqual(sv.decidir_aviso(r1["aviso_id"], rid, aprobar=True), "enviado")
        with self.assertRaises(ErrorServicio):
            sv.decidir_aviso(r1["aviso_id"], rid, aprobar=True)                                      # ya decidido
        with sv.db.tx() as t:
            envio = t.uno("SELECT * FROM envios")
            self.assertEqual(envio["estado"], "simulado")
            self.assertIn("000-DEMO", envio["mensaje"])
            auditoria = json.dumps(t.todos("SELECT * FROM auditoria"))
        self.assertNotIn(SECRETO, auditoria)
        for accion in ["consentimiento_aceptado", "aporte_clasificado", "aviso_generado", "aviso_aprobado"]:
            self.assertIn(accion, auditoria)

        # revocación: se borra todo lo de la persona y queda un registro mínimo
        cuenta = sv.revocar(pid)
        self.assertEqual(cuenta["aportes"], 2)
        with sv.db.tx() as t:
            for tabla in ["aportes", "predicciones", "avisos", "envios", "personas_confianza"]:
                self.assertEqual(t.uno(f"SELECT COUNT(*) AS n FROM {tabla}")["n"], 0, tabla)
            self.assertEqual(t.uno("SELECT activa, codigo_hash FROM personas")["activa"], 0)
            self.assertIsNotNone(t.uno("SELECT revocado_en FROM consentimientos")["revocado_en"])
            self.assertIn("consentimiento_revocado", json.dumps(t.todos("SELECT accion FROM auditoria")))
        with self.assertRaises(SinConsentimiento):
            sv.enviar_aporte(pid, TEXTO_ALTO)
        with self.assertRaises(CredencialesInvalidas):
            sv.iniciar_sesion_persona(codigo)
        self.assertNotIn(SECRETO.encode(), self.dbpath.read_bytes())

    def test_sin_destinatario(self):
        sv = self.armar()
        pid, _ = sv.registrar_persona("v")
        r = sv.enviar_aporte(pid, TEXTO_ALTO)
        rid = sv.crear_revisor("rev", "clave-larga-de-prueba")
        self.assertEqual(sv.decidir_aviso(r["aviso_id"], rid, True), "aprobado_sin_destinatario")

    def test_rechazar(self):
        sv = self.armar()
        pid, _ = sv.registrar_persona("v")
        r = sv.enviar_aporte(pid, TEXTO_ALTO)
        self.assertEqual(sv.decidir_aviso(r["aviso_id"], None, False), "rechazado")

    def test_politica_permite_ver_texto_y_queda_auditado(self):
        sv = self.armar(revisor_ve_texto_original=True)
        pid, _ = sv.registrar_persona("v")
        r = sv.enviar_aporte(pid, TEXTO_ALTO)
        rid = sv.crear_revisor("rev", "clave-larga-de-prueba")
        self.assertEqual(sv.ver_texto_original(r["aviso_id"], rid), TEXTO_ALTO)
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM auditoria WHERE accion='ver_texto_original'")["n"], 1)

    def test_revision_no_obligatoria_envia_directo(self):
        sv = self.armar()
        sv.aj.decision = {**sv.aj.decision, "revision_humana_obligatoria": False}
        pid, _ = sv.registrar_persona("v")
        sv.agregar_persona_confianza(pid, "Alguien", "a@b.test")
        r = sv.enviar_aporte(pid, TEXTO_ALTO)
        self.assertEqual(sv.detalle_aviso(r["aviso_id"])["estado"], "enviado")

    def test_sin_rutas_no_se_envia(self):
        sv = self.armar()
        sv.rutas = []
        pid, _ = sv.registrar_persona("v")
        r = sv.enviar_aporte(pid, TEXTO_ALTO)
        self.assertFalse(r["mostrar_rutas"])
        self.assertIsNone(r["vista_previa"])
        rid = sv.crear_revisor("rev", "clave-larga-de-prueba")
        with self.assertRaises(ErrorServicio):
            sv.decidir_aviso(r["aviso_id"], rid, True)

    def test_limites(self):
        sv = self.armar()
        pid, _ = sv.registrar_persona("v")
        with self.assertRaises(ErrorServicio):
            sv.enviar_aporte(pid, "   ")
        with self.assertRaises(ErrorServicio):
            sv.enviar_aporte(pid, "x" * 60000)
        for i in range(3):
            sv.agregar_persona_confianza(pid, f"P{i}", f"c{i}@x.test")
        with self.assertRaises(ErrorServicio):
            sv.agregar_persona_confianza(pid, "Extra", "e@x.test")           # máximo (demo: 3)
        with self.assertRaises(ErrorServicio):
            sv.crear_revisor("corta", "123")

    def test_login_revisor(self):
        sv = self.armar()
        rid = sv.crear_revisor("rev", "clave-larga-de-prueba")
        self.assertEqual(sv.autenticar_revisor("rev", "clave-larga-de-prueba"), rid)
        with self.assertRaises(CredencialesInvalidas):
            sv.autenticar_revisor("rev", "mala")
        with self.assertRaises(CredencialesInvalidas):
            sv.autenticar_revisor("nadie", "clave-larga-de-prueba")

    def test_retencion(self):
        sv = self.armar()
        pid, _ = sv.registrar_persona("v")
        sv.enviar_aporte(pid, TEXTO_ALTO)
        viejo = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat(timespec="seconds")
        with sv.db.tx() as t:
            t.ejecutar("UPDATE aportes SET creado_en=?", (viejo,))
            t.ejecutar("UPDATE avisos SET creado_en=?", (viejo,))
        res = sv.purgar_vencidos()
        self.assertEqual(res, {"aportes": 1, "avisos": 1})
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM aportes")["n"], 0)

    def test_auditoria_rechaza_texto_libre(self):
        with self.assertRaises(ValueError):
            _detalle({"nota": "texto libre con espacios y signos, ¡no permitido!"})
        with self.assertRaises(ValueError):
            _detalle({"x": "a" * 50})
        self.assertIn("banda", _detalle({"banda": "prioritario", "n": 3, "ok": True}))


class TestPlantillas(unittest.TestCase):
    def test_todas_renderizan(self):
        env = crear_entorno()
        res = {"aviso_generado": True, "mostrar_rutas": True, "rutas_texto": "- X: 000", "vista_previa": "<script>alert(1)</script>"}
        aviso = {"id": 1, "estado": "pendiente_revision", "origen_mensaje": "respaldo", "mensaje": "m {{RUTAS}}",
                 "mensaje_final": "m final", "rutas_ok": True, "estructura": {"nivel_banda": "prioritario"}}
        casos = {
            "inicio.html": {}, "consentimiento.html": {"texto": "# T", "error": "e"},
            "codigo.html": {"codigo": "1-abc"}, "acceso.html": {"error": "e"},
            "aportar.html": {"csrf": "c", "confianza": [{"nombre": "N"}], "error": "e"},
            "resultado.html": {"res": res}, "revocado.html": {"cuenta": {"aportes": 1, "avisos": 1}},
            "revision_login.html": {}, "revision_lista.html": {"avisos": [{"id": 1, "banda": "prioritario", "confianza_banda": "alta", "origen_mensaje": "r", "creado_en": "t"}]},
            "revision_detalle.html": {"a": aviso, "csrf": "c", "puede_ver_texto": True, "texto": "t"},
            "error.html": {"mensaje": "m"},
        }
        for nombre, ctx in casos.items():
            html = env.get_template(nombre).render(demo=True, **ctx)
            self.assertIn("MODO DEMOSTRACIÓN", html, nombre)
        html = env.get_template("resultado.html").render(demo=False, res=res)
        self.assertNotIn("<script>alert(1)</script>", html)                  # autoescape activo
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
