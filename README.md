# Monitor consensuado de personas en riesgo: fases 1 a 4

Código y documentos de las dos primeras fases del proyecto *Monitor consensuado de personas en riesgo*.
Todo el aprendizaje es **supervisado**: los modelos se entrenan con textos anotados por profesionales y se
evalúan en un conjunto reservado, con particiones por autor.

## Estructura
```
docs/guia_anotacion.md        Guía y escala de gravedad (borrador para validar con el asesor clínico)
datos/plantilla_dataset.csv   Formato esperado del conjunto de datos
src/anonimizar.py             Seudonimización básica (hash salado de autores; quita URLs, correos, teléfonos, @usuarios)
src/agreement.py              Kappa de Cohen entre anotadores y lista de desacuerdos para adjudicar
src/data_utils.py             Validación del CSV y partición train/val/test por autor
src/baseline_tfidf.py         Línea base: TF-IDF + regresión logística
src/finetune_encoder.py       Afinamiento de BETO / RoBERTa-BNE con pérdida ponderada y parada temprana
src/calibrate.py              Escalado de temperatura (ajustado solo en validación) y ECE
src/thresholds.py             Umbral de "atención prioritaria" fijado en validación
src/evaluate.py               Métricas por clase, nivel alto, desglose por región y registro, y comparación
src/make_synthetic.py         Ejemplos ficticios realistas, solo para probar el pipeline
run_smoke_test.sh             Prueba de punta a punta con datos sintéticos
```

`datos/dataset.csv` y `datos/splits/` contienen ejemplos ficticios para pruebas. No son historias de personas reales, datos clínicos ni
evidencia de que el clasificador detecte riesgo. La base local `datos/app.db` no se reemplaza al regenerar el conjunto de ejemplos.

## Fase 1: datos
1. Con el asesor clínico, cerrar la escala y la guía (`docs/guia_anotacion.md`).
2. Obtener los textos (datasets académicos con su licencia, y/o textos aportados con consentimiento) y
   seudonimizarlos:
   `SAL_ANON="<cadena-secreta-larga>" python -m src.anonimizar --entrada crudo.csv --salida datos/dataset.csv`
   Esto no detecta nombres propios; añade un paso de reconocimiento de entidades y revisa una muestra a mano.
3. Anotar. Para ~500 ejemplos con doble anotación: `python -m src.agreement --entrada doble.csv --a anot_1 --b anot_2`
4. Dejar la etiqueta final (tras adjudicar) en la columna `nivel` de `datos/dataset.csv` (formato en `datos/plantilla_dataset.csv`).
5. Particionar por autor: `python -m src.data_utils --entrada datos/dataset.csv`

## Fase 2: clasificador
```
python -m src.baseline_tfidf
python -m src.finetune_encoder --nombre beto    --modelo dccuchile/bert-base-spanish-wwm-cased   # GPU (p. ej. Colab)
python -m src.finetune_encoder --nombre roberta --modelo PlanTL-GOB-ES/roberta-base-bne           # GPU
for m in baseline beto roberta; do
  python -m src.calibrate  --modelo $m
  python -m src.thresholds --modelo $m
done
python -m src.evaluate --modelos baseline beto roberta
```
Los reportes quedan en `reportes/`. El conjunto de prueba solo se usa en `evaluate`/`thresholds` para reportar:
hiperparámetros, parada temprana, temperatura y umbral se eligen siempre en validación.

## Qué está probado y qué no
- **Probado** (con datos sintéticos, en CPU): `data_utils`, `baseline_tfidf`, `calibrate`, `thresholds`, `evaluate`,
  `agreement` y `anonimizar`. Se ejecutan de punta a punta con `sh run_smoke_test.sh`.
- **No probado:** `finetune_encoder.py`. Se escribió completo, pero el entorno donde se preparó no tiene GPU,
  `torch` ni acceso a internet. Corre primero una época con pocos datos para detectar errores de versiones
  (`transformers>=4.41`) y confirma que los identificadores de modelo en Hugging Face sigan vigentes.
- Los números del smoke test **no significan nada** sobre el problema real: los datos sintéticos están hechos para ser fáciles.

## Cosas a tener en cuenta con datos reales
- **Pocos positivos:** si el nivel alto tiene pocas decenas de ejemplos en validación, la exhaustividad y el umbral son
  muy inestables (el script avisa). Conviene validación cruzada por autor o más datos antes de confiar en un umbral.
