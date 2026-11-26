"""Pruebas del análisis de chats exportados (WhatsApp / Telegram), con datos sintéticos y proveedor simulado."""
import io
import json
import unittest
import zipfile

from app.plantillas import crear_entorno
from app.servicio import ErrorServicio, SinConsentimiento, SinConsentimientoChat
from src.chat.cargar import cargar_exportacion
from src.chat.modelos import ErrorExportacion, normalizar_nombre
from src.chat.paquete import Paquete
from src.chat.telegram import analizar_telegram
from src.chat.whatsapp import analizar_whatsapp
from tests import test_audio as ta
from tests.test_app import Base, SECRETO

ALTO = "Pienso hacerme daño hoy y temo no poder mantenerme a salvo. Necesito que alguien de confianza me acompañe y me ayude ahora."
BAJO = "Hoy estoy tranquila y tengo planes de salir con mis amistades; me siento bien."
OPUS_A = b"OggS" + b"\x00" * 1200 + b"AUD-PROPIO"
OPUS_B = b"OggS" + b"\x00" * 1200 + b"AUD-OTRA-PERSONA"


def hacer_zip(archivos: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nombre, datos in archivos.items():
            z.writestr(nombre, datos)
    return b.getvalue()


def chat_android(propio_audio="PTT-20240312-WA0001.opus", otro_audio="PTT-20240312-WA0002.opus"):
    return "\n".join([
        "12/3/24, 14:30 - Los mensajes y las llamadas están cifrados de extremo a extremo. Más información",
        f"12/3/24, 14:31 - Ana Demo: {BAJO}",
        f"12/3/24, 14:32 - Luis Demo: {ALTO}",
        f"12/3/24, 14:33 - Ana Demo: {propio_audio} (archivo adjunto)",
        f"12/3/24, 14:34 - Luis Demo: {otro_audio} (archivo adjunto)",
        f"12/3/24, 14:35 - Ana Demo: Hoy voy a leer un libro y descansar. NOGUARDAR_xyz",
        "segunda línea del mismo mensaje",
    ])


class TestWhatsApp(unittest.TestCase):
    def test_android_variantes(self):
        txt = "\n".join([
            "12/3/24, 14:30 - Mensaje del sistema sin autor",
            "12/03/2024, 2:31 p. m. - Ana Demo: hola uno",
            "continúa en otra línea",
            "29.01.18, 23:33 - Luis Demo: hola dos <Se editó este mensaje>",
            "12/3/24, 14:40 - Ana Demo: IMG-20240312-WA0003.jpg (archivo adjunto)",
            "12/3/24, 14:41 - Ana Demo: <Multimedia omitido>",
            "12/3/24, 14:42 - Ana Demo: audio omitido",
            "12/3/24, 14:43 - Ana Demo: Se eliminó este mensaje",
            "12/3/24, 14:44 - Ana Demo: PTT-20240312-WA0009.opus (archivo adjunto)",
        ])
        m = analizar_whatsapp(txt)
        self.assertEqual([x.autor for x in m], ["Ana Demo", "Luis Demo"] + ["Ana Demo"] * 5)
        self.assertEqual(m[0].texto, "hola uno\ncontinúa en otra línea")
        self.assertEqual(m[1].texto, "hola dos")                       # sin el marcador de edición
        self.assertEqual((m[2].texto, m[2].audio, m[2].omitido), ("", None, None))      # imagen: ignorada
        self.assertEqual(m[3].omitido, "multimedia")
        self.assertEqual(m[4].omitido, "audio")
        self.assertEqual(m[5].texto, "")                               # eliminado
        self.assertEqual(m[6].audio, "PTT-20240312-WA0009.opus")

    def test_ios_con_caracteres_invisibles(self):
        txt = ("\u200e[12/3/24, 14:35:10] Ana Demo: ruido_001 hola\n"
               "[12/3/24, 2:36:11\u202fp.\u202fm.] Ana Demo: \u200e<adjunto: 00000012-AUDIO-2024-03-12-14-36-11.opus>\n"
               "[12/3/24, 14:37:00] Luis Demo: ruido_002\n")
        m = analizar_whatsapp(txt)
        self.assertEqual(len(m), 3)
        self.assertEqual(m[0].texto, "ruido_001 hola")
        self.assertEqual(m[1].audio, "00000012-AUDIO-2024-03-12-14-36-11.opus")

    def test_no_es_whatsapp(self):
        with self.assertRaises(ErrorExportacion):
            analizar_whatsapp("esto no es un chat\nsolo texto suelto")

    def test_nombres(self):
        self.assertEqual(normalizar_nombre("\u200eAna  DEMO "), normalizar_nombre("ana demo"))


class TestTelegram(unittest.TestCase):
    def test_un_chat(self):
        d = {"messages": [
            {"type": "service", "actor": "Ana Demo", "text": ""},
            {"type": "message", "from": "Ana Demo", "text": "ruido_001"},
            {"type": "message", "from": "Ana Demo", "text": [{"type": "bold", "text": "ruido_002"}, " y más"]},
            {"type": "message", "from": "Ana Demo", "media_type": "voice_message",
             "file": "voice_messages/audio_1.ogg", "text": ""},
            {"type": "message", "from": "Luis Demo", "media_type": "voice_message",
             "file": "(File not included. Change data exporting settings to download.)", "text": ""},
            {"type": "message", "from": None, "text": "cuenta eliminada"},
        ]}
        m = analizar_telegram(json.dumps(d))
        self.assertEqual(len(m), 4)
        self.assertEqual(m[1].texto, "ruido_002 y más")
        self.assertEqual(m[2].audio, "voice_messages/audio_1.ogg")
        self.assertEqual(m[3].omitido, "audio")

    def test_cuenta_completa_y_errores(self):
        d = {"chats": {"list": [{"messages": [{"type": "message", "from": "A", "text": "x"}]},
                                 {"messages": [{"type": "message", "from": "B", "text": "y"}]}]}}
        self.assertEqual(len(analizar_telegram(json.dumps(d))), 2)
        for malo in ["{no es json", json.dumps({"otro": 1}), json.dumps({"messages": []})]:
            with self.assertRaises(ErrorExportacion):
                analizar_telegram(malo)


class TestPaquete(unittest.TestCase):
    def test_zip_whatsapp_y_lectura_de_audio_por_nombre_base(self):
        z = hacer_zip({"Chat de WhatsApp con Luis.txt": chat_android(), "PTT-20240312-WA0001.opus": OPUS_A,
                       "__MACOSX/._x.txt": "basura"})
        exp, paq = cargar_exportacion(z)
        self.assertEqual(exp.origen, "whatsapp")
        self.assertEqual(paq.leer("ptt-20240312-wa0001.OPUS"), OPUS_A)        # sin distinguir mayúsculas
        self.assertIsNone(paq.leer("no-existe.opus"))
        self.assertIsNone(paq.leer("PTT-20240312-WA0001.opus", max_bytes=10))  # supera el tope
        self.assertEqual(len(exp.propios("ana demo")), 3)

    def test_zip_telegram(self):
        d = {"messages": [{"type": "message", "from": "Ana Demo", "text": "hola", "media_type": "voice_message",
                           "file": "voice_messages/a.ogg"}]}
        exp, paq = cargar_exportacion(hacer_zip({"result.json": json.dumps(d), "voice_messages/a.ogg": OPUS_A}))
        self.assertEqual(exp.origen, "telegram")
        self.assertEqual(paq.leer("voice_messages/a.ogg"), OPUS_A)

    def test_txt_y_json_sueltos(self):
        self.assertEqual(cargar_exportacion(chat_android().encode())[0].origen, "whatsapp")
        self.assertEqual(cargar_exportacion(json.dumps({"messages": [{"type": "message", "from": "A", "text": "x"}]}).encode())[0].origen, "telegram")

    def test_protecciones(self):
        with self.assertRaises(ErrorExportacion):
            Paquete(b"PK\x03\x04basura-no-es-un-zip")
        with self.assertRaises(ErrorExportacion):
            Paquete(hacer_zip({f"f{i}.txt": "x" for i in range(10)}), max_miembros=5)
        with self.assertRaises(ErrorExportacion):
            Paquete(hacer_zip({"a.txt": "x" * 5000}), max_descomprimido=1000)
        with self.assertRaises(ErrorExportacion):
            cargar_exportacion(hacer_zip({"foto.jpg": b"\xff\xd8"}))           # sin chat dentro


class ASRStub:
    """Devuelve una transcripción distinta según el audio recibido y registra qué audios se enviaron."""

    def __init__(self, mapa):
        self.mapa, self.llamadas = mapa, []

    def transcribir(self, datos):
        self.llamadas.append(datos)
        texto = next((t for marca, t in self.mapa.items() if marca in datos), "")
        return {"texto": texto, "id": "t-1", "duracion_s": 2.0, "eliminado_proveedor": True}


class TestAnalisisChat(Base):
    def armar_chat(self, asr=None):
        sv = self.armar()
        sv.aj.audio = {**sv.aj.audio, "habilitado": asr is not None}
        sv.asr = asr
        return sv

    def _persona(self, sv):
        pid, _ = sv.registrar_persona("v")
        return pid

    def _volcado(self, sv):
        with sv.db.tx() as t:
            return json.dumps({n: t.todos(f"SELECT * FROM {n}") for n in
                               ["auditoria", "trabajos", "avisos", "predicciones", "envios"]}, default=str)

    def test_solo_se_analizan_los_mensajes_propios(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        # las señales de riesgo están únicamente en los mensajes de la OTRA persona
        tid = sv.iniciar_analisis_chat(pid, chat_android().encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        tr = sv.obtener_trabajo(pid, tid)
        self.assertEqual(tr["estado"], "completado")
        self.assertIsNone(tr["aviso_id"])
        self.assertEqual(tr["marcados"], 0)
        # nada de lo analizado se guardó: ni los mensajes ajenos, ni los propios no marcados, ni nombres
        dump = self._volcado(sv) + self.dbpath.read_bytes().decode("latin-1")
        for prohibido in ["Luis Demo", ALTO, "NOGUARDAR_xyz", BAJO]:
            self.assertNotIn(prohibido, dump)
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM aportes")["n"], 0)

    def test_aviso_y_solo_se_guardan_los_fragmentos_marcados(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        txt = chat_android().replace("Hoy voy a leer un libro y descansar. NOGUARDAR_xyz", f"{ALTO} SOLOESTE_abc")
        tid = sv.iniciar_analisis_chat(pid, txt.encode(), "ana demo", acepto_chat=True, en_segundo_plano=False)
        tr = sv.obtener_trabajo(pid, tid)
        self.assertGreaterEqual(tr["marcados"], 1)
        self.assertIsNotNone(tr["aviso_id"])
        self.assertTrue(tr["resultado"]["mostrar_rutas"])
        with sv.db.tx() as t:
            aportes = t.todos("SELECT texto_cif FROM aportes")
        self.assertTrue(1 <= len(aportes) <= 20)
        claro = [self.cripto.descifrar(a["texto_cif"]) for a in aportes]
        self.assertTrue(any("SOLOESTE_abc" in c for c in claro))
        self.assertFalse(any("Luis Demo" in c for c in claro))                       # nada de la otra persona
        self.assertNotIn("SOLOESTE_abc".encode(), self.dbpath.read_bytes())        # cifrado en la base
        self.assertIn("pendiente_revision", self._volcado(sv))

    def test_audio_propio_se_transcribe_y_el_ajeno_nunca_se_envia(self):
        asr = ASRStub({b"AUD-PROPIO": ALTO, b"AUD-OTRA-PERSONA": ALTO})
        sv = self.armar_chat(asr)
        pid = self._persona(sv)
        z = hacer_zip({"_chat.txt": chat_android(), "PTT-20240312-WA0001.opus": OPUS_A, "PTT-20240312-WA0002.opus": OPUS_B})
        tid = sv.iniciar_analisis_chat(pid, z, "Ana Demo", acepto_chat=True, acepto_audio=True, en_segundo_plano=False)
        tr = sv.obtener_trabajo(pid, tid)
        self.assertEqual(asr.llamadas, [OPUS_A])                                   # el audio de Luis jamás salió
        self.assertEqual(tr["audios_hechos"], 1)
        self.assertIsNotNone(tr["aviso_id"])                                       # el audio propio sí disparó el aviso
        self.assertTrue(sv.consentimiento_audio_activo(pid))
        self.assertNotIn(b"AUD-PROPIO", self.dbpath.read_bytes())

    def test_sin_consentimiento_de_audio_se_omiten_los_audios_pero_se_analiza_el_texto(self):
        asr = ASRStub({b"AUD-PROPIO": ALTO})
        sv = self.armar_chat(asr)
        pid = self._persona(sv)
        z = hacer_zip({"_chat.txt": chat_android(), "PTT-20240312-WA0001.opus": OPUS_A})
        tid = sv.iniciar_analisis_chat(pid, z, "Ana Demo", acepto_chat=True, acepto_audio=False, en_segundo_plano=False)
        tr = sv.obtener_trabajo(pid, tid)
        self.assertEqual(asr.llamadas, [])
        self.assertEqual((tr["estado"], tr["audios_hechos"], tr["audios_omitidos"]), ("completado", 0, 1))
        self.assertGreater(tr["procesados"], 0)

    def test_exportacion_sin_multimedia_cuenta_audios_omitidos(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        txt = f"12/3/24, 14:31 - Ana Demo: {BAJO}\n12/3/24, 14:32 - Ana Demo: audio omitido\n"
        tr = sv.obtener_trabajo(pid, sv.iniciar_analisis_chat(pid, txt.encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False))
        self.assertEqual(tr["audios_omitidos"], 1)

    def test_telegram_con_audio(self):
        asr = ASRStub({b"AUD-PROPIO": ALTO})
        sv = self.armar_chat(asr)
        pid = self._persona(sv)
        d = {"messages": [{"type": "message", "from": "Ana Demo", "text": BAJO},
                          {"type": "message", "from": "Ana Demo", "media_type": "voice_message", "text": "",
                           "file": "voice_messages/audio_1.ogg"}]}
        z = hacer_zip({"result.json": json.dumps(d), "voice_messages/audio_1.ogg": OPUS_A})
        tr = sv.obtener_trabajo(pid, sv.iniciar_analisis_chat(pid, z, "Ana Demo", acepto_chat=True, acepto_audio=True,
                                                              en_segundo_plano=False))
        self.assertEqual(tr["origen"], "telegram")
        self.assertIsNotNone(tr["aviso_id"])

    def test_fallos_repetidos_del_proveedor_detienen_los_audios(self):
        class Falla:
            llamadas = 0

            def transcribir(self, datos):
                Falla.llamadas += 1
                from src.audio.asr_assemblyai import ErrorASR
                raise ErrorASR("x")
        sv = self.armar_chat(Falla())
        pid = self._persona(sv)
        lineas = [f"12/3/24, 14:{30 + i} - Ana Demo: PTT-2024-WA{i:04d}.opus (archivo adjunto)" for i in range(6)]
        z = hacer_zip({"_chat.txt": "\n".join(lineas), **{f"PTT-2024-WA{i:04d}.opus": OPUS_A for i in range(6)}})
        tr = sv.obtener_trabajo(pid, sv.iniciar_analisis_chat(pid, z, "Ana Demo", acepto_chat=True, acepto_audio=True,
                                                              en_segundo_plano=False))
        self.assertEqual(Falla.llamadas, 3)                                        # no se insiste
        self.assertEqual(tr["audios_omitidos"], 6)

    def test_validaciones_de_entrada(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        datos = chat_android().encode()
        with self.assertRaises(SinConsentimientoChat):
            sv.iniciar_analisis_chat(pid, datos, "Ana Demo", en_segundo_plano=False)
        with self.assertRaises(ErrorServicio) as cm:
            sv.iniciar_analisis_chat(pid, datos, "Nadie", acepto_chat=True, en_segundo_plano=False)
        self.assertIn("Ana Demo", str(cm.exception))                               # lista los nombres detectados
        for args in [(b"", "Ana Demo"), (datos, "  "), (b"esto no es un chat", "Ana Demo")]:
            with self.assertRaises(ErrorServicio):
                sv.iniciar_analisis_chat(pid, *args, acepto_chat=True, en_segundo_plano=False)
        sv.aj.analisis = {**sv.aj.analisis, "max_tamano_exportacion_mb": 0.0001}
        with self.assertRaises(ErrorServicio):
            sv.iniciar_analisis_chat(pid, datos, "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        sv.aj.analisis = {**sv.aj.analisis, "max_tamano_exportacion_mb": 100, "max_mensajes_exportacion": 1}
        with self.assertRaises(ErrorServicio):
            sv.iniciar_analisis_chat(pid, datos, "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        sv.aj.analisis = {**sv.aj.analisis, "max_mensajes_exportacion": 50000, "chat_habilitado": False}
        with self.assertRaises(ErrorServicio):
            sv.iniciar_analisis_chat(pid, datos, "Ana Demo", acepto_chat=True, en_segundo_plano=False)

    def test_sin_consentimiento_general(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        sv.revocar(pid)
        with self.assertRaises(SinConsentimiento):
            sv.iniciar_analisis_chat(pid, chat_android().encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False)

    def test_revocar_a_mitad_del_analisis_no_guarda_nada(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        real = sv.clf
        llamadas = {"n": 0}

        class Revoca:
            nombre = real.nombre

            def clasificar(self_, texto):
                return real.clasificar(texto)

            def clasificar_largo(self_, texto, **kw):
                llamadas["n"] += 1
                if llamadas["n"] == 10:
                    sv.revocar(pid)
                return real.clasificar_largo(texto, **kw)
        sv.clf = Revoca()
        lineas = [f"12/3/24, 14:{i % 60:02d} - Ana Demo: {ALTO} n{i}" for i in range(60)]
        sv.iniciar_analisis_chat(pid, "\n".join(lineas).encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        with sv.db.tx() as t:
            for tabla in ["aportes", "predicciones", "avisos", "trabajos"]:
                self.assertEqual(t.uno(f"SELECT COUNT(*) AS n FROM {tabla}")["n"], 0, tabla)

    def test_en_segundo_plano_y_aislamiento_entre_personas(self):
        sv = self.armar_chat()
        pid, otra = self._persona(sv), self._persona(sv)
        tid = sv.iniciar_analisis_chat(pid, chat_android().encode(), "Ana Demo", acepto_chat=True)   # hilo aparte
        sv._ejecutor.shutdown(wait=True)
        self.assertEqual(sv.obtener_trabajo(pid, tid)["estado"], "completado")
        self.assertIsNone(sv.obtener_trabajo(otra, tid))                          # solo la dueña ve su trabajo

    def test_auditoria_sin_texto_ni_nombres(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        txt = chat_android().replace("Hoy voy a leer un libro y descansar. NOGUARDAR_xyz", f"{ALTO} {SECRETO}")
        sv.iniciar_analisis_chat(pid, txt.encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        with sv.db.tx() as t:
            aud = json.dumps(t.todos("SELECT * FROM auditoria"))
        self.assertNotIn(SECRETO, aud)
        self.assertNotIn("Demo", aud)
        for accion in ["consentimiento_chat_aceptado", "chat_cargado", "chat_analizado"]:
            self.assertIn(accion, aud)

    def test_revocar_borra_trabajos_y_consentimiento_de_chat(self):
        sv = self.armar_chat()
        pid = self._persona(sv)
        sv.iniciar_analisis_chat(pid, chat_android().encode(), "Ana Demo", acepto_chat=True, en_segundo_plano=False)
        sv.revocar(pid)
        with sv.db.tx() as t:
            self.assertEqual(t.uno("SELECT COUNT(*) AS n FROM trabajos")["n"], 0)
            self.assertIsNotNone(t.uno("SELECT revocado_en FROM consentimientos_chat")["revocado_en"])


class TestTextosLargos(Base):
    def test_limite_ampliado_y_ventanas(self):
        sv = self.armar()
        pid, _ = sv.registrar_persona("v")
        # señal solo al final de un texto largo (≈ 20 000 caracteres): se detecta por ventanas
        largo = "Hoy estoy bien y quiero descansar. " * 900 + ALTO
        self.assertGreater(len(largo), 19000)
        self.assertTrue(sv.enviar_aporte(pid, largo)["aviso_generado"])
        self.assertGreater(self.clf.clasificar_largo(largo)["ventanas"], 5)
        self.assertGreater(self.clf.clasificar_largo(largo)["p_alto"], self.clf.clasificar(largo)["p_alto"])
        with self.assertRaises(ErrorServicio):
            sv.enviar_aporte(pid, "x" * 50001)


class TestPlantillasChat(unittest.TestCase):
    def test_render(self):
        env = crear_entorno()
        base = dict(demo=False, csrf="c", confianza=[], max_mb=25, max_mb_chat=100, max_chars=50000, audio=True,
                    audio_consentido=False, texto_consentimiento_audio="a", chat=True, chat_consentido=False,
                    texto_consentimiento_chat="<b>c</b>")
        h = env.get_template("aportar.html").render(**base)
        for esperado in ['action="/chat"', 'name="archivo_chat"', 'name="mi_nombre"', 'name="acepto_chat"', "&lt;b&gt;", 'maxlength="50000"']:
            self.assertIn(esperado, h)
        h = env.get_template("aportar.html").render(**{**base, "chat_consentido": True})
        self.assertNotIn('name="acepto_chat"', h)
        h = env.get_template("aportar.html").render(**{**base, "chat": False})
        self.assertNotIn('action="/chat"', h)
        t = {"estado": "procesando", "procesados": 5, "mensajes_texto": 10, "audios_total": 2, "audios_hechos": 1,
             "audios_omitidos": 0, "resultado": None}
        self.assertIn('http-equiv="refresh"', env.get_template("trabajo.html").render(demo=False, t=t))
        t = {**t, "estado": "completado", "audios_omitidos": 2,
             "resultado": {"mostrar_rutas": True, "rutas_texto": "- X", "vista_previa": "<i>m</i>"}}
        h = env.get_template("trabajo.html").render(demo=False, t=t)
        self.assertNotIn('http-equiv="refresh"', h)
        self.assertIn("con multimedia", h)
        self.assertIn("&lt;i&gt;", h)
        self.assertIn("No se pudo completar", env.get_template("trabajo.html").render(demo=False, t={**t, "estado": "error"}))


if __name__ == "__main__":
    unittest.main()
