"""Pruebas de la fase 3 (no necesitan GPU). Ejecutar: python -m unittest discover tests -v"""
import csv
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.pendientes import PendienteError, escanear_proyecto, es_pendiente
from src.redactor import rutas
from src.redactor.esquema import EstructuraInvalida, validar_estructura
from src.redactor.generar import Redactor
from src.redactor.preparar_pares import preparar
from src.redactor.reglas import cargar_reglas
from src.redactor.verificador import verificar

EST = {"nivel_banda": "prioritario", "categoria_general": "general", "confianza_banda": "alta",
       "destinatario_rol": "persona_confianza", "canal": "correo"}
REGLAS = {"longitud_min": 20, "longitud_max": 400, "frases_prohibidas": ["frase vetada"],
          "terminos_prohibidos": ["diagnostico"], "elementos_obligatorios": {"prioritario": ["{{RUTAS}}"], "atencion": []}}
BUEN = "MENSAJE DE PRUEBA. Acércate con calma y sin juzgar. Estos servicios ayudan:\n{{RUTAS}}"


class TestEsquema(unittest.TestCase):
    def test_valida(self):
        self.assertEqual(validar_estructura(EST), EST)

    def test_rechaza_texto_original(self):
        with self.assertRaises(EstructuraInvalida) as cm:
            validar_estructura({**EST, "texto": "lo que escribió la persona"})
        self.assertIn("minimización", str(cm.exception))

    def test_rechaza_valores_y_faltantes(self):
        with self.assertRaises(EstructuraInvalida):
            validar_estructura({**EST, "nivel_banda": "critico"})
        with self.assertRaises(EstructuraInvalida):
            validar_estructura({k: v for k, v in EST.items() if k != "canal"})
        with self.assertRaises(EstructuraInvalida):
            validar_estructura(EST, categorias_permitidas=["otra"])


