# Lo que debe aportar el equipo (checklist)

Todo lo pendiente está marcado en el código con `[COMPLETAR ...]`. Para ver qué falta en cada momento:

```
python -m src.verificar_pendientes
```
Los archivos de `config/` incluyen actualmente ejemplos ficticios para probar el prototipo. `config/politicas.json` los marca
con `_solo_demostracion: true`; `python -m src.verificar_pendientes` debe seguir reportándolo hasta que el equipo sustituya y
valide todos esos valores. Sin `MODO_DEMO=1`, la aplicación **no arranca** mientras estén activos esos valores ficticios o
queden datos por completar. Con `MODO_DEMO=1` se pueden recorrer los flujos, pero **nunca debe usarse con personas reales**.
Quitar la marca de demostración no equivale a aprobación: se requiere revisión clínica, jurídica y ética, rutas locales verificadas
y pruebas del sistema antes de cualquier uso real.

## 1. Personas y permisos (antes de tocar datos reales)
| Qué | Quién |
|---|---|
| Asesor clínico (psicólogo/a o psiquiatra) que valide escala, guía, reglas y mensajes | Equipo |
| Aval del comité de ética (o equivalente de la institución) | Equipo / institución |
| Asesoría jurídica: base legal y consentimiento (Ley 1581 de 2012) | Equipo / institución |
| Dónde se alojará el sistema (servidor, país, quién administra) | Equipo / institución |

## 2. Archivos de `config/`
| Archivo | Qué completar | Lo define |
|---|---|---|
| `consentimiento_v1.md` | Texto completo del consentimiento y su identificador de versión | Jurídico + ética |
| `politicas.json` | `version_politica`, `responsable_tratamiento`, `retencion_aportes_dias`, `revisor_ve_texto_original`, `mostrar_vista_previa_a_persona`, `canal_envio`, `max_destinatarios_por_persona`, `protocolo_sin_destinatario` | Equipo + jurídico + ética |
| `reglas_decision.json` | `modelo_clasificador` (baseline/beto/roberta), `umbral_prioritario` (de `salidas/<modelo>/umbrales.json`), `umbral_atencion` (o `null`), `confianza_baja_max`, `confianza_media_max` | Técnico + clínico |
| `reglas_mensaje.json` | `longitud_max_caracteres`, `frases_prohibidas`, `terminos_diagnosticos_prohibidos` | Clínico |
| `rutas_atencion.csv` | Cada servicio de ayuda con teléfono, horario, fecha y quién lo verificó **en fuente oficial**. El sistema ignora las filas incompletas | Clínico / equipo |
| `mensajes_respaldo.csv` | Reemplazar los mensajes ficticios de demostración por textos redactados y revisados por profesionales; conservar el marcador `{{RUTAS}}` en el prioritario | Clínico |
| `instruccion_sistema.txt` | Lineamientos de tono y contenido para el redactor | Clínico |

## 3. Datos de entrenamiento
| Qué | Dónde | Quién |
|---|---|---|
| Conjunto anotado para el clasificador (≥ 500 con doble anotación para medir kappa) | `datos/dataset.csv` (formato en `datos/plantilla_dataset.csv`) | Anotadores + clínico |
| Pares (estructura mínima → mensaje de referencia), idealmente ≥ 200 | copiar `datos/redactor/pares_plantilla.csv` a `datos/redactor/pares.csv` y completar; marcar `estado = aprobado` solo tras revisión de un segundo profesional | Psicólogos |
| Modelo base del redactor (pesos abiertos; revisar licencia y recursos) | argumento `--modelo_base` de `afinar_lora` y variable `REDACTOR_MODELO_BASE` | Técnico |
| Criterios de aceptación de los mensajes (promedios mínimos) | `docs/rubrica_evaluacion_mensajes.md` | Clínico |

## 4. Variables de entorno (`.env`)
`python -m app.generar_env` crea el archivo con claves nuevas. Para producción además:
`DATABASE_URL` de PostgreSQL, y los datos del canal de envío (SMTP u otro proveedor).
**Haz copia de `CLAVE_CIFRADO` en un lugar seguro y separado**: sin ella los datos cifrados no se pueden recuperar.

