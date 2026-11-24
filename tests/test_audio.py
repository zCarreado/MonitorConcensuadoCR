"""Pruebas del reconocimiento de audio (AssemblyAI) con un transporte SIMULADO: no usan red ni clave real."""
import json
import unittest

from app.ajustes import Ajustes
from app.plantillas import crear_entorno
from app.servicio import ErrorServicio, SinConsentimiento, SinConsentimientoAudio
from src.audio.asr_assemblyai import ClienteAssemblyAI, ErrorASR, base_url_region
from src.audio.evaluar_wer import wer
from src.audio.validacion import AudioInvalido, detectar_formato, validar_audio
from src.pendientes import escanear_proyecto, PendienteError
from tests.test_app import Base, SECRETO, TEXTO_ALTO

CLAVE_FALSA = "clave-falsa-de-prueba-123"
WAV = b"RIFF" + (2000).to_bytes(4, "little") + b"WAVE" + b"fmt " + b"\x00" * 1500
AUDIO_UNICO = WAV + b"AUDIO-UNICO-XYZ"


class FakeAssemblyAI:
    """Imita los endpoints de AssemblyAI y registra las llamadas."""

    def __init__(self, texto="texto reconocido", estados=("processing", "completed"), upload_status=200,
                 delete_status=200, error_msg=None, duracion=3.2):
        self.llamadas, self.estados, self.texto = [], list(estados), texto
        self.upload_status, self.delete_status, self.error_msg, self.duracion = upload_status, delete_status, error_msg, duracion

    def solicitar(self, metodo, url, headers, cuerpo=None, timeout=60):
        self.llamadas.append((metodo, url, dict(headers), cuerpo))
        ruta = url.split(".com", 1)[1]
        if metodo == "POST" and ruta == "/v2/upload":
            return self.upload_status, ({"upload_url": "https://cdn.fake/abc"} if self.upload_status == 200 else {"error": "x"})
        if metodo == "POST" and ruta == "/v2/transcript":
            return 200, {"id": "tr-123", "status": "queued"}
        if metodo == "GET" and ruta == "/v2/transcript/tr-123":
            est = self.estados.pop(0) if len(self.estados) > 1 else self.estados[0]
            if est == "completed":
                return 200, {"id": "tr-123", "status": "completed", "text": self.texto,
                             "audio_duration": self.duracion, "language_code": "es"}
            if est == "error":
                return 200, {"id": "tr-123", "status": "error", "error": self.error_msg or "fallo"}
            return 200, {"id": "tr-123", "status": est}
        if metodo == "DELETE" and ruta == "/v2/transcript/tr-123":
            return self.delete_status, {"id": "tr-123", "status": "completed"}
        return 404, {"error": "no existe"}

    def metodos(self):
        return [(m, u.split(".com", 1)[1]) for m, u, *_ in self.llamadas]


def cliente(fake, **kw):
    return ClienteAssemblyAI(CLAVE_FALSA, transporte=fake, dormir=lambda s: None, **kw)