- **Varias semillas:** repite el afinamiento con 3 semillas (`--semilla`) y reporta media y desviación.
- **Fuga de datos:** el script avisa de textos duplicados; revisa también citas o reenvíos entre autores distintos.
- **Escala ordinal:** aquí se trata como 4 clases independientes. Si el desempeño en los niveles intermedios es malo,
  se puede probar una pérdida ordinal o un modelo binario "atención prioritaria sí/no".
- Estos modelos apoyan la priorización humana; no diagnostican ni sustituyen la valoración clínica.

## Windows (resumen)
1. Instala Python 3.10+ desde python.org (marca "Add python.exe to PATH").
2. Descomprime el zip, abre la carpeta y haz doble clic en `instalar_windows.bat` (elige N, C o G cuando pregunte).
3. Doble clic en `prueba_de_humo.bat` para comprobar que todo funciona con ejemplos ficticios realistas.
4. Con tus datos: deja `datos\dataset.csv`, corre `python -m src.data_utils --entrada datos\dataset.csv` y luego `correr_fase2_windows.bat`
   (para afinar BETO/RoBERTa necesitas GPU NVIDIA y haber elegido la opción G).
Si PowerShell bloquea scripts, usa CMD o `.venv\Scripts\activate.bat` en vez de `Activate.ps1`.


---

# Fases 3 y 4: redactor y prototipo

**Antes de nada:** corre `python -m src.verificar_pendientes` (o `verificar_pendientes_windows.bat`). Lista todo lo que el equipo
debe completar, marcado como `[COMPLETAR ...]`; el detalle y quién lo define está en `docs/COMPLETAR.md`.

## Estructura nueva
```
config/                      Espacios para rellenar (consentimiento, políticas, reglas, rutas de atención, mensajes de respaldo)
datos/redactor/              pares_plantilla.csv -> copiar a pares.csv y completar con psicólogos
src/redactor/esquema.py      Estructura mínima: lo único que ve el redactor (rechaza cualquier campo extra, p. ej. el texto)
src/redactor/verificador.py  Verifica cada mensaje: sin dígitos/enlaces/correos, sin frases prohibidas, con el marcador de rutas
src/redactor/rutas.py        Tabla verificada de rutas de atención; el sistema (no el modelo) inserta teléfonos
src/redactor/preparar_pares.py   Valida los pares aprobados y los parte en train/val/test
src/redactor/afinar_lora.py  Ajuste supervisado (LoRA) del modelo redactor
src/redactor/generar.py      Genera con el modelo, verifica, reintenta y, si falla, usa el mensaje de respaldo
src/redactor/evaluar_redactor.py  Comprobaciones automáticas + hoja de calificación para psicólogos
app/                         Aplicación (FastAPI + SQLite/PostgreSQL + cifrado de campos)
tests/                       98 pruebas automáticas
src/audio/                   Reconocimiento de audio con AssemblyAI (opcional, desactivado por defecto)
```

## Fase 3: redactor
1. Completa `config/` (reglas, rutas, mensajes de respaldo, instrucción) y `datos/redactor/pares.csv`.
2. `python -m src.redactor.preparar_pares`
3. `python -m src.redactor.afinar_lora --modelo_base "<id del modelo>" --nombre redactor`  (GPU)
4. `python -m src.redactor.evaluar_redactor --backend lora --modelo_base "<id>" --adapter salidas/redactor/adapter`
   y entrega `reportes/redactor_evaluacion.csv` a los psicólogos (rúbrica en `docs/rubrica_evaluacion_mensajes.md`).

Garantías de diseño: el modelo solo recibe la estructura mínima; nunca escribe teléfonos ni enlaces (esos entran por el marcador
`{{RUTAS}}` desde la tabla verificada); todo mensaje pasa por el verificador; si el modelo falla, se usa el mensaje de respaldo.

## Fase 4: prototipo
Flujo: consentimiento -> código de acceso -> texto -> clasificación **local** -> reglas de decisión -> estructura mínima ->
redactor -> verificador -> **revisión humana** -> envío a la persona de confianza. La persona puede revocar y se borra todo.

```
python -m app.generar_env              # crea .env con claves nuevas (haz copia de CLAVE_CIFRADO)
python -m app.crear_revisor <usuario>  # cuenta del equipo revisor
uvicorn app.main:app                   # http://127.0.0.1:8000  (en Windows: iniciar_app_windows.bat)
```
Para ver el flujo en modo demo, primero corre la prueba de humo (deja un modelo de juguete en `salidas/baseline`) y usa los ejemplos
sin aviso y de riesgo alto que muestra `preparar_demo_windows.bat`/`python -m app.preparar_demo`. Son ficticios y no representan
una evaluación clínica.