class TestVerificador(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(verificar(BUEN, "prioritario", REGLAS), [])

    def test_digitos_y_enlaces_fuera_del_marcador(self):
        v = verificar("MENSAJE DE PRUEBA llama al 123 4567 o entra a www.ejemplo.com {{RUTAS}}", "prioritario", REGLAS)
        self.assertIn("contiene_digitos", v)
        self.assertIn("contiene_enlace", v)

    def test_correo(self):
        self.assertIn("contiene_correo", verificar("MENSAJE DE PRUEBA escribe a a@b.c {{RUTAS}}", "prioritario", REGLAS))

    def test_frases_y_terminos_ignora_acentos(self):
        v = verificar("MENSAJE DE PRUEBA con Frase Vetada y un DIAGNÓSTICO {{RUTAS}}", "prioritario", REGLAS)
        self.assertTrue(any(x.startswith("frase_prohibida") for x in v))
        self.assertTrue(any(x.startswith("termino_prohibido") for x in v))

    def test_marcadores(self):
        self.assertIn("marcador_desconocido", verificar("MENSAJE DE PRUEBA {{OTRO}} {{RUTAS}}", "prioritario", REGLAS))
        self.assertIn("marcador_rutas_repetido", verificar("MENSAJE DE PRUEBA {{RUTAS}} y {{RUTAS}}", "prioritario", REGLAS))

    def test_falta_marcador_obligatorio_y_longitud(self):
        self.assertTrue(any("falta_elemento" in x for x in verificar("MENSAJE DE PRUEBA sin rutas aquí", "prioritario", REGLAS)))
        self.assertTrue(any("muy_corto" in x for x in verificar("corto", "atencion", REGLAS)))
        self.assertTrue(any("muy_largo" in x for x in verificar("x" * 500, "atencion", REGLAS)))
        self.assertEqual(verificar("   ", "atencion", REGLAS), ["mensaje_vacio"])


class TestRutas(unittest.TestCase):
    def _csv(self, filas):
        d = tempfile.mkdtemp()
        p = Path(d) / "r.csv"
        cols = ["id", "nombre", "tipo", "cobertura", "telefono", "horario", "url", "aplica_a_bandas",
                "fecha_verificacion", "verificado_por", "fuente_oficial"]
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(filas)
        return p

    def test_solo_filas_completas_y_insercion(self):
        base = dict(id="1", nombre="SERVICIO DE PRUEBA", tipo="linea", cobertura="nacional", telefono="000-PRUEBA",
                    horario="24 horas", url="", aplica_a_bandas="prioritario", fecha_verificacion="2000-01-01",
                    verificado_por="tester", fuente_oficial="prueba")
        pend = dict(base, id="2", telefono="[COMPLETAR: número]")
        r = rutas.cargar_rutas(self._csv([base, pend]))
        self.assertEqual(len(r), 1)
        out = rutas.insertar(BUEN, r, "prioritario")
        self.assertIn("000-PRUEBA", out)
        self.assertNotIn("{{RUTAS}}", out)

    def test_sin_rutas_bloquea(self):
        with self.assertRaises(rutas.SinRutas):
            rutas.insertar(BUEN, [], "prioritario")

    def test_plantilla_real_no_tiene_rutas_verificadas(self):
        self.assertEqual(rutas.cargar_rutas(), [])      # el equipo debe completar config/rutas_atencion.csv


class TestPares(unittest.TestCase):
    def _df(self):
        filas = []
        for i in range(30):
            banda = "prioritario" if i % 2 == 0 else "atencion"
            msg = f"MENSAJE DE PRUEBA numero uno {'a' * i}. Acércate con calma y sin juzgar." + (" {{RUTAS}}" if banda == "prioritario" else "")
            filas.append({**EST, "id": str(i), "nivel_banda": banda, "mensaje_referencia": msg,
                          "redactado_por": "t", "revisado_por": "t", "estado": "aprobado"})
        filas[1]["estado"] = "borrador"
        filas[2]["mensaje_referencia"] = "[COMPLETAR: mensaje]"
        filas[3]["mensaje_referencia"] = "MENSAJE llama al 3001234567 {{RUTAS}} " + "x" * 30
        filas[4]["canal"] = "Correo Electrónico!"
        return pd.DataFrame(filas)

    def test_filtra_y_particiona(self):
        reglas = {**REGLAS, "longitud_min": 30}
        parts, rech = preparar(self._df(), reglas)
        motivos = " | ".join(m for _, m in rech)
        self.assertEqual(len(rech), 4)
        self.assertIn("estado", motivos); self.assertIn("pendiente", motivos)
        self.assertIn("contiene_digitos", motivos); self.assertIn("estructura inválida", motivos)
        total = sum(len(v) for v in parts.values())
        self.assertEqual(total, 26)
        ids = [x["id"] for v in parts.values() for x in v]
        self.assertEqual(len(ids), len(set(ids)))                  # sin fuga entre particiones
        self.assertTrue(len(parts["test"]) > 0 and len(parts["val"]) > 0)


class TestRedactorRespaldo(unittest.TestCase):
    def test_demo_usa_mensaje_de_demostracion(self):
        red = Redactor(backend="respaldo", demo=True)
        r = red.redactar(EST)
        self.assertEqual(r["origen"], "respaldo")
        self.assertIn("DEMOSTRACIÓN", r["mensaje"])
        self.assertEqual(verificar(r["mensaje"], "prioritario", red.reglas), [])

    def test_sin_demo_exige_completar(self):
        with self.assertRaises(PendienteError):
            cargar_reglas(demo=False)                              # la plantilla aún tiene pendientes
        red = Redactor(backend="respaldo", demo=True)
        red.demo = False
        with self.assertRaises(PendienteError):
            red.redactar(EST)

    def test_rechaza_estructura_con_texto(self):
        with self.assertRaises(EstructuraInvalida):
            Redactor(backend="respaldo", demo=True).redactar({**EST, "texto": "no debería llegar aquí"})

    def test_lora_requiere_parametros(self):
        with self.assertRaises(ValueError):
            Redactor(backend="lora", demo=True)


class TestPendientes(unittest.TestCase):
    def test_marca(self):
        self.assertTrue(es_pendiente("[COMPLETAR: algo]"))
        self.assertFalse(es_pendiente("listo"))

    def test_escanea_plantillas(self):
        res = escanear_proyecto()
        for f in ["config/reglas_decision.json", "config/politicas.json", "config/rutas_atencion.csv",
                  "config/mensajes_respaldo.csv", "config/consentimiento_v1.md", "config/instruccion_sistema.txt"]:
            self.assertIn(f, res)


if __name__ == "__main__":
    unittest.main()
