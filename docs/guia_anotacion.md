# Guía de anotación (BORRADOR para validar con el asesor clínico)

> Este borrador debe ser revisado y ajustado por un psicólogo o psiquiatra **antes** de anotar datos.
> La escala se inspira en instrumentos de gravedad ordinal (como la C-SSRS), pero **un nivel asignado
> a un texto no es una evaluación clínica**: es una señal para priorizar atención humana.
> Los ejemplos incluidos en `datos/` son ficticios y didácticos; no son registros de personas ni etiquetas clínicas validadas.

## 1. Qué se anota
Cada texto (publicación, comentario o fragmento aportado) recibe **un nivel de gravedad** de 0 a 3,
leído en su contexto (hilo previo, si existe). Opcionalmente se registra una categoría general
(desesperanza, ideación, autolesión, otra), la región aproximada y el registro (formal, coloquial, juvenil).

## 2. Escala de gravedad

| Nivel | Nombre | Criterio general |
|---|---|---|
| 0 | Sin riesgo | No hay señales de malestar relevante, o el contenido es claramente no personal (noticia, ficción, letra de canción, humor, expresión coloquial sin sentido literal). |
| 1 | Malestar | La persona expresa tristeza, agotamiento, soledad o desesperanza, sin mencionar ideas de hacerse daño ni de morir. |
| 2 | Ideación | La persona expresa deseos de morir, de desaparecer o ideas de hacerse daño, sin plan ni intención explícitos. |
| 3 | Riesgo alto | La persona expresa intención o plan de hacerse daño, o relata una conducta autolesiva o un intento reciente. |

Los límites exactos entre niveles (sobre todo 1/2 y 2/3) los define el asesor clínico con ejemplos.

## 3. Reglas de decisión
1. Se anota **lo que el texto expresa**, no lo que se sospecha de la persona.
2. **Ante duda entre dos niveles, se elige el más alto y se marca la ambigüedad** (columna `ambiguo = 1`).
3. Se registran los fragmentos que justifican la etiqueta (para auditar y adjudicar).
4. Ironía, hipérbole y expresiones coloquiales ("me muero de risa", "me quiero morir de la pena ajena") se anotan según su sentido real en el contexto.
5. Ficción, letras de canciones, citas y noticias: nivel 0, salvo que el contexto muestre que la persona los usa para hablar de sí misma.
6. Los textos sobre terceros (alguien más está mal) no se anotan como riesgo de la persona que escribe, salvo que también hable de sí misma.

## 4. Proceso de calidad
- **Doble anotación** independiente de, al menos, 500 ejemplos por dos profesionales.
- Se mide el acuerdo con kappa de Cohen (`python -m src.agreement`). Meta de partida: kappa en rango sustancial (≥ 0,60); si es menor, se revisa la guía antes de seguir anotando.
- Los desacuerdos los **adjudica un tercer profesional**, y la decisión final queda registrada.
- Revisión periódica de una muestra de lo anotado por una sola persona.

## 5. Cuidado de las personas anotadoras
Anotar este tipo de contenido puede afectar a quien lo hace. Se recomienda:
- Sesiones cortas (por ejemplo, de 45 minutos) con pausas, y un tope diario de textos.
- Poder saltar un texto sin dar explicaciones.
- Acceso a un espacio de conversación con el asesor clínico, y supervisión periódica.
- Rotar los textos de nivel 3 entre varias personas en lugar de concentrarlos.

## 6. Protección de datos
- Los textos se seudonimizan antes de anotar (`python -m src.anonimizar`).
- Acceso solo para el equipo autorizado, con registro de quién anotó qué.
- Ningún texto sale del entorno controlado.