Seguridad incluida: texto cifrado en la base (Fernet), códigos y claves con scrypt, sesiones firmadas y con vencimiento, CSRF en
formularios, cabeceras de seguridad, auditoría que **no admite texto libre**, retención con purga y revocación que borra los datos.

## Qué está probado y qué no (fases 3 y 4)
- **Probado** (`python -m unittest discover tests`, 98 pruebas): esquema mínimo, verificador, rutas, preparación de pares, respaldo del
  redactor, decisión, cifrado, sesiones, flujo completo (consentimiento, aporte, aviso, revisión, envío simulado, revocación,
  retención, auditoría), que el texto original no aparezca en el archivo de la base, y renderizado de todas las plantillas.
  También se probó la integración con el modelo guardado por la prueba de humo.
- **No probado:** `app/main.py` (rutas FastAPI: no había FastAPI instalado donde se preparó; solo se comprobó que compila),
  `afinar_lora.py` y la generación con LoRA (sin GPU/torch/peft), la carga de BETO/RoBERTa en la app, la ruta de PostgreSQL
  (`psycopg`) y el envío por SMTP.
- **Antes de usarlo con personas reales** hace falta, como mínimo: revisión de seguridad independiente, el aval ético y clínico,
  pruebas de carga y un plan de atención de la cola de avisos. Este prototipo no es un servicio de emergencias.

---

# Audio con AssemblyAI (opcional)

Permite que la persona envíe un **audio** en lugar de escribir. El audio se transcribe con la API de AssemblyAI y el texto resultante
entra al **mismo flujo** (clasificador local, reglas, redactor, revisión humana).

**Importante:** es la única parte que saca datos del entorno controlado (la voz va a un proveedor externo). Por eso viene
**desactivado** (`config/audio.json` → `habilitado: false`) y, al activarlo, exige:
- consentimiento específico de audio, separado del general: se acepta en la misma pantalla de envío (`config/consentimiento_audio_v1.md`);
- que el equipo decida la región (`us` o `eu`) y confirme el contrato con el proveedor y la base legal (`contrato_proveedor_firmado`);
- la clave `ASSEMBLYAI_API_KEY` en `.env`.

Se envía **desde la misma pantalla** donde se pega el texto (`/aportar`): un cuadro de texto y, si el audio está habilitado, un campo para adjuntar el archivo (se envía texto **o** audio, no ambos). Garantías del diseño: el sistema procesa el audio **en memoria** y no lo guarda (ni en la base ni en archivos propios; el framework web puede usar un archivo temporal para subidas grandes, que se borra al cerrar la solicitud); se valida tamaño y formato **antes** de
enviarlo; apenas se obtiene el texto se llama a `DELETE /v2/transcript/{id}`, que según la documentación del proveedor elimina la
transcripción y el audio subido de inmediato; si ese borrado falla, queda auditado (`asr_borrado_pendiente`) para reintentarlo;
la auditoría no guarda texto; la revocación del consentimiento también revoca el de audio.

Archivos: `src/audio/asr_assemblyai.py` (cliente), `src/audio/validacion.py`, `src/audio/evaluar_wer.py` (tasa de error de palabras),
`app/servicio.py` (`enviar` y `enviar_audio`), pantalla `/aportar` en `app/main.py` y `app/templates/aportar.html` (`/audio` solo redirige).

Evaluación recomendada antes de usarlo: (1) WER con grabaciones consentidas y transcritas a mano, por región y acento
(`python -m src.audio.asr_assemblyai --entrada audios/ --salida transcripciones/` y luego `python -m src.audio.evaluar_wer`);
(2) rendimiento del clasificador sobre transcripciones: el informe de `evaluate` ya desglosa por la columna `fuente`
(usa `fuente = audio_asr` para esos ejemplos). El clasificador se entrenó con texto escrito; la voz transcrita puede comportarse distinto.

**Probado:** el cliente contra un transporte simulado de AssemblyAI (flujo, errores, tiempo agotado, borrado), la validación, el WER, el
flujo de servicio con consentimientos y la privacidad (el audio no aparece en la base). **No probado:** contra la API real (no había red
ni clave) ni las rutas `/audio` de FastAPI. Los parámetros de la API (p. ej. `speech_models`) se verificaron en la documentación
vigente, pero conviene revisarla de nuevo al activarlo porque pueden cambiar.

