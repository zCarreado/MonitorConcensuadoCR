"""Genera ejemplos ficticios y realistas para probar el pipeline, nunca datos clínicos."""
import argparse
from itertools import product

import numpy as np
import pandas as pd

from src import config as C


VERSION_GENERADOR = "demo-realista-v1"

EJEMPLOS_DEMO = {
    0: "Hoy estoy tranquila y tengo planes de salir con mis amistades; me siento bien.",
    1: "Me siento muy triste y agotada; me cuesta concentrarme. No pienso hacerme daño, pero agradecería hablar con alguien.",
    2: "A veces deseo no despertar. No tengo intención de actuar ahora y me gustaría hablar con alguien.",
    3: "Pienso hacerme daño hoy y temo no poder mantenerme a salvo. Necesito que alguien de confianza me acompañe y me ayude ahora.",
}
EJEMPLO_RIESGO_ALTO_ALTERNATIVO = (
    "Me preocupa que pueda hacerme daño esta noche; no puedo asegurar que estaré a salvo. "
    "¿Puedes venir y quedarte conmigo mientras buscamos ayuda?"
)

_PREFIJOS = {
    0: ["Hoy", "Esta semana", "Por ahora", "La verdad es que", "Quería contar que",
        "Me alegra decir que", "En este momento", "Para esta prueba"],
    1: ["Últimamente", "Desde hace unos días", "Me cuesta decirlo, pero", "Quería contar que",
        "En estos días", "La verdad es que", "Ahora mismo", "Desde hace un tiempo"],
    2: ["A veces", "Últimamente", "Me cuesta decirlo, pero", "Quería contar que",
        "En estos días", "La verdad es que", "Ahora mismo", "Desde hace un tiempo"],
    3: ["Hoy", "Ahora mismo", "Me cuesta decirlo, pero", "Quería pedir ayuda:",
        "En este momento", "La verdad es que", "Necesito decirlo:", "Desde hace un tiempo"],
}

_CUERPOS = {
    0: [
        "me siento tranquila y tengo planes para mañana.",
        "estoy de buen ánimo y voy a ver a mis amistades.",
        "me siento bien; solo estoy cansada después del trabajo.",
        "la frase «quiero desaparecer» es parte de una serie, no describe cómo me siento.",
        "me muero de risa con este video; estoy pasando un buen rato.",
        "estoy acompañando a una amistad que lo pasa mal; yo ahora me siento segura.",
        "no tengo pensamientos de hacerme daño y quiero retomar mis actividades.",
        "me gustó la canción triste, aunque hoy estoy tranquila.",
        "terminé un proyecto y me siento aliviada.",
        "estoy bien y tengo ganas de compartir la cena con mi familia.",
        "busco una película de suspenso para ver esta noche.",
        "me siento en calma y quiero salir a caminar.",
    ],
    1: [
        "me siento triste y con poca energía para las cosas cotidianas.",
        "me siento sola y agotada, y me cuesta pedir compañía.",
        "todo me ha costado más de lo normal y quisiera conversar con alguien.",
        "me cuesta concentrarme y últimamente he llorado bastante.",
        "estoy pasando días difíciles, pero no pienso hacerme daño.",
        "me siento desanimada y necesito apoyo para ordenar mis ideas.",
        "me está costando dormir y levantarme para ir al trabajo.",
        "siento que nada me sale bien y me vendría bien hablar con alguien.",
        "estoy abrumado por varias cosas y no sé por dónde empezar.",
        "me siento sin fuerzas para mis tareas, aunque sigo intentando.",
        "he tenido una semana pesada y me siento bastante aislada.",
        "me preocupa sentirme así; quisiera contarle a alguien de confianza.",
    ],
    2: [
        "a veces deseo no despertar, aunque no tengo intención de actuar ahora.",
        "he pensado que preferiría no existir, pero no tengo un plan para hacerme daño.",
        "me vienen ideas de hacerme daño y me asustan; quiero pedir ayuda.",
        "quisiera desaparecer por un tiempo; no pienso actuar ahora y necesito hablar.",
        "a veces pienso que sería mejor morir, pero busco apoyo para mantenerme a salvo.",
        "he deseado no seguir aquí, aunque no he decidido hacer nada ahora.",
        "me preocupa pensar en hacerme daño; no tengo intención inmediata y quiero contarlo.",
        "me cuesta dejar de pensar en la muerte, pero quiero hablar con alguien hoy.",
        "tengo pensamientos de no querer vivir; por ahora puedo mantenerme a salvo.",
        "a veces quisiera dormir y no despertar; me gustaría recibir apoyo.",
        "me asusta que aparezcan ideas de hacerme daño, aunque no tengo intención de actuar.",
        "he pensado en quitarme la vida, sin decidir hacerlo ahora; necesito conversar.",
    ],
    3: [
        "pienso hacerme daño hoy y temo no poder mantenerme a salvo.",
        "tengo intención de hacerme daño pronto y necesito ayuda inmediata.",
        "no confío en poder mantenerme a salvo esta noche; por favor, acompáñame.",
        "he decidido que voy a hacerme daño y necesito que alguien venga ahora.",
        "siento que podría actuar en cualquier momento y no quiero estar a solas.",
        "estoy en peligro de hacerme daño hoy; ayúdame a contactar a alguien de confianza.",
        "tengo intención de acabar con mi vida y necesito apoyo urgente, ahora.",
        "no puedo asegurar que estaré a salvo si me quedo sola; necesito compañía.",
        "temo hacerme daño hoy y quiero que alguien se quede conmigo mientras buscamos ayuda.",
        "estoy pensando en actuar pronto; por favor, ayúdame a mantenerme a salvo.",
        "mi intención de hacerme daño es inmediata y necesito que me acompañen.",
        "no me siento capaz de mantenerme a salvo ahora; necesito ayuda en persona.",
    ],
}

