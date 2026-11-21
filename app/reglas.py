"""Reglas de decisión: convierten las probabilidades del clasificador en (o no) un aviso con estructura mínima."""
from src.redactor.esquema import validar_estructura


def decidir(c: dict, umbral_prioritario: float, umbral_atencion=None):
    """c = salida de ClasificadorLocal.clasificar. Devuelve None o {'banda', 'p'}."""
    if c["p_alto"] >= umbral_prioritario:
        return {"banda": "prioritario", "p": c["p_alto"]}
    if umbral_atencion is not None and c["p_algo"] >= umbral_atencion:
        return {"banda": "atencion", "p": c["p_algo"]}
    return None


def banda_confianza(p: float, baja_max: float, media_max: float) -> str:
    return "baja" if p <= baja_max else ("media" if p <= media_max else "alta")


def construir_estructura(decision: dict, canal: str, baja_max, media_max, categoria="general",
                         destinatario_rol="persona_confianza", categorias_permitidas=None) -> dict:
    return validar_estructura({
        "nivel_banda": decision["banda"],
        "categoria_general": categoria,
        "confianza_banda": banda_confianza(decision["p"], baja_max, media_max),
        "destinatario_rol": destinatario_rol,
        "canal": canal,
    }, categorias_permitidas=categorias_permitidas)
