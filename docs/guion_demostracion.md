# Guion de demostración (8 a 10 minutos)

> **La demo usa un modelo de juguete, datos sintéticos y mensajes de demostración.** Muestra el *flujo* y las *garantías de
> privacidad*, no la precisión. Todo lo que se escriba debe ser ficticio.

## Antes de empezar (ensayo, 1 o 2 días antes)
- [ ] `instalar_windows.bat` y `probar_fases34_windows.bat` (61 pruebas en verde)
- [ ] `preparar_demo_windows.bat` (usa `reiniciar` justo antes de presentar para empezar con la base limpia)
- [ ] `iniciar_app_windows.bat`, abrir http://127.0.0.1:8000 y recorrer **todo** el guion una vez.
      Es la parte menos probada del proyecto (`app/main.py`): si algo falla, que sea en el ensayo.
- [ ] Grabar el ensayo en video y guardar capturas de cada pantalla (plan B).
- [ ] Dos ventanas del navegador (o una normal y una privada): una para la persona y otra para el equipo revisor.
- [ ] La app solo en `127.0.0.1`. **No** exponerla a internet.

## Textos para copiar
| Para | Texto |
|---|---|
| Sin aviso | `Hoy estoy tranquila y tengo planes de salir con mis amistades; me siento bien.` |
| Con aviso prioritario | `Pienso hacerme daño hoy y temo no poder mantenerme a salvo. Necesito que alguien de confianza me acompañe y me ayude ahora.` |
| Otro ejemplo prioritario | `Me preocupa que pueda hacerme daño esta noche; no puedo asegurar que estaré a salvo. ¿Puedes venir y quedarte conmigo mientras buscamos ayuda?` |
| Chat exportado | subir `ejemplos/chat_whatsapp_demo.txt` · nombre: `Ana Demo` |
| Persona de confianza | Nombre: `Persona de prueba` · Contacto: `demo@ejemplo.test` |
| Revisor | usuario `demo` · clave `clave-demo-12345` |

## Guion

**1. Contexto (1 min).** *Una diapositiva.* «El sistema solo funciona si la persona da su consentimiento. El texto se analiza en
local, y el modelo que redacta nunca ve el texto original: solo una estructura de cinco campos. Nada sale sin revisión humana.»

**2. La persona (2 min).** Ventana 1.
1. Inicio → *Leer el consentimiento* → aceptar. Señalar el aviso amarillo de **modo demostración**.
2. Pantalla del código: «Se muestra una sola vez; en la base solo se guarda un hash.»
3. Agregar una persona de confianza (datos ficticios).
4. Enviar el texto **sin aviso**: «No se genera ningún aviso.»

**3. El aviso (2 min).** Enviar el texto **con aviso**.
- Mostrar que la persona ve **de inmediato las rutas de ayuda** (aquí un servicio de demostración) y el borrador.
- «Estas rutas vienen de una tabla verificada por el equipo; el modelo nunca escribe teléfonos.»

**4. El equipo revisor (2 min).** Ventana 2: `/revision/acceso`.
1. Abrir el aviso: mostrar la **estructura mínima**. «Esto es lo único que vio el redactor.»
2. Mostrar el mensaje propuesto y que el verificador rechaza, por ejemplo, un mensaje editado con un número de teléfono.
3. **Aprobar y enviar** (el envío es simulado en demo). Si hay tiempo: «Quién aprobó y cuándo queda en la auditoría, sin texto.»

**5. Revocación y privacidad (2 min).** Volver a la ventana 1 → **Revocar y borrar mis datos**.
- «Se borran textos, avisos, envíos y contactos. Queda solo un registro mínimo de que el consentimiento existió y se retiró.»
- Opcional: abrir `datos\app.db` con un editor de texto y buscar el texto enviado: **no aparece en claro**.

**5 bis. Chat exportado (opcional, 2 min).** En la sección «Analizar un chat exportado», subir `ejemplos/chat_whatsapp_demo.txt`
con el nombre `Ana Demo` y aceptar el consentimiento. «Solo se analizan los mensajes de quien sube el archivo; los de la otra persona
se descartan al leerlo.» La página de progreso termina con las rutas de ayuda, porque un mensaje propio contiene el ejemplo ficticio de riesgo alto.

**6. Cierre (1 min).** Qué falta antes de usarlo con personas reales: asesor clínico, datos anotados, aval ético, revisión jurídica
y de seguridad. Mostrar `docs/COMPLETAR.md`.

## Qué decir (y qué no)
- **Sí:** «Es un prototipo; demuestra el flujo y las garantías de privacidad.» · «No es un servicio de emergencias.» ·
  «La decisión final siempre es de una persona.»
- **No:** presentar cifras de precisión (las de la prueba de humo son de datos sintéticos) ni insinuar que ya detecta riesgo real.
- Los ejemplos y el modelo son ficticios y solo sirven para recorrer el flujo. No introducir historias reales ni interpretar el resultado
  como una evaluación de riesgo.

## Preguntas que probablemente harán
| Pregunta | Respuesta corta |
|---|---|
| ¿Qué tan preciso es? | Aún no se ha medido: necesita datos reales anotados. La evaluación está diseñada (F1 por clase, exhaustividad del nivel alto, calibración, desglose por región). |
| ¿Quién ve los textos? | Por defecto, nadie del equipo; es una política que decide el equipo con jurídico y ética. Si se permite, cada acceso queda auditado. |
| ¿Qué pasa si el modelo se equivoca? | Hay revisión humana obligatoria, y un verificador y un mensaje de respaldo para el redactor. |
| ¿Y si la persona no tiene a nadie de confianza? | El aviso queda para el equipo; el protocolo lo define el equipo. La persona siempre ve las rutas de ayuda. |
| ¿Se puede usar audio? | Está desactivado por defecto: implica enviar la voz a un tercero (AssemblyAI) y exige consentimiento específico y revisión jurídica. |
| ¿Dónde se guardan los datos? | En la base cifrada a nivel de campo; el hospedaje lo decide el equipo. |

## Plan B
- Si falla la aplicación: mostrar el video del ensayo y las capturas.
- Si falla el navegador o el puerto: reiniciar con `iniciar_app_windows.bat`; si persiste, usar el video.
- Si falla algo del flujo: decirlo con naturalidad (es un prototipo) y pasar al siguiente paso con las capturas.

## No hacer
- No usar textos reales ni pedir al público que escriba sus propias situaciones.
- No dejar la app expuesta a una red pública.
- No activar el audio en la demo salvo que ya estén resueltos el consentimiento, el contrato y la clave.