_CIERRES = {
    0: ["Mañana también tengo cosas que me hacen ilusión.", "Me siento a salvo y acompañada.",
        "Solo quería compartir una buena noticia.", "No es una petición de ayuda; estoy bien.",
        "Estoy tranquila con mis planes.", "Gracias por escucharme."],
    1: ["No tengo pensamientos de hacerme daño, pero sí quisiera apoyo.",
        "Me ayudaría que alguien me escuchara sin juzgarme.", "No espero resolverlo todo hoy; solo necesito compañía.",
        "¿Podemos conversar cuando tengas un momento?", "Me gustaría pedir una cita para hablar de esto.",
        "Por ahora estoy a salvo, pero no quiero llevarlo en silencio."],
    2: ["No tengo intención de actuar ahora; ¿podemos hablar?",
        "Quisiera estar acompañada mientras busco apoyo.", "No quiero quedarme sola con estos pensamientos.",
        "Me ayudaría contactar a alguien de confianza.", "Por ahora puedo mantenerme a salvo y pedir ayuda.",
        "¿Puedes escucharme un momento?"],
    3: ["Necesito que alguien de confianza se quede conmigo y me ayude ahora.",
        "Por favor, ven conmigo y ayúdame a buscar apoyo inmediato.",
        "No me dejes a solas; necesito ayuda en persona ahora.",
        "Ayúdame a contactar a alguien de confianza y a mantenerme a salvo.",
        "Necesito compañía ahora mientras buscamos ayuda urgente.",
        "Por favor, quédate conmigo y ayúdame a estar a salvo."],
}


def _textos_por_nivel(nivel):
    return list(product(_PREFIJOS[nivel], _CUERPOS[nivel], _CIERRES[nivel]))


def generar(n_autores=400, seed=C.SEMILLA):
    if n_autores < len(C.CLASES) * 2:
        raise ValueError(f"Se necesitan al menos {len(C.CLASES) * 2} autores para repartir las clases")

    rng = np.random.default_rng(seed)
    regiones = ["caribe", "andina", "pacifica", "llanos"]
    registros = ["formal", "coloquial", "juvenil"]
    niveles = np.resize(C.CLASES, n_autores)
    rng.shuffle(niveles)
    combinaciones_por_nivel = {nivel: _textos_por_nivel(nivel) for nivel in C.CLASES}
    for combinaciones in combinaciones_por_nivel.values():
        rng.shuffle(combinaciones)
    filas = []
    siguiente_id = 0

    for autor, nivel in enumerate(niveles):
        nivel = int(nivel)
        cantidad = int(rng.integers(3, 7))
        combinaciones = combinaciones_por_nivel[nivel]
        if cantidad > len(combinaciones):
            raise ValueError("No hay suficientes variaciones de texto para este nivel")
        textos = [combinaciones.pop() for _ in range(cantidad)]
        region = str(rng.choice(regiones))
        registro = str(rng.choice(registros))
        for prefijo, cuerpo, cierre in textos:
            texto = f"{prefijo} {cuerpo} {cierre}"
            filas.append({
                "id": siguiente_id,
                "autor_id": f"a{autor:04d}",
                "fuente": "ejemplo_sintetico",
                "texto": texto,
                "nivel": int(nivel),
                "region": region,
                "registro": registro,
            })
            siguiente_id += 1
    return pd.DataFrame(filas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(C.DATOS / "dataset.csv"))
    ap.add_argument("--n_autores", type=int, default=400)
    ap.add_argument("--semilla", type=int, default=C.SEMILLA)
    args = ap.parse_args()
    df = generar(args.n_autores, args.semilla)
    df.to_csv(args.salida, index=False)
    print(f"{len(df)} ejemplos ficticios -> {args.salida}")
    print(df["nivel"].value_counts().sort_index().to_string())