class TestCliente(unittest.TestCase):
    def test_flujo_correcto_y_borrado(self):
        f = FakeAssemblyAI(texto="hola mundo")
        r = cliente(f).transcribir(AUDIO_UNICO)
        self.assertEqual(r["texto"], "hola mundo")
        self.assertTrue(r["eliminado_proveedor"])
        ms = f.metodos()
        self.assertEqual(ms[0], ("POST", "/v2/upload"))
        self.assertEqual(ms[1], ("POST", "/v2/transcript"))
        self.assertEqual(ms[-1], ("DELETE", "/v2/transcript/tr-123"))
        self.assertEqual(f.llamadas[0][3], AUDIO_UNICO)                      # bytes crudos en la carga
        self.assertEqual(f.llamadas[0][2]["authorization"], CLAVE_FALSA)     # sin prefijo Bearer
        self.assertEqual(f.llamadas[0][2]["content-type"], "application/octet-stream")
        cuerpo = json.loads(f.llamadas[1][3])
        self.assertEqual(cuerpo["language_code"], "es")
        self.assertEqual(cuerpo["speech_models"], ["universal-3-5-pro", "universal-2"])
        self.assertEqual(cuerpo["audio_url"], "https://cdn.fake/abc")

    def test_sondea_hasta_completar(self):
        f = FakeAssemblyAI(estados=("queued", "processing", "completed"))
        cliente(f).transcribir(AUDIO_UNICO)
        self.assertEqual(sum(1 for m, _ in f.metodos() if m == "GET"), 3)

    def test_error_del_proveedor_borra_igual(self):
        f = FakeAssemblyAI(estados=("error",), error_msg="Transcoding failed")
        with self.assertRaises(ErrorASR) as cm:
            cliente(f).transcribir(AUDIO_UNICO)
        self.assertIn("Transcoding failed", str(cm.exception))
        self.assertEqual(f.metodos()[-1][0], "DELETE")

    def test_tiempo_agotado_borra(self):
        f = FakeAssemblyAI(estados=("processing",))
        reloj = iter([0, 1, 2, 999, 999, 999])
        c = ClienteAssemblyAI(CLAVE_FALSA, transporte=f, dormir=lambda s: None, reloj=lambda: next(reloj), espera_max_s=10)
        with self.assertRaises(ErrorASR) as cm:
            c.transcribir(AUDIO_UNICO)
        self.assertIn("tiempo de espera", str(cm.exception))
        self.assertEqual(f.metodos()[-1][0], "DELETE")

    def test_borrado_fallido_se_informa(self):
        r = cliente(FakeAssemblyAI(delete_status=500)).transcribir(AUDIO_UNICO)
        self.assertFalse(r["eliminado_proveedor"])

    def test_sin_borrado_si_se_desactiva(self):
        f = FakeAssemblyAI()
        r = cliente(f, eliminar=False).transcribir(AUDIO_UNICO)
        self.assertIsNone(r["eliminado_proveedor"])
        self.assertNotIn("DELETE", [m for m, _ in f.metodos()])

    def test_errores_http_sin_filtrar_la_clave(self):
        for status, frag in [(401, "credenciales"), (429, "límite"), (503, "no está disponible")]:
            with self.assertRaises(ErrorASR) as cm:
                cliente(FakeAssemblyAI(upload_status=status)).transcribir(AUDIO_UNICO)
            self.assertIn(frag, str(cm.exception))
            self.assertNotIn(CLAVE_FALSA, str(cm.exception))

    def test_fallo_de_carga_no_intenta_borrar(self):
        f = FakeAssemblyAI(upload_status=500)
        with self.assertRaises(ErrorASR):
            cliente(f).transcribir(AUDIO_UNICO)
        self.assertEqual(f.metodos(), [("POST", "/v2/upload")])             # no hay id que borrar

    def test_regiones_y_clave(self):
        self.assertEqual(base_url_region("us"), "https://api.assemblyai.com")
        self.assertEqual(base_url_region("EU"), "https://api.eu.assemblyai.com")
        with self.assertRaises(ValueError):
            base_url_region("co")
        with self.assertRaises(ValueError):
            ClienteAssemblyAI("")


