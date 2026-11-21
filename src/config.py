"""Configuración común de las fases 1 y 2."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATOS = ROOT / "datos"
SPLITS = DATOS / "splits"
SALIDAS = ROOT / "salidas"
REPORTES = ROOT / "reportes"

# Columnas obligatorias del conjunto de datos
COL_ID = "id"
COL_AUTOR = "autor_id"
COL_TEXTO = "texto"
COL_NIVEL = "nivel"          # etiqueta principal: gravedad ordinal 0..3
COLS_OBLIGATORIAS = [COL_ID, COL_AUTOR, "fuente", COL_TEXTO, COL_NIVEL]
COLS_OPCIONALES = ["categoria", "region", "registro"]

# Escala de gravedad (borrador; se define con el asesor clínico, ver docs/guia_anotacion.md)
CLASES = [0, 1, 2, 3]
NOMBRES = ["sin_riesgo", "malestar", "ideacion", "riesgo_alto"]
NIVEL_ALTO_MIN = 2           # niveles >= 2 se tratan como "requiere atención prioritaria"

SEMILLA = 42
FRAC_VAL = 0.15
FRAC_TEST = 0.15
RECALL_OBJETIVO = 0.90       # meta de exhaustividad para la clase "alto" al fijar umbrales

# Fases 3 y 4
CONFIG = ROOT / "config"
DATOS_REDACTOR = DATOS / "redactor"
MARCA_PENDIENTE = "[COMPLETAR"   # todo dato que debe aportar el equipo lleva esta marca
