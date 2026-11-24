"""Acceso a base de datos. SQLite (desarrollo/pruebas) o PostgreSQL (producción).

El SQL es portable: parámetros con "?", que se traducen a "%s" para PostgreSQL, e INSERT ... RETURNING id.
La ruta de PostgreSQL (psycopg) NO se ha probado; las pruebas usan SQLite.
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = [
    "CREATE TABLE IF NOT EXISTS personas (id {PK}, codigo_hash TEXT NOT NULL, creado_en TEXT NOT NULL, activa INTEGER NOT NULL DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS consentimientos (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), version_texto TEXT NOT NULL, aceptado_en TEXT NOT NULL, revocado_en TEXT)",
    "CREATE TABLE IF NOT EXISTS consentimientos_audio (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), version_texto TEXT NOT NULL, aceptado_en TEXT NOT NULL, revocado_en TEXT)",
    "CREATE TABLE IF NOT EXISTS consentimientos_chat (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), version_texto TEXT NOT NULL, aceptado_en TEXT NOT NULL, revocado_en TEXT)",
    "CREATE TABLE IF NOT EXISTS trabajos (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), origen TEXT NOT NULL, estado TEXT NOT NULL, mensajes_texto INTEGER NOT NULL DEFAULT 0, audios_total INTEGER NOT NULL DEFAULT 0, audios_hechos INTEGER NOT NULL DEFAULT 0, audios_omitidos INTEGER NOT NULL DEFAULT 0, procesados INTEGER NOT NULL DEFAULT 0, marcados INTEGER NOT NULL DEFAULT 0, aviso_id INTEGER, error TEXT, creado_en TEXT NOT NULL, terminado_en TEXT)",
    "CREATE TABLE IF NOT EXISTS personas_confianza (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), nombre_cif TEXT NOT NULL, contacto_cif TEXT NOT NULL, creado_en TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS aportes (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), texto_cif TEXT NOT NULL, creado_en TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS predicciones (id {PK}, aporte_id INTEGER NOT NULL REFERENCES aportes(id), modelo TEXT NOT NULL, probs_json TEXT NOT NULL, p_alto REAL NOT NULL, nivel_pred INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS avisos (id {PK}, persona_id INTEGER NOT NULL REFERENCES personas(id), aporte_id INTEGER REFERENCES aportes(id), banda TEXT NOT NULL, confianza_banda TEXT NOT NULL, estructura_json TEXT NOT NULL, mensaje TEXT NOT NULL, origen_mensaje TEXT NOT NULL, estado TEXT NOT NULL, revisor_id INTEGER, revisado_en TEXT, creado_en TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS revisores (id {PK}, usuario TEXT NOT NULL UNIQUE, clave_hash TEXT NOT NULL, creado_en TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS envios (id {PK}, aviso_id INTEGER NOT NULL, destinatario_id INTEGER, canal TEXT NOT NULL, estado TEXT NOT NULL, mensaje TEXT NOT NULL, creado_en TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS auditoria (id {PK}, ts TEXT NOT NULL, actor TEXT NOT NULL, accion TEXT NOT NULL, objeto TEXT, detalle TEXT)",
]


class _Tx:
    def __init__(self, conn, es_pg):
        self.conn, self.es_pg = conn, es_pg

    def _sql(self, sql):
        return sql.replace("?", "%s") if self.es_pg else sql

    def ejecutar(self, sql, params=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), params)
        return cur

    def uno(self, sql, params=()):
        r = self.ejecutar(sql, params).fetchone()
        return dict(r) if r is not None else None

    def todos(self, sql, params=()):
        return [dict(r) for r in self.ejecutar(sql, params).fetchall()]

    def insertar(self, sql, params=()):
        r = self.ejecutar(sql + " RETURNING id", params).fetchone()
        return r["id"] if isinstance(r, dict) else r[0]


class BaseDatos:
    def __init__(self, url: str):
        self.url = url
        self.es_pg = url.startswith("postgres")
        if not self.es_pg:
            self.ruta = url.replace("sqlite:///", "", 1)
            if self.ruta != ":memory:":
                Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)

    def _conectar(self):
        if self.es_pg:
            import psycopg
            from psycopg.rows import dict_row
            return psycopg.connect(self.url, row_factory=dict_row)
        conn = sqlite3.connect(self.ruta)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA secure_delete=ON")       # sobrescribe lo borrado (revocación del consentimiento)
        return conn

    @contextmanager
    def tx(self):
        conn = self._conectar()
        try:
            yield _Tx(conn, self.es_pg)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def crear_esquema(self):
        pk = "SERIAL PRIMARY KEY" if self.es_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
        with self.tx() as t:
            for s in ESQUEMA:
                t.ejecutar(s.replace("{PK}", pk))