## 5. Chats exportados (WhatsApp, Telegram)
Se activa por defecto (`config/analisis.json` → `chat_habilitado`). **El archivo exportado contiene mensajes de otras personas**
(datos personales de terceros que no consintieron). El diseño los descarta al leer el archivo: no se clasifican, no se guardan y sus
notas de voz nunca se envían a ningún tercero; solo se analiza lo que escribió quien sube el archivo. Pero el sistema **no puede
verificar** que esa persona sea realmente la dueña del nombre que indica, por eso hace falta una declaración expresa y revisión jurídica.
| Qué | Dónde | Quién |
|---|---|---|
| Texto del consentimiento para analizar chats (incluye la declaración «este chat es mío» y qué pasa con los mensajes de terceros) y su versión | `config/consentimiento_chat_v1.md`, `config/analisis.json` → `version_consentimiento_chat` | Jurídico + ética |
| Base legal para tratar, aunque sea de forma transitoria en memoria, los mensajes de terceros contenidos en el archivo | — | Jurídico |
| Cuántos fragmentos marcados se exigen para un aviso prioritario (`minimo_marcados_prioritario`, por defecto 1: lo más sensible) | `config/analisis.json` | Clínico |
| Límites: tamaño del archivo (100 MB), mensajes (50 000), audios por exportación (50), caracteres por texto (50 000) y por mensaje (10 000) | `config/analisis.json` | Equipo |
| Cómo se atiende a quien sube un chat cuyo análisis tarda (audios) | — | Equipo |
| Anotar chats reales (mensajes cortos, jerga, ironía) para evaluar el clasificador: está entrenado con textos, no con conversaciones | `datos/dataset.csv` (`fuente = chat`) | Anotadores + clínico |

## 6. Audio con AssemblyAI (OPCIONAL; viene desactivado)
Solo se revisa si en `config/audio.json` se pone `"habilitado": true`. **Es la única parte del sistema que envía datos
(la voz) a un tercero fuera del entorno controlado**, así que requiere decisión expresa del equipo.
| Qué | Dónde | Quién |
|---|---|---|
| Decidir si se usa audio y justificarlo ante el comité de ética | — | Equipo + ética |
| Región del proveedor: `us` (endpoint por defecto, datos en EE. UU.) o `eu` (datos en la UE). No hay endpoint en Colombia: es una **transferencia internacional de datos** | `config/audio.json` → `region_proveedor` | Jurídico |
| Contrato / acuerdo de tratamiento de datos con el proveedor y base legal de la transferencia; solo entonces poner `contrato_proveedor_firmado: true` | `config/audio.json` | Jurídico |
| Texto del consentimiento **específico** de audio (separado del consentimiento general) y su versión | `config/consentimiento_audio_v1.md`, `version_consentimiento_audio` | Jurídico + ética |
| Duración máxima de un audio | `config/audio.json` → `duracion_max_segundos` | Equipo |
| Clave de API de la cuenta de AssemblyAI | variable de entorno `ASSEMBLYAI_API_KEY` en `.env` | Técnico |
| Medir el WER con grabaciones consentidas y transcritas por una persona, por región y acento | `python -m src.audio.evaluar_wer` | Técnico |
| Anotar también transcripciones de audio (`fuente = audio_asr`) para evaluar el clasificador sobre voz transcrita | `datos/dataset.csv` | Anotadores + clínico |

## 7. Cuentas del equipo revisor
`python -m app.crear_revisor <usuario>` (clave de al menos 12 caracteres). Define quién tendrá cuenta y con qué protocolo.

## 8. Decisiones que no son de código (pero el código las necesita)
- Qué pasa cuando hay un aviso prioritario y la persona no registró a nadie de confianza (`protocolo_sin_destinatario`).
- Quién atiende la cola de avisos, en qué horarios y en cuánto tiempo (el sistema no es un servicio de emergencias).
- Cómo y quién responde a una persona que escribe algo de riesgo cuando nadie del equipo está disponible.
  (Por eso se recomienda dejar `mostrar_rutas_a_persona_si_prioritario = true`.)