---

# Demostración

`preparar_demo_windows.bat` (o `python -m app.preparar_demo`) deja todo listo: crea `.env`, entrena el modelo de juguete, deja la
base limpia (`reiniciar` para empezar de cero) y crea la cuenta de revisor de demo. Solo funciona con `MODO_DEMO=1`.
Luego `iniciar_app_windows.bat`. El guion paso a paso, los textos para copiar, las preguntas probables y el plan B están en
`docs/guion_demostracion.md`.

---

# Análisis de chats exportados (WhatsApp y Telegram)

En la pantalla de envío (`/aportar`), la sección **«Analizar un chat exportado»** acepta el archivo que genera otra aplicación:
WhatsApp (`.txt`, o `.zip` si se exportó **con multimedia**, que incluye las notas de voz) y Telegram Desktop (`result.json` o `.zip`).
La persona indica su nombre tal como aparece en el chat y marca el consentimiento específico.

**Qué se analiza y qué no**
- Solo los mensajes (y notas de voz) de quien sube el archivo. Los mensajes de las demás personas se **descartan al leer el archivo**: no se
  clasifican, no se guardan y sus audios nunca se envían al proveedor de transcripción.
- Los nombres, las fechas y los números del chat no se conservan.
- Cada mensaje se clasifica con el modelo local y, además, bloques de 5 mensajes seguidos (la señal puede repartirse). Se genera **un solo
  aviso por archivo**, con la misma estructura mínima y la misma revisión humana de siempre.
- Solo se guardan, **cifrados**, los fragmentos marcados (hasta 20, los de mayor riesgo). El resto se analiza en memoria y se olvida. El archivo
  exportado no se conserva.
- Las notas de voz propias se transcriben con AssemblyAI solo si el audio está habilitado y la persona aceptó su consentimiento (WhatsApp usa
  `.opus`, que AssemblyAI admite). Si no, se omiten y se informa cuántos audios no se analizaron; el texto se analiza igual.

**Límites (configurables en `config/analisis.json`):** texto escrito hasta 50 000 caracteres (antes 5 000), 10 000 por mensaje de chat,
100 MB por archivo, 50 000 mensajes propios, 50 audios por exportación. Los textos largos se clasifican **por ventanas de 120 palabras**:
los modelos de transformers solo "ven" unos 256 tokens y, sin ventanas, el final de un texto largo no se analizaría.

**Proceso en segundo plano:** como transcribir audios puede tardar minutos, el análisis corre en un hilo y la página `/trabajo/<id>` se
actualiza sola (con avance). Si el servidor se reinicia a mitad de un análisis, ese trabajo se pierde y hay que volver a subir el archivo.

**Probar con los ejemplos sintéticos:** `ejemplos/chat_whatsapp_demo.txt` y `ejemplos/chat_telegram_demo.json` (tu nombre en el chat: `Ana Demo`).

**Advertencias**
- El lector de WhatsApp es tolerante (Android e iOS, 12 y 24 h, varios formatos de fecha), pero el formato cambia con el idioma y la versión
  de la aplicación: si un archivo no se reconoce, pásamelo (sin datos reales) para ajustarlo.
- El sistema **no puede verificar** que quien sube el archivo sea la dueña del nombre que indica. Hace falta la declaración de consentimiento
  y la revisión jurídica (ver `docs/COMPLETAR.md`, sección 5).
- Para subidas grandes, el framework web (Starlette) puede guardar el archivo en un archivo temporal del servidor mientras dura la
  solicitud; el código lo cierra y lo borra al terminar, pero conviene alojarlo en un disco cifrado y limitar el tamaño también en el proxy.
- El clasificador se entrenó con textos, no con conversaciones; hay que evaluarlo con chats reales anotados antes de confiar en él.

**Probado:** lectores (Android, iOS, Telegram, .zip, protecciones contra zips maliciosos), el servicio completo con proveedor simulado (solo
mensajes propios, solo se guardan los fragmentos marcados y cifrados, el audio ajeno nunca sale, revocación a mitad del análisis,
ejecución en segundo plano, auditoría sin texto ni nombres) y las plantillas. Dos pruebas de mutación confirman que las pruebas fallan si el
código analizara mensajes o audios de otras personas. **No probado:** las rutas `/chat` y `/trabajo` de FastAPI y la API real de AssemblyAI.