class TestValidacionYWER(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(validar_audio(WAV, 10 ** 6), "wav")
        self.assertEqual(detectar_formato(b"ID3\x03" + b"\x00" * 12), "mp3")
        self.assertEqual(detectar_formato(b"OggS" + b"\x00" * 12), "ogg")
        self.assertEqual(detectar_formato(b"fLaC" + b"\x00" * 12), "flac")
        self.assertEqual(detectar_formato(b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 4), "m4a/mp4")
        self.assertEqual(detectar_formato(bytes([0x1A, 0x45, 0xDF, 0xA3]) + b"\x00" * 12), "webm")
        self.assertIsNone(detectar_formato(b"%PDF-1.7" + b"\x00" * 8))

    def test_rechazos(self):
        with self.assertRaises(AudioInvalido):
            validar_audio(b"RIFF", 10 ** 6)                                  # muy corto
        with self.assertRaises(AudioInvalido):
            validar_audio(WAV, 100)                                          # demasiado grande
        with self.assertRaises(AudioInvalido):
            validar_audio(b"%PDF-1.7" + b"\x00" * 2000, 10 ** 6)             # no es audio

    def test_wer(self):
        r = wer("Hola, ¿cómo estás hoy?", "hola como estas hoy")
        self.assertEqual(r["palabras_ref"], 4)
        self.assertEqual(r["sustituciones"], 2)                              # cómo/como, estás/estas
        self.assertAlmostEqual(r["wer"], 0.5)
        self.assertEqual(wer("uno dos tres", "uno dos tres")["wer"], 0.0)
        self.assertEqual(wer("uno dos tres", "")["borrados"], 3)
        self.assertEqual(wer("uno", "uno dos")["inserciones"], 1)


class TestServicioAudio(Base):
    def armar_audio(self, fake=None, habilitado=True, **kw):
        sv = self.armar(**kw)
        sv.aj.audio = {**sv.aj.audio, "habilitado": habilitado}
        self.fake = fake or FakeAssemblyAI(texto=TEXTO_ALTO)
        sv.asr = cliente(self.fake) if habilitado else None
        return sv

    def _persona(self, sv, con_audio=True):
        pid, _ = sv.registrar_persona("v")
        if con_audio:
            sv.aceptar_consentimiento_audio(pid, "audio-v-test")
        return pid

    def test_flujo_de_audio_llega_al_mismo_pipeline(self):
        sv = self.armar_audio()
        pid = self._persona(sv)
        r = sv.enviar_audio(pid, AUDIO_UNICO)
        self.assertEqual(r["origen"], "audio")
        self.assertTrue(r["aviso_generado"])                                 # la transcripción se clasificó
        self.assertEqual(self.fake.metodos()[-1][0], "DELETE")              # y se borró en el proveedor
        # el audio no se guarda y el texto transcrito solo está cifrado
        datos_db = self.dbpath.read_bytes()
        self.assertNotIn(b"AUDIO-UNICO-XYZ", datos_db)
        self.assertNotIn(SECRETO.encode(), datos_db)
        with sv.db.tx() as t:
            aud = json.dumps(t.todos("SELECT * FROM auditoria"))
        self.assertIn("asr_ok", aud)
        self.assertNotIn(SECRETO, aud)
        self.assertNotIn("borrado_pendiente", aud)

    def test_requiere_ambos_consentimientos(self):
        sv = self.armar_audio()
        pid = self._persona(sv, con_audio=False)
        with self.assertRaises(SinConsentimientoAudio):
            sv.enviar_audio(pid, AUDIO_UNICO)
        self.assertEqual(self.fake.llamadas, [])                              # no se contactó al proveedor
        sv.aceptar_consentimiento_audio(pid, "v")
        sv.revocar(pid)
        with self.assertRaises(SinConsentimiento):
            sv.enviar_audio(pid, AUDIO_UNICO)
        with sv.db.tx() as t:
            self.assertIsNotNone(t.uno("SELECT revocado_en FROM consentimientos_audio")["revocado_en"])

    def test_deshabilitado_por_defecto(self):
        sv = self.armar()
        self.assertFalse(sv.audio_habilitado())
        pid, _ = sv.registrar_persona("v")
        with self.assertRaises(ErrorServicio):
            sv.enviar_audio(pid, AUDIO_UNICO)
        sv2 = self.armar_audio(habilitado=False)
        with self.assertRaises(ErrorServicio):
            sv2.enviar_audio(self._persona(sv2, con_audio=False), AUDIO_UNICO)

    def test_validacion_antes_de_enviar_al_proveedor(self):
        sv = self.armar_audio()
        pid = self._persona(sv)
        with self.assertRaises(ErrorServicio):
            sv.enviar_audio(pid, b"%PDF-1.7" + b"\x00" * 3000)
        with self.assertRaises(ErrorServicio):
            sv.enviar_audio(pid, WAV + b"\x00" * sv.max_bytes_audio())
        self.assertEqual(self.fake.llamadas, [])

    def test_fallos(self):
        sv = self.armar_audio(FakeAssemblyAI(estados=("error",)))
        pid = self._persona(sv)
        with self.assertRaises(ErrorServicio) as cm:
            sv.enviar_audio(pid, AUDIO_UNICO)
        self.assertIn("escribe el texto", str(cm.exception))
        sv = self.armar_audio(FakeAssemblyAI(texto=""))
        with self.assertRaises(ErrorServicio) as cm:
            sv.enviar_audio(self._persona(sv), AUDIO_UNICO)
        self.assertIn("No se detectó voz", str(cm.exception))
        sv = self.armar_audio(FakeAssemblyAI(texto="algo", duracion=99999))
        with self.assertRaises(ErrorServicio) as cm:
            sv.enviar_audio(self._persona(sv), AUDIO_UNICO)
        self.assertIn("duración máxima", str(cm.exception))

    def test_borrado_fallido_queda_auditado_para_reintento(self):
        sv = self.armar_audio(FakeAssemblyAI(texto=TEXTO_ALTO, delete_status=500))
        sv.enviar_audio(self._persona(sv), AUDIO_UNICO)
        with sv.db.tx() as t:
            fila = t.uno("SELECT detalle FROM auditoria WHERE accion='asr_borrado_pendiente'")
        self.assertIn("tr-123", fila["detalle"])


class TestConfigAudio(unittest.TestCase):
    def test_deshabilitado_no_exige_nada_de_audio(self):
        self.assertFalse(Ajustes(modo_demo=True).audio_habilitado)
        res = escanear_proyecto()
        self.assertNotIn("config/audio.json", res)
        self.assertNotIn("config/consentimiento_audio_v1.md", res)

    def test_habilitado_exige_completar_y_clave(self):
        aj = Ajustes(modo_demo=False)
        aj.audio = {**aj.audio, "habilitado": True}
        aj.api_key_asr = ""
        with self.assertRaises(PendienteError) as cm:
            aj.validar_arranque()
        msg = str(cm.exception)
        for esperado in ["region_proveedor", "contrato_proveedor_firmado", "ASSEMBLYAI_API_KEY", "consentimiento_audio"]:
            self.assertIn(esperado, msg)
        with self.assertRaises(PendienteError):
            aj.a("region_proveedor")

    def test_demo_usa_valores_de_juguete(self):
        aj = Ajustes(modo_demo=True)
        self.assertEqual(aj.a("region_proveedor"), "us")
        self.assertEqual(aj.a("duracion_max_segundos"), 120)

    def test_plantillas(self):
        env = crear_entorno()
        base = dict(demo=False, csrf="c", confianza=[], max_mb=25, texto_consentimiento_audio="<b>t</b>")
        h = env.get_template("aportar.html").render(audio=True, audio_consentido=False, **base)
        self.assertIn('enctype="multipart/form-data"', h)
        self.assertIn('name="archivo"', h)
        self.assertIn('name="acepto_audio"', h)                              # consentimiento en la misma pantalla
        self.assertIn("&lt;b&gt;", h)                                        # autoescape
        h = env.get_template("aportar.html").render(audio=True, audio_consentido=True, **base)
        self.assertIn('name="archivo"', h)
        self.assertNotIn('name="acepto_audio"', h)                           # ya consintió
        h = env.get_template("aportar.html").render(audio=False, audio_consentido=False, **base)
        self.assertNotIn('name="archivo"', h)                                # audio deshabilitado: solo texto
        self.assertIn('name="texto"', h)


class TestPantallaUnica(TestServicioAudio):
    """sv.enviar: el punto de entrada de la pantalla donde se envía el texto o el audio."""

    def test_solo_texto_no_toca_al_proveedor(self):
        sv = self.armar_audio()
        pid = self._persona(sv, con_audio=False)
        r = sv.enviar(pid, texto=TEXTO_ALTO)
        self.assertTrue(r["aviso_generado"])
        self.assertEqual(self.fake.llamadas, [])

    def test_texto_y_audio_a_la_vez_se_rechaza(self):
        sv = self.armar_audio()
        pid = self._persona(sv)
        with self.assertRaises(ErrorServicio):
            sv.enviar(pid, texto="hola", audio=AUDIO_UNICO)
        self.assertEqual(self.fake.llamadas, [])

    def test_vacio_se_rechaza(self):
        sv = self.armar_audio()
        pid = self._persona(sv)
        for kw in [{}, {"texto": "   "}, {"audio": b""}]:
            with self.assertRaises(ErrorServicio):
                sv.enviar(pid, **kw)

    def test_audio_sin_aceptar_el_consentimiento(self):
        sv = self.armar_audio()
        pid = self._persona(sv, con_audio=False)
        with self.assertRaises(SinConsentimientoAudio):
            sv.enviar(pid, audio=AUDIO_UNICO)
        self.assertEqual(self.fake.llamadas, [])
        self.assertFalse(sv.consentimiento_audio_activo(pid))

    def test_aceptar_en_la_misma_pantalla_y_enviar(self):
        sv = self.armar_audio()
        pid = self._persona(sv, con_audio=False)
        r = sv.enviar(pid, audio=AUDIO_UNICO, acepto_audio=True)
        self.assertEqual(r["origen"], "audio")
        self.assertTrue(r["aviso_generado"])
        self.assertTrue(sv.consentimiento_audio_activo(pid))
        sv.enviar(pid, audio=AUDIO_UNICO)                                     # la segunda vez ya no pide aceptar
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM consentimientos_audio")["n"], 1)

    def test_audio_deshabilitado(self):
        sv = self.armar_audio(habilitado=False)
        pid = self._persona(sv, con_audio=False)
        with self.assertRaises(ErrorServicio):
            sv.enviar(pid, audio=AUDIO_UNICO, acepto_audio=True)
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM consentimientos_audio")["n"], 0)


if __name__ == "__main__":
    unittest.main()
