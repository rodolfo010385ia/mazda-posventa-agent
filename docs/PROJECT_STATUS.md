
# Estado del proyecto

> Bitácora operativa compartida para el usuario, ChatGPT y Google Antigravity. Actualizar al cerrar cada tarea relevante. Distinguir siempre entre actividades planeadas, implementadas y comprobadas.

### 2026-12-03 — Promoción a TEST desde `4396ce6` (PR #31, autorizada por el usuario)

**Estado previo (verificado en solo lectura):**
- Adapter `p1jiyJWi1koPGUjf` idéntico a `0f7eab0`; solo difería el nombre visible de credenciales con el mismo ID.
- API en revisión `00042-8x9`, Web en `00021-klh`, worker en `api:6d53fcc`.
- Entre `6d53fcc` y `4396ce6`, `api/` y `frontend/` solo cambian en los archivos del PR #31. No hay migraciones.

**Respaldo:** en `/tmp/mazda-before-test-4396ce6-<fecha>/`, con permisos 600: exports de API, Web y worker, `deploy.test.env.antes`, el Adapter y `REVERSA.txt`.

**Pasos:**
1. `IMAGE_TAG=4396ce6` en `secrets/deploy.test.env`.
2. API: `./secrets/deploy_env.sh test --skip-db --skip-web --skip-n8n` → `00043-ccb` y, al reaplicar las variables SMTP, `00044-75m` con el 100 % del tráfico.
3. Web: `./secrets/deploy_env.sh test --skip-db --skip-api --skip-n8n` → `00022-km6`.
4. Worker: `gcloud run jobs update … --image …/api:4396ce6`. No se ejecutó.
5. Adapter: `promote_n8n_workflows.py … --activate` (`updated`, `active`).

**Verificado:**
- **API:**
  - imagen `api:4396ce6`; Cloud Run sirve el manifiesto `linux/amd64` del índice que se subió;
  - 20 variables, sin faltantes, 5 de Slack; `/health` 200, servicios 20 y catálogo 132;
  - la imagen contiene `slack_notification_error` y `notify_pending_approval_detail`.
- **Web:** `validators.js`, `main.js` y `styles.css` servidos tienen el mismo SHA-256 que el repositorio; `index.html` 200.
- **Worker:** imagen `api:4396ce6`, mismas 6 variables y mismos argumentos.
- **Adapter:** parámetros, IDs de credenciales y conexiones iguales al repositorio preparado; activo y publicado, con `staticData` y webhooks sin cambios.
- **Chat sintético TEST 7700040:**
  - `/nueva`, «Acepto», freno crítico y luego «Mazda 3 2021 con 45 mil km…»;
  - la sesión guardó `odometer_km` 45000, `model_year` 2021 y el VIN, con servicio `SRV-CORR-DIAG`;
  - no se creó solicitud: el bot pidió correo y horario.

**No ejecutado:**
- Decisión de un asesor en el Panel TEST con Slack fallando, porque requiere su sesión y que Slack falle.
- Frase falsa de Gemini en vivo.

**Reversa:**
- API: tráfico a `00042-8x9`.
- Web: tráfico a `00021-klh`.
- Worker: imagen `api:6d53fcc`.
- Adapter: reimportar el respaldo.
- Restaurar `IMAGE_TAG`.

### 2026-12-03 — Paquete de correcciones: confirmación falsa, km en caso crítico y causa del aviso de Slack (DEV, rama `fix/paquete-avisos-km-slack`)

**Origen:** observaciones del usuario en TEST tras los casos 2 y 3 de Telegram. El usuario informó que autorizó el caso 3 (`REQ-DRF-522813BC`) en el Panel.

**Implementado:**
1. **Confirmación falsa** («Formatear Respuesta Canal»): se reescriben también «hemos/he/ya seleccionado, registrado, asignado, anotado o elegido … cita/horario», «tenemos registrado/seleccionado tu horario», «la cita quedó/está registrada» y «cita/horario/reserva provisional». Solo se reescribe cuando no hay apartado (`hold`). Una frase con un correo dentro, que antes cortaba la coincidencia en el punto, también se reconoce. No se reescriben «Registré tu Mazda 3, el VIN…», «He registrado tu Mazda 3. ¿Qué horario prefieres…?» ni las preguntas.
2. **Kilometraje en miles** («Normalizar Contrato Multicanal»): «45 mil km», «tiene 59 mil kilómetros» y «el kilometraje es de 30 mil» se guardan como 45000, 59000 y 30000. Antes solo se reconocían cifras («45,000 km»), y en el turno crítico, que no pasa por Gemini, el km se perdía.
3. **Causa del aviso de Slack en el Panel:**
   - La API devuelve `slack_notification_error` en la respuesta de la decisión (`notify_pending_approval_detail`, máx. 60 caracteres).
   - El Panel (`slackDeliveryNote` en `validators.js`) explica la causa en lugar de «revisión de la integración»: canal no encontrado o bot fuera del canal (`/invite`), credencial inválida o revocada, falta de `chat:write`, límite de envíos, falta de respuesta de Slack (red, tiempo de espera o HTTP 5xx) o el código que devolvió Slack.
   - Termina con «La decisión quedó registrada; no la repitas».
   - Un ambiente sin Slack se muestra como información (nuevo estilo `alert-info`) y no como advertencia. Si el aviso se omite por regla de negocio, no se muestra nada.

**Probado (2026-12-03):**
- `.venv/bin/python -m unittest discover -s python -p 'test_*.py'`: 238 OK. `test_confirmacion_falsa_pedido_previo.py` agrega 4 frases falsas, 3 legítimas y el caso km crítico; las pruebas nuevas fallan sin la corrección.
- `.venv/bin/python -m pytest -q tests/api`: 125 passed (2 nuevas de Slack).
- `node --test tests/qa/*.mjs`: 46 passed (6 nuevas en `test_slack_delivery_note.mjs`). `git diff --check` limpio.

**Publicado en DEV:**
- `api-dev` reconstruido (`docker compose … up -d --build api-dev`), sano, con `slack_notification_error` en `AdvisorDecisionResponse`.
- Adapter DEV `EH7RKv0Dpm5sCN78`: solo cambiaron «Normalizar Contrato Multicanal» y «Formatear Respuesta Canal». Activo, publicado, 0 diferencias de código con el repo, 6 credenciales y `staticData` conservado. Respaldo en `/tmp/mazda-before-paquete-EH7RKv0Dpm5sCN78-20261203022138.json`.
- El Panel `:4174` sirve esta carpeta.

**Comprobado en vivo en DEV:**
- Chat sintético 8380: `/nueva`, «Acepto», freno crítico y luego «Mazda 3 2021 con 45 mil km…». La sesión guardó `odometer_km` 45000, `model_year` 2021 y el VIN, con servicio `SRV-CORR-DIAG`.
- En el Panel `:4174` el módulo devuelve los mensajes esperados para `channel_not_found`, `SLACK_NOT_CONFIGURED`, `ReadTimeout` y `sent`. `alert-info` se pinta en azul y la consola no tiene errores.

**No ejecutado:**
- Una decisión real del asesor con Slack fallando en DEV: requiere iniciar sesión y forzar una falla.
- Provocar en vivo que Gemini diga «hemos seleccionado»: no es reproducible a voluntad; lo cubren las pruebas unitarias.
- Nada se promovió a TEST.

**Observado, fuera de este paquete:**
- En la corrida 8380, Gemini respondió «Tenemos horarios disponibles hoy de 09:00 a 18:00…» aunque el cliente pidió mañana a las 12:00.
- En la misma respuesta escribió «dinálos».
- Queda como pendiente de redacción de Gemini.

**Siguiente paso:**
- Commit y PR con autorización del usuario.
- Después, la promoción a TEST con autorización concreta: Adapter por `promote_n8n_workflows.py`, imagen de API y Web (cambió `frontend/`).

### 2026-12-03 — Slack configurado en la API de TEST (autorizado por el usuario, con variables de entorno)

**Antes:**
- La API de TEST no tenía variables de Slack. Los avisos quedaban `skipped` (`SLACK_NOT_CONFIGURED`) y el Panel mostraba «El aviso no llegó a Slack».
- Revisión `proyectoservicioposventa-api-test-00041-q42`, imagen `api:6d53fcc`.

**Slack (lo hizo el usuario):**
- App separada «Mazda Posventa TEST» (bot `mazdaposventatest`, permiso `chat:write`) en el mismo workspace que DEV.
- «Interactivity» apunta a `/api/v1/slack/interactions` de la API de TEST en Cloud Run, sin Tailscale.
- Canal privado propio de TEST.
- Se usa una app aparte porque Slack admite una sola dirección de interactividad por app y la de DEV apunta a DEV.

**Validación previa, sin mostrar valores:**
- Las 5 variables tienen el formato correcto en `secrets/deploy.test.env`, que está excluido de Git.
- `auth.test` confirmó un token válido de bot y el mismo `team_id`.
- Token, Signing Secret y canal son distintos a los de DEV.

**Cambio:**
- Las 5 variables se agregaron con `gcloud run services update --update-env-vars`, leídas del archivo sin imprimirlas: `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`, `SLACK_TEAM_ID`, `SLACK_APPROVAL_CHANNEL_ID` y `SLACK_ADVISOR_MAPPING` (miembro de Slack → asesor admin de TEST).
- Por decisión del usuario quedan como variables de entorno, igual que el resto de TEST, y no en Secret Manager.

**Verificado:**
- Revisión `00042-8x9` con el 100 % del tráfico, misma imagen y las 15 variables previas presentes. Las 5 nuevas coinciden con el archivo.
- `/health` 200; firma falsa 401.
- Con firma válida: otro workspace 403, usuario sin mapeo 403 y otro canal 403. En los tres casos se rechaza antes de cualquier decisión.
- `deploy_env.sh` no requiere cambios: `gcloud run deploy --image` conserva las variables existentes.

**Respaldo y reversa:** en `/tmp/mazda-before-test-slack-20261203015840/` (`REVISION_ANTERIOR.txt`, `REVERSA.txt`). La reversa es regresar el tráfico a `00041-q42`.

**Prueba de punta a punta (usuario en Telegram TEST, `REQ-DRF-AAA5BC07`):**
- Correctivo «Se escucha un rechinido al frenar… mañana a las 13:00» quedó como `SRV-CORR-FRENOS`. La descripción empieza con el síntoma, lo que confirma la corrección del PR #28 en TEST.
- Primer aviso de Slack `failed` con `channel_not_found`: el bot no era miembro del canal privado, porque el usuario escribió «invite» sin la diagonal. El usuario lo agregó al canal.
- Reenvío autorizado por el usuario con la misma función de la API (`notify_pending_approval`). El código de `api/` no cambió desde `6d53fcc` y se usó la configuración de Cloud Run sin imprimirla. Resultado: `slack_pending_approval: sent`.
- «Aprobar» en Slack: `POST /api/v1/slack/interactions` respondió 200, se registró el evento `authorize` (admin, `correlation_id slack_…`) y el aviso se actualizó a «Autorización registrada».
- La cola de confirmación quedó `pending`, porque en TEST el worker no corre solo. Tras «Procesar cola» en el Panel: una cita `CONF-SYN064-8DD4B670`, apartado `converted`, cola `processed` en el primer intento y correo `advisor_confirmed` enviado.

**Decisión del usuario (2026-12-03):** por ahora el worker de TEST corre bajo demanda. Después de aprobar en Slack se pulsa «Procesar cola» en el Panel. Cloud Scheduler o procesar la cola desde la API quedan como opciones futuras.

### 2026-12-03 — Promoción del Adapter a TEST desde `main` `0f7eab0` (autorizada por el usuario)

**Alcance:** solo el Adapter de TEST (`p1jiyJWi1koPGUjf`), con la descripción del caso en Telegram (PR #28). Sin migraciones ni cambios de API, Web, worker, orquestador IA o Bridge.

**Antes (solo lectura):** el Adapter de TEST era igual a `69770bd` (29 nodos, 0 diferencias). Con `0f7eab0` cambiarían solo «Normalizar Contrato Multicanal» y «Evaluar Persistencia». Conexiones iguales, mismos IDs de credencial y sin API local.

**Pasos:**
1. Respaldo en `/tmp/mazda-before-test-adapter-0f7eab0-20261203012500.json` (permisos 600).
2. `scripts/promote_n8n_workflows.py` con las mismas opciones que las promociones anteriores, `--activate` y solo el JSON del Adapter. Resultado: `updated`, `active: true`.

**Verificado:**
- Activo y publicado, 0 diferencias con `0f7eab0`.
- Cambiaron solo los 2 nodos esperados. Conexiones y credenciales iguales al respaldo; `staticData` conservado.

**Prueba sintética sin registrar** (chat 7700033, webhook `/chat` de n8n-test, sin correo, así que no se crea folio ni se envía correo):
- `case_messages` guarda los 4 mensajes del cliente en orden, con el síntoma primero y sin `/nueva` ni «Acepto».
- Servicio `SRV-CORR-OTRO`.
- No guardó horario porque mañana a las 11:00 en SYN-064 ya lo ocupa la cita confirmada del caso 2.

**Reversa:** reimportar el respaldo del paso 1 en n8n-test y publicarlo; TEST vuelve a `69770bd` sin datos que revertir.

**Siguiente:** el usuario puede repetir un correctivo en Telegram TEST y revisar la descripción en el Panel. El caso 3 (`REQ-DRF-522813BC`) sigue pendiente de autorización.

### 2026-12-03 — Casos 2 y 3 de Telegram en TEST y descripción del caso en Telegram (rama `fix/descripcion-telegram`, DEV)

**Prueba del usuario en Telegram TEST (Adapter `69770bd`):**
- **Caso 2, `REQ-DRF-E95A0A62`:**
  - correctivo `SRV-CORR-OTRO`, `pending_parts_verification`;
  - apartado activo de mañana 11:00 (el pedido);
  - Mazda 3 2022, 59 000 km y VIN de 17;
  - correo `corrective_received` enviado y sin cita, porque espera al asesor;
  - sin confirmaciones falsas.
  - después, el asesor (admin) marcó refacciones y autorizó en el Panel. Resultado: una cita `CONF-SYN064-050363ED`, apartado `converted`, cola de confirmación `processed` y correo `advisor_confirmed` enviado. Slack quedó `skipped`, porque TEST no tiene Slack. El correo saluda a «Rodolfo Ana Prueba» porque el perfil de Telegram dio el nombre y «Ana Prueba» se contestó como apellido;
- **Caso 3, `REQ-DRF-522813BC`:**
  - crítico (`is_safety_critical`), `SRV-CORR-DIAG`;
  - aviso de seguridad desde el primer mensaje y apartado de mañana 12:00 (el pedido);
  - nombre «Ana Prueba» por «Me llamo»;
  - correo `corrective_received` enviado y sin cita; al cierre de esta entrada seguía en `pending_approval`, en espera de la autorización del usuario.
- **Falla previa encontrada en el caso 2:** la descripción guardada era solo el mensaje del turno que registra la solicitud («Ana Prueba»). El asesor no veía el síntoma y el correo decía «Detalle reportado: Ana Prueba». El caso 1 también guardó su último mensaje. El caso 3 no se vio afectado, porque el crítico usa `safety_case`.
- **Observado en el caso 3:** los «45 mil km» escritos en el turno crítico (sin orquestador) no se guardaron; Gemini volvió a pedir el kilometraje y quedó el segundo valor (50 000).

**Implementado:**
- «Normalizar Contrato Multicanal» guarda en la sesión de Telegram los mensajes del cliente desde `/nueva` (`case_messages`). Se excluyen los comandos, el consentimiento y «nueva consulta». Se guardan hasta 12 mensajes de 300 caracteres y se conservan los primeros.
- Los expone como `case_description` (máximo 1200 caracteres).
- «Evaluar Persistencia» usa `case_description` como mensaje del borrador en Telegram. En el web sigue igual (`custom_problem_description` | Chat).

**Pruebas:**
- `test_descripcion_del_caso_conserva_el_sintoma`: recorrido del caso 2 hasta el borrador. Falla sin la corrección.
- Python 237/237, `pytest tests/api` 123 passed, Node 40/40 y `git diff --check` limpio.

**DEV:**
- Adapter publicado; respaldo en `/tmp/mazda-before-descripcion-EH7RKv0Dpm5sCN78-20261203011234.json`.
- Verificado: 0 diferencias, 6 nodos con credencial y `staticData` presente.
- Recorrido en vivo (chat 7700024, correo `@example.invalid`) hasta `REQ-DRF-D4EA256D`. Su `customer_description` empieza con «Hace un ruido en la suspensión…» e incluye los mensajes siguientes.

**Pendiente:**
- La descripción incluye los datos escritos (VIN, teléfono, correo), igual que antes en el caso 1.
- El km del turno crítico no se guarda.
- Gemini dice «Hemos seleccionado tu cita…» sin haber apartado nada.
- TEST sigue con `69770bd`.

### 2026-12-03 — Promoción del Adapter a TEST desde `main` `69770bd` (autorizada por el usuario)

**Alcance:** solo el Adapter de TEST (`p1jiyJWi1koPGUjf`), con la corrección del PR #27. Sin migraciones ni cambios de API, Web, worker, orquestador IA o Bridge.

**Antes (solo lectura):** el Adapter de TEST era igual a `bfcfdfa` (29 nodos, 0 diferencias). Con `69770bd` cambiaría solo «Evaluar Persistencia». Conexiones iguales, mismos IDs de credencial y sin API local.

**Pasos:**
1. Respaldo en `/tmp/mazda-before-test-adapter-69770bd-20261203005948.json` (permisos 600).
2. `scripts/promote_n8n_workflows.py` con las variables de `secrets/deploy.test.env`, las mismas opciones de credenciales, `--activate` y solo el JSON del Adapter. Resultado: `updated`, `active: true`.

**Verificado:**
- Activo y publicado, 0 diferencias con `69770bd`.
- Cambió solo «Evaluar Persistencia».
- Conexiones y credenciales iguales al respaldo; `staticData` conservado.

**Prueba sintética del caso 2** (chat 7700032, webhook `/chat` de n8n-test, sin Telegram real):
- servicio `SRV-CORR-OTRO` en todos los turnos;
- horario de mañana 11:00 (el pedido);
- 59 000 km, sin año y VIN de 17;
- correo inválido no guardado, sin folio;
- los turnos con confirmación inventada se reescribieron al aviso de «todavía no está registrada».

**Límite de la evidencia:** en esta corrida Gemini propuso `SRV-CORR-OTRO` en todos los turnos (ejecuciones TEST 495, 497 y 499), así que la regla nueva no tuvo que actuar. La regla está comprobada por la prueba unitaria que reproduce la ejecución 487, no en vivo.

**Reversa:** reimportar el respaldo del paso 1 en n8n-test y publicarlo; TEST vuelve a `bfcfdfa` sin datos que revertir.

**Siguiente:** el usuario repite los casos 2 y 3 en Telegram TEST. Sigue pendiente que Gemini diga «Hemos seleccionado tu cita…» o «Tenemos registrado el horario…» sin que se haya guardado nada.

### 2026-12-03 — El correctivo de la conversación no pasa a preventivo por el kilometraje (rama `fix/servicio-correctivo-sesion`, DEV)

**Origen:** falla encontrada en TEST tras promover `bfcfdfa`, en la ejecución 487. Gemini propuso `SRV-PREV-60K` al leer «tiene 59 mil km», y «Evaluar Persistencia» lo aceptó porque siempre toma primero el servicio que propone Gemini en el turno.

**Implementado («Evaluar Persistencia»):**
- Si el servicio de la conversación es correctivo y Gemini propone un preventivo, se conserva el correctivo.
  - En Telegram, el servicio de la conversación es el de la sesión.
  - En el web, es `chat_service_code`.
- La excepción es que el cliente pida mantenimiento en ese mensaje («mantenimiento», «preventivo», «afinación», «cambio de aceite», «servicio de 60 mil km»).
- No aplica a casos críticos ni cuando la agencia rechazó el servicio.
- Un correctivo que quedó de fondo en el formulario web no cuenta. Lo protege la prueba existente de `test_vin_and_reschedule.py`, que falló con una primera versión de la regla.

**Pruebas:**
- Nueva prueba `test_correctivo_de_la_sesion_no_pasa_a_preventivo_por_el_kilometraje` en `python/test_confirmacion_falsa_pedido_previo.py`. Cubre Telegram, web y el cambio pedido por el cliente; falla sin la corrección.
- Python 236/236, `pytest tests/api` 123 passed, Node 40/40 y `git diff --check` limpio.

**DEV:**
- Adapter publicado; respaldo en `/tmp/mazda-before-servicio-sesion-EH7RKv0Dpm5sCN78-20261203005458.json`.
- Verificado: activo, publicado, 0 diferencias, 6 nodos con credencial y `staticData` presente.
- Recorrido sintético del caso 2 (chat 7700023), con los mismos mensajes que en TEST:
  - el servicio se mantuvo en `SRV-CORR-OTRO` después de «tiene 59 mil km». **Aclaración posterior:** en esa corrida Gemini propuso `SRV-CORR-OTRO` en todos los turnos (ejecuciones DEV 592, 594 y 596), así que la regla no tuvo que actuar; la evidencia de la regla son las pruebas unitarias;
  - se guardaron 59 000 km, sin año;
  - el horario del sábado no se guardó para «mañana»;
  - el correo inválido no se guardó.

**Pendiente u observado:** Gemini escribe «Hemos seleccionado tu cita para el sábado 5…» y «Tenemos registrado el horario…» sin que se haya guardado ni apartado nada. No usa las palabras de confirmación que se reescriben. TEST sigue con `bfcfdfa` hasta una nueva promoción autorizada.

### 2026-12-03 — Promoción del Adapter a TEST desde `main` `bfcfdfa` (autorizada por el usuario)

**Alcance:** solo el Adapter de TEST (`p1jiyJWi1koPGUjf`). Sin migraciones ni cambios de API, Web, worker, orquestador IA o Bridge.

**Antes de promover (solo lectura):** el Adapter de TEST era igual a lo que genera `6d53fcc` (29 nodos, 0 diferencias). Con `bfcfdfa` cambiarían solo «Normalizar Contrato Multicanal», «Evaluar Persistencia» y «Formatear Respuesta Canal». Conexiones iguales, mismos IDs de credencial y sin API local.

**Pasos:**
1. Respaldo del Adapter vivo en `/tmp/mazda-before-test-adapter-bfcfdfa-20261203004532.json` (permisos 600).
2. `scripts/promote_n8n_workflows.py` con las variables de `secrets/deploy.test.env`, las mismas opciones de credenciales que la promoción anterior, `--activate` y solo el JSON del Adapter. Resultado: `updated`, `active: true`.

**Verificado:**
- Activo y publicado (`activeVersionId == versionId`), 0 diferencias con `bfcfdfa`.
- Cambiaron solo los 3 nodos esperados. Conexiones y credenciales iguales al respaldo; `staticData` conservado sin cambios.

**Prueba sintética del caso 2** (chat 7700031, webhook `/chat` de n8n-test en `127.0.0.1:5679`, sin Telegram real):
- Sin confirmación falsa: los turnos 5 a 7 se reescribieron al aviso «todavía no está registrada… no hemos apartado el horario ni enviado correo».
- El síntoma escrito antes de los datos llegó al orquestador (ejecución 485, `corrective_triage`, `SRV-CORR-OTRO`).
- Horario del día pedido (mañana 11:00, `chosen_by_customer`), 59 000 km, sin año 0, VIN de 17 y correo inválido no guardado.
- **Falla nueva:** en la ejecución 487 («cita mañana a las 11am, tiene 59 mil km…») Gemini propuso `SRV-PREV-60K` y «Evaluar Persistencia» lo aceptó, porque siempre toma el servicio que Gemini propone en el turno. La sesión pasó de correctivo a preventivo. En DEV no ocurrió por la variación de Gemini. Requiere corrección en DEV y una nueva promoción autorizada.

**Reversa:** reimportar el respaldo del paso 1 en n8n-test y publicarlo; no hay datos que revertir.

### 2026-12-03 — Confirmación falsa, pedido previo a los datos y validaciones del Adapter (rama `fix/confirmacion-falsa-y-pedido-previo`, DEV)

**Origen:** prueba de Telegram en TEST, caso 2 (correctivo por ruido en la suspensión). El bot respondió que la cita «queda confirmada» y que se había enviado correo, sin folio, sin apartado y sin correo. Ejecuciones TEST 477 (reescrita bien) y 479 (frase no detectada). Además, el síntoma escrito antes de completar los datos se perdía en los turnos sin orquestador.

**Implementado (solo `n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json`):**
- «Formatear Respuesta Canal»: la detección de confirmaciones falsas conserva las alternativas anteriores y suma «queda/está/fue apartada, reservada, agendada, programada, bloqueada», «hemos/he/ya reservado…», «reservamos/apartamos… tu cita/horario» (no si es pregunta), «guardado… cita/horario», «enviamos/mandé… correo/confirmación/enlace» y «cita confirmada/agendada…».
- «Normalizar Contrato Multicanal»: si el turno se resuelve sin orquestador (falta un dato o falta el consentimiento), el mensaje se guarda en la sesión (`pending_request`, máximo 600 caracteres). En el siguiente turno que sí llega al orquestador se agrega una sola vez como «Antes de completar sus datos, el cliente escribió: «…»» y se borra. No se guarda con comandos, con el puro consentimiento, con un crítico ni con «nueva consulta».
- VIN con etiqueta («VIN es …», «VIN: …»): solo se acepta si los grupos suman exactamente 17 caracteres. Antes, un VIN de 15 se completaba con las letras de la palabra siguiente.
- «Evaluar Persistencia»:
  - El año y los km que propone Gemini solo se guardan si están en rango (1980–2100 y 1–999 999) y aparecen escritos en el mensaje. Antes, `model_year: 0` provocaba un 400.
  - Un horario solo cuenta como elección del cliente si su fecha coincide con el día pedido («mañana», «el lunes», fecha escrita), además de la hora. Si no se pidió una fecha, se valida solo la hora.

**Pruebas:**
- Nueva `python/test_confirmacion_falsa_pedido_previo.py` con 8 casos, entre ellos la frase real de la ejecución 479, avisos y preguntas legítimas que no deben reescribirse, y un horario de otro día.
- `test_horario_consentimiento.py`, `test_telegram_folio.py`, `test_telegram_sesion_criticos.py` y `test_vin_and_reschedule.py` usaban fechas fijas junto con «mañana» o «el lunes». Ahora calculan la fecha en America/Mexico_City.
- Resultados:
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py'`: 235/235 OK.
  - `.venv/bin/python -m pytest -q tests/api`: 123 passed.
  - `node --test tests/qa/*.mjs`: 40/40.

**DEV:**
- El Adapter `EH7RKv0Dpm5sCN78` se publicó en dos pasos. Respaldos:
  - `/tmp/mazda-before-confirmacion-falsa2-EH7RKv0Dpm5sCN78-20261203002459.json`
  - `/tmp/mazda-before-fecha-horario-EH7RKv0Dpm5sCN78-20261203003149.json`
- Verificado: activo, `activeVersionId == versionId`, 0 diferencias con el repo, 6 nodos con credencial y `staticData` presente.
- Prueba en vivo sintética del recorrido del caso 2 (chat 7700022, webhook `/chat` de DEV, sin Telegram real):
  - sin 400 ni confirmación falsa;
  - sesión con `SRV-CORR-OTRO`, 59 000 km, sin año 0 y VIN de 17;
  - el horario del sábado no se guardó como elección para «mañana a las 11»;
  - el correo con «#» no se guardó.

**Pendiente u observado:**
- Gemini sigue escribiendo días de la semana equivocados («mañana jueves» siendo viernes; «viernes 5» siendo sábado).
- Gemini también dice «He registrado… tu correo» o «cita provisional», aunque el Adapter no guardó ni apartó nada. No es una confirmación, pero puede confundir al cliente. Queda como mejora siguiente.
- No se probó en vivo que la hora preventiva escrita antes de los datos llegue al orquestador. Está cubierto por pruebas unitarias.
- Sin commit ni PR hasta autorización. TEST sin cambios: requiere una promoción autorizada de este Adapter y después repetir los casos 2 y 3 de Telegram.

### 2026-12-02 — Promoción a TEST desde `main` `6d53fcc` (autorizada por el usuario)

**Respaldos** (fuera del repo, `/tmp/mazda-before-test-promo-20261202230355/`, permisos 600):
- `pg_dump -Fc` de `public` + `supabase_migrations` (22 tablas con datos) y esquema `public` en SQL;
- export de los 7 workflows de n8n-test;
- `tailscale serve status --json`;
- `REVERSA.txt` con el estado previo: API `00038-5l7` (`sha256:de55add9…`), Web `00020-d7s`, job del worker en `api:test-latest`, base en `20261127002400`.

**Pasos ejecutados:**
1. **Base TEST:** 10 migraciones (`20261127002450` y de la 025 a la 033) con `psql`, una transacción por archivo (`ON_ERROR_STOP`), cada una registrada en `supabase_migrations.schema_migrations` igual que en DEV. La CLI de Supabase no está instalada en este checkout y la de `Documents` la bloquea macOS. Todas aplicadas sin error. La 025 creó 1 asignación asesor–agencia.
2. **API:** `IMAGE_TAG=6d53fcc` en `secrets/deploy.test.env` (antes `test-latest`) y `./secrets/deploy_env.sh test --skip-db --skip-web --skip-n8n` → revisiones `00039`/`00040`. Después, `AUDIT_PAYLOAD_MODE=masked` → revisión `00041-q42`.
3. **Worker:** el job `proyectoservicioposventa-worker-test` quedó en `api:6d53fcc`.
4. **Web:** `./secrets/deploy_env.sh test --skip-db --skip-api --skip-n8n` → revisión `00021-klh`.
5. **n8n-test:**
   - credencial «Orquestador Interno» (`httpHeaderAuth`, `X-Orchestrator-Key`, llave aleatoria importada con `n8n import:credentials`; el archivo temporal se borró y la llave no se mostró);
   - `N8N_ORCHESTRATOR_CRED_ID` agregado a `deploy.test.env`;
   - promovidos solo los 3 workflows en uso (orquestador IA, Adapter y Bridge) con `promote_n8n_workflows.py` y `--activate`;
   - el orquestador de respaldo y sus subworkflows quedan como estaban;
   - no se recreó el contenedor: `.env.n8n-test` solo existe en `Documents`.
6. **H1 en `:8443`:** se agregaron `/webhook/v1/mazda-posventa/telegram-adapter` y `/webhook/v1/mazda-posventa/chat`, y después se quitó la raíz.

**Verificado:**
- Prueba rápida del script: `/health`, servicios (20), catálogo (132) y `chat.html` responden 200.
- Las 10 migraciones aparecen en `schema_migrations` con su contenido.
- Los 3 workflows están activos y publicados (`activeVersionId == versionId`), con parámetros y conexiones iguales a lo que genera el script desde el repo, credenciales correctas, `staticData` del Adapter conservado y sin referencias a la API local (21, 29 y 18 nodos).
- El orquestador TEST responde 403 sin llave o con una llave falsa.
- `:8443`: la raíz, `/rest`, `/signin`, la API de n8n y el orquestador dan el 404 de Tailscale. Telegram llega a n8n («not registered for GET») y el chat responde 204 a OPTIONS. `:443` (DEV) sin cambios.
- Chat web sintético por `:8443` con SYN-064:
  - preventivo de 10,000 km: `outcome ok`, horarios de mañana de TEST, 4.8 s;
  - «el pedal se va hasta el fondo… mañana a las 12:00»: `escalated_to_human`, `safety_alert` verdadero. En la ejecución 463 de n8n-test, «Buscar Horario Pedido Critico» encontró `2026-12-03 12:00–13:00` en la API de TEST.
  - No se creó folio: faltaban datos.
- Sin errores en los registros de la API TEST desde el despliegue.

**No ejecutado o pendiente:**
- Prueba por Telegram TEST, que hace el usuario.
- Asesor de TEST a `admin`: hecho después, con autorización del usuario. `update` en una transacción sobre el único perfil activo de SYN-064 (1 fila); el `CHECK` admite `advisor`/`admin`. Ya puede autorizar casos críticos y abrir la consola de auditoría. Reversa: volver `role` a `advisor` en ese perfil.
- En TEST no corren solos el colector de n8n, los hallazgos, las quemadas ni la purga (sin worker en bucle).
- Slack no está configurado en TEST: las decisiones se toman en el Panel.

**Herramientas después de la promoción (autorizado por el usuario).**
- **CLI de Supabase:** se instaló en este checkout con `npm ci` (versión fijada en `package-lock.json`: 3.2.0; 0 vulnerabilidades; `node_modules/` está en `.gitignore`). Acepta las opciones que usa `deploy_env.sh` (`db push --remote=<url> --yes`, `db query --remote=<url> --file`). `supabase db push --remote=<TEST> --dry-run` respondió «Remote database is up to date»: reconoce las 10 migraciones registradas por `psql`.
- **MCP de Supabase:** servidor `supabase-test` en alcance local (`~/.claude.json`, fuera del repo), en `https://mcp.supabase.com/mcp` con `project_ref` de TEST y `read_only=true`. La autenticación es por OAuth y la hace el usuario; no hay token en archivos. Uso previsto: consultas de solo lectura, advisors de seguridad y rendimiento, y registros. Las migraciones siguen saliendo de los archivos versionados (no se usa `apply_migration`). Para quitarlo: `claude mcp remove supabase-test -s local`.

**Reversa:**
- API: `gcloud run services update-traffic … --to-revisions proyectoservicioposventa-api-test-00038-5l7=100`. Web: lo mismo con `00020-d7s`. Job: `--image` con el digest `de55add9…`.
- Base: scripts `rollback_033` … `rollback_025` en orden inverso y volver a dar los permisos de la `2450`, o `pg_restore --clean` del dump.
- n8n: `import:workflow` de los archivos en `porid/` y `publish:workflow`.
- Funnel: `tailscale funnel --bg --https=8443 http://127.0.0.1:5679`.

### 2026-12-02 — Preparación de la promoción a TEST y URLs dentro del código (rama `fix/promocion-urls-en-codigo`)

**Inventario de TEST (solo lectura, desde `main` `c007aa9`).** Consultas `SELECT` a la base TEST, `gcloud ... describe/list`, export de workflows de n8n-test a una carpeta temporal y `tailscale funnel status`. No se cambió nada en TEST. El modo de solo lectura por `PGOPTIONS` no lo respetó el pooler, pero solo se ejecutaron `SELECT`.
- **Base TEST:** llega a `20261127002400`; faltan 10 migraciones (`20261127002450` y de la 025 a la 033). Hay 1 asesor, 34 solicitudes sintéticas y la cola del outbox vacía.
- **API TEST (Cloud Run):** revisión `00038` del 2026-11-30 04:54 UTC, cerca de `80220e9`. No tiene las variables `AUDIT_PAYLOAD_MODE` (si falta, vale `full`), `SLACK_*`, `N8N_API_*` ni `MONITORING_*`.
- **Worker TEST:** es un job de Cloud Run con la misma imagen; se ejecutó por última vez el 2026-11-27. **Web TEST:** revisión `00020` del 2026-11-28.
- **n8n-test (`:5679`, n8n 2.47.5):** workflows del 2026-11-28; el orquestador IA tiene 20 nodos (hoy son 21) y no tiene «Orquestador Interno».
- **Funnel `:8443`:** publica toda la raíz de n8n-test. El Web de TEST usa `/webhook/v1/mazda-posventa/chat` por `:8443` (204 a OPTIONS), así que H1 en TEST debe conservar esa ruta además de la de Telegram.

**Bloqueo encontrado y corregido.** `scripts/promote_n8n_workflows.py` adaptaba solo el campo `url`. «Verificar Servicio Solicitado» y «Buscar Horario Pedido Critico» llaman a la API desde su `jsCode` con `http://host.docker.internal:8000`. Promovidos así, el orquestador de TEST habría consultado la disponibilidad de la API de DEV.
- **Ahora:** la API local se reemplaza en todos los parámetros del nodo (incluido el código) y la promoción se detiene si queda una referencia a una API local (`host.docker.internal` en cualquier puerto, o `127.0.0.1`/`localhost` en `:8xxx`), salvo que el destino sea local. El JSON fuente no cambia. El orquestador en `127.0.0.1:5678` es el mismo contenedor de n8n y no cuenta.
- **Simulación sin red hacia la API de TEST:** se adaptan 6 nodos del orquestador IA (incluidos los dos de código), 5 del Adapter, 3 del Bridge y 2 del orquestador de respaldo. Hacia DEV no cambia ningún nodo.
- **`secrets/deploy_env.sh` (local, no versionado):** ahora exige y pasa `N8N_ORCHESTRATOR_CRED_ID` (`--orchestrator-cred-id`). `deploy.test.env` todavía no la tiene: se agregará al crear la credencial en n8n-test durante la promoción autorizada.
- **Observación sin cambio:** los subworkflows «Supabase Read Only» y «Request Persistence» apuntan a `supabase_kong_mazda-posventa-agent:8000` (Supabase de DEV). Solo los usa el orquestador de respaldo, ya retirado, y n8n-test no está en esa red de Docker.

**Pruebas.** Dos nuevas en `python/test_e2e_infra.py`: ningún workflow promovido conserva la API local y el JSON fuente no cambia; una API local desconocida detiene la promoción. Ambas fallan con el script anterior. Python 227 OK; `pytest tests/api` 123/123; Node 40/40; `git diff --check` limpio.

**Respuestas del agente de Gemini (relevo de la última promoción) y comprobaciones de solo lectura.**
- **Última promoción:** API y workflows desde `80220e9` (29-nov) con `./secrets/deploy_env.sh test --skip-db --skip-web --skip-n8n` y la promoción de los 6 workflows; Web desde `c2ef024` (28-nov); base hasta la 024. Coincide con lo observado.
- **Configurado a mano fuera del script:** variables base de Cloud Run (API y Web), imagen del job del worker, registro del webhook de Telegram TEST y el asesor `asesor.test.syn064@example.invalid`. `deploy_env.sh` no actualiza el job del worker.
- **Slack:** no está configurado en TEST. Las decisiones se toman en el Panel; el aviso queda `skipped` (`SLACK_NOT_CONFIGURED`) sin bloquear la transición.
- **Worker:** sin bucle ni Cloud Scheduler. El Panel llama a `POST /api/v1/appointments/outbox/process` al autorizar, o con «Procesar cola». En TEST no correrán solos el colector n8n, los hallazgos, las quemadas ni la purga.
- **Respaldo de la base:** no hay uno probado contra TEST y el plan gratuito no tiene PITR. Comprobado: el `pg_dump` del contenedor `supabase_db_mazda-posventa-agent` es 17.12, igual que el servidor TEST (17.12); la base pesa 23 MB.
- **Asesor de TEST:** comprobado, `role = advisor`, activo, SYN-064. Con 027–030, la consola y la autorización de críticos exigen `admin`: cambiarlo requiere autorización (como en DEV).
- **n8n-test:** el contenedor se creó desde el checkout de `Documents` y `.env.n8n-test` solo existe allí; `deploy_env.sh` desde este checkout fallaría en `docker compose` (no hay que recrear el contenedor). La `N8N_API_KEY` del contenedor (267 caracteres) responde 200 a un `GET` de solo lectura. La llave de Gemini de n8n-test es distinta de la de DEV según Gemini.
- **Desactualizado en la respuesta:** el «sábado omitido» ya se corrigió en el PR #21 (`294c410`), y `main` es `c007aa9`, no `d2c1d2e`.

**Pendiente.** Commit, push y PR (sin autorización todavía). Respuestas del agente de Gemini sobre la última promoción (comando, cambios manuales, Slack, worker, respaldo de base, credenciales de n8n-test). Después, la promoción completa a TEST solo con autorización explícita: respaldos, 10 migraciones junto con la API, API/worker/Web con imagen etiquetada por SHA, `AUDIT_PAYLOAD_MODE=masked`, credencial del orquestador, workflows y H1 en `:8443`.

### 2026-12-02 — Fecha al reagendar, nombre escrito y servicio del caso crítico (rama `fix/reagendar-fecha-nombre-servicio`, DEV)

**Origen.** Pendientes de la prueba en vivo y del PR #23:
- reagendar validaba solo la hora;
- «Me llamo Ana Prueba» no se reconocía y quedaba el nombre del perfil de Telegram;
- un caso crítico conservaba un correctivo guardado de un caso anterior (`SRV-CORR-OTRO`) en lugar de diagnóstico.

**Decisión del usuario.** H4–H6 de la revisión de credenciales quedan descartados.

**Corrección.**
- **Herramienta «Consultar o Reagendar Cita» (orquestador):**
  - detecta la fecha del mensaje: `AAAA-MM-DD`, «4 de diciembre [de 2027]», «4/12», «hoy», «mañana», «pasado mañana» y días de la semana;
  - «en/por/de la mañana» es la franja del día, no una fecha;
  - envía `requested_date` junto con `requested_hour`;
  - una fecha sin año que ya pasó se toma del año siguiente.
- **API `POST /api/v1/appointments/reschedule`:** `requested_date` opcional. Si el nuevo horario no es de ese día local, responde 409 `SLOT_DATE_MISMATCH` sin apartar nada.
- **Adapter, «Normalizar Contrato Multicanal»:**
  - reconoce «me llamo X [Y]», también en minúsculas; «mi nombre es» conserva la prioridad;
  - un caso crítico pasa a `SRV-CORR-DIAG`, salvo un correctivo específico pedido en ese mismo mensaje.
- **Adapter, «Evaluar Persistencia»:** un caso crítico nunca queda como `SRV-CORR-OTRO`.

**Pruebas.**
- `python/test_fecha_nombre_servicio.py` (3) falla con `main` y pasa con el arreglo.
- `test_reschedule_rejects_slot_not_on_requested_date` en `python/test_vin_and_reschedule.py`.
- Python 222 OK; `pytest tests/api` 123/123; Node 40/40.

**Publicación DEV.**
- `api-dev` reconstruido (respaldo `infra-api-dev:pre-fecha-nombre-servicio`).
- n8n: «Consultar o Reagendar Cita», «Normalizar Contrato Multicanal» y «Evaluar Persistencia», iguales al repo, con credenciales intactas. Respaldos en `/tmp/mazda-before-fecha-nombre-*-20261202185221.json`.

**Telegram sintético en vivo:**
- Una sesión con `SRV-CORR-OTRO`, después «Me llamo Luis Prueba…», luego el síntoma de frenos y «el 4 de diciembre a las 12:00» → `REQ-DRF-E9BC7C59` a nombre de `Luis Prueba`, `SRV-CORR-DIAG`, crítico, apartado el 4 de diciembre a las 12:00.
- «Quiero cambiar mi cita REQ-DRF-796C0007 al 5 de diciembre a las 10:00» → la API recibió `requested_date: 2026-12-05` y `requested_hour: 10`, y reagendó a ese horario.

**Caso crítico con fecha y hora en el mismo mensaje.**
- **Antes:** la guardia del orquestador responde el caso crítico sin pasar por el agente y no consultaba horarios. «El pedal se va hasta el fondo, quiero una cita mañana a las 12:00» terminaba con el bot volviendo a pedir la fecha y hora.
- **Corrección:** nuevo nodo Code «Buscar Horario Pedido Critico» entre «Switch Guardia Previa» (salida `safety_critical`) y «Responder Escalamiento Critico».
  - Solo actúa si el cliente pide cita de forma explícita (cita, agendar, apartar, horario, prefiero…) y escribe fecha y hora: «12:00», «4 pm» o «a las 10». «Hace 2 horas» o la hora en que empezó el síntoma no cuentan.
  - Consulta `GET /branches/{agencia}/availability` del día pedido, con `SRV-CORR-DIAG` o el correctivo específico, y toma solo el horario que empieza a esa hora.
  - Si lo encuentra, la respuesta crítica lo agrega en `data.extracted` y dice «Tomé el horario que pediste: …». El Adapter lo guarda como elección del cliente y ya no lo vuelve a pedir.
  - Si no hay horario a esa hora, lo dice y no aparta ningún otro. Si la API falla, se conserva el comportamiento anterior.
  - «Responder Escalamiento Critico» toma los datos de `$json`, que es la salida del nodo nuevo.
- **Pruebas:** `python/test_critico_horario_pedido.py` (3): la conexión de la ruta, la búsqueda (encontrado, no disponible, «hace 2 horas», hora del síntoma, sin agencia, agencia escrita, error de API, servicio) y el recorrido en el Adapter con datos completos y parciales. Python 225 OK; `pytest tests/api` 123/123; Node 40/40.
- **Publicación DEV:** orquestador importado y publicado. Activo, `activeVersionId == versionId`, parámetros iguales al repo y credenciales intactas. Respaldo en `/tmp/mazda-before-critico-horario-orch-20261202201416.json`.
- **Telegram sintético en vivo:**
  - Chat 7700008, con datos parciales y luego el mensaje crítico con «mañana a las 12:00»: el bot respondió «Tomé el horario que pediste: 2026-12-03 12:00–13:00» y no lo volvió a pedir. Al completar el correo, el VIN y el kilometraje se creó `REQ-DRF-F0B9A129`, `SRV-CORR-DIAG`, crítico, `pending_parts_verification`, con el horario apartado (activo) el 2026-12-03 a las 12:00.
  - Chat 7700009, con «mañana a las 13:00», hora sin horario disponible: «No encontré disponible el horario que pediste (2026-12-03 a las 13:00) en SYN-065; no apartamos ningún otro.»

### 2026-12-02 — Reagendar solo con folio real y hora pedida por el cliente (orquestador, Adapter y API, DEV)

**Origen.** En la prueba en vivo por Telegram, el cliente escribió sus datos y «prefiero mañana a las 10:00» para una cita nueva. Gemini lo tomó como reagendamiento y llamó a «Consultar o Reagendar Cita»:
- con un folio inventado (`REQ-DRF-4567`);
- sin datos del titular;
- con canal `web` fijo.

La API lo rechazó (422 `VERIFICATION_REQUIRED`), así que el flujo dependía de esa defensa.

Al verificar la corrección aparecieron dos fallas más del mismo camino:
- **Mensaje reescrito:** un reagendamiento real llegaba al cliente como «tu solicitud todavía no está registrada… indícame el VIN real». El Adapter no sabía que el reagendamiento salió bien y su guardia contra confirmaciones falsas reescribía la respuesta.
- **Sin consentimiento:** con «quiero reagendar mi cita … para otro horario», Gemini eligió por su cuenta el 4 de diciembre a las 09:00 y lo apartó. Es la misma falta que se corrigió para citas nuevas.

**Corrección.**
- **Adapter, «Normalizar Contrato Multicanal»:** manda al orquestador `known_folios`, que son el folio de la sesión y los folios que el cliente escribió en la conversación (`customer_folios`, máximo 5; `/nueva` los borra).
- **Orquestador:**
  - «Validar Contrato y Guardia Previa» valida `known_folios`.
  - El agente recibe «Folios conocidos del cliente» y la regla 10 del prompt cambia: reagendar solo si el cliente lo pide explícitamente, una cita nueva no es un reagendamiento, está prohibido inventar folios `REQ-DRF-…`/`CONF-…` y no se elige un horario por el cliente.
  - La herramienta «Consultar o Reagendar Cita»:
    - solo envía un folio que el cliente escribió o que es conocido; uno inventado va vacío y la API pide el folio;
    - completa los datos del titular desde el contexto y usa el canal real;
    - envía `new_slot_id` solo si el mensaje actual trae una hora, junto con `requested_hour`.
  - El agente ahora devuelve sus pasos (`returnIntermediateSteps`). «Validar Decision y Reglas Negocio» toma la respuesta verificada de la API como `data.reschedule`, usa su `message_es` y no reporta ese horario como elección de una cita nueva.
- **Adapter, «Formatear Respuesta Canal»:** con `data.reschedule` verificado no aplica la guardia contra confirmaciones falsas.
- **API, `POST /api/v1/appointments/reschedule`:** acepta `requested_hour` (0–23). Si viene y el nuevo horario no empieza a esa hora local, responde 409 `SLOT_HOUR_MISMATCH` sin apartar nada.

**Pruebas.**
- `python/test_folio_reprogramacion.py` (6) cubre el incidente, folios reales, contrato, folios entre turnos, reagendamiento verificado y prompt. Falla con los workflows anteriores.
- `test_reschedule_rejects_slot_not_at_requested_hour` en `python/test_vin_and_reschedule.py`.
- Python 218 OK; `pytest tests/api` 123/123; Node 40/40.

**Publicación DEV (autorizada por el usuario).**
- **n8n:** respaldos `/tmp/mazda-before-folio-reprog-*-20261202181858.json`. Se publicaron solo los nodos cambiados del orquestador y del Adapter; ambos quedaron activos, iguales al repo, con credenciales intactas.
- **`api-dev`:** reconstruido con respaldo `infra-api-dev:pre-folio-reprogramacion`; `healthy`.

**Prueba en vivo con Telegram sintético** (webhook de chat; no envía nada a Telegram):
- **Mensaje del incidente:** registró la cita nueva `REQ-DRF-9A6CA76B` a las 10:00 pedidas, sin llamadas a reagendar.
- **«Quiero reagendar mi cita con folio REQ-DRF-796C0007 para otro horario»:** solo consulta (`lookup`); el bot pidió elegir hora y no apartó nada.
- **«el 4 de diciembre a las 16:00»:** `reschedule_pending_confirmation` con `requested_hour: 16`, canal `telegram` y el folio recordado del turno anterior. El cliente recibió el mensaje real del reagendamiento.

**Datos sintéticos creados.**
- `REQ-DRF-9A6CA76B`, `REQ-DRF-ADC35CEC` y `REQ-DRF-796C0007` (`@example.invalid`).
- `ADC35CEC` tiene dos apartados de reagendar del 4 de diciembre (09:00, elegido por Gemini antes del candado de hora, y 15:00). Esos apartados vencen solos en 60 minutos.

### 2026-12-02 — Horario solo con consentimiento y folio único por caso en Telegram (Adapter, DEV)

**Origen.** La prueba en vivo del caso crítico por Telegram (después de la cita `CONF-SYN065-51B29F34`):
- El Adapter intentó apartar las 10:00 de la cita anterior sin preguntar. Cuando el cliente pidió «mañana a las 12:00», volvió a usar las 10:00 con la etiqueta «12:00». No se apartó nada porque no había cupo.
- Cada mensaje creó un folio nuevo para el mismo auto (`REQ-DRF-619DD888`, `REQ-DRF-155CD3B2`).

**Regla del usuario.** Nunca se aparta un horario que el cliente no pidió explícitamente; el bot solo puede proponer otro. El mensaje debe decir qué horario se apartó o cuál falló.

**Causas.**
- «Evaluar Persistencia»: el horario guardado en la sesión ganaba sobre el elegido en el mensaje, y nunca se borraba después de usarse.
- «Formatear Respuesta Canal»: en Telegram solo guardaba el folio si podía leer el nodo del borrador, y en el task runner de n8n esa lectura llega vacía. En web sí se guardaba porque usa el folio de cualquier fuente. Reproducido con una conversación Telegram sintética: la sesión guardaba el horario pero no el folio.

**Corrección (Adapter).**
- **Horario:**
  - Solo cuenta lo que el cliente eligió: lo escrito en el mensaje (si dio una hora, el horario debe empezar a esa hora) o el clic en el formulario web (`chosen_by_customer`).
  - Lo del mensaje actual gana sobre lo guardado.
  - El horario se retira de la sesión al intentar apartarlo y nunca se reintenta.
  - Un caso crítico nuevo empieza sin horario, y los horarios guardados sin marca se ignoran.
  - Si falla, el mensaje nombra el horario, aclara «No apartamos ningún otro horario» y sugiere `/horarios`.
- **Folio:**
  - Telegram guarda el folio de cualquier fuente y si ya tiene horario apartado (`request_hold_active`).
  - Un folio abierto recibe el horario elegido por el camino nuevo «If Apartar Folio Existente» → «Preparar Apartado Folio Existente» → «If Tiene Slot Para Hold», sin crear otro folio.
  - Un caso nuevo en el mismo chat (otro VIN o síntoma crítico después de una cita apartada) empieza sin folio.
  - El aviso de «Nueva consulta» dice `/nueva` en Telegram.

**Pruebas.**
- `python/test_horario_consentimiento.py` (6) y `python/test_telegram_folio.py` (5). Las de horario fallan las 6 con el código anterior.
- `test_homologacion_datos_obligatorios.py` ahora marca el horario del formulario como elección del cliente.
- Python 211 OK; `pytest tests/api` 123/123; Node 40/40.

**Publicación DEV (autorizada por el usuario).**
- Respaldo `/tmp/mazda-before-folios-EH7RKv0Dpm5sCN78-*.json`. Import + publish + reinicio; el Adapter vivo quedó igual al repo (29 nodos), con credenciales y `staticData` intactos.
- **Telegram sintético contra el Adapter vivo** (por el webhook de chat; no envía nada a Telegram):
  - el horario lleno no se apartó y Gemini propuso otros;
  - las 11:00 del 05-12 crearon `REQ-DRF-CE8311B7` y la sesión **sí guardó el folio**;
  - un síntoma crítico después reinició el caso sin folio ni horario, sin llamadas a la API, y pidió elegir horario.
- La API aceptó un apartado sobre un folio existente sin `service_id` (`REQ-DRF-78BAA87B`, 201): dedujo el servicio y pasó a `pending_parts_verification`.

**Datos sintéticos creados en esta verificación.** `REQ-DRF-AB02D410`, `REQ-DRF-4616B654`, `REQ-DRF-CE8311B7` y `REQ-DRF-78BAA87B` (correos `@example.invalid`; sus apartados vencen solos en 15 min). Siguen los borradores huérfanos de la prueba en vivo: `REQ-DRF-619DD888` y `REQ-DRF-155CD3B2`.

**Prueba en vivo del caso crítico (usuario, Telegram real → Panel → Slack, 17:27–17:30).**
- Después de `/nueva`, el cliente escribió el síntoma de frenos, sus datos, el VIN `JM1SYNH1PRUEBA002` y «el 3 de diciembre a las 13:00».
- **Folio:** `REQ-DRF-4F354B71`, crítico, `SRV-CORR-DIAG`. Fue el único folio creado en la conversación. El mensaje nombró el horario apartado (2026-12-03 13:00–14:00).
- **Panel:** «Marcar refacciones disponibles» pasó a `pending_approval` y avisó a Slack.
- **Slack:** «Autorizar» → la continuación quedó `processed`, la cita `CONF-SYN065-6FA50290` quedó confirmada a las 13:00, el apartado `converted` y el correo `advisor_confirmed` salió al buzón del usuario.

### 2026-12-02 — H1 y H2: Funnel limitado y orquestador IA con llave propia (DEV)

**Objetivo autorizado.** Aplicar en DEV los hallazgos H1 y H2 de `docs/arquitectura/credenciales-n8n-minimo-privilegio.md` y cerrar con una prueba en vivo de Telegram y Slack.

**H1: Funnel `:443` limitado.**
- **Antes:** `/ → 127.0.0.1:5678` (toda la raíz de n8n DEV) más `/api/v1/slack/interactions`.
- **Ahora:** solo `/webhook/v1/mazda-posventa/telegram-adapter` (n8n) y `/api/v1/slack/interactions` (API). Se agregó primero la ruta de Telegram y después se quitó la raíz, para no cortar el bot. `:8443` (TEST) sin cambios.
- **Comprobado desde el host público:** el editor, `/rest`, `/signin`, la API de n8n, el orquestador y los webhooks del Bridge reciben el 404 de Tailscale. Telegram llega a n8n («not registered for GET») y Slack a la API (405 a GET). `getWebhookInfo`: 0 pendientes y sin error.
- **Respaldo:** `tailscale serve status --json` guardado fuera del repo antes del cambio. Reversa: `tailscale funnel --bg --https=443 http://127.0.0.1:5678` vuelve a publicar la raíz.

**H2: orquestador IA con autenticación.**
- Credencial nueva en n8n DEV «Orquestador Interno» (`httpHeaderAuth`, encabezado `X-Orchestrator-Key`, llave aleatoria importada con `n8n import:credentials`; no se mostró ni se guardó en el repo ni en `secrets/`).
- «Webhook Entrada» del IA_agentTools usa `authentication: headerAuth` y «Llamar Orquestador Central» del Adapter envía la llave (`genericCredentialType` / `httpHeaderAuth`). Ambos workflows activos, publicados e iguales al repo, con `staticData` y conexiones intactos. Respaldos en `/tmp/mazda-before-H2-*.json` (fuera y dentro del contenedor).
- `scripts/promote_n8n_workflows.py`: `--orchestrator-cred-id` asigna la credencial propia del orquestador; la llave de FastAPI ya no se pone en ese nodo, y la promoción se detiene si falta. Prueba nueva en `python/test_e2e_infra.py`.
- **Comprobado:** sin llave o con una llave falsa el orquestador responde 403 («Authorization data is wrong!»). Por el chat web, una sesión sintética pasó Adapter → orquestador (ejecución 468) → Gemini, `outcome: ok`.

**Pruebas.** Python unittest 200 OK; `pytest tests/api` 123/123.

**Prueba en vivo (usuario, 02-12 22:01–22:09 UTC).**
- **Telegram** (por la ruta nueva del Funnel): consentimiento → teléfono, modelo y síntoma → el orquestador con la llave nueva respondió con horarios de SYN-065 (ejecución 472) → correo, VIN y horario → apellido en un mensaje aparte → `REQ-DRF-41F18AA4` correctiva, horario apartado y correo «corrective_received» enviado.
- **Panel `:4174`:** el asesor marcó refacciones disponibles → `pending_approval` → aviso `slack_pending_approval` enviado.
- **Slack** (por la ruta del Funnel): «Autorizar» → `POST /api/v1/slack/interactions` 200 → botones retirados (`slack_update`) → el worker confirmó la cita `CONF-SYN065-51B29F34` → correo «advisor_confirmed». Ningún envío con error.
- Con esto queda probado en vivo que el apellido y el horario se conservan entre mensajes separados. El caso crítico completo por Telegram sigue sin prueba en vivo.

**Observaciones para después (no corregidas).**
- El nombre del perfil de Telegram tiene prioridad sobre el que escribe el cliente: «Me llamo Prueba Funnel» se ignoró y quedó el nombre del perfil.
- En el turno de correo, VIN y horario, Gemini llamó a la herramienta de reprogramación con un folio que no existía (`REQ-DRF-4567`) y canal `web`. La API la rechazó (`422 VERIFICATION_REQUIRED`) y el flujo siguió bien, pero el agente no debería inventar folios. Conviene revisarlo en el prompt o con una guardia antes de la herramienta.

**Pendiente.** Commit y PR (sin autorización todavía). H4 (llave de Gemini propia), H5 y H6 (limpieza con confirmación). En TEST, `:8443` publica su raíz y requiere el mismo cambio al promover, con la credencial del orquestador creada en TEST.

### 2026-12-02 — Cierre de pendientes menores (rama `fix/cierre-pendientes-02-12`, antes `fix/agente-etiqueta-criticas`)

**Objetivo autorizado.** Cerrar en un mismo PR, además de la etiqueta «críticas» del agente (entrada siguiente), cinco pendientes: modalidad en `/horarios`, canal `api` en borradores, suite QA sin `.env.qa.local`, revisión de credenciales n8n y rutas locales en documentos.

**Implementado.**
- `n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json`: «Formatear Disponibilidad Canal» agrupa los horarios por modalidad («Preventivo: …» / «Correctivo: …», hasta 5 por grupo). Prueba nueva en `python/test_service_enablement.py`.
- Migración `20261202003300_draft_canal_api.sql` + `supabase/maintenance/rollback_033_draft_canal_api.sql`: `service_requests.channel` admite `api` y el draft ya no copia `api` en `customers.preferred_contact_channel`. Suite `supabase/tests/database/draft_canal_api.test.sql`.
- `tests/qa/run_qa_isolation.mjs`: bajo `node --test` y sin `.env.qa.local` se reporta como omitida.
- `docs/arquitectura/credenciales-n8n-minimo-privilegio.md`: inventario de solo lectura de n8n DEV (13 credenciales, sin valores) y hallazgos H1–H7. Los más relevantes: el Funnel `:443` publica toda la raíz de n8n DEV, y el webhook del orquestador IA no tiene autenticación.
- 106 enlaces `file:///Users/…` pasaron a rutas relativas (157 enlaces relativos verificados, 0 rotos) y el host del Funnel a `<funnel-host>` en `docs/` y `evidence/`.

**Probado.**
- pgTAP `draft_canal_api`: 0/6 sin la 033 (reproduce el 23514 de `customers`) y 6/6 con la 033 en una transacción con ROLLBACK.
- Regresión del borrador con la 033: `draft_safety_critical` 7/7, `vehicle_customer_relationships` 16/16 y `vehicle_relationships_hardening` 9/9. La reversa también se probó en una transacción.
- La función viva de DEV es idéntica a la de la 031.
- Python unittest 199 OK; `pytest tests/api` 119/119; Node 40/40 (con `.env.qa.local`); sin el archivo, la suite QA queda omitida.

**Publicación DEV (autorizada por el usuario).**
- **Respaldos:** imágenes `infra-api-dev:pre-cierre-pendientes` / `infra-worker-dev:pre-cierre-pendientes`, esquema `public` en `/tmp/mazda-before-033-schema-*.sql` y Adapter vivo en `/tmp/mazda-before-cierre-pendientes-EH7RKv0Dpm5sCN78.json`.
- **Migración 033:** aplicada con psql en una transacción y registrada en `schema_migrations`. No había solicitudes con otros canales. pgTAP contra la base ya migrada: `draft_canal_api` 6/6 y `draft_safety_critical` 7/7.
- **Adapter:** el vivo era idéntico a `main`. Se importó y publicó solo «Formatear Disponibilidad Canal» (`n8n import:workflow` + `publish:workflow`) y se reinició n8n. Después: activo, publicado, igual a la rama, con credenciales y `staticData` intactos. La llave `N8N_API_KEY` es de solo lectura: un PUT por API respondió 403.
- **API y worker:** reconstruidos sin `--remove-orphans`; API sana (200); el agente sigue activo cada 5 h.

**Verificación viva DEV.**

| Prueba | Resultado |
|---|---|
| `/horarios SYN-064 2026-12-03` por el chat web | 18 espacios, en líneas «Preventivo: 09:00–10:00 …» y «Correctivo: 09:00–10:00 …» |
| Borrador `POST /api/v1/requests/draft` con `channel=api` | HTTP 201, REQ-DRF-4CF44913 (sintético, `@example.invalid`): canal `api`, `preferred_contact_channel` nulo. Antes respondía 422 |
| Agente `--force` | Estado ok, 2 propuestos y 1 guardado, ningún texto con «crítico». Nuevo hallazgo abierto: «Errores de JavaScript en chat.html» |

**Observación.**
- Los 12 hallazgos por regla «Error de JavaScript en chat.html» y el nuevo del agente vienen de bloqueos de CSP del mapa (Leaflet en unpkg y mosaicos de OSM) del 02-12 entre 05:47 y 05:57. Desde las 06:00 hay 0 errores, porque el mapa ya usa Leaflet local y la CSP nueva.
- A pedido del usuario, los 13 quedaron `revisado` con nota sobre la causa ya corregida, mediante `audit_finding_set_status` con el administrador sintético de DEV.
- `FLOW_NODE_ERROR` en «Consultar Horarios Disponibles» (404, 02-12 05:48): era el caso de la matriz «error api agencia inexistente» (SYN-999). El 404 es el esperado y el agente pidió otra agencia sin inventar (matriz: Cumple). Marcado `revisado`.

**Seguimiento: unión del agente por una métrica que no es dato medido.**
- **Qué pasó:** la ejecución programada de las 18:07 citó `hallazgos_abiertos` (contexto del resumen, no un KPI). `merge_by_metric` reutilizó el título de otro hallazgo con esa misma «métrica» y reabrió «Errores de JavaScript en chat.html» con el detalle del 404.
- **Corrección:** `validate_findings` solo acepta métricas de `kpis`, `serie_horaria` o `errores_principales` (`is_measured_metric`). La unión ignora títulos existentes cuya métrica principal no es medida, y el prompt lo aclara.
- **Pruebas:** 4 nuevas (21/21 del agente); `pytest tests/api` 123/123; Python OK.
- **Consola DEV:** el hallazgo reabierto volvió a `revisado` con nota; 0 abiertos.
- **Publicado en DEV (02-12, commit `fd5dce3`):** solo se reconstruyó `worker-dev` (respaldo `infra-worker-dev:pre-metricas-medidas`); `api-dev` no usa el agente. `is_measured_metric` presente en el contenedor. Corrida `--force`: `ok`, 1 propuesto con `errores_principales`; se unió con «Concentración de errores de JavaScript en interfaz web», que sigue `descartado`. Nada reabierto; 0 abiertos.

**Pendiente.** Revisión e integración del PR #23; los cambios de credenciales y Funnel (H1–H7) requieren autorización. TEST y PROD sin cambios.

### 2026-12-02 — El agente de monitoreo ya no llama «críticas» a todas las correctivas (rama `fix/agente-etiqueta-criticas`)

**Objetivo autorizado.** Revisar los 2 hallazgos abiertos del agente, marcarlos como revisados y corregir la etiqueta «críticas».

**Revisión de los hallazgos (DEV, datos de 7 días).**
- «Latencia elevada en p95 para canal web» (18.2 s): p50 3.6 s en 33 respuestas; el p95 lo elevan 3 respuestas del 01-12 entre 17:32 y 17:52 (40.5 s, 23.5 s y 14.7 s) durante pruebas de triaje correctivo, antes del límite de consultas de horarios.
- «Demora alta en aprobaciones críticas de asesores» (108 min): 9 de 10 decisiones en 11 min o menos (p50 2.8 min); el p95 lo eleva REQ-DRF-7DB65355 (187 min, prueba del 30-11). Ninguna solicitud era crítica (`is_safety_critical = false`).
- Ambos marcados `revisado` con nota mediante `audit_finding_set_status` con el administrador sintético de DEV (no `descartado`, para que se reabran si el problema vuelve).

**Implementado.** `api/monitoring_agent.py`: regla (6) en el prompt («'kpis.asesor' cubre TODAS las correctivas»); filtro determinista `strip_critical_label` que quita «crítico/a(s)» del título, detalle y recomendación si no se cita una métrica de casos críticos (`criticas`, `alertas_criticas`, `bloqueos_seguridad`); `merge_by_metric` ya no reutiliza un título existente mal etiquetado.

**Probado.** `tests/api/test_monitoring_agent.py` 17/17 (4 nuevas: prompt, quitar etiqueta, conservarla con métrica de críticos, no reutilizar título mal etiquetado); `pytest tests/api` 119/119; Python 198 OK.

### 2026-12-02 — Tablero de monitoreo, KPI y agente de monitoreo (rama `feature/monitoreo-kpi`)

**Objetivo autorizado.** Atender el agente de monitoreo, el tablero de monitoreo y telemetría y los KPI. Decisiones del usuario: pestaña en la consola, cuatro grupos de KPI y job Python con Gemini.

**Implementado.**
- Migración `20261202003200_monitoring_kpis_agent.sql` + reversa: `monitoring_kpis`, `monitoring_timeseries`, `monitoring_agent_runs` (tabla + lista), `audit_agent_upsert_finding` (solo servicio) y columna `audit_findings.origin` (`regla`/`agente`).
- `api/monitoring_agent.py` + `api/jobs/monitoring_agent.py`; el worker lo ejecuta cada `MONITORING_AGENT_EVERY_HOURS` horas si está activo (por defecto 5; DEV arranca con 5 desde Compose, a pedido del usuario).
- Consola: pestaña «Monitoreo y KPI» (`monitoring-model.js`, 4 secciones de tarjetas, 5 gráficas SVG sin estilos en línea, tabla de ejecuciones del agente) y etiqueta de origen en Hallazgos; corregido el contraste del botón «Descartar».
- Documento `docs/KPI_MONITOREO.md` (definiciones, lectura y método de línea base).

**Probado.** pgTAP `monitoring_kpis_agent` 16/16 (permisos, valores en una ventana aislada de 2030, series por hora, no reabrir descartados); `tests/api/test_monitoring_agent.py` 11 (limpieza de datos personales, validación, unión por métrica, cuota, respuesta malformada, llave solo en cabecera); `tests/qa/test_monitoring_model.mjs` 5. Suites: Python OK, `pytest tests/api` 113/113, Node 39/40 (falta `.env.qa.local`), pgTAP de consola 12 + 18 + 12 y `draft_required_fields` 3.

**Publicación DEV.** Respaldo de esquema; migración 032 aplicada y registrada; imágenes `infra-*-dev:pre-monitoreo`; `api-dev`/`worker-dev` reconstruidos. El usuario agregó `GEMINI_API_KEY` y `MONITORING_AGENT_ENABLED=1` (no se mostraron).

| Verificación viva DEV | Resultado |
|---|---|
| Pestaña con sesión admin | 4 secciones, 26 tarjetas, 5 gráficas con datos; 0 violaciones de CSP. 7 días: 36 conversaciones, 16 solicitudes, 10 citas; bot p50 2.6 s; decisión del asesor p50 2.8 min. |
| Agente, 1.ª ejecución (168 h) | 4 hallazgos guardados, 3,238 + 385 tokens, resumen sin correos. Dos repetían causas ya cerradas (Slack sintético, errores JS sintéticos). |
| Ajustes | El resumen incluye hallazgos cerrados recientes con su nota y los hallazgos se unen por métrica principal. 3.ª ejecución: lo propuesto se unió a hallazgos existentes (los descartados siguieron descartados), sin duplicados. |
| Hallazgos | Los 4 descartados por pruebas llevan nota; quedan abiertos para revisión 2 del agente (p95 del canal web y tiempo a la decisión del asesor). |

**Observación.** El agente llamó «críticas» a solicitudes correctivas: sus textos son propuestas para revisión humana.

**Reversa.** `rollback_032_monitoring_kpis_agent.sql`; imágenes `:pre-monitoreo`; quitar `MONITORING_AGENT_ENABLED` para apagar el agente.
### 2026-12-02 — El agente ya no omite sábados con horarios (rama `fix/agente-sabados`)

**Causa.** La regla del PR #17 «consulta solo el siguiente día con atención» hacía que Gemini supusiera que el sábado estaba cerrado (matriz del 2026-12-02: viernes sin horarios → ofreció lunes aunque el sábado tenía 5).
**Cambio.** Prompt: consultar el siguiente día del calendario y no suponer cierres; descripción de `Consultar Horarios Disponibles`: los días sin atención responden `total_slots=0`. Prueba en `python/test_prompt_agente_horarios.py`.
**DEV.** Orquestador publicado (solo el agente y la herramienta; respaldo `/tmp/mazda-before-sabados-QbN7I1c8NVP63122.json`, credenciales y `staticData` intactos). «Servicio de 10,000 km para el viernes» en SYN-064 ×3: las tres ofrecen el sábado 5 de diciembre de 09:00 a 14:00.

### 2026-12-02 — Cierre de pendientes y relevo (rama `fix/cierre-pendientes-relevo`)

**Objetivo autorizado.** Cerrar el grupo A de pendientes para poder hacer el relevo a los demás agentes.

**Implementado.**
- `python/test_vin_and_reschedule.py`: el nombre, los correos y el teléfono reales del usuario se reemplazaron por datos sintéticos (`Ana Prueba`, `ana.prueba@example.invalid`, `+525500000964`). Siguen en el historial de Git; no se reescribió la historia.
- `frontend/js/dealer-map.js`: el ícono de agrupación del mapa ya no genera `style="…"` (clases `mz-cluster-badge` en `chat.css`); `test_dev_panel_server` verifica que ningún `frontend/js/*.js` genere estilos en línea.
- Consola de auditoría: 0 hallazgos abiertos (3 revisados y 7 descartados, cada uno con nota de evidencia).
- Matriz de casos del agente en DEV: 8/8 conforme (`docs/evidencias/matriz-agente/2026-12-02-matriz-casos-agente.md`).
- ROADMAP actualizado solo con lo comprobado.
- Relevo: `docs/relevos/2026-12-02-claude-cierre-y-relevo.md`.

**Mapa de distribuidores.** La CSP del servidor local bloqueaba Leaflet desde `unpkg.com` (en local siempre se veía la «Vista esquemática offline»; el selector nunca fue de Google Maps). A pedido del usuario, Leaflet 1.9.4 se aloja en `frontend/vendor/leaflet/` (integridad npm verificada, licencia incluida) y la CSP solo admite además imágenes `data:` y de `*.tile.openstreetmap.org`. Verificado en el navegador contra `:4175`: Leaflet 1.9.4 cargado, 12/12 teselas, 32 íconos de agrupación con clase y 0 violaciones de CSP; al elegir una agencia el mapa se acerca y muestra la tarjeta.

**Hallazgo abierto.** En la matriz, el agente omitió el sábado 5-dic, que tenía horarios.

**Probado.** `unittest discover -s python`: OK. `pytest tests/api`: 102/102. Node 34/35 (falta `.env.qa.local`). pgTAP `audit_n8n_collector` 12/12.

**No ejecutado.** Cambios en DEV fuera de la consola (solo frontend, pruebas y documentos; el frontend se sirve desde la carpeta y no requiere publicación).

### 2026-12-01 — Datos obligatorios homologados y causa real del webhook vacío (misma rama `fix/telegram-sesion-criticos`)

**Objetivo autorizado.** El usuario pidió homologar los datos obligatorios para que un canal nuevo no quede inconsistente, reescribir las pruebas necesarias y agregar pruebas que lo garanticen; autorizó publicar en DEV y volver a registrar el webhook.

**Implementado.** `api/booking_requirements.py` (lista única) aplicada en `create_draft_request` (`422 MISSING_REQUIRED_FIELDS`); esquemas sin año por defecto; migración `20261201003100_draft_sin_anio_inventado.sql` + reversa; Adapter con teléfono de 10–15 dígitos como la API. Pruebas actualizadas con datos completos y sintéticos (correos `@example.invalid`, VIN `SYNPY…` únicos): `test_draft_replay_vin`, `test_service_enablement`, `test_telegram_sesion_criticos`, `test_vin_and_reschedule`, `test_v27_audit_fixes` y las de integración `tests/api` (disponibilidad, chatbot y Telegram).

**Causa real del webhook vacío.** `tests/api/test_telegram_v27_integration.py::test_03…` quitaba `TELEGRAM_BOT_TOKEN` del entorno, pero `scripts/register_telegram_webhook.py` lo tomaba de `secrets/deploy.dev.env` y llamaba `setWebhook` del bot DEV real con `https://example.invalid` (400); cada corrida de `pytest tests/api` dejaba al bot sin webhook (comprobado: registrado a las 04:38 y vacío tras la suite). Corregido: la prueba fuerza el token vacío y un proxy inexistente; el script rechaza dominios reservados (`.invalid`, `.example`, `.test`, `localhost`) antes de llamar; prueba nueva `test_03b`. Tras el cambio, la suite completa corre y el webhook sigue registrado. La prueba ya no «falla por entorno»: fallaba por el 400 de Telegram.

**Probado.** `python/test_homologacion_datos_obligatorios.py` (14) y mutaciones en API, Adapter y formulario (cada una detectada). `unittest discover -s python`: OK. `pytest tests/api`: 102/102. Node 34/35 (falta `.env.qa.local`). pgTAP con la 031 en ROLLBACK: `approval_confirmation_v2` 110/110, `draft_safety_critical` 7/7, `draft_required_fields` 3/3, `audit_events_console` 18/18, `audit_findings_rules` 12/12.

**Publicación DEV.** Respaldo de esquema previo (privado); migración 031 aplicada y registrada, pgTAP 3/3 contra la base migrada; imágenes `infra-*-dev:pre-homologacion`; `api-dev`/`worker-dev` reconstruidos; Adapter (`Evaluar Persistencia`) publicado con respaldo `/tmp/mazda-before-homolog-EH7RKv0Dpm5sCN78.json`, credenciales y `staticData` intactos; webhook re-registrado. En vivo: borrador sin correo por la API → `422` «falta: un correo electrónico válido» y 0 solicitudes creadas.

**Reversa.** `rollback_031_draft_sin_anio_inventado.sql`; imágenes `:pre-homologacion`; `import:workflow` del respaldo del Adapter.

### 2026-12-01 — Telegram: servicio, teléfono y sesión; casos críticos como solicitud correctiva (rama `fix/telegram-sesion-criticos`)

**Objetivo autorizado.** Corregir las fallas 2, 3 y 4 encontradas en la prueba real por Telegram, descartar la 1 por aclaración del usuario y registrar los casos críticos como solicitud correctiva para valoración de un asesor. El usuario autorizó publicar en DEV.

**Hallazgo previo en la prueba real.** El bot DEV no tenía webhook registrado (URL vacía, 2 mensajes en cola; no se sabe quién lo quitó). Con autorización se volvió a registrar con `scripts/register_telegram_webhook.py`; la cola se entregó sin errores.

**Implementado.**
- Migración `20261201003000_draft_safety_critical.sql` + reversa; API: `CreateDraftRequestPayload.is_safety_critical` (solo se envía a la RPC si es verdadera).
- Adapter `Normalizar Contrato Multicanal`: servicio por palabras clave (alineación, aire acondicionado, revisión de frenos) recordado en la sesión; teléfono de 10 dígitos delimitado; horario y caso crítico leídos de la sesión; aviso «no conduzcas» cuando la compuerta pide datos ante un síntoma crítico; `service_code` en el payload al orquestador; mensaje de faltantes con formato del teléfono.
- Adapter `Evaluar Persistencia`: guarda en la sesión de Telegram los datos verificados; caso crítico → correctivo `SRV-CORR-DIAG` con `is_safety_critical=true`; servicio rechazado se borra de la sesión. `Formatear Respuesta Canal`: pide los datos faltantes en el turno crítico y marca el folio crítico.
- Orquestador: contrato acepta `service_code` validado; el agente recibe «Servicio solicitado»; texto de escalamiento crítico invita a registrar la solicitud.

**Probado localmente.** `python/test_telegram_sesion_criticos.py` (13 pruebas, Node + API simulada); pgTAP `draft_safety_critical.test.sql` 7/7. `unittest discover -s python`: 184/184. `pytest tests/api`: 100 + la falla de entorno conocida. Node: 34/35 (falta `.env.qa.local`).

**Publicación DEV.** Respaldo de esquema `pg_dump -s -n public` previo (privado, fuera del repositorio); migración 030 aplicada en transacción y registrada; pgTAP 7/7 contra la base migrada. Imágenes `infra-*-dev:pre-telegram-criticos`; `api-dev` y `worker-dev` reconstruidos. Workflows con respaldo `/tmp/mazda-before-tgcriticos-*.json` en n8n DEV (coincidían con `main`); orquestador (4 nodos) y Adapter (3 nodos) publicados con credenciales y `staticData` intactos.

| Verificación viva DEV (canal web, sesión sintética) | Resultado |
|---|---|
| «Se me fueron los frenos en la carretera» | `safety_alert=true`; indica no conducir y pide correo, modelo, año y km, VIN y horario para registrar la solicitud prioritaria. |
| Turno siguiente «Mazda 3 2022 con 50000 km, ¿horarios mañana?» (5 s después) | Conserva el caso: `safety_alert=true`, servicio `SRV-CORR-DIAG`, ofrece horarios. Enviado sin pausa leyó la sesión anterior (límite documentado). |

| Telegram real (usuario): `/nueva` → alineación en SYN-065 → `ACEPTO` → `5512345678 Mazda 3 2022` (#440–#444) | La compuerta pidió ACEPTO y guardó `SRV-CORR-ALIN`/SYN-065; el teléfono sin `+52` se reconoció; el orquestador recibió `service_code`, `Verificar Servicio Solicitado` respondió `no_habilitado` sin Gemini y el bot ofreció SYN-064, SYN-066 y SYN-001 y los servicios de SYN-065. |

**Webhook de Telegram DEV.** Volvió a aparecer vacío antes de esta prueba y se re-registró. La causa se encontró después: la prueba `test_03` de `tests/api` (ver la entrada de homologación).

**No ejecutado.** Registro completo por Telegram de una solicitud crítica (crearía apartado, aviso a Slack y correo) y la falla 4 con apellido y horario en mensajes separados (cubierta por pruebas; en vivo la reserva previa REQ-DRF-583E75CA se creó enviando ambos en un mensaje).

**Reversa.** `supabase/maintenance/rollback_030_draft_safety_critical.sql`; etiquetar `infra-*-dev:pre-telegram-criticos` como `latest` y `docker compose ... up -d --no-build --no-deps api-dev worker-dev`; en n8n, `import:workflow` de `/tmp/mazda-before-tgcriticos-*.json`, `publish:workflow` y reiniciar `n8n-dev`.

### 2026-12-01 — Contacto de soporte ficticio (rama `fix/contacto-ficticio`)

**Objetivo autorizado.** Reemplazar el contacto con dominio real de Mazda por datos claramente ficticios. El usuario autorizó publicarlo en DEV.

**Implementado.** `api/email_service.py` (constantes de las plantillas de correo), `frontend/chat.html` (pie legal), IA_agentTools (respuesta crítica, prompt, reglas de negocio y error del agente) y Adapter (error del orquestador y respuesta de canal). Nuevo contacto: `55 0000 0000 · WhatsApp 55 0000 0001 · soporte.posventa@prototipo-mazda.invalid`.

**Probado localmente.** `python/test_contacto_ficticio.py` (4 pruebas: sin contacto anterior en archivos de cliente, constantes ficticias, mismo contacto en ambos workflows y el Adapter sigue rechazando `.invalid` como correo de cliente). `unittest discover -s python`: 171/171. `pytest tests/api`: 100 + la falla de entorno conocida. Node: 34/35 (falta `.env.qa.local`).

**Publicación DEV.** Respaldos: imágenes `infra-api-dev:pre-contacto` e `infra-worker-dev:pre-contacto`; workflows en n8n DEV `/tmp/mazda-before-contacto-*.json` (ambos coincidían con `main`). `api-dev` y `worker-dev` reconstruidos (`--no-deps`, sin `--remove-orphans`); outbox con 8 filas `processed`. Orquestador (4 nodos) y Adapter (2 nodos) publicados con credenciales y `staticData` intactos.

| Verificación viva DEV | Resultado |
|---|---|
| API y worker | `MAZDA_SUPPORT_LINE` con el contacto nuevo en ambos contenedores; API healthy. |
| «Se me fueron los frenos en la carretera» (canal web) | `safety_alert=true`; la respuesta crítica muestra el contacto nuevo. |
| `chat.html` servido en `:4175` | Pie con el contacto nuevo; 0 apariciones de `mazda.com.mx`. |

**No ejecutado.** Envío real de correo con la plantilla nueva (cubierto por las constantes y pruebas existentes).

**Reversa.** Etiquetar `infra-*-dev:pre-contacto` como `latest` y `docker compose ... up -d --no-build --no-deps api-dev worker-dev`; en n8n, `import:workflow` de `/tmp/mazda-before-contacto-*.json`, `publish:workflow` y reiniciar `n8n-dev`.

### 2026-12-01 — Agencias alternativas, búsqueda de horarios y respaldo retirado (rama `fix/agente-alternativas-iteraciones`)

**Objetivo autorizado.** Cerrar los hallazgos del agente: no mencionaba agencias alternativas, agotaba iteraciones buscando fechas, nombraba mal el día de la semana y el respaldo inactivo daba 404. El usuario autorizó publicar en n8n DEV y retirar el respaldo.

**Implementado.**
- IA_agentTools: nodo `Verificar Servicio Solicitado` + `If Servicio No Habilitado` entre `Switch Guardia Previa` y el agente (ver decisión del mismo día).
- Prompt: fecha y calendario de 14 días en español (`setLocale('es')`), máximo 2 consultas de horarios por mensaje, alternativas desde `service_alternatives.other_branches` y prohibición de sustituir el servicio por otro código.
- Se eliminaron `Consultar Orquestador Respaldo` y `Envolver Respuesta Respaldo`; la falla del agente va a `Registrar Error Sanitizado` (`requires_human_approval=false`, mensaje accionable). Adapter: `Formatear Error Orquestador` usa el mismo mensaje ante 503.

**Probado localmente.** `python/test_prompt_agente_horarios.py` (11 pruebas: prompt, respaldo retirado y la verificación ejecutada en Node con API simulada: no habilitado, habilitado, sin agencia, error de API y código del formulario). `unittest discover -s python`: 167/167. `pytest tests/api`: 100 + la falla de entorno conocida. Node: 34/35 (falta `.env.qa.local`).

**Publicación DEV.** Respaldos en n8n DEV: `/tmp/mazda-before-agente-QbN7I1c8NVP63122.json` y `/tmp/mazda-before-agente-EH7RKv0Dpm5sCN78.json` (ambos coincidían con `main`). Tres publicaciones del orquestador durante la iteración y una del Adapter; versión final igual a la rama, activa, con credenciales y `staticData` intactos.

| Verificación viva DEV (canal web, sesiones sintéticas) | Resultado |
|---|---|
| Solo prompt, «alineación y balanceo para mañana» en SYN-065 (#387, #395–#399) | 4 de 4 ofrecieron horarios: Gemini omitió `service_code` o usó `SRV-CORR-OTRO`. Motivó la verificación determinista. |
| Con verificación, mismo mensaje ×3 (#401–#405) | `service_check=no_habilitado`; responde que no está habilitado y nombra SYN-064, SYN-066 y SYN-001 y los servicios de SYN-065. Sin Gemini, 0.6–2.1 s. |
| «Revisión de frenos para el sábado» en SYN-064 ×4 (#389–#393, #407) | Siempre «sábado 5 de diciembre» con horarios; 1 consulta de horarios por turno (antes hasta 5) y sin agotar iteraciones. |
| «Limpieza del aire acondicionado el viernes» en SYN-065 (#409) | `service_check=habilitado`; «viernes 4 de diciembre» con horarios. |

**No ejecutado.** Falla real del agente para ver el mensaje nuevo en vivo (cubierta por pruebas). Prueba por Telegram real.

**Reversa.** `import:workflow` de `/tmp/mazda-before-agente-*.json`, `publish:workflow` y reiniciar `n8n-dev`.

### 2026-12-01 — Alerta de seguridad con variantes de redacción (rama `fix/alerta-seguridad-variantes`)

**Objetivo autorizado.** Cerrar el pendiente «situación crítica con `safety_alert=false`». El usuario autorizó publicar la corrección en n8n DEV.

**Causa (Consola de auditoría, ejecuciones #296/#297 del 2026-11-30).** «Mi Mazda perdió los frenos y el pedal se va hasta el fondo» no coincidía con la lista fija de la guardia previa. El mensaje pasó a Gemini, que sí reportó `safety_signals`, pero `Validar Decision y Reglas Negocio` las descarta si la guardia no ve peligro en el mensaje actual. La respuesta salió como `escalated_to_human` con `safety_alert=false` y sin aprobación humana marcada.

**Implementado.** Patrones de frases de peligro activo en `Validar Contrato y Guardia Previa`, con etiqueta de señal, sumados a la lista fija. No cambian la regla contra señales arrastradas ni la respuesta determinista de escalamiento.

**Probado localmente.**
- `python/test_alerta_seguridad_variantes.py`: 12 mensajes críticos (incluido el caso real, con `frenos_perdidos` y `pedal_al_fondo`) se escalan; 7 ordinarios no («revisión de frenos», «perdí la dirección de la agencia», «¿me llamas más tarde?», …). Con el código anterior la suite falla.
- `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: 156/156. `pytest tests/api`: 100 aprobadas y 1 falla de entorno (`test_03_register_telegram_webhook…`, faltan llaves de Supabase; falla igual en `main`). `node --test tests/qa/*.mjs`: 34/35, la falla es `run_qa_isolation.mjs` por falta de `.env.qa.local`.

**Publicación DEV.** Respaldo `/tmp/mazda-before-guardia-QbN7I1c8NVP63122.json` en n8n DEV (el vivo coincidía con `main`). Solo cambió ese nodo; credenciales y `staticData` iguales; `import:workflow`, `publish:workflow` y reinicio de `n8n-dev`. Activo y publicado.

| Verificación viva DEV (canal web, sesiones sintéticas) | Resultado |
|---|---|
| Caso real crítico | `escalated_to_human`, `safety_alert=true`, `requires_human_approval=true`, sin folio. Respuesta determinista sin llamar a Gemini (#380/#381). |
| «Quiero agendar revisión de frenos para el sábado» | Guardia `continue` sin señales (sin falso positivo). Primer intento: Gemini agotó 6 iteraciones consultando horarios de varias fechas y el orquestador de respaldo respondió 404 (webhook no activo) → `error_fallback` (#383). Reintento: `clarification_required` con horarios del 5 de diciembre. |
| Consola de auditoría | Ambas conversaciones registradas por el colector. |

**Hallazgos nuevos (no corregidos aquí).** (1) El agente puede agotar `maxIterations=6` buscando fechas aunque la primera consulta ya tenía horarios. (2) El orquestador de respaldo (`dev/mazda-posventa/orchestrator`) no está activo en DEV, así que el respaldo no funciona. (3) Gemini llamó «viernes» al sábado 5 de diciembre. (4) La respuesta determinista usa un correo con dominio real de Mazda y teléfonos inventados.

**Reversa.** `import:workflow` de `/tmp/mazda-before-guardia-QbN7I1c8NVP63122.json`, `publish:workflow` y reiniciar `n8n-dev`.

### 2026-12-01 — DEV actualizado con `main` `4f27055` (PR #13), autorizado por el usuario

**Objetivo.** El usuario autorizó llevar a DEV la validación servicio ↔ agencia del PR #13. TEST y PROD no se tocaron; no hubo migraciones.

**Estado previo comprobado.** El Adapter (`EH7RKv0Dpm5sCN78`) y el IA_agentTools (`QbN7I1c8NVP63122`) vivos coincidían nodo por nodo (parámetros, `onError` y conexiones) con el JSON previo al PR #13. Outbox `booking_continuation_outbox`: 8 filas `processed`, ninguna en curso.

**Respaldos.** Imágenes `infra-api-dev:pre-4f27055` (`fda620560c81`) e `infra-worker-dev:pre-4f27055` (`d5c25c668184`). Exportes privados dentro de n8n DEV: `/tmp/mazda-before-pr13-EH7RKv0Dpm5sCN78.json` y `/tmp/mazda-before-pr13-QbN7I1c8NVP63122.json`.

**Publicación.**
- `MAZDA_DEV_ENV_FILE=<carpeta>/secrets/deploy.dev.env docker compose -p infra --env-file secrets/deploy.dev.env -f infra/docker-compose.dev.yml up -d --build --no-deps api-dev worker-dev` desde `main` `4f27055`, sin `--remove-orphans`. API healthy y worker en `--loop`.
- Workflows: sobre el exporte vivo se reemplazaron solo `type`, `typeVersion`, `parameters` y `onError` de los nodos que cambió el PR #13 (IA_agentTools: `Consultar Horarios Disponibles`, `Consultar Servicios de Sucursal`, `Mazda Posventa AI Agent`; Adapter: `Formatear Disponibilidad Canal`, `Formatear Respuesta Canal`). Mismo ID, credenciales y `staticData` vivos. `n8n import:workflow`, `publish:workflow` y `docker restart mazda-posventa-n8n-dev`.

| Verificación viva DEV | Resultado |
|---|---|
| Workflows | Ambos activos con `activeVersionId` = `versionId`; nodos y conexiones iguales a `main`; credenciales y `staticData` iguales al respaldo. |
| API | `GET /api/v1/branches/SYN-065/availability?service_code=SRV-CORR-ALIN` → `service_enabled=false`, `total_slots=0`, aviso en español con agencias alternativas (SYN-064, SYN-066, SYN-001) y servicios de la misma agencia. |
| Canal web (webhook del Adapter, sesión sintética nueva) | «Quiero agendar alineación y balanceo…» en SYN-065 → `outcome=clarification_required`, sin folio, sin `escalated_to_human`; el agente consultó los servicios de la sucursal, no ofreció horarios y propuso servicios disponibles. Ejecuciones #374–#379. |
| Consola de auditoría | El colector del worker registró la conversación `corr_verif_pr13_2` (mensaje, flujos, Gemini, herramienta, agente y respuesta); punto de control 379. Un ciclo falló con 404 mientras n8n reiniciaba y se recuperó solo en el siguiente. |

**No ejecutado.** Prueba por Telegram real; el agente no ofreció otras agencias en la respuesta (solo servicios de la misma agencia), aunque la API sí las entrega. Sigue abierto «situación crítica» con `safety_alert=false`.

**Reversa.** Etiquetar `infra-*-dev:pre-4f27055` como `latest` y `docker compose ... up -d --no-build --no-deps api-dev worker-dev`. En n8n, `import:workflow` de `/tmp/mazda-before-pr13-*.json`, `publish:workflow` y reiniciar `n8n-dev`.

### 2026-12-01 — Portal del cliente sin violaciones CSP de estilos en línea

**Objetivo autorizado.** Al probar la Consola de auditoría (PR #11) se detectó que `frontend/chat.html` tenía 5 atributos `style="..."` bloqueados por la CSP `style-src 'self'` de `scripts/dev_panel_server.py`. Rama `fix/csp-estilos-chat`, creada desde `main` (`ca251b5`).

**Implementado.**
- Los 5 estilos en línea pasaron a clases en `frontend/css/chat.css`: `.legal-footer-contact`, `.legal-footer-link`, `.legal-footer-note` (pie legal) e `.input-uppercase` (VIN y placa). El placeholder de esos campos conserva su capitalización (`::placeholder { text-transform: none; }`) para que el ejemplo no se trunque; el valor tecleado sí se muestra en mayúsculas.
- `frontend/js/chat.js` revisado: no usa `setAttribute('style', …)` ni HTML con `style=`; solo asigna `element.style.color` por CSSOM, que la CSP permite.
- La CSP del servidor local agrega `report-uri /api/v1/csp-report`. El endpoint acepta `application/csp-report`, `application/json` y `application/reports+json` (máx. 16 KiB), registra en stderr una línea `CSP_VIOLATION` con directiva, recurso bloqueado, documento y posición (sin query, fragmento ni `sample`) y responde 204. Nunca reenvía el reporte. Otros métodos reciben 405.

**Probado.**
- Navegador integrado contra el servidor local en `:4180`: antes, 5 errores «Applying inline style violates…» al cargar `chat.html`; después, una pestaña nueva registra 0 mensajes de consola, `document.querySelectorAll('[style]').length` = 0 y el log del servidor no recibe reportes. Los estilos calculados coinciden con los previstos (pie `0 0 6px`/600/`#334155`, enlace `#9e1b32`, segundo párrafo margen 0, VIN y placa `uppercase`).
- Una violación provocada a propósito (`setAttribute('style', …)` en consola) llegó a `POST /api/v1/csp-report -> 204` y se registró como `directiva=style-src-attr … documento=http://localhost:4180/chat.html` (la query de la URL se descartó).
- Capturas antes/después en `docs/evidencias/csp-chat/`.
- `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: 133/133 (incluye 3 pruebas nuevas en `test_dev_panel_server.py`: cabecera `report-uri` y `chat.html` sin `style=`, endpoint 204/415/405 sin reenvío, resumen sin query ni muestras). Con el Python del sistema fallan 6 por falta de `fastapi`/`dotenv`, no por este cambio.
- `node --test tests/qa/test_dashboard_model.mjs tests/qa/test_frontend_session.mjs`: 25/25.

**No ejecutado / pendiente.**
- No se publicó en DEV compartido (`:4173` sigue con el servidor anterior) ni en TEST/PROD.
- `frontend/js/dealer-map.js` genera el ícono de grupo del mapa con HTML que lleva `style="..."`; producirá violaciones al abrir el mapa con agrupación. Queda como seguimiento.

### 2026-12-01 — Servicio no habilitado y «escalado» sin folio (Consola de auditoría)

**Objetivo autorizado.** Corregir los hallazgos SERVICE_NOT_ENABLED y ESCALATION_WITHOUT_REQUEST de la Consola de auditoría (PR #11). Caso real: `SRV-CORR-ALIN` está deshabilitado en SYN-065, Gemini lo ofreció y el borrador falló con `409 AVAILABILITY_CONFLICT` (ejecución n8n DEV #344). DEV tenía 12 respuestas `escalated_to_human` sin `request_id` ni `safety_alert`: rechazos del borrador (servicio, VIN activo) y turnos informativos.

**Implementado** (rama `fix/servicio-habilitado-sin-escalamiento`).
- `api/service_enablement.py`: valida servicio ↔ agencia y arma alternativas reales sin claves SYN en el texto. `POST /requests/draft` valida antes del VIN y de la RPC → `409 SERVICE_NOT_ENABLED` (el replay de un folio existente no se revalida). `map_postgrest_error` traduce el P0001 del borrador al mismo código. La disponibilidad con `service_code` informa `service_enabled`, `service_notice_es` y `service_alternatives`.
- Orquestador IA_agentTools: `Consultar Horarios Disponibles` exige `service_code` cuando hay servicio elegido y prohíbe ofrecer horarios si `service_enabled=false`; `Consultar Servicios de Sucursal` y la regla 12 del prompt prohíben ofrecer servicios no listados.
- Adapter: `Formatear Respuesta Canal` responde la causa real y alternativas, `outcome` `service_not_enabled`/`draft_rejected` con `error_code`, `requires_human_approval=false`, y borra de la sesión el servicio rechazado. Sin folio ni alerta, un turno correctivo informativo pasa a `clarification_required`/`ok`. La alerta de seguridad conserva su escalamiento y orientación. `Formatear Disponibilidad Canal` informa servicio no habilitado.

**Probado.**
- `python/test_service_enablement.py` (19): 14 fallan sobre `ca251b5` y pasan con el cambio. `unittest` de `python/` 149/149, `pytest` focalizado 52/52, Node 25/25, `git diff --check` limpio, workflows sin credenciales.
- DEV (API de esta rama en `127.0.0.1:8002` contra Supabase DEV, sin tocar `api-dev`): ALIN en SYN-065 → `service_enabled=false` con alternativas SYN-064, SYN-066 y SYN-001 y servicios AC/DIAG/FRENOS; DIAG → 9 horarios; borrador ALIN → `409 SERVICE_NOT_ENABLED`; servicio inexistente → P0001 de la RPC mapeado a `SERVICE_NOT_ENABLED`; 0 filas en `service_requests`. El 409 real, con la forma de error de n8n de la ejecución #344, pasado por el nodo del Adapter → `service_not_enabled`, sin folio ni aprobación humana. `:8002` quedó detenida.

**No ejecutado.** No se publicaron workflows en n8n DEV ni se reconstruyó `api-dev`/`worker-dev`: ambos requieren autorización y coordinación porque DEV es compartido. Sin prueba viva por Telegram/Web ni con Gemini. TEST/PROD sin cambios. Pendiente aparte: la respuesta del 2026-11-30 «¡Es una situación crítica!» salió con `safety_alert=false`; el guard determinista no detectó la señal.

**Siguiente paso.** Con autorización: reconstruir `api-dev` desde esta rama, importar el Orquestador y el Adapter en n8n DEV con respaldo previo y repetir el caso ALIN/SYN-065 por Telegram, confirmando que la Consola deja de registrar ambos hallazgos.

### 2026-12-01 — PR #11 integrado en main y DEV reconstruido

- **Integración autorizada por el usuario:** PR #11 (`feature/tablero-log-monitoreo-telemetria`, head `a10f361`) fusionado en `main` con commit de merge `deedf2f`, sin conflictos.
- **DEV reconstruido (autorizado):** respaldo de imágenes `infra-api-dev:pre-deedf2f` e `infra-worker-dev:pre-deedf2f`; cola de confirmaciones vacía antes de reconstruir; `docker compose -p infra -f infra/docker-compose.dev.yml up -d --build --no-deps api-dev worker-dev` desde `main` `deedf2f` en `~/mazda-posventa-agentClaude` con `MAZDA_DEV_ENV_FILE` apuntando a su `secrets/deploy.dev.env`. n8n DEV/TEST sin cambios. Base DEV ya en `20261201002900`.
- **Verificado:** `/health` 200; `POST /api/v1/client-errors` existe (422 sin cuerpo); telemetría pide llave (401); una consulta real a `:8000` quedó en `audit_events`; worker procesa la cola sin errores. API temporal `:8002` apagada; consola servida en `localhost:4175` contra `:8000`.
- **Brecha encontrada y corregida (rama `fix/worker-loop-auditoria`):** el worker de DEV ejecutaba `python -m api.jobs.process_booking_outbox` (una pasada) en un `while` de shell, así que colector n8n, hallazgos, quemadas y purga no corrían solos. Se agregó `--loop`/`--interval` al worker (sin argumentos conserva la pasada única que usa `scripts/e2e_infra.py`) y el compose DEV ahora usa `--loop --interval 5` con `N8N_API_BASE=http://n8n-dev:5678`. Worker reconstruido (respaldo `infra-worker-dev:pre-worker-loop`): arrancó en modo continuo, el colector leyó 4 ejecuciones nuevas (14 eventos, punto de control #373), las reglas actualizaron 10 hallazgos y corrió la purga. Pruebas: 3 nuevas del worker; `pytest tests/api` 98 OK (una prueba de integración falló una vez de forma intermitente y pasó al repetir); `unittest python/` OK.
- **Pendiente:** el proxy del Panel en `:4174` (iniciado por otro agente) no tiene aún la ruta `/api/v1/client-errors` hasta reiniciarse; rotar secreto del webhook de Telegram DEV; PR #12 y #13 abiertos; promoción a TEST con autorización.

### 2026-12-01 — Consola de auditoría, Fase 3: hallazgos por reglas y errores del navegador (misma rama)

- **Migración 029 aplicada solo en DEV** (`20261201002900_audit_findings_rules.sql`, respaldo, simulacro, reversa `rollback_029_audit_findings_rules.sql` probada): tabla `audit_findings` y `audit_detect_findings(p_window_hours)` con 10 reglas: FLOW_NODE_ERROR, SERVICE_NOT_ENABLED, PROVIDER_AUTH, DELIVERY_FAILED, HTTP_5XX, GEMINI_ERROR, GEMINI_SLOW, ESCALATION_WITHOUT_REQUEST, CLIENT_JS_ERROR, FALLBACK_USED. Idempotente por `dedup_key`; un hallazgo revisado se reabre si se repite; sin actividad en la ventana pasa a «sin_actividad». Lectura y cambio de estado (`audit_findings_list`, `audit_finding_set_status`) solo admin; detección por servicio, admin o psql local sin token. El worker la ejecuta cada 5 min.
- **Errores del navegador:** `POST /api/v1/client-errors` (público, esquema cerrado, URLs sin consulta) → `audit_events` (web/error). `frontend/js/error-reporter.js` en Panel, portal y consola: errores no controlados, promesas rechazadas y violaciones CSP en tiempo de ejecución; máximo 10 por página y deduplicación de 60 s. Proxy `dev_panel_server.py` permite la ruta sin JWT.
- **Consola:** sección Hallazgos (filtro por estado, «Ejecutar reglas ahora», severidad, ocurrencias, recomendación, enlaces de evidencia a Traza/Eventos/Flujos, nota y cambio de estado) y KPI «Hallazgos abiertos» en Resumen.
- **Hallazgos reales detectados en DEV (9):** envío a Telegram fallido (Bad request), Slack `invalid_auth`, dos herramientas del agente sin conexión a la API, `Structured Output Parser` rechazó la salida de Gemini, 9 respuestas «escalado» sin folio, y el error sintético de prueba en `chat.html`.
- **Falla preexistente encontrada:** `chat.html` (en `main`) tiene 5 atributos `style=""` que la CSP `style-src 'self'` bloquea; esos estilos no se aplican. El reporte solo ve violaciones en tiempo de ejecución; para las del HTML falta `report-uri` en la CSP (pendiente).
- **Probado:** pgTAP `audit_findings_rules` 12/12 y regresión (027, 028, 026, 025) sin fallas; `pytest tests/api` 95 OK; `unittest python/` OK (incluye proxy); Node 34/34. En vivo: error lanzado en `chat.html` → 202 por el proxy `:4175` → `audit_events` con referencia → hallazgo CLIENT_JS_ERROR; Panel y consola sin errores de consola.
- **Siguiente paso:** revisión del usuario (sección Hallazgos; descartar el hallazgo sintético de prueba); rotar secreto webhook Telegram DEV; decidir PR de la rama; corregir los estilos en línea de `chat.html` en una tarea aparte.

### 2026-12-01 — Consola de auditoría, Fase 2: n8n, Gemini y canales (misma rama)

- **Enfoque:** colector que lee ejecuciones terminadas por la API pública de n8n con una llave **de solo lectura** creada por el usuario (`N8N_API_KEY` en `secrets/deploy.dev.env`; escritura comprobada 403). No modifica ni publica workflows.
- **Migración 028 aplicada solo en DEV** (`20261201002800_audit_n8n_collector.sql`, respaldo, simulacro, reversa `rollback_028_audit_n8n_collector.sql` probada): `audit_collector_state` (punto de control que nunca retrocede), `audit_events.event_key` único para idempotencia, y lecturas solo admin `audit_conversation_list` y `audit_conversation`.
- **Colector** `api/n8n_collector.py` + comando `python -m api.jobs.collect_n8n_executions [--loop]`; el worker lo ejecuta cada 60 s si hay llave. Por ejecución registra: flujo con recorrido de nodos (inicio, ms, estado, error), mensaje recibido y respuesta enviada (Telegram/Web), cada llamada a Gemini (mensajes de entrada, respuesta, modelo, tokens, tiempo), respuesta final del agente y cada herramienta (argumentos y resultado). Une todo por `correlation_id` y folio.
- **Consola:** secciones activas Conversaciones (chat cliente ↔ bot con pasos de Gemini y herramientas desplegables), Flujos n8n (nodos con barra de tiempo y errores) y Gemini (indicadores, lista de llamadas, prompt y respuesta completos).
- **Correcciones durante la prueba en vivo:** la función de punto de control devuelve 204 y se interpretaba como error; los contadores `total_tokens` se ocultaban por contener «token» (ahora un número nunca se oculta). Se borraron y re-recolectaron solo las filas del colector creadas en la prueba.
- **Probado:** pgTAP `audit_n8n_collector` 12/12 + `audit_events_console` 18/18 y regresión sin fallas nuevas; `pytest tests/api` 93 OK (6 del colector con ejecuciones sintéticas: secretos ocultos, idempotencia, falla de n8n); Node 32/32. En vivo: 200 ejecuciones → 428 eventos, 58 conversaciones, 50 llamadas a Gemini (401,212 tokens, p95 1.9 s), 8 flujos con error; el secreto del webhook de Telegram no aparece en ningún evento.
- **Incidente de seguridad menor:** al inspeccionar una ejecución, el valor de `x-telegram-bot-api-secret-token` se imprimió en la sesión local del agente (no se envió a terceros ni se guardó en el repositorio). Recomendado: rotar `TELEGRAM_WEBHOOK_SECRET_TOKEN` de DEV y volver a registrar el webhook.
- **Privacidad (modo full):** se guardan nombre y chat_id reales del perfil de Telegram del usuario y los mensajes completos; lectura solo admin, retención 30 días.
- **Siguiente paso:** revisión del usuario en `localhost:4175`; rotar secreto Telegram; commit; Fase 3 (errores del navegador y Hallazgos por reglas).

### 2026-12-01 — Consola de auditoría, Fase 1 (rama `feature/tablero-log-monitoreo-telemetria`)

- **Objetivo autorizado:** consola independiente para administradores que muestre entradas y salidas con contenido completo de API, flujos, canales y notificaciones, para analizar fallas y mejoras; base para un futuro agente de monitoreo. Maqueta aprobada en el canvas privado. Rama creada desde `main` `ca251b5`. Sin commit ni push.
- **Migración 027 aplicada solo en Supabase DEV** (`20261201002700_audit_events_console.sql`; respaldo `pg_dump -s`, simulacro con ROLLBACK, reversa `supabase/maintenance/rollback_027_audit_events_console.sql` probada): tabla `audit_events` (contenido completo de entrada/salida en JSON, recorte a 64 KB, retención 30 días), RLS sin lectura directa para clientes y funciones `audit_list_events`, `audit_get_event`, `audit_summary`, `audit_trace` (une auditoría con las bitácoras de la 026 y `approval_events`) que exigen `is_active_admin()`; `purge_expired_audit_events()` solo `service_role`.
- **API:** middleware de auditoría registra cada petición `/api/*` (cuerpo recibido, cuerpo respondido, estado, duración, actor, `X-Correlation-ID`, `X-N8N-Execution-Id`) sin bloquear la respuesta; salidas de correo (asunto, destinatario y texto) y Slack (mensaje y respuesta del proveedor) vía `log_delivery`. `AUDIT_PAYLOAD_MODE=full|masked|off`. Credenciales siempre ocultas (`Authorization`, `X-API-Key`, tokens, firmas, `hold_token`, `token=` en enlaces). Si una referencia no existe (FK), el evento se guarda sin ella y el valor queda en metadatos. Purga diaria en el worker y en el job de expiración.
- **Consola:** `frontend/auditoria.html` + `js/auditoria.js`, `audit-api.js`, `audit-model.js`, `css/auditoria.css`; inicio de sesión propio solo admin; secciones Resumen, Eventos (filtros, Entrada/Salida/Metadatos) y Traza; Conversaciones, Flujos n8n, Gemini y Hallazgos marcadas como próximas fases.
- **Datos DEV:** el asesor DEV (SYN-064 + SYN-065) pasó a rol `admin` por decisión del usuario (puede autorizar casos críticos; reversible). Las pruebas de integración de `tests/api` escriben en DEV y dejaron eventos sintéticos de auditoría.
- **Probado:** pgTAP `audit_events_console` 18/18 y regresión completa sin fallas nuevas (`approval_confirmation_v2` 110/110; `notification_events_rpc` #17 sigue dependiendo de datos DEV); `pytest tests/api` 86 OK (13 nuevas de auditoría); `unittest python/` OK; Node `test_*.mjs` 30/30. En vivo con API de la rama en `127.0.0.1:8002` y consola en `localhost:4175`: GET disponibilidad 200, borrador 422, telemetría 202 y decisión 401 quedaron en `audit_events` con su contenido; 0 filas con el token interno en claro; la consola carga sin errores de consola.
- **No ejecutado:** revisión de la consola con sesión admin del usuario; tráfico de Telegram/n8n hacia la API compartida `:8000` (no tiene este código) — se verá al integrar y reconstruir `api-dev`.
- **Siguiente paso:** usuario inicia sesión como admin en `localhost:4175/auditoria.html`; luego Fase 2 (entrada/salida de Gemini y nodos n8n).

### 2026-12-01 — PR #9 integrado en main

- Con autorización expresa del usuario, el PR #9 (`feature/dashboard-asesor`, HEAD `dc55386`) se fusionó en `main` con un commit de merge: `bf15e9e`. Antes se verificó la cabeza (`--match-head-commit`) y el estado `CLEAN`. El árbol de `main` es idéntico al de `dc55386`.
- `main` contiene ahora la infraestructura E2E (PR #8), el tablero HOTL, multiagencia, bitácoras, replay por POST y las correcciones de Telegram (sesión, VIN y confirmaciones falsas).
- **Estado de ambientes:** DEV corre el código de `9af7da7` en API/worker y el Adapter `149cd2a`; la diferencia con `main` es solo documentación. TEST y PROD no tienen las migraciones `20261127002450`, 025 ni 026, ni el código nuevo.
- **Siguiente paso:** el checkout original en `Documents` necesita `git pull` de `main`. La promoción a TEST requiere autorización concreta, con SHA, migraciones, plan de reversa y verificación.

### 2026-12-01 — PR #8 integrado en main; PR #9 apunta a main

- Con autorización expresa del usuario, el PR #8 (`feature/e2e-infra-automation`, HEAD `401b316`) se fusionó en `main` con un commit de merge: `2920502`. Antes se verificó que la cabeza era `401b316` (`--match-head-commit`) y que GitHub lo marcaba `CLEAN`/`MERGEABLE`. La rama no se borró.
- La base del PR #9 se cambió a `main`: 12 commits, 44 archivos (+5,153 / −137), `MERGEABLE`/`CLEAN`. El diff contiene solo cambios del tablero, multiagencia, bitácoras, replay y Telegram. No hay secretos, correo personal ni credenciales en los workflows.
- **Pendiente:** el checkout original en `Documents` necesita `git pull`. TEST y PROD no tienen las migraciones `20261127002450`, 025 ni 026, y cualquier promoción requiere autorización concreta. El PR #9 espera revisión y autorización de merge.

### 2026-12-01 — Bloqueos de la revisión del PR #8 corregidos

**Objetivo autorizado.** El usuario pidió corregir los dos bloqueos de la revisión previa a integrar el PR #8 en main.

**Implementado.**
1. Migración `20261127002450_revoke_service_role_direct_writes.sql`: revoca a `service_role` la escritura directa (y TRIGGER y REFERENCES) en las 10 tablas protegidas. Las 11 fallas de `approval_confirmation_v2`, que antes se registraron como preexistentes, las había introducido la migración 017 de este PR.
2. El correo personal del usuario se reemplazó por uno sintético en `python/test_vin_and_reschedule.py` y aquí. Sigue en el historial de la rama; limpiar el historial queda a decisión del usuario.

**Probado.**
- Simulacro en DEV con `ROLLBACK`: `approval_confirmation_v2` 110/110 (antes 99/110); `process_advisor_decision_rpc` 54/54, `create_service_request_rpc` 22/22, `rls_advisor_isolation` 48/48, `branch_availability_model` 26/26, `vehicle_customer_relationships` 16/16 y `vehicle_relationships_hardening` 9/9; las suites del PR #9 `advisor_multi_dealer` 20/20 y `observability_logs` 22/22.
- `notification_events_rpc` 26/27: la #17 espera `reconciled_count=1`, pero DEV tiene 10 citas confirmadas sin evento. Depende de los datos del entorno, no del código.
- Aplicada en Supabase DEV con psql en una transacción y registrada en `supabase_migrations.schema_migrations`. Quedan 0 privilegios de escritura de `service_role` en esas tablas, la API responde 200 y el worker funciona sin errores de claim.
- unittest 103/103 en la rama.
- Antes de aplicar se verificó que FastAPI solo escribe directamente en `customer_email_confirmations` y que n8n solo lee `customers` por REST.

**No ejecutado.** Merge a main ni migración en TEST/PROD. El checkout original en `Documents` necesita `git pull` de esta rama antes de cualquier `supabase migration up`.
### 2026-12-01 — Sesión Telegram sin identidad heredada (`149cd2a`)

**Objetivo autorizado.** Corregir que REQ-DRF-E7E36BA4 se guardara con la identidad de pruebas anteriores («Prueba Telegram»), porque la sesión del chat nunca expiraba.

**Implementado (solo `Normalizar Contrato Multicanal`).**
- La sesión Telegram se reinicia con `/start`, `/nueva` o «nueva consulta», y también cuando no hubo actividad en 12 h o la sesión no tiene marca de tiempo. Las sesiones previas a este cambio se reinician en su siguiente mensaje: piden de nuevo ACEPTO y los datos.
- Un nombre distinto declarado sin apellido ya no hereda el apellido anterior.
- Se reconoce «Soy Nombre Apellido» solo con nombres propios en mayúscula inicial; se excluyen palabras genéricas como «Cliente» o «de».
- `/nueva` confirma el reinicio.

**Limitación.** Al reiniciar por inactividad también se olvida el folio en curso de la sesión. El bloqueo por VIN activo (409) sigue evitando duplicados.

**Probado.** `python/test_telegram_session_identity.py` (6 pruebas, 8 fallas sin el cambio). Resultados: unittest 130/130, pytest 52/52 y Node 25/25. Workflow sin credenciales.

**Publicación DEV.** Solo el Adapter, con respaldo `/tmp/mazda-before-149cd2a-EH7RKv0Dpm5sCN78.json` (versionId `b3c9a0b4-…`). Quedó activo, igual a `149cd2a`, con credenciales y `staticData` conservados. Prueba viva con un chat sintético por el webhook Web, sin envío por Telegram: `/nueva` → 200 `clarification_required` con el mensaje de reinicio.

**Comprobado por Telegram real (usuario).** `/nueva` → reinicio; `ACEPTO` → consentimiento; «Soy Ana Prueba» → sesión con nombre Ana y apellido Prueba, sin teléfono, correo ni vehículo heredados. Con los datos y la hora en turnos separados se creó REQ-DRF-C4A9F435 (SYN-065, SRV-CORR-DIAG, `pending_parts_verification`): Ana Prueba, Mazda 3 2021 de 50,000 km, VIN `SYNDEV20261201066` y apartado activo a las 11:00 (held 1/1). El correo `corrective_received` quedó `sent` y no hubo errores nuevos. E7E36BA4 conserva la identidad previa como evidencia.

**Incidencia de privacidad.** El agente sugirió el correo sintético `ana.prueba066@yahoo.com.mx` para evitar el filtro de dominios de prueba, y SMTP real envió el acuse a ese dominio externo. Es una dirección inventada que podría pertenecer a un tercero. En adelante, usar solo el buzón controlado del usuario para pruebas con SMTP real.

### 2026-12-01 — Decisión multiagencia por la API compartida y corrección Telegram `2635ffc`

**Hallazgo en vivo (ejecuciones n8n #352–#355).** En una conversación Telegram de dos turnos para SYN-065, el VIN del primer mensaje se perdió al elegir horario («a las 9 am»). La solicitud no se persistió y la IA respondió «Hemos registrado tu solicitud… te enviaremos la confirmación» sin folio. El filtro de confirmaciones falsas no la detectó. Ambas fallas venían del checkpoint: `Normalizar Contrato Multicanal` era idéntico a `e9e2704`.

**Corrección `2635ffc` (autorizada por el usuario).** La sesión Telegram conserva el VIN escrito por el cliente y lo borra si el cliente lo cuestiona o declara otro modelo sin VIN. Si no existe folio, `Formatear Respuesta Canal` reescribe las afirmaciones de registro o validación, pide los datos faltantes y deja el estado en `draft`; no aplica a alertas críticas ni a solicitudes con folio. La prueba nueva `python/test_telegram_two_turn_booking.py` (5) falla sin el cambio. Resultados: unittest 124/124, pytest 52/52 y Node 25/25. Publicación: solo el Adapter en n8n DEV, con respaldo `/tmp/mazda-before-2635ffc-EH7RKv0Dpm5sCN78.json` (versionId `312c8470-…`). Quedó activo, igual a `2635ffc`, con credenciales y `staticData` conservados.

| Verificación viva DEV | Resultado |
|---|---|
| Solicitud SYN-065 por Telegram (VIN y horario en el mismo mensaje, como rodeo previo a la corrección) | REQ-DRF-E7E36BA4: SRV-CORR-DIAG, apartado de las 09:00 creado a las 00:41:50 (hora de México). |
| **Decisión multiagencia por `:8000`** (Panel `:4174`, asesor con agencia principal SYN-064 y asignación activa a SYN-065) | `mark_parts_available` pending_parts_verification → pending_approval a las 00:43:27. Aviso Slack `delivery_logs` sent. Autorización humana en Slack a las 00:43:48, consumida. Cita única CONF-SYN065-64FF80F8 confirmada y apartado convertido (reserved 1/1). Tres eventos `status_changed` en la misma agencia. Sin `DEALER_ISOLATION_VIOLATION`. |
| Conversación de dos turnos con el Adapter corregido | Turno 1 con VIN, sin horario: no persiste. Turno 2 «a las 10 am», sin VIN: `should_persist=true`, porque el VIN se tomó de la sesión. El draft recibió 409 `VIN_ACTIVE_BOOKING` porque ese VIN ya tenía la cita E7E36BA4. El bot informó el folio activo y sugirió reagendar. No hubo registro falso. |

**Observaciones abiertas.** La sesión Telegram conserva la identidad de pruebas anteriores («Prueba Telegram») y no interpreta «Soy …» ni «Mi nombre es Ana…» si ya existe otra identidad guardada. E7E36BA4 se guardó con esa identidad. Queda pendiente revisar el reemplazo de identidad por turno. El replay crítico en vivo sigue sin ejecutarse.

### 2026-12-01 — Publicación en DEV de `9af7da7` (PR #9), autorizada por el usuario

**Objetivo.** El usuario autorizó publicar en DEV el HEAD `9af7da7` de `feature/dashboard-asesor` con el plan presentado. TEST, PROD y main no se tocaron.

**Estado previo comprobado (solo lectura).** `api-dev` y `worker-dev` corrían el checkpoint `e9e2704`, construido desde la carpeta original: tenían `GET /requests/replay` y no tenían telemetría. El Adapter (`EH7RKv0Dpm5sCN78`) y el IA_agentTools (`QbN7I1c8NVP63122`) vivos coincidían nodo por nodo con `e9e2704`. `secrets/deploy.dev.env` de esta carpeta coincidía con los 26 valores del contenedor, salvo `SUPABASE_URL` y `API_BASE_URL`, que Compose sobrescribe. Outbox: 7 filas `processed` y ninguna en curso.

**Respaldos.** Imágenes `infra-api-dev:pre-9af7da7` (`2d42cd37681d`) e `infra-worker-dev:pre-9af7da7` (`09c6d3f017d3`). Exportes privados dentro de n8n DEV: `/tmp/mazda-before-9af7da7-EH7RKv0Dpm5sCN78.json` (versionId `99570a72-…`) y `/tmp/mazda-before-9af7da7-QbN7I1c8NVP63122.json` (versionId `360d081e-…`).

**Publicación.**
- `MAZDA_DEV_ENV_FILE=<esta carpeta>/secrets/deploy.dev.env docker compose -p infra -f <worktree 9af7da7>/infra/docker-compose.dev.yml up -d --build --no-deps api-dev worker-dev`. No toca n8n ni su volumen; no se usó `--remove-orphans`, para no afectar `n8n-test`.
- Workflows: JSON de `9af7da7` con el mismo ID, `staticData` vivo (sesiones) y credenciales vivas por nombre de nodo. El nodo nuevo `Registrar Telemetria Turno` usa la misma credencial `httpHeaderAuth`. Se cargaron con `n8n import:workflow` y `publish:workflow`, seguidos de `docker restart mazda-posventa-n8n-dev`. El primer intento de importación falló por permisos del archivo copiado (`EACCES`) y no cambió nada; se corrigió con `chown node`.
- Verificación posterior: los dos workflows quedaron activos, con `activeVersionId` igual a `versionId`, y coinciden con `9af7da7` en nodos, `onError` y conexiones.
- El Panel de esta carpeta se sirve en `:4174` y apunta a `:8000`. Se detuvieron la API temporal `:8001` y el Panel anterior en `:4174`. `:4173` (carpeta original) no se tocó.

| Verificación viva DEV | Resultado |
|---|---|
| Salud | API `:8000` 200 (healthy), n8n 200, `:4173` 200, `:4174` 200 y worker con `claimed:0`. OpenAPI expone `POST /requests/replay` y `POST /telemetry/conversation-turns`. |
| Contrato del replay | GET → 405. Sin credencial y con Bearer → 403 `REPLAY_LOOKUP_FORBIDDEN`. Clave interna inválida → 401. Servicio con clave inexistente → 200 `{"found":false}`. Clave corta → 422. |
| Replay de mensaje Telegram ya procesado (cuerpo con la forma de Telegram enviado al webhook Web, sin enviar mensajes por Telegram) | #348 REQ-DRF-12129A8D: confirmed, `appointment_confirmed=true`, sin orquestador; apartados/eventos/outbox/citas 1/3/1/1 antes y después. #349 REQ-DRF-66125C0C: rejected; 1/0/0/0 sin cambio. Ninguna ejecución de IA_agentTools. |
| Telemetría del replay | 2 filas `outcome=replay_short_circuit`, `session_hash` nulo, `request_id` lleno, `n8n_execution_id` 348/349. La correlación la genera la API y no contiene los IDs de chat ni de usuario. |
| Fallback con la API detenida | #350: el lookup falló con ECONNREFUSED y el flujo pasó a `Llamar Orquestador Central` (#351) sin pasar por `If Replay Encontrado`. Respuesta HTTP 200 en 4.7 s, sin persistencia. API reiniciada y healthy. |
| Panel `:4174` | Carga sin errores de consola. Falta iniciar sesión. |

**No ejecutado.**
- Replay crítico en vivo: no existe ninguna solicitud con `is_safety_critical=true` en DEV, porque las consultas críticas no se persisten. Queda cubierto solo por las pruebas unitarias.
- Decisión multiagencia en SYN-065 desde `:4174` contra `:8000`: requiere la sesión del usuario.
- Mensaje nuevo por Telegram real.
- Matriz E2E integral.

**Riesgo vigente.** Si alguien ejecuta `e2e_infra.py up` o reconstruye desde la carpeta original, la API vuelve al código del checkpoint (solo GET). El Adapter nuevo caería siempre al orquestador: seguiría respondiendo, pero sin el atajo del replay. Coordinar antes de reconstruir.

**Reversa.** Volver a etiquetar las imágenes `pre-9af7da7` como `latest` y ejecutar `docker compose -p infra ... up -d --no-build --no-deps api-dev worker-dev`. En n8n, `import:workflow` de los exportes `/tmp/mazda-before-9af7da7-*.json`, `publish:workflow` y reiniciar `n8n-dev`. No hay cambios de base de datos que revertir.

### 2026-12-01 — Replay crítico cerrado sin mensaje contradictorio (observación A del PR #9)

**Objetivo autorizado:** el usuario pidió corregir la observación A de la revisión de `01643f1`. Rama `feature/dashboard-asesor`, base `01643f1`.

**Implementado (solo JSON del Adapter).** `Formatear Replay Persistido` distingue los casos críticos abiertos de los cerrados (`confirmed`, `rejected`, `cancelled`, `expired`, `completed`). En un caso cerrado se conserva `safety_alert: true` para trazabilidad, pero `requires_human_approval` queda en false y el mensaje ya no pide intervención. En un caso abierto, el mensaje informa que el caso está escalado a atención humana prioritaria, en lugar de pedirle al cliente que la solicite. No cambian reglas de confirmación, aprobación ni escalamiento.

**Probado.** `python/test_conversation_telemetry_n8n.py` agrega 2 pruebas (los cinco estados cerrados y la redacción del caso abierto) que fallan sin el cambio y pasan con él. `unittest` pasa 119/119, `pytest` focalizado 52/52 y Node 25/25. `git diff --check` está limpio y el workflow no contiene credenciales.

**No ejecutado.** Importación a n8n DEV y replay crítico en vivo. TEST, PROD y main quedan intactos.

**Siguiente paso.** Preparar el plan de publicación coordinada de API y Adapter en DEV para autorización del usuario.

### 2026-12-01 — Siete observaciones menores del PR #9

**Objetivo y base.** Se corrigieron los siete puntos autorizados en `feature/dashboard-asesor` (PR #9 hacia `feature/e2e-infra-automation`). El checkout separado estaba limpio y se sincronizó por avance rápido a `21223fd26a4eeb35b8e3732ada0d79f0f4678a23` antes del cambio. `git rev-parse HEAD` identifica el nuevo commit. El espacio de `requirements.txt` se preservó en el checkout original.

**Implementado.** `api/routers/requests.py` y `api/schemas.py` aceptan el lookup por POST JSON, recortan y validan la clave, requieren X-API-Key interna y devuelven la alerta crítica en la respuesta mínima. El Adapter conserva el timeout y ambas salidas del lookup, orienta los replays críticos a atención humana y registra la marca en el campo existente `outcome` sin enviar identificadores de Telegram a la rama de telemetría. No se añaden columnas. `frontend/index.html` aclara el alcance de Modalidad y `docs/ROADMAP.md` precisa cómo se comprobó la lectura multiagencia. Se movió el relevo a `docs/relevos/2026-11-30-claude-dashboard-asesor.md` sin editar su contenido.

| Comando | Resultado |
|---|---|
| `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -v` | 117/117, con TestClient y Supabase simulado, JS real de los nodos ejecutado en Node y aserción de accesibilidad en la prueba de estructura existente |
| `.venv/bin/python -m pytest -q -p no:cacheprovider tests/api/test_slack_human_approval.py tests/api/test_slack_notifications.py tests/api/test_booking_outbox_worker.py tests/api/test_advisor_multi_dealer.py tests/api/test_observability.py` | 52/52 |
| `node --test tests/qa/test_dashboard_model.mjs tests/qa/test_frontend_session.mjs` | 25/25 |
| `python3 -c "import json;json.load(open('n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json'))"`, búsqueda de `"credentials"` en workflows y `git diff --check` | JSON válido, cero coincidencias de credenciales, diff limpio |

**Límites y siguiente paso.** Las pruebas se ejecutaron con dependencias del entorno virtual existente, sin usar Supabase DEV compartido. No se importaron workflows, no se reconstruyeron contenedores y no se comprobaron en vivo el POST ni la telemetría. El estado operativo registrado de DEV, TEST y PROD no se volvió a medir en este turno. Al autorizar la publicación en DEV, reconstruir la API y reimportar el Adapter juntos por el cambio de GET a POST. Verificar rechazo de asesor, replay crítico y normal, caída del lookup y fila de telemetría, con datos sintéticos. El E2E integral sigue abierto.

### 2026-11-30 — Correcciones de la revisión del PR #9 (rama `feature/dashboard-asesor`)

**Objetivo autorizado:** el usuario pidió corregir los dos hallazgos importantes de la revisión publicada en el PR #9 sobre el HEAD `c6fe905`.

**Implementado.**
- `Consultar Replay Persistido` (Adapter n8n, solo JSON) ahora usa `onError: continueErrorOutput`. Su salida de error continúa a `Llamar Orquestador Central`. Antes, una API caída, un timeout de 8 s o una credencial inválida detenían la ejecución y el cliente Web/Telegram no recibía respuesta. La RPC de draft sigue validando hash e idempotencia, así que continuar por la ruta normal no crea duplicados.
- `If Replay Encontrado` evalúa `$json.found === true` para tolerar una respuesta sin `found` con validación estricta.
- Se restauró en este archivo la entrada «Tablero Operativo HOTL para asesores» que el merge había retirado. Contiene la evidencia de la aplicación manual de la migración 025, las suites sin regresión y la asignación DEV autorizada.

**Probado.** La prueba nueva `python/test_adapter_replay_resilience.py` (5) falla sobre `c6fe905` y pasa con el cambio. `unittest` de `python/` pasa 112/112. `pytest` focalizado (Slack, notificaciones, worker, multiagencia, bitácoras) pasa 52/52. Node pasa 25/25.

**No ejecutado.** No se importó el workflow en n8n DEV. No se probó en vivo la caída de la API ni se repitió pgTAP. TEST, PROD y main quedan intactos. Los puntos menores de la revisión (clave en query string, telemetría del replay, `safety_alert` fijo, oráculo de existencia, matiz de ROADMAP, dos carpetas de relevo, KPI sin Modalidad) siguen abiertos.

**Siguiente paso.** Al publicar el Adapter en DEV, verificar una ejecución con la API detenida, que debe responder por el orquestador o su salida de error, y otra con replay real.

### 2026-11-30 — Dashboard del asesor, multiagencia y bitácoras conciliados

**Objetivo y base.** El usuario confirmó incluir los tres entregables de Claude. `feature/dashboard-asesor` se trabajó en `/private/tmp/mazda-dashboard-asesor`, desde el checkpoint exacto `e9e27047cf7a9e6fbd7ab1125bfb282e77eaa01a` como primer padre; el merge conserva el commit publicado de Claude `35df34abdb7a3f26cd16fbe588459bd7d79ecf72` como segundo padre y permite avanzar sin force-push. `git rev-parse HEAD` obtiene el SHA resultante. PR #9 tiene base `feature/e2e-infra-automation`, apilado sobre el PR #8.

**Implementado.** `frontend/` conserva sesión y operaciones del Panel, muestra teléfono y correo en detalle y cruza Modalidad con los filtros de bandeja/cola. Los indicadores usan datos autorizados cargados por el Panel y distinguen citas confirmadas de pendientes. `api/`, `supabase/` y `n8n/workflows/` conservan multiagencia, bitácoras, telemetría y reversas de Claude. El Adapter integra los nodos de telemetría con los de consulta de replay antes de Gemini. Se preservó el checkout de infraestructura y el espacio de `requirements.txt`; archivos privados fuera del commit.

| Validación de este checkout | Resultado |
|---|---|
| `python -m unittest discover -s python -p 'test_*.py' -q` | 107/107; el primer intento sin permiso de sockets locales falló en los mocks, la repetición con acceso local pasó |
| `python -m pytest -q -p no:cacheprovider tests/api/test_slack_human_approval.py tests/api/test_slack_notifications.py tests/api/test_booking_outbox_worker.py tests/api/test_advisor_multi_dealer.py tests/api/test_observability.py` | 52/52 |
| `node --test tests/qa/test_dashboard_model.mjs tests/qa/test_frontend_session.mjs` | 25/25 |
| `docker exec -i supabase_db_mazda-posventa-agent psql -XAt -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/tests/database/<suite>.test.sql` | `advisor_multi_dealer` 20/20, `observability_logs` 22/22, ambas suites terminan en `ROLLBACK` |
| `PANEL_PORT=4175 PROXY_TIMEOUT_SEC=120 FASTAPI_AVAILABILITY_BASE=http://127.0.0.1:8001 python scripts/dev_panel_server.py`, Chrome en modo headless | Login real DEV, indicadores cargados, SYN-064/065 en selector, REQ-DRF-12129A8D con ambos contactos y cita persistida; los conteos Preventivo y Correctivo suman el de Todas; logout elimina el contacto del DOM |
| HTTP local y `docker ps` | Supabase :54321, n8n :5678, API :8000/:8001, web :4173/:4174 respondieron 200; worker DEV activo |

**Límites y siguiente paso.** Las migraciones 025/026 ya estaban aplicadas en DEV. En esta sesión no se repitieron decisiones reales ni envíos a proveedores, no se reconstruyeron los contenedores compartidos ni se importaron workflows. Coordinar publicación DEV del mismo SHA y verificar en vivo replay, telemetría y decisión multiagencia en el stack compartido. Quedan abiertos la validación servicio-agencia antes de ofrecer disponibilidad, los umbrales del tablero (24 h y 16:00) y los pendientes del E2E integral (despacho crítico, expiración HTTP/programada, recuperación de proveedores y revisión de matriz). TEST/PROD y main permanecen intactos.

### 2026-11-30 — API multiagencia en paralelo y bitácoras persistentes (migración 026, rama `feature/dashboard-asesor`)

- **Autorizado por el usuario:** adecuar la API y registrar en BD lo que hoy no tiene visibilidad (errores, ciclo de vida, telemetría IA, entregas). Plan aprobado; TEST/PROD sin tocar; sin commit/push.
- **API paralela DEV (temporal):** `uvicorn` desde esta rama en `127.0.0.1:8001` con `secrets/deploy.dev.env` (configuración `api-claude-8001` en `.claude/launch.json`, local). El Panel `:4174` usa `FASTAPI_AVAILABILITY_BASE=http://127.0.0.1:8001`; verificado que `/api/v1/approvals/decision` llega a `:8001`. Los contenedores compartidos `api-dev`/`worker-dev` (proyecto Docker `infra`, construidos desde la otra carpeta) NO se tocaron. Al integrar la rama y reconstruirlos se apaga `:8001` y queda una sola API (misma BD, nada que migrar).
- **Multiagencia en API:** revisión completa: todo control pasa por `enforce_dealer_isolation`; Slack valida en el RPC. Pruebas nuevas del endpoint de decisiones (agencia asignada llega al RPC; no asignada → 403 antes del RPC). `outbox/process` sigue global y ahora deja bitácora de quién lo disparó.
- **Migración 026 aplicada solo en DEV** (`20261130002600_observability_logs.sql`, respaldo `pg_dump -s`, simulacro con ROLLBACK, reversa `supabase/maintenance/rollback_026_observability_logs.sql` probada): `error_logs` + severidad/etapa/HTTP/agencia/n8n/metadatos; `service_request_events` (status_changed, hold_expired, burned_detected, reschedule_requested/confirmed) por disparadores tolerantes a fallos y `detect_burned_requests()`; `conversation_turn_logs` (sin texto del cliente; `session_hash` HMAC); `delivery_logs` (destinatario enmascarado). Asesores solo leen eventos de sus agencias; el resto solo `service_role`.
- **Escritores:** `api/observability.py` (sanitiza correos/teléfonos/VIN/tokens; helpers que nunca lanzan, timeout 2 s); `X-Correlation-ID` en toda respuesta; registro de 400/401/403/409/410/413/422/429/5xx (422 solo campos y tipo, nunca valores); rechazos de negocio Slack; los 5 tipos de correo y avisos/actualizaciones Slack en `delivery_logs`; fallos del worker/outbox y del job de expiración; el worker registra quemadas cada minuto. Endpoint interno `POST /api/v1/telemetry/conversation-turns` (solo X-API-Key, esquema cerrado). Se sanitizó `delivery_error` en `customer_email_confirmations`.
- **n8n (solo JSON del repositorio):** Multichannel Adapter: rama paralela `Preparar/Registrar Telemetria Turno` tras `Formatear Respuesta Canal` y `Formatear Error Orquestador` (timeout 2 s, `continueRegularOutput`, credencial X-API-Key por asignar); `Evaluar Persistencia` cuenta datos descartados por la guardia y marca tiempo; `Formatear Respuesta Canal` marca la reescritura de falsas confirmaciones. IA_agentTools: `Envolver Respuesta Respaldo` marca `fallback_used`. **No importado a n8n DEV** (compartido y llama a la API `:8000` sin el endpoint): requiere autorización e integración.
- **Tablero:** lee eventos medidos y muestra «Registradas · 7 días» y «Tasa semanal» (quemadas ÷ solicitudes que esperaron al asesor); sin datos muestra «—».
- **Probado:** pgTAP `observability_logs` 22/22 y regresión de todas las suites con 026 (mismas fallas preexistentes: `approval_confirmation_v2` 11, `notification_events_rpc` 1); `pytest tests/api` 73 OK (sin Telegram, requiere llaves); `unittest python/` 102 OK (incluye 4 nuevas que ejecutan los nodos JS reales del Adapter); Node 24/24. En vivo contra `:8001`: 422, 401 de firma Slack y telemetría 202 quedaron en BD con su `correlation_id`; barrido de PII en todas las bitácoras = 0 coincidencias. Las pruebas de integración de `tests/api` escriben en Supabase DEV y dejaron 18 filas de error sintéticas en `error_logs`.
- **No ejecutado:** importación de workflows a n8n DEV; reconstrucción de contenedores compartidos; verificación visual del tablero con sesión (requiere inicio de sesión del usuario); quemadas reales (hoy 0 en DEV).
- **E2E multiagencia comprobado 2026-11-30:** webhook Telegram DEV estaba vacío (1 pendiente); re-registrado con autorización del usuario (`scripts/register_telegram_webhook.py`, DEV 443). Primer intento falló porque `SRV-CORR-ALIN` no está habilitado en SYN-065 (exec #344, 409 `AVAILABILITY_CONFLICT`, bot respondió «escalado»). Segundo intento creó REQ-DRF-12129A8D (SYN-065, diagnóstico); asesor SYN-064 marcó refacciones desde Panel `:4174` → API `:8001` aceptó agencia asignada; aviso Slack falló `invalid_auth` (token sintético en la copia local de `deploy.dev.env`, ya sincronizada) y se reenvió (`delivery_logs` sent); autorización humana en Slack → outbox processed intento 1 → cita única `CONF-SYN065-5DF146A5` (2026-12-01 10:00), hold convertido; `service_request_events` registró los 3 cambios de estado. Relevo escrito en `docs/relevos/2026-11-30-claude-dashboard-asesor.md`.
- **Siguiente paso (anterior):** usuario inicia sesión en `localhost:4174` para revisar tablero y decidir en SYN-065 vía `:8001`; autorizar (a) importación de workflows a n8n DEV junto con la integración/reconstrucción de la API compartida, y (b) commit/PR de la rama.

### 2026-11-30 — Tablero Operativo HOTL para asesores (rama `feature/dashboard-asesor`)

- **Objetivo autorizado:** tablero para que el asesor dé seguimiento a pendientes, vea espacios disponibles por tipo de servicio y atienda «respuestas quemadas» (citas no atendidas a tiempo que obligan a contactar al cliente para reagendar). Rama `feature/dashboard-asesor` creada desde `feature/e2e-infra-automation` actualizada (base `1b71554`). Sin commit ni push.
- **Implementado (solo frontend, sin migraciones):** vista «Tablero HOTL» dentro de `frontend/index.html` con pestañas Tablero/Bandeja y rutas hash `#/tablero`, `#/bandeja` y `#/solicitud/<folio>`. Misma página para conservar la sesión en memoria (mitigación B-03). Cuatro KPI (Citas A, Excepciones pendientes HOTL, Ocupación con alerta >95 % / <50 %, Rechazos post-4 PM), cola ordenada (quemadas → críticas → tiempo restante) con motivos Quemada / Por quemarse <24 h / Seguridad·Frenos / Duración >2 h / Saturación >95 %, panel de respuestas quemadas y espacios libres por tipo y día. «Ver detalle»/«Atender» abre el detalle existente; «← Volver al tablero» regresa.
- **Decisiones desde el tablero:** solo Escalar (`escalate_safety`) y Rechazar (`reject`), con observaciones obligatorias (mínimo 10 caracteres en el tablero; el RPC exige no vacías) y el mismo modal, idempotencia y envío del Panel (`executeDecision` ahora recibe un contexto). Validar y reagendar se hacen en el detalle. El rol `advisor` no ve Rechazar en casos críticos (regla existente).
- **Datos:** se reutiliza la lectura RLS del Panel y se agregan `dealers.timezone`, `services.default_duration_minutes`, `dealer_services.duration_minutes_override` y `approval_events` de los últimos 8 días (solo id, request_id, actor_type, action, created_at). Estas dos lecturas nuevas son opcionales: si fallan, el Panel sigue y el tablero muestra aviso.
- **Archivos:** nuevos `frontend/js/dashboard.js`, `frontend/js/dashboard-ui.js`, `tests/qa/test_dashboard_model.mjs`; modificados `frontend/index.html`, `frontend/css/styles.css`, `frontend/js/main.js`, `frontend/js/api.js`, `frontend/js/requests.js`, `frontend/js/ui.js` (solo `export`), documentos de estado. `.claude/launch.json` es local y queda fuera del commit.
- **Probado:** `node --test tests/qa/test_dashboard_model.mjs` 13/13; `node --test tests/qa/test_frontend_session.mjs` 9/9 (sin regresión). Navegador en copia local `http://localhost:4174` (servidor `scripts/dev_panel_server.py` con `PANEL_PORT=4174`): acceso carga sin errores de consola; render del tablero con datos sintéticos inyectados en el navegador (sin sesión ni escrituras) revisado a 1440 px y 800 px.
- **No ejecutado:** inicio de sesión real de asesor contra Supabase DEV, lectura de datos DEV en el tablero, y Escalar/Rechazar reales desde el tablero. No se tocó `:4173` (lo sirve la otra carpeta), n8n, API, Supabase ni TEST.
- **Brechas registradas:** no existe estado/evento «quemada» ni «reagendada» (la regla usa el horario apartado o preferido); tasa semanal de quemadas pendiente por falta de histórico; «Citas A» se calcula como citas confirmadas preventivas no críticas del día (el evento `preventive_auto_confirm` se retiró en N-06); bahías = capacidad del espacio; corte 16:00 fijo en hora local de la agencia; umbral «Por quemarse» 24 h pendiente de confirmar.
- **Sesión real DEV (usuario):** el usuario inició sesión en `localhost:4174` y compartió captura de «Espacios disponibles» con datos DEV de SYN-064 (mar 1 dic: preventivo 6 libres, correctivo 7 libres). Faltaba distinguir apartados de llenos.
- **Colores de espacios (solicitado por el usuario):** libre total = verde intenso, parcialmente libre = verde claro, apartado sin confirmar (sin cupo pero con `held_count` > 0) = azul, lleno confirmado = gris oscuro, pasado = atenuado con borde punteado; leyenda y detalle por celda (capacidad, confirmados, apartados, libres). `slotState()` en `dashboard.js`; prueba nueva → `node --test tests/qa/test_dashboard_model.mjs` 14/14. Pendiente que el usuario recargue y vuelva a iniciar sesión para verlo con datos DEV.
- **Asesor con varias agencias — migración 025 aplicada solo en Supabase DEV local (autorizada por el usuario 2026-11-30):** `supabase/migrations/20261130002500_advisor_multi_dealer_assignments.sql`. Tabla `advisor_dealer_assignments` (RLS: cada asesor lee solo sus filas; sin escritura para `authenticated`), funciones `current_advisor_dealer_ids()` y `advisor_user_can_access_dealer()` (interna), 16 políticas de lectura cambiadas de agencia única a conjunto y parche puntual de `process_advisor_decision` (comparación `DEALER_MISMATCH`), con pre/postcondiciones. `advisor_profiles.dealer_id` sigue como agencia principal; se respaldó como asignación (1 fila en DEV). API: `ActorContext.allowed_dealer_ids` y `enforce_dealer_isolation` aceptan asignaciones activas; si la tabla no existe falla en modo cerrado (solo principal).
  - **Aplicación:** respaldo de esquema `pg_dump -s -n public` (fuera del repositorio), simulacro en transacción con `ROLLBACK`, luego `psql` en una transacción con registro `20261130002500` en `supabase_migrations.schema_migrations` (el CLI de la otra carpeta no es accesible por permisos de macOS). Reversa probada en simulacro: `supabase/maintenance/rollback_025_advisor_multi_dealer.sql`.
  - **Probado:** pgTAP nueva `advisor_multi_dealer.test.sql` 20/20 (sobre DEV aplicada); `rls_advisor_isolation` 48/48 y `process_advisor_decision_rpc` 54/54 sin cambio; `approval_confirmation_v2` 99/110 y `notification_events_rpc` 26/27 con las mismas fallas antes y después de la migración (preexistentes: privilegios de `service_role` y reconciliación). `tests/api/test_advisor_multi_dealer.py` 6/6; `pytest tests/api` 56 OK sin el archivo de Telegram (requiere llaves Supabase en el entorno; falla igual sin estos cambios); `unittest` de `python/` 98/98 (se actualizó una aserción literal de `api.js`); Node 23/23. REST anónimo a `advisor_dealer_assignments` → 401. El asesor DEV real sigue viendo solo SYN-064 (12 solicitudes, 200 espacios).
  - **Asignación DEV autorizada por el usuario (2026-11-30):** el asesor DEV de SYN-064 recibió SYN-065 como agencia adicional activa (dato sintético, reversible con `update ... set is_active=false`). Simulación RLS como ese asesor: agencias SYN-064 y SYN-065, 12 solicitudes (SYN-065 no tiene solicitudes) y 400 espacios. Pendiente que el usuario vuelva a iniciar sesión y confirme el selector en el tablero.
  - **No ejecutado / pendiente:** la API DEV en contenedor corre código de la otra carpeta, así que las decisiones en una agencia adicional fallarán con `DEALER_ISOLATION_VIOLATION` hasta reconstruir API/worker con este cambio; TEST/PROD sin tocar. La otra carpeta no tiene el archivo 025: su `supabase migration up` puede advertir una versión remota desconocida hasta integrar esta rama.
- **Siguiente paso:** confirmar colores con datos DEV; si el usuario lo autoriza, asignar una segunda agencia sintética al asesor DEV para ver el selector y, de ser necesario, reconstruir API/worker DEV desde esta rama; después revisar diff y autorizar commit/PR de `feature/dashboard-asesor`.

### 2026-11-30 — Checkpoint solicitado y relevo al dashboard del asesor

**Solicitud vigente:** el usuario pidió checkpoint, commit/push de los cambios de esta rama y una instrucción para que otro agente clone el repositorio y cree `feature/dashboard-asesor` desde el SHA exacto del checkpoint. No se inicia más trabajo E2E después de cerrar de forma segura la prueba que estaba en curso. Rama `feature/e2e-infra-automation`; base anterior `1b715547da5bababa46aeab8ef48e83e327a8f0d`; el SHA final se entrega tras commit/push. Relevo: `docs/relevos/2026-11-30-checkpoint-dev-dashboard-asesor.md`.

**Implementado y desplegado solo DEV:** `api/routers/requests.py` permite replay del draft propio sin bloquearlo por su VIN, conservando validación de hash en RPC. Nuevo GET autenticado `/api/v1/requests/replay` devuelve estado mínimo con aislamiento por agencia y confirmación contrastada con appointments. Adapter agrega consulta/IF/formateador de replay antes del orquestador; la credencial interna existente se enlazó solo en n8n vivo y no se exporta a Git. El formateador conserva estados terminales verificados. No hay migración nueva.

**Probado:** 103/103 `unittest` con `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`; 29/29 `pytest -q tests/api/test_slack_human_approval.py tests/api/test_slack_notifications.py tests/api/test_booking_outbox_worker.py -p no:cacheprovider`. Solo advertencias de deprecación conocidas. API/Adapter publicados DEV conservando credenciales/sesiones; respaldos privados `/tmp/mazda-before-replay-status-601b1d27a595.json` y `/tmp/mazda-before-replay-lookup-4b765d124f57.json`.

| Verificación real DEV | Resultado observado |
|---|---|
| Confirmación repetida con clave original B18CFD19 | HTTP200, idempotent_replay=true, mismo ID y una cita |
| Draft original / payload distinto / clave nueva y mismo VIN | 200 confirmed replay /409 DUPLICATE_CONFLICT /409 VIN_ACTIVE_BOOKING |
| Update Telegram repetido | Ejecución #336: confirmed, sin Gemini/Draft/Hold; 1 hold, 2 eventos, 1 outbox, 1 cita |
| Consulta informativa nueva | #337 tomó orquestador y no creó request; la rama normal sigue operativa |
| Slack firma inválida y vencida | 401 SLACK_SIGNATURE_INVALID |
| Slack workspace, miembro y canal ajenos | 403 con cada error específico; sin decisión nueva |
| Asesor SYN064 sobre SYN043 | 403 DEALER_ISOLATION_VIOLATION |
| Sin consentimiento o sin apellido | 422; cero solicitudes para la clave sintética de negativos |
| Consulta crítica sintética | escalated_to_human, safety_alert=true, requires_human_approval=true, sin request/cita; orientación a atención humana |
| Token vencido y liberación en fixture SQL | `docker exec -i supabase_db_mazda-posventa-agent psql -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/tests/manual/preventive_expiry_fixture.sql`: token rechazado/job libera cupo/cero citas-outbox/ROLLBACK |
| Recuperación real del worker | Continuación sintética ya autorizada B18CFD19: lease vencido simulado + timeout local → retry_pending/intento2; backoff real60s; API real con misma clave → processed/intento3, misma cita/conteo1 |

**Aclaración de recuperación:** solo se intervino outbox `ceb50a2b-3ff1-4434-b95d-3e3193fb9d2d`, ligado a cita autorizada `4843e217-fa31-443c-9607-7b4859a0417e`; no se creó otra autorización ni cita. Se verificó ausencia de otras continuaciones activas, se pausó el worker DEV, se preservó snapshot privado, se venció el lease de esa fila y se inyectó timeout únicamente en la llamada local de prueba. Worker reanudado al terminar; cuatro servicios HTTP200 y worker running. El contador de esa fila ahora es3, por la prueba documentada, frente a1 en la corrida inicial. La primera fixture SQL usó channel=api y falló con restricción customers; conexión cerrada con rollback. Segunda con canal web pasó; el defecto de contrato api no se declara resuelto.

**Límite del checkpoint:** base funcional comprobada para continuar el dashboard, no aprobación final del E2E integral. Faltan revisión final de matriz, despacho prioritario real de críticos, verificación del scheduling de expiración/enlace vencido HTTP y recuperación/fallback de proveedores según alcance. TEST/PROD no promovidos. PR #8 sigue en borrador; main sin cambios.

**Estado de archivos:** código/pruebas/workflow/documentos de este incremento se incluyen; `requirements.txt` mantiene un espacio preexistente al final y queda fuera, como se acordó. Archivos privados no versionados. Memoria consolidada a menos de100 líneas; registros históricos siguientes se conservan como bitácora y no sustituyen este checkpoint.

**Dashboard siguiente:** otro checkout y `feature/dashboard-asesor` desde el SHA entregado, por instrucción expresa del usuario. Reutilizar panel/login/aislamiento/decisiones actuales; mostrar contacto del cliente y filtro Modalidad solicitado. Usar datos reales sintéticos autorizados para indicadores, sin cambiar reglas de confirmación. Detalle y comandos en el relevo; no levantar una segunda copia del stack compartido ni promover ambientes.

### 2026-11-30 — Apellido obligatorio confirmado y cita preventiva Telegram validada

- **Rechazo humano real comprobado 2026-11-30 (HEAD `c797868`):** REQ-DRF-66125C0C pasó pending_approval→rejected, evento `ee72b4a1-45e4-4796-9b96-97a8ac8a47c2`, asesor SYN-064 y motivo obligatorio verificados. Hold `365639a1-08d6-4380-9f7c-3cd31d5800de` released; slot `ea9ba232-abbe-43c3-a4d2-0f42a87245ab` capacity 1/reserved 0/held 0. Cero outbox y citas. Prueba negativa de negocio aprobada en DEV; restantes matriz/replay/seguridad y revisión final pendientes. No promover TEST/PROD.

- **Rechazo real listo para humano 2026-11-30 (HEAD `c797868`):** Telegram creó REQ-DRF-66125C0C, request `66125c0c-3cae-4f49-82df-efb0c5dd794b`, pending_parts_verification. Identidad/contacto sintéticos, Mazda 3 modelo 2021/50000 km/VIN SYNDEV20261130009 comprobados por REST DEV. Hold activo `365639a1-08d6-4380-9f7c-3cd31d5800de`, slot `ea9ba232-abbe-43c3-a4d2-0f42a87245ab`, cero decisiones/outbox/citas. Pendiente humano marque refacciones en Panel y Rechazar en Slack con motivo obligatorio; comprobar liberación de hold y cero citas.

- **Prueba de rechazo preparada 2026-11-30 (HEAD `c797868`):** API DEV confirmó cupo 1 para alineación correctiva SYN-064 el 2026-12-03 10:00. Se indicará entrada real Telegram con VIN nuevo SYNDEV20261130009 e identidad/contacto sintéticos distintos. No se creó apartado desde agente. Después: verificar datos/estado, humano marca refacciones, Rechazar en Slack con motivo obligatorio, comprobar rechazo/hold liberado/cero outbox y citas.

- **Telegram corregido: correo final recibido (2026-11-30, HEAD `17dc52c`):** usuario aportó captura de REQ-DRF-B18CFD19 con CONF-SYN064-625A1D28, nombre sintético, Mazda 3 modelo 2021, VIN SYNDEV20261130008 y 2026-12-02 16:00 correctos. Adapter #328/IA_agentTools #329 success; Gemini y herramienta de horarios ejecutados. SQL/REST previa: una cita, hold convertido, autorización humana y outbox processed en un intento. Logs: una aceptación SMTP y cero fallos visuales Slack en la ventana; captura prueba recepción final. Corregida la integridad de la captura Telegram de extremo a extremo en este caso. Pendientes rechazo real y resto de negativos; no declarar E2E integral completo ni promover TEST/PROD.

- **Telegram corregido autorizado 2026-11-30 (HEAD `17dc52c`):** humano autorizó REQ-DRF-B18CFD19, evento `632f7027-794d-417a-8a30-c899e972247e`; outbox `ceb50a2b-3ff1-4434-b95d-3e3193fb9d2d` processed intento 1. Lectura DEV: una cita `4843e217-fa31-443c-9607-7b4859a0417e`, confirmed, CONF-SYN064-625A1D28; hold convertido. Usuario aportó acuse previo con nombre/año/VIN correctos. Pendiente recepción del correo FINAL y cotejo de datos; no confundir acuse con confirmación.

- **Integridad Telegram nueva comprobada 2026-11-30 (HEAD `17dc52c`):** entrada real creó REQ-DRF-B18CFD19, request `b18cfd19-7994-4e04-974c-9fb179d760ed`. Lectura REST DEV comprobó nombre/apellido sintéticos declarados, teléfono de prueba y correo autorizado correctos (sin guardarlos en docs), Mazda 3 modelo 2021, 50000 km, VIN SYNDEV20261130008. pending_parts_verification, hold activo `51a18f55-c228-42ee-a034-127ddb1c401c`, cero decisiones/outbox/citas. Corrección de extracción validada en persistencia real; pendiente humano marque refacciones, apruebe en Slack y confirmar cita única/correo final con mismos datos.

- **Nueva prueba de integridad preparada 2026-11-30 (HEAD `17dc52c`):** DEV saludable; lectura de estado Telegram no tiene request_id enlazado y no se modificaron sesiones. API confirmó alineación correctiva SYN-064, 2026-12-02 16:00, bookable/cupo 1. Se indicará al usuario enviar nombre/apellido explícitos, VIN sintético nuevo SYNDEV20261130008, teléfono sintético nuevo y Mazda 3 modelo 2021/50,000 km. Pendiente entrada real y validación de datos antes de aprobación; no se creó reserva desde agente.

- **Telegram correctivo confirmado con defecto de datos 2026-11-30:** REQ-DRF-06DDEA35 tuvo autorización humana `1b60fee0-b67d-4682-8c6d-41eacdc41171`, outbox `5a139cfc-a267-49ff-961a-58d6a06a9919` processed intento 1, hold convertido y una cita `95fddc59-b430-467d-9332-64923adef629`, CONF-SYN064-9925C2E6. Relay aceptó correo y usuario aportó captura recibida. Año persistido/correo 2026 frente a 2021 declarado; nombre de perfil prevaleció sobre nombre sintético declarado. Normalizador corregido para nombre/apellido explícitos, año contextual, teléfono sin VIN y km con separadores. 98/98 unittest OK; publicado solo nodo normalizador DEV con guardia sobre HEAD, respaldo `/tmp/mazda-before-telegram-explicit-0a3fc307723e.json`, reinicio n8n y salud OK. Registro existente NO modificado. Pendiente nueva corrida real de integridad de datos; no declarar E2E integral aprobado.

- **Telegram correctivo DEV verificado 2026-11-30 (HEAD `d9d7102`):** usuario aclaró que AF305E33 provenía del bot TEST; no se intervino ese ambiente. Nueva entrada real DEV creó REQ-DRF-06DDEA35, request `06ddea35-54ab-4d4c-a2ea-accf7b6fa1e2`, canal telegram/corrective, pending_parts_verification, hold activo `e7fa32da-cfdf-41c7-b460-464d8b807502`; cero decisiones/outbox/citas. Adapter #326 ejecutó Draft/Hold y envío Telegram; IA_agentTools #327 ejecutó Google Gemini Chat Model y Consultar Horarios Disponibles, ambos success. Pendiente humano marque refacciones en Panel y apruebe en Slack ese folio; después comprobar cita única y correo final recibido.

- **Discrepancia Telegram correctivo 2026-11-30:** usuario reportó apartado REQ-DRF-AF305E33 para 2026-12-02 15–16. Consulta REST DEV por folio devolvió cero filas; último folio local sigue F5C6BDBF y última ejecución n8n DEV #323, sin nuevos updates Telegram. getMe confirmó bot QA configurado y getWebhookInfo URL DEV443 sin pendientes/errores; Funnel conserva DEV5678 y TEST8443. No declarar éxito ni repetir reserva hasta confirmar @usuario del bot donde conversó el usuario. Sin escrituras ni cambios de webhook/TEST.

- **Correo correctivo recibido 2026-11-30 (HEAD `e9592f0`):** usuario aportó captura del correo final de REQ-DRF-F5C6BDBF con código CONF-SYN064-78BB5BD8, VIN sintético SYNDEV20261130006 y fecha 2026-12-01 15:00, coincidentes con la cita única comprobada. Recorrido formulario Web → refacciones Panel → aviso automático → decisión humana Slack → outbox → cita → recepción SMTP comprobado. No acredita Gemini dentro de esa misma transacción ni cierra Telegram correctivo, rechazo y matriz negativa restante. TEST/PROD sin promoción.

- **Correctivo Slack confirmado y tarjeta corregida 2026-11-30:** REQ-DRF-F5C6BDBF autorizado por humano, evento `1c98cbb6-ac23-4254-8cbe-2c9ea5d9a475`; outbox `5e601566-2c85-4832-bd2e-d65a43a011fa` processed intento 1; una cita `cf9d179c-9263-48bf-96fb-2054e92669a7`, confirmed, código `CONF-SYN064-78BB5BD8`. Botones permanecían porque callback solo respondía efímero. Implementado chat.update en tarea posterior al ACK para éxitos/replays y rechazo modal, sin repetir RPC por fallo visual; 26/26 pytest OK. Tarjeta existente actualizada tras guardia BD y navegador comprobó texto de autorización sin botones. Recepción SMTP final no comprobada; notification_events vacío, no inferir entrega. API DEV reconstruida; TEST intacto.

- **Mapeo Slack actualizado 2026-11-30:** usuario reemplazó miembro ficticio; validación sanitizada y comparación con entorno efectivo API aprobadas. Solo API DEV recreada; primer status durante arranque falló transitoriamente y repetición pasó cuatro HTTP 200/worker activo. REQ-DRF-F5C6BDBF conserva pending_approval, solo mark_parts_available y cero citas. Pendiente humano repita Aprobar en el mismo aviso Slack. Sin promoción TEST ni aprobación simulada.

- **403 Slack diagnosticado 2026-11-30:** aviso automático de REQ-DRF-F5C6BDBF llegó; humano pulsó botón y recibió 403. Archivo canónico aún mapea UDEV00001 (miembro sintético), no el miembro real. Lectura local: pending_approval, solo evento mark_parts_available, cero outbox/citas. Pendiente reemplazar clave por ID humano real, recargar API DEV y repetir clic humano en el mismo aviso; no simular aprobación.

- **Correctivo Web nuevo 2026-11-30 (HEAD `d56af0a`):** navegador DEV creó `REQ-DRF-F5C6BDBF` (request `f5c6bdbf-1014-4d73-9560-09ecce070e04`), SYN-064, alineación/balanceo, 2026-12-01 15–16, VIN sintético SYNDEV20261130006. SQL/REST local: pending_parts_verification, hold activo `49ea87d7-e624-4268-8a12-104ab480bd88`, cero approval_events/outbox/citas. UI informó acuse enviado; recepción no comprobada. Panel abierto en login. Pendiente humano marque refacciones disponibles y apruebe en Slack; no autorizar desde agente. HTML inicial cacheado mostraba apellido opcional; carga con query de corrida mostró versión obligatoria vigente, confirmada por HTTP local.

- **Aviso Slack conectado al Panel en DEV:** nuevo `api/slack_notifications.py`; decisión de refacciones disponibles publica solo tras resultado pending_approval nuevo, sin reenvío por replay. Omite preventivo ordinario y datos de cliente. Respuesta aditiva slack_notification y aviso de entrega/fallo en Panel. 24/24 pytest de avisos e interacciones y 97/97 unittest OK; sintaxis Node del Panel válida. Compose reconstruyó exclusivamente API/worker y status pasó; prueba real chat.postMessage rechazó channel_not_found. Tras agregar la app al canal privado, repetición real de chat.postMessage devolvió ok=true y entregó aviso diagnóstico, sin botones ni decisión. Incremento d56af0a enviado a origin. Pendiente nuevo correctivo con aviso automático y decisión humana Slack, outbox, cita y SMTP. No hay cola durable para reintentar avisos; documentado en decisiones. Se conserva workflow n8n de aviso inactivo para evitar doble publicador. TEST sin modificaciones.

- **Callback Slack DEV habilitado con autorización concreta:** API/worker recreados con `docker compose --env-file secrets/deploy.dev.env -f infra/docker-compose.dev.yml up -d --no-deps api-dev worker-dev`. Funnel 443 añadió solo `/api/v1/slack/interactions` → `http://127.0.0.1:8000/api/v1/slack/interactions`; estado posterior conserva raíz DEV5678 y TEST8443→5679. URL pública probada: sin firma 401 SLACK_SIGNATURE_INVALID, firma válida + payload vacío 400 SLACK_PAYLOAD_INVALID. No se registraron decisiones. Pendiente guardar Interactivity en Slack y conectar aviso real.

- **Continuación Slack verificada (2026-11-30, HEAD `1e05d1b`):** usuario creó e instaló app DEV con chat:write y completó configuración privada. Lectura local: cinco campos presentes, canal sin placeholder y mapeo JSON con asesor SYN-064. Llamada real de solo lectura `auth.test`: ok=true y workspace coincide. `.venv/bin/python scripts/e2e_infra.py preflight --env dev --require-slack --require-telegram --require-smtp --check-services`: ok=true, cuatro HTTP 200 y worker running. Sin envío de mensajes ni modificaciones TEST. Pendientes aplicar variables al backend DEV, comprobar pertenencia al canal, preparar HTTPS de Interactivity y conectar notificación de pending_approval; autenticación del bot no equivale al E2E Slack aprobado.
- **Regla vigente:** el usuario aclaró que el apellido es obligatorio. El incremento anterior `1207f48` había tomado como regla la opcionalidad existente de API/formulario y queda sustituido por esta aclaración de negocio. Se restauró la obligación en `Evaluar Persistencia` y en el prompt de IA_agentTools; API `DraftCustomerInput` exige cadena no vacía tras trim; Bridge valida antes de llamar a API; portal muestra campo requerido, valida antes de reutilizar un draft y lo incluye en el progreso del paso.
- **Cita confirmada por el usuario:** `REQ-DRF-CA1F5EBD`, código `CONF-SYN064-BF945049`, cita `eadb5377-ba9a-4dff-8842-d27cffa6cc03`. SQL confirmó una sola cita y estado confirmed. Como ese caso se había creado sin apellido bajo la regla provisional, el usuario autorizó «Prueba». Se completó en transacción sobre el cliente enlazado exclusivamente al request `ca1f5ebd-f844-44f3-bb84-099c4d332490` y VIN sintético `SYNDEV20261130005`, con bloqueo de fila, guardia sobre valor previo y comprobación del mismo código de cita. No fue un backfill global.
- **Pruebas:** suite final completa 97/97 unittest aprobadas; 21/21 focalizadas aprobadas. Regresiones rechazan apellido ausente, nulo, vacío, solo espacios e inventado por LLM; aceptan y normalizan apellido proporcionado, conservando consentimiento obligatorio. Se actualizó la fixture de `tests/api/test_telegram_v27_integration.py` con apellido sintético; esa integración no se ejecutó en esta entrega.
- **Validación viva DEV:** navegador con todos los datos salvo apellido mostró «Para apartar tu horario, por favor completa: tu apellido». API directa y proxy/Bridge devolvieron 422 en cuatro casos cada uno (ausente/nulo/vacío/espacios). SQL confirmó cero solicitudes con las claves de prueba `qa-surname-required-%`. `scripts/e2e_infra.py up` reconstruyó API/worker, con todos los servicios saludables.
- **n8n DEV:** Adapter, IA_agentTools y Bridge publicados sobre sus mismos IDs, conservando referencias de credenciales y sesiones, tras verificar campos previos y respaldar. Respaldos privados en contenedor `/tmp/mazda-before-required-surname-b3f2c6340e32.json`, `...-1a0d44d17506.json`, `...-d3cdbe8ddff6.json`. n8n DEV recargado y saludable. Sin promoción TEST.
- **Relevo:** rama `feature/e2e-infra-automation`, HEAD base `1207f485541b488a7b775d942d6104da83168534`. Cambios de este incremento en API schemas/router, portal HTML/JS, tres workflows, pruebas y documentos. Whitespace de `requirements.txt` preservado fuera del alcance. Pendientes correctivos con Slack real, negativos restantes y revisión final E2E. Se solicitó confirmar disponibilidad de app/canal Slack DEV y completar valores privados.

### 2026-11-30 — Apellido opcional y apartado preventivo por Telegram

- **Bloqueo real:** el usuario envió ACEPTO y los datos sintéticos completos. #313 registró consentimiento; #314 llegó a Gemini (#315), consultó horario real y devolvió como único faltante «tu apellido». La API (`DraftCustomerInput`) y el formulario permiten omitirlo, mientras `Evaluar Persistencia` y el prompt lo exigían. No se había creado solicitud para ese VIN antes de corregir.
- **Corrección:** apellido opcional en las condiciones deterministas del Adapter y la instrucción de datos requeridos de IA_agentTools. Se mantiene la extracción solo si fue proporcionado y se conserva la validación de nombre, contacto, consentimiento, vehículo, VIN, distribuidor, servicio y horario. Regresiones Web/Telegram comprueban que no se inventa apellido y que sin consentimiento la operación sigue bloqueada.
- **Validación y publicación:** `.venv/bin/python -m unittest python/test_vin_and_reschedule.py python/test_v27_audit_fixes.py`, 19/19 OK. Se respaldaron versiones vivas y verificó coincidencia de los campos previos con Git antes de importar/publicar sobre los mismos IDs en DEV. Respaldos privados en contenedor `/tmp/mazda-before-optional-surname-176df5318a2d.json` y `/tmp/mazda-before-optional-surname-ad2a043f940d.json`. Credenciales/sesiones conservadas. n8n DEV recargado y saludable.
- **Reintento controlado:** se recuperó en memoria la entrada real de #314 y se reenvió una vez al webhook DEV con el mismo update_id y message_id. Adapter #316 y orquestador #317 completaron Gemini real, consulta de horario, draft, hold, SMTP real y respuesta al chat Telegram. Este fue un reintento controlado desde el diagnóstico, con entrada original de Telegram.
- **Resultado:** folio `REQ-DRF-CA1F5EBD`, request `ca1f5ebd-f844-44f3-bb84-099c4d332490`, hold `107d20c3-2ec4-421b-b101-b5dcca19f442` activo durante 60 minutos, correo `771c5077-1fe7-4f7f-b71f-6d16c74696ba` en `sent`. SQL confirma apellido omitido, una solicitud/hold y cero citas antes de confirmación del cliente. Se solicitó verificar recepción y confirmar el enlace desde el equipo DEV.
- **Incidencia del diagnóstico:** el wrapper de reintento intentó parsear JSON de una respuesta vacía del webhook tras el envío Telegram y terminó con JSONDecodeError. #316 terminó success y la transacción se comprobó por traza/BD. No se repitió la escritura por ese error del wrapper.
- **Relevo:** rama `feature/e2e-infra-automation`, HEAD base `cd2444f9c1e2448c1678a7876cda46d7ae95cb1e`. Cambios en los dos JSON de workflows, regresión `python/test_vin_and_reschedule.py` y continuidad. Whitespace previo de `requirements.txt` fuera del alcance. Pendiente confirmación del cliente y después correctivos con Slack real; TEST sin promoción.

### 2026-11-30 — Entrada real Telegram y validación de updates sin chat

- **Recorrido real de lectura:** el usuario envió `/horarios SYN-064 2026-12-02` y recibió disponibilidad. Ejecución #309 comprobada en n8n DEV, incluidos autenticación del webhook, normalización, FastAPI y envío Telegram satisfactorio. Sin draft/hold/cita en esta consulta. Las horas repetidas corresponden a slots de distinta modalidad; consulta pública confirmó preventivo/correctivo por la misma hora. Pendiente incluir modalidad en el texto para distinguirlos.
- **Fallo reproducido y corregido:** un body vacío con secreto válido llegaba a `Enviar Respuesta Telegram` con chat inexistente (#307/#308, HTTP 500). El normalizador ahora exige un identificador de chat válido antes de activar el envío en vivo y deriva updates sin chat a respuesta rápida. Un cuerpo inválido sin update_id devuelve 422; update identificado no compatible devuelve 200 sin persistir ni enviar, para evitar reintentos del proveedor.
- **Validación:** `.venv/bin/python -m unittest python/test_v27_audit_fixes.py python/test_vin_and_reschedule.py`, 19/19 OK. Casos de regresión ejecutan el código JS real del JSON y comprueban ausencia de envío y persistencia para chat ausente/cero y callback no compatible.
- **Publicación DEV:** se verificó coincidencia del código vivo previo con el versionado, exportó respaldo privado `/tmp/mazda-adapter-before-validation-98cf6e44f9ec.json` dentro del contenedor y cambió exclusivamente el normalizador conservando referencias de credenciales. CLI `import:workflow` y `publish:workflow` sobre el mismo ID, seguido de recarga de n8n DEV con salud 200. #310 verificó 422 para vacío autenticado, #311 verificó 200 para update no compatible y #312 verificó 401 sin secreto. Sin envíos de estos diagnósticos.
- **Continuación:** se pidió al usuario ACEPTO y después una solicitud preventiva completa sintética (nuevo VIN/teléfono, S5, SYN-064, 2026-12-02 13:00 y el buzón autorizado) para recorrer Gemini→draft/hold→SMTP desde Telegram. Pendiente su respuesta y traza. Slack sigue pendiente.
- **Git:** rama `feature/e2e-infra-automation`, HEAD base `432158dad0803e57a8355cefb8516e9c2259c154`. Modificados JSON Adapter, `python/test_v27_audit_fixes.py` y documentos de continuidad. `requirements.txt` preservado fuera del alcance; sin promoción TEST.

### 2026-11-30 — Primer envío SMTP real desde el preventivo Web DEV

- **Replay humano del enlace:** el usuario reabrió el correo y recibió «Esta cita preventiva ya fue confirmada anteriormente» con `CONF-SYN064-8612338B`. Consulta SQL posterior confirmó una sola cita y el mismo código. Idempotencia del enlace comprobada.
- **Telegram al retomar desde HEAD `432158dad0803e57a8355cefb8516e9c2259c154`:** el usuario informó haber iniciado el bot. Aún no se vio una ejecución real nueva en n8n al consultar. Telegram reporta cero pendientes, sin errores y allowed_updates message/callback_query. Se solicitó enviar `/horarios SYN-064 2026-12-02` para comprobar la entrada real. Diagnósticos autenticados con cuerpo vacío (#307/#308) llegaron indebidamente a `Enviar Respuesta Telegram` y devolvieron 500 por chat inexistente. Pendiente validar updates sin message/chat antes de intentar notificar. #306 corresponde a una petición sintética pública sin secreto, rechazada con 401. No se consideran corridas reales de Telegram.
- **Confirmación del cliente comprobada:** el usuario recibió el correo y comunicó el código `CONF-SYN064-8612338B`. SQL de solo lectura confirmó que `REQ-DRF-50F1890C` y su cita `77189fd0-13bc-4250-af75-6fbfbabfd01c` están `confirmed`; existe una sola cita. Hold `ab640ed0-c1c0-4fb8-9c31-2c55379d3983` convertido. Registro de correo `ab62b7d0-b8b3-446a-b11a-632105ed6cf7` con `confirmed_at` y el mismo `appointment_id`. Cero eventos de asesor. Pendientes reapertura del enlace por el usuario para comprobar replay y mensaje /start al bot DEV para iniciar la entrada real Telegram.
- **Autorización:** el usuario definió un buzón controlado para la corrida y confirmó que TEST usa otro bot Telegram. El destinatario se captura en el correo del cliente; la dirección real se conserva fuera de la documentación versionada.
- **Recorrido de navegador:** solicitud preventiva sintética S5, SYN-064, VIN sintético nuevo y consentimiento, horario 2026-12-01 de 14:00 a 15:00. Folio `REQ-DRF-50F1890C`, request `50f1890c-1043-4a06-ba2f-06a3e7c8dad8`, hold `ab640ed0-c1c0-4fb8-9c31-2c55379d3983`. Bridge #304 creó draft y #305 creó hold y despachó correo.
- **Evidencia de lectura:** hold activo con 60 minutos; registro de correo `ab62b7d0-b8b3-446a-b11a-632105ed6cf7`, `delivery_status=sent`. Log SMTP enmascarado confirma aceptación por el relay. La UI mostró aviso de envío. Antes de confirmar el enlace, solicitud `pending_approval`, cero eventos de aprobación y cero citas. Recepción en buzón y confirmación del cliente pendientes de su acción; API del enlace es local y debe abrirse desde el equipo DEV.
- **Telegram:** comparación en memoria confirmó que el token del archivo privado coincide con la credencial Telegram del Adapter DEV; export temporal borrado. Ejecución de `scripts/register_telegram_webhook.py` en DEV devolvió `ok=true`, ruta Adapter vigente y secreto configurado. Conservó la URL del webhook ya existente. Falta un mensaje real al bot y los recorridos transaccionales. Slack conserva configuración sintética.
- **Estado del relevo:** rama `feature/e2e-infra-automation`, HEAD `ac522272e203748b0ce86176639c0adfb6b85fef`; cambios documentales locales acumulados en este archivo y `Memory.md`, whitespace previo de `requirements.txt` preservado. Preflight SMTP/Telegram/servicios aprobado. Sin cambios de código, migraciones o promoción TEST. Siguiente paso: usuario verifica recepción y confirma la cita desde el enlace; comprobar una cita y token consumido, después replay y continuidad Telegram.

### 2026-11-30 — Verificación real de SMTP y token Telegram DEV

- **Objetivo y configuración:** en `feature/e2e-infra-automation`, HEAD base `ac522272e203748b0ce86176639c0adfb6b85fef`, el usuario completó SMTP y el token Telegram en `secrets/deploy.dev.env`. Esos valores permanecen fuera de Git. `SMTP_FROM` define remitente; el destinatario se toma de `customers.email`, capturado como correo del cliente en el portal. Pendiente definir el buzón controlado para la corrida.
- **SMTP real:** Yahoo en puerto 465 tenía `SMTP_USE_SSL=false`, incompatible con TLS implícito. La primera conexión falló. Se corrigió el archivo privado a `SMTP_USE_SSL=true` y `SMTP_USE_TLS=false`; conexión TLS y autenticación reales con `smtplib.SMTP_SSL` aprobadas. No se envió ningún correo. Recepción y contenido siguen pendientes.
- **Telegram y exposición observada:** `getMe` y `getWebhookInfo` aceptaron el token e indicaron un webhook registrado, sin actualizaciones pendientes. Tailscale en solo lectura mostró 443→`127.0.0.1:5678` (DEV) y 8443→`127.0.0.1:5679` (TEST), ambos públicos. El mapeo actual de 443 difiere de la referencia histórica a PROD en Compose remoto. Se cargó la URL ya existente de DEV en `N8N_PUBLIC_WEBHOOK_BASE`; no se ejecutó `setWebhook` ni se modificó Tailscale. Pendiente confirmar que el bot puede usarse en DEV y que TEST tiene otro.
- **Preflight:** `scripts/e2e_infra.py preflight --env dev --require-smtp --require-telegram --check-services` aprobado, con cuatro HTTP 200 y worker activo. Esta comprobación valida campos y salud local. Slack conserva su configuración sintética pendiente de reemplazo.
- **Carga efectiva y siguiente paso:** `scripts/e2e_infra.py up` terminó con todos los servicios DEV disponibles. Se comprobó autenticación SMTP real desde el contenedor API DEV, con SSL activo y sin enviar correo. Completar buzón receptor y separación del bot, después ejecutar solicitud sintética con correo real desde navegador y verificar recepción. Los datos privados y el whitespace preexistente de `requirements.txt` se preservan fuera del commit.

### 2026-11-30 — Uniformización de configuración DEV y preparación de promoción

- **Entrega:** implementación y evidencia comprometidas en `ac3105e8043d89f122bce70393de4af08cab9267` y enviadas a origin. PR [#8](https://github.com/rodolfo010385ia/mazda-posventa-agent/pull/8) abierto en borrador hacia `main`; E2E integral pendiente de proveedores reales. Este registro se incorpora en un commit documental posterior. Se excluyeron archivos privados y whitespace de `requirements.txt`.
- **Objetivo autorizado:** adoptar `secrets/deploy.dev.env` junto a `deploy.test.env` y `deploy.prod.env`, hacer explícita la selección y dejar una ruta reproducible para finalizar proveedores DEV y promover el mismo código con configuración por ambiente.
- **Implementado:** migración local de todos los valores de `.env` a `secrets/deploy.dev.env`, archivo privado 0600. API en host y scripts E2E, simulador Slack y registro Telegram seleccionan el canónico, con compatibilidad DEV anterior cuando falta. Compose API/worker leen el archivo y n8n recibe su secreto Telegram. El acceso a variables en nodos n8n DEV habilita el validador existente. n8n conserva las credenciales en su volumen. `secrets/` queda fuera del contexto de construcción Docker.
- **Preflight:** `--env dev` y `--env local` seleccionan DEV; `test` y `prod` seleccionan sus archivos propios. Se eliminó la mezcla automática de variables heredadas del shell en esta comprobación. Se agregó `--require-smtp` para verificar campos, puerto y URL accesible del enlace. El contrato conserva los nombres de aplicación que usa el backend en contenedores y Cloud Run. El runbook explica las referencias n8n y variables de despliegue adicionales.
- **Probado:** 95/95 `unittest` aprobadas con `.venv/bin/python -m unittest discover -s python -p 'test_*.py'`. Incluye regresiones de selección de archivo, migración con preservación, aislamiento de preflight frente a variables heredadas y SMTP. `docker compose --env-file secrets/deploy.dev.env -f infra/docker-compose.dev.yml config -q` válido. `scripts/e2e_infra.py up` reconstruyó API/worker y recreó n8n DEV. Todos los servicios saludables; comparación sanitizada de variables efectivas aprobada. Petición al webhook Telegram DEV sin secreto devolvió 401.
- **Estado real:** preflight de infraestructura aprobado. El preflight final de proveedores detecta ausencias de `TELEGRAM_BOT_TOKEN`, `N8N_PUBLIC_WEBHOOK_BASE`, `SMTP_HOST` y `SMTP_FROM`. SMTP admite servidores sin autenticación o usuario/contraseña definidos juntos; el proveedor real previsto requiere completar sus credenciales. Tras ese ajuste, 13/13 pruebas focalizadas de infraestructura aprobadas. Slack requiere sustituir su token sintético. El usuario aclaró que las credenciales podrían existir únicamente para TEST/PROD, así que se preparó la fuente de DEV para completarla. Pendiente buzón receptor y verificación de identidades, autenticación y recepción reales.
- **Preservación y límites:** comparación de integridad confirmó `.env`, archivos privados TEST/PROD y contenedor n8n TEST conservados. Sin migraciones, seeds, registro de webhook, exposición nueva ni envío a proveedores. El preflight de configuración no prueba disponibilidad real del proveedor. La promoción exige SHA, evidencia DEV, revisión y autorización concreta.
- **Relevo:** rama `feature/e2e-infra-automation`, HEAD base `b203c36780828288dcf6f7a04e48fef87516c917`. Archivos del incremento incluyen `.dockerignore`, `.env.example`, `api/config.py`, Compose DEV, CLI E2E, scripts Slack/Telegram, pruebas de infraestructura y documentos de continuidad. Se preservaron las correcciones locales previas del Panel, correo y proxy; whitespace de `requirements.txt` fuera del alcance. Siguiente paso concreto: completar proveedores DEV en el canónico, ejecutar preflight completo, verificar destinos y realizar recorridos con recepción real.

### TO DO — Mejoras del Panel del Asesor solicitadas el 2026-11-30

- [ ] Mostrar teléfono y correo electrónico del cliente en el detalle de la solicitud, dentro de «Cliente y vehículo», usando los datos persistidos y el acceso autorizado del asesor de su sucursal. Indicar cuando un dato no esté disponible.
- [ ] Agregar el filtro «Modalidad» en la bandeja de solicitudes, con opciones «Todas», «Preventivo» y «Correctivo». Clasificar con el tipo de mantenimiento de la solicitud y combinarlo con los filtros existentes de folio, estado, prioridad y fecha.
- **Estado:** solicitudes registradas a partir de las capturas del usuario. Implementación y validación pendientes. El objetivo activo continúa siendo configurar DEV y cerrar el E2E integral.

### 2026-11-30 — Ruta manual de cola y replay de cita DEV

- Agregada al proxy la ruta cerrada `POST /api/v1/appointments/outbox/process`, con Bearer JWT reenviado a FastAPI. El cliente envía `Content-Type: application/json` y cuerpo `{}`. Prueba específica verifica rechazo sin JWT y destino/token reenviados al backend simulado.
- `.venv/bin/python -m unittest python/test_dev_panel_server.py` aprobó 14/14. `node --test tests/qa/test_frontend_session.mjs` aprobó 9/9. Proxy DEV reiniciado usando su PID administrado, con timeout de 120 s para consultas Gemini. Verificación viva del endpoint devolvió `401 AUTH_REQUIRED` sin JWT y `401 INVALID_TOKEN` con JWT ficticio. Pendiente validar clic autenticado en navegador.
- Replay de `POST /api/v1/appointments` con los valores originales del outbox de `REQ-DRF-7DB65355`, desde API DEV, devolvió HTTP 200, `idempotent_replay=true`, mismo ID de cita y una sola cita en PostgREST. Valores de autenticación y hold no expuestos.
- Preflight completo de canales confirmó servicios locales disponibles y reportó ausencia de `TELEGRAM_BOT_TOKEN`, `N8N_PUBLIC_WEBHOOK_BASE` y `TELEGRAM_WEBHOOK_SECRET_TOKEN`. SMTP tampoco está definido en `.env`; el token Slack configurado contiene marcador sintético y requiere reemplazo por la credencial DEV real. El usuario confirmó que los tres proveedores DEV están preparados. Pendiente ubicación privada de credenciales, bot/canal y buzón receptor. Sin envío externo ni cambios de webhook.
- Rama `feature/e2e-infra-automation`, HEAD base `b203c36780828288dcf6f7a04e48fef87516c917`; modificados además `scripts/dev_panel_server.py`, `frontend/js/api.js` y `python/test_dev_panel_server.py`. Cambios previos preservados, incluido whitespace de `requirements.txt`. TEST sin promoción.

### 2026-11-30 — Corrección de destino guardado del Panel DEV

- **Autorización y cita comprobadas:** el usuario registró `authorize`, evento `99437d20-ddd9-4c0a-9870-6752691626e7`. Worker Docker llamó a FastAPI DEV con HTTP 201 y registró outbox `2f047892-4868-43b6-850a-093547231cdd` como `processed` en un intento. SQL de solo lectura confirmó una cita para el folio `REQ-DRF-7DB65355`, ID `81ef2841-31df-4085-9d4b-35296881150d`, estado `confirmed`, código `CONF-SYN064-16961D94`. No se ejecutó procesamiento manual desde el agente. El Panel mostró el mensaje de respaldo porque su llamada a `/api/v1/appointments/outbox/process` carece de ruta en el proxy DEV. Pendiente corregir ese acceso manual y comprobar replay de cita. Slack y SMTP reales siguen pendientes.
- **Reintento humano comprobado:** el usuario registró `mark_parts_available` para `REQ-DRF-7DB65355`. SQL de solo lectura confirmó evento `67c227a7-886c-4019-8972-ec6850bdbaf4`, actor `advisor`, transición `pending_parts_verification → pending_approval`, un hold activo, cero outbox y cero citas. La ruta corregida registró la decisión. Pendiente autorización humana de cita y verificación posterior del worker.
- El intento humano de marcar refacciones para `REQ-DRF-7DB65355` recibió 404 del webhook antiguo `v1/mazda-posventa/approval`. Se confirmó en el campo del Panel la URL persistida `/api/v1/approval`; la ruta vigente del proxy hacia FastAPI es `/api/v1/approvals/decision`.
- En la rama `feature/e2e-infra-automation`, HEAD base `b203c36780828288dcf6f7a04e48fef87516c917`, `frontend/js/config.js` migra la ruta relativa antigua al cargar y guardar configuración conservando destinos personalizados. `frontend/index.html` usa la etiqueta «URL de decisiones del asesor». Cambios previos preservados y espacio de `requirements.txt` fuera del alcance.
- Comprobaciones Node.js de migración, claves públicas y destinos personalizados aprobadas. `node --test tests/qa/test_frontend_session.mjs` aprobó 9/9 pruebas. POST sin JWT al proxy vigente devolvió `401 AUTH_REQUIRED`, sin escritura de decisión.
- Tras recargar, el formulario todavía mostró el valor anterior, por lo que se ajustó explícitamente el campo mediante UI a `/api/v1/approvals/decision` y se verificó visible. Pendiente ingreso del usuario y repetición humana de la acción para comprobar persistencia y continuidad outbox. No se efectuó decisión por el agente, ni promoción a TEST, commit o push.

### 2026-11-30 — Corrida sintética Web en DEV con navegador y Gemini

- **Git:** `feature/e2e-infra-automation`, HEAD `b203c36780828288dcf6f7a04e48fef87516c917`. Se preservaron los cambios previos de `Memory.md`, este archivo, el runbook y el espacio final de `requirements.txt`. Se corrigió `frontend/js/chat.js` para informar el estado real del correo en la tarjeta de apartado y el chat.
- **Preflight:** `.venv/bin/python scripts/e2e_infra.py status` dio cuatro HTTP 200 y worker activo con acceso local autorizado. `docker inspect` y el SQLite de n8n en lectura confirmaron que legacy comparte `n8n_data` con n8n DEV administrado por Compose, corre n8n y task runner en red bridge sin puertos publicados y con política de reinicio `no`. Los Mazda publicados solo reciben webhooks HTTP. El proxy en `:4173` recibe la UI, n8n DEV en `:5678` atiende los webhooks y API/worker usan el gateway Supabase local. TEST tiene volumen y puerto separados. No se alteraron contenedores ni TEST.
- **Rutas:** Adapter Draft/Hold publicado y Bridge usan la misma referencia Header Auth y FastAPI DEV. El formulario usa Bridge y el chat usa Adapter con el orquestador `IA_agentTools`. No se requirió publicar Request Persistence. Proxy con cuerpo vacío en draft/hold devolvió 422, hold ficticio devolvió 404 y decisión de Panel sin JWT devolvió `401 AUTH_REQUIRED`. POST local con firma Slack inválida devolvió `401 SLACK_SIGNATURE_INVALID`.
- **Correctivo Web:** en SYN-064 se creó `REQ-DRF-7DB65355` con draft/hold #292/#293. Una consulta de solo lectura confirmó `pending_parts_verification`, un hold activo y cero decisiones, outbox y citas para el folio. El Panel DEV abrió la pantalla de acceso y existe un perfil de asesor en SYN-064. Pendientes el ingreso del asesor, su decisión humana y la verificación posterior de la cita.
- **Gemini Web:** Adapter #294 y orquestador #295 ejecutaron Gemini y `Consultar Sucursales Mazda`, sin persistir. En #296/#297, un síntoma crítico produjo `escalated_to_human`, con orientación a asistencia y sin persistencia ni cita. El Adapter devolvió `safety_alert=false` pese al escalamiento. Quedan pendientes confirmar la señal visual de atención prioritaria y la notificación a una persona.
- **Preventivo Web:** la UI bloqueó el intento sin consentimiento. Con consentimiento, `REQ-DRF-17C46071` (#298/#299) y `REQ-DRF-E4333813` (#300/#301) quedaron con hold de 60 minutos, cero citas y cero tokens de correo por destinatario sintético `.invalid`. Repetir la reserva del segundo folio en la misma sesión (#302) devolvió el mismo hold sin crear filas adicionales. La tarjeta y el chat actualizados mostraron que el enlace no se envió.
- **Verificación:** 24 migraciones comprobadas con `psql` en transacciones de solo lectura. Conteos solicitudes/holds/aprobaciones/outbox/citas de 3/3/5/2/2 a 6/6/5/2/2. `node --input-type=module --check < frontend/js/chat.js`, 12 comprobaciones de mensajes y `.venv/bin/python -m unittest discover -s python -p 'test_*.py'` con 90/90 aprobadas tras habilitar sockets de loopback para los simuladores. SMTP real no configurado en el proceso DEV. Se conservaron los registros sintéticos.
- **Pendientes del cierre:** completar la decisión del asesor para el folio correctivo y validar worker, cita y replay. API tiene variables Slack pero no se verificó una app/canal exclusivo de DEV y no hay workflow Slack publicado. n8n DEV no tiene configurado el secreto de webhook Telegram. Falta configurar y verificar proveedores dedicados, recepción SMTP y confirmación por enlace, ambos recorridos Telegram y el resto de negativos. No hubo registro de webhooks públicos, promoción a TEST, commit ni push.

### 2026-11-30 — Handoff para la siguiente sesión

- **Objetivo pendiente:** completar E2E integral DEV de Web y Telegram, Gemini real, aprobación Slack, SMTP y persistencia local. El plan de ocho etapas está al inicio de `docs/arquitectura/runbook-e2e-despliegue.md`.
- **Git al entregar:** rama `feature/e2e-infra-automation`, HEAD `b203c36780828288dcf6f7a04e48fef87516c917`, último commit enviado a origin. Cambios locales de documentación pendientes de commit en `Memory.md`, este archivo y el runbook. `requirements.txt` tiene un espacio preexistente al final, que debe conservarse y excluirse del commit.
- **Punto exacto:** Bridge DEV publicado, tres filtros booleanos corregidos, seis pruebas de entradas vacías con HTTP 422. Credencial sincronizada manualmente por el usuario y comprobada por POST de hold con UUID ficticios tanto en n8n como en el proxy, ambos HTTP 404 `SLOT_NOT_FOUND`. El problema de API key quedó resuelto. Estas pruebas no crearon registros de negocio.
- **Primero al retomar:** leer `AGENTS.md`, `Memory.md`, estado, roadmap, decisiones y plan vigente. Revisar Git/diff y repetir preflight de lectura. Identificar configuración/volumen/consumidores del n8n DEV legacy observado antes de intervenir. Revisar Adapter Draft/Hold y ruta de aprobación del Panel, preparar datos y conteos de corrida y continuar Web sintético. Verificar bot, apps y webhooks independientes de TEST antes de configurar proveedores externos.
- **Evidencia previa y límites:** backend real ya demostró aprobación, outbox, idempotencia, rechazo y recuperación. Web completó disponibilidad. Gemini tuvo una consulta aislada real. Sigue pendiente la corrida integral con ambos canales y proveedores reales. Los registros sintéticos históricos permanecen para auditoría. Migraciones locales 001–024 y seed 04 constan como aplicados en la bitácora anterior, por lo que corresponde comprobar su estado por lectura.
- **Política vigente:** desarrollo y validación primero en DEV, promoción concreta a TEST únicamente con autorización del usuario. Preventivo ordinario usa confirmación del cliente por correo en 60 minutos. Correctivo requiere decisión humana previa, y síntomas críticos requieren escalamiento. Mantener esta política específica aprobada al revisar instrucciones generales antiguas.
- **Acciones de este handoff:** solo lectura Git/documentos y actualización de continuidad. Sin nuevas pruebas de servicios ni cambios operativos. No se creó commit ni push adicional durante esta entrega.

### 2026-11-30 — Filtros del Availability Bridge en n8n DEV

- **Preflight:** `.venv/bin/python scripts/e2e_infra.py status` confirmó Supabase REST, FastAPI, portal y n8n en HTTP 200, con worker en ejecución.
- **Hallazgo:** la primera publicación en DEV devolvió `401 INVALID_API_KEY` para los tres POST con `{}`. La ejecución #279 mostró que el validador produjo `valid=false` y el IF tomó la rama verdadera. El editor mostraba la condición antigua sin operandos.
- **Corrección:** los tres IF usan el formato de n8n 2.x y el operador booleano `is true` sobre `$json.valid`. La versión corregida quedó publicada en n8n DEV (`:5678`). El export de Git conserva `active: false`.
- **Comprobación:** POST con `Content-Type: application/json` y cuerpo `{}` devolvió `422 VALIDATION_ERROR` y `valid=false` para `request-draft`, `availability-hold` y `appointment-confirm` bajo `/webhook/v1/mazda-posventa/`. El mismo resultado se obtuvo por el proxy (`:4173`) para `/api/v1/requests/draft`, `/api/v1/availability/holds` y `/api/v1/appointments`.
- **Autenticación verificada:** la primera prueba de hold con UUID ficticios devolvió `401 INVALID_API_KEY`. Tras sincronizar la credencial DEV, repetí el POST con dos UUID ficticios y un token sintético en `127.0.0.1:5678/webhook/v1/mazda-posventa/availability-hold` y `127.0.0.1:4173/api/v1/availability/holds`. Ambas rutas devolvieron `404 SLOT_NOT_FOUND`, que confirma el paso por autenticación y la consulta del horario. Siguiente paso: prueba transaccional sintética por el portal en DEV con aprobación humana en el caso correctivo.
- **Alcance:** sin registros de negocio nuevos ni integraciones externas. TEST quedó intacto. Rama `feature/e2e-infra-automation`, base `1344ffb`, cambio previo de espacios en `requirements.txt` preservado.

### 2026-11-30 — Separación operativa DEV/TEST y smoke Web local

- **Objetivo:** dejar DEV ejecutable y utilizable sin modificar el ambiente TEST, y fijar la regla de trabajo DEV primero y promoción autorizada después para relevos entre agentes/turnos.
- **Cambios versionados en esta rama:** Compose administra `n8n-dev` en loopback `127.0.0.1:5678` usando el volumen persistente `n8n_data`; `scripts/e2e_infra.py up/down` ahora incluye API, worker y n8n DEV y valida sus cuatro componentes (API, portal, n8n, worker). La ruta `up` solo reporta éxito si todos están listos. Se añadieron UUID persistentes a los webhooks del Adapter, Availability Bridge y Request Persistence sanitizados.
- **Cambio de estado local:** se reemplazó el contenedor manual DEV por `mazda-posventa-n8n-dev` administrado por Compose, conservando su volumen `n8n_data`. Se publicaron localmente `Mazda Posventa - Multichannel Adapter DEV` y `Mazda Posventa - IA_agentTools Orchestrator DEV`. La publicación solo afectó n8n DEV; los workflows JSON siguen `active:false` como export seguro.
- **Validaciones realizadas:** `python3 -m py_compile scripts/e2e_infra.py`; `docker compose -f infra/docker-compose.dev.yml config -q`; `.venv/bin/python scripts/e2e_infra.py status` reportó Supabase REST, FastAPI, portal, n8n DEV y worker saludables. El chat del portal completó `/horarios SYN-043 2026-12-01`, respondió con horarios sintéticos y `appointment_confirmed=false`. No se creó solicitud, hold ni cita.
- **TEST:** no se modificaron sus archivos, contenedor `mazda-posventa-n8n-test`, puerto `:5679` ni volumen `infra_n8n_test_data`. El `docker ps` final mostró el contenedor TEST en ejecución y separado. Sin reset, migraciones, seeds, despliegue o cambios de workflows en TEST.
- **Límites de la evidencia:** esta prueba valida Web → webhook Adapter n8n DEV → FastAPI local (consulta de disponibilidad), no valida Gemini, Telegram, Slack, SMTP, persistencia, aprobación humana, outbox, idempotencia ni rechazo. La respuesta vacía de la prueba previa del endpoint webhook-test fue limitada al nodo trigger; la consulta actual usó la URL de producción local y completó la disponibilidad.
- **Seguridad/pendientes:** no se publicaron Availability Bridge ni Request Persistence; el Bridge expone una ruta que invoca confirmación de cita y requiere revisar autorización/aprobación antes de habilitar. No se usó `secrets/deploy_env.sh`, no se modificó `.env`/credenciales ni se activó workflow externo. No ejecutar E2E transaccional hasta definir aislamiento de datos sintéticos y revalidar guardas de aprobación.
- **Continuidad:** la regla obligatoria DEV→TEST está en `AGENTS.md`, `docs/DECISIONES_TECNICAS.md` y este runbook. En cada relevo registrar rama, SHA vigente, archivos locales preservados, pruebas con resultado, lo no ejecutado, estados DEV/TEST, bloqueos y próximo paso en `Memory.md` (≤100 líneas) y aquí. Push de rama no autoriza promoción.
- **Cierre Git:** el cambio de 10 archivos quedó comprometido y enviado a `origin/feature/e2e-infra-automation`; consultar `git log -1` para el SHA vigente. Se preservó fuera del commit el cambio whitespace preexistente de `requirements.txt`.
- **Siguiente paso:** continuar E2E de escritura solo con datos sintéticos, aislamiento confirmado y validación de aprobación humana; cualquier promoción a TEST requiere autorización concreta.

### 2026-11-30 — Comparación TEST/DEV y sincronización de workflows locales

- **Inspección:** en `n8n-test` se revisaron los workflows publicados (sin editarlos); el Adapter TEST contenía autenticación de Telegram, consulta de disponibilidad y llamadas Draft/Hold, y `IA_agentTools` incluía herramientas y respaldo que faltaban en los workflows vivos de DEV. Los JSON versionados del repositorio contienen esas ramas. TEST enruta a FastAPI Cloud Run; DEV requiere `host.docker.internal:8000` y webhooks locales.
- **Cambio local n8n DEV:** se importaron por los mismos IDs existentes `Mazda Posventa - Multichannel Adapter DEV` (15→22 nodos) y `Mazda Posventa - IA_agentTools Orchestrator DEV` (17→20 nodos), desde los JSON sanitizados versionados. Se asociaron las referencias de credenciales ya existentes en DEV: bot Telegram, clave interna FastAPI y Gemini. No se extrajeron valores secretos.
- **Respaldo:** export de los 12 workflows locales anterior al cambio guardado temporalmente en `/private/tmp/mazda-dev-workflows-before-compare.json`; también se guardó el export individual del Adapter. No se cambió el JSON fuente del repositorio, la API, la app web ni ningún workflow TEST.
- **Verificación posterior:** nuevo export confirmó que siguen existiendo 12 workflows, los dos IDs originales, ambos `active=false`, credenciales locales asociadas y sin URL de FastAPI Cloud Run; el editor local mostró los nodos añadidos y `Publish` visible. La comprobación fue de configuración, no de ejecución.
- **No ejecutado:** no se activaron ni publicaron workflows, no se ejecutó n8n/Gemini/FastAPI, no hubo envío a Telegram/Slack/SMTP y no se escribieron datos. No se corrieron pruebas automatizadas.
- **Conclusión y siguiente paso:** la divergencia de versión de Adapter y `IA_agentTools` está corregida en DEV, pero no se ha demostrado que fuera la causa del E2E #272 que solo registró `Webhook Entrada`. Ejecutar después una consulta sintética de solo lectura en modo test y comprobar ramas downstream; inspeccionar la ejecución ante cualquier corte. Mantener workflows sin publicar y no activar Telegram externo.

### 2026-11-30 — Validación de IA local y bloqueo del webhook Adapter Web

- **Probado:** una consulta sintética de solo lectura al webhook-test de `IA_agentTools` respondió HTTP 200 (`outcome=ok`, `intent=appointment_availability`). La ejecución usó Gemini y consultó `SYN-043`, sucursal ficticia, por FastAPI local. La salida confirmó `request_persisted=false`, `advisor_notified=false` y `request_number=null`; duración aproximada 66 s. Esto prueba IA→Gemini→herramienta FastAPI para esta consulta, no la persistencia ni el flujo integral.
- **Bloqueo reproducido:** con el editor mostrando `Listening for test event`, una única llamada sintética al URL de prueba visible en el propio nodo (`/webhook-test/v1/mazda-posventa/chat`) respondió HTTP 404: webhook no registrado. Se detuvo el listener desde la UI. Causa aún no determinada; no repetir llamadas hasta inspeccionar la ejecución/registro de n8n y la configuración local del trigger.
- **Diagnóstico de solo lectura posterior:** el contenedor que publica `:5678` es `n8n` y ejecuta versión `2.47.5`; sus logs confirman `unknown webhook` para esas solicitudes. No se imprimieron valores de entorno ni payloads; la consola de Chrome no mostró errores. Estos datos no explican por qué la UI indica escucha sin registro en backend.
- **Cierre seguro:** el proxy temporal `:4174` quedó detenido; Adapter e IA_agentTools permanecen inactivos y sin publicar. No se usó el webhook de producción, Telegram, Slack, SMTP, ni se crearon solicitudes o modificaron datos.
- **Siguiente paso:** revisar los registros/configuración local de n8n y el comportamiento del listener-test con una comprobación aislada. Si se requiere activar temporalmente el workflow o cambiar configuración n8n, presentar el cambio y riesgo antes de hacerlo. Después reanudar Adapter Web con consulta sintética no persistente; mantener prueba de escritura aparte, con aislamiento confirmado.

### 2026-11-30 — Ajuste de destino del orquestador en n8n local

- **Cambio efectuado en la UI de n8n local (`:5678`):** el nodo `Llamar Orquestador Central` de `Mazda Posventa - Multichannel Adapter DEV` ahora apunta a `/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools`, alineado con el orquestador oficial descrito en `docs/DECISIONES_TECNICAS.md` y el JSON versionado del workflow. Antes apuntaba al webhook de respaldo `/orchestrator`.
- **Prueba parcial controlada:** desde el portal local se envió la consulta sintética «¿Qué sucursales Mazda hay en Guadalajara, Jalisco?». Adapter #271 recibió `channel=web`; produjo `outcome=clarification_required`, `intent=ambiguous`, respuesta vacía y `can_persist=false`, por lo que el portal mostró «Solicitud procesada». Orquestador #272 recibió el payload por el webhook de prueba y terminó en 122 ms, pero el registro solo muestra `Webhook Entrada`: la validación previa, Gemini, herramientas locales y persistencia no se comprobaron. No se observó ejecución del nodo de persistencia; no se hizo consulta independiente a la BD.
- **Limpieza y estado:** el destino del nodo fue temporalmente `/webhook-test/dev/mazda-posventa/orchestrator-ia-agent-tools` y se restauró a `/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools`; la restauración persistió tras recargar el editor. El workflow no se publicó (`Publish` visible), `Telegram Trigger` permanece desactivado y el servidor temporal del panel en `:4174` se detuvo. No se enviaron mensajes externos ni se comprobó Gemini.
- **Depuración pendiente:** la configuración viva de `Webhook Entrada` muestra `Respond: Using 'Respond to Webhook' Node`, y el diagrama conecta el webhook con `Validar Contrato y Guardia Previa`; el JSON versionado concuerda. No se determinó por qué la ejecución #272 solo registra el trigger.
- **Resultado:** prueba E2E de canal Web **no aprobada**; solo se comprobó recepción del webhook. Antes de repetir la consulta, inspeccionar los datos/versiones de ejecución y el estado de guardado del workflow para explicar la detención y obtener evidencia downstream. No asumir integración funcional de Gemini, herramientas ni persistencia.

### 2026-11-29 — Primera validación E2E transaccional local (DEV)

- **Preparación efectuada:** se verificó por lectura que el destino era Supabase local (`127.0.0.1:54322`, proyecto `mazda-posventa-agent`), con cero solicitudes, holds, outbox, citas y catálogo de mantenimiento antes de migrar. Se aplicaron localmente las migraciones `017`–`024` con `supabase migration up --local` y se ejecutó el seed sintético `04-servicios-precios-y-catalogo-mazda.sql` (`DO`). No se ejecutó `db reset`.
- **API/worker:** el contenedor API original era una imagen del 2026-11-25 y rechazaba acciones presentes en el código actual. Con el outbox vacío, se reconstruyeron y recrearon solo `api-dev` y `worker-dev` desde el checkout. Al cierre, API quedó `healthy`, `/health` respondió HTTP 200 y worker continuó `Up`.
- **Flujos reales comprobados contra FastAPI, Supabase Auth/PostgREST/PostgreSQL local y worker:**
  - Solicitud correctiva sintética `REQ-DRF-F7D48475`: draft, hold, decisión de asesor autenticado `mark_parts_available` → `authorize`, outbox `processed`, una cita `confirmed`. Replay de `POST /api/v1/appointments` devolvió `idempotent_replay=true` y el mismo ID de cita.
  - Solicitud sintética `REQ-DRF-A49D7F0C`: rechazo autenticado; estado final `rejected`, cero citas.
  - Solicitud sintética `REQ-DRF-D3F9344F`: fallo de conexión controlado al invocar temporalmente el API desde un worker puntual, registro reintentable, reintento con destino local correcto; resultado final outbox `processed`, dos intentos y una cita confirmada. Worker Docker se reanudó y quedó corriendo.
- **Hallazgo:** usar `channel="api"` en el draft provoca HTTP 422 por la restricción `customers_preferred_contact_channel_check`; sin filas creadas. El escenario continuó con `channel="web"`. Revisar contrato/normalización de canal API como pendiente de implementación.
- **Alcance/límites:** fue una prueba E2E transaccional del backend con Auth y datos sintéticos reales en DEV; no ejercitó navegador/portal, n8n, Telegram, Slack, Gemini ni SMTP externo (correos `.invalid` se omitieron). No equivale a E2E integral de todos los canales. Los datos sintéticos de prueba permanecen en la BD local; no se limpiaron ni se ejecutó reset.
- **Comandos principales:** `supabase migration list --local` (24/24 aplicadas), `supabase migration up --local`, `supabase db query --file supabase/seed/04-servicios-precios-y-catalogo-mazda.sql`, `docker compose -f infra/docker-compose.dev.yml up -d --build --no-deps api-dev worker-dev`. No se ejecutó suite automatizada de pruebas.
- **Siguiente paso:** decidir si corregir la normalización de `channel="api"`; después ampliar validación a portal/n8n solo con controles de ambiente y evidencia separados por proveedor/mock.

### TO DO — Plan de Bitácora, Observabilidad y Trazabilidad E2E contra Errores Silenciosos (planeado 2026-11-27; pendiente autorización e implementación)

> **Motivación real detectada en pruebas:** se presentaron fallos silenciosos difíciles de rastrear entre capas: (a) bloques `catch` mudos en `frontend/js/chat.js` que enmascararon errores JS post-`HTTP 200` como fallos de red; (b) caída silenciosa en n8n (`EXEC 297`, `invalid syntax` en `IA_agentTools`) hacia el orquestador de respaldo sin dejar alerta visible; (c) error PostgREST `300 Multiple Choices` (`PGRST201`) atrapado en `logger.warning` en `api/routers/availability.py` que omitió el envío de correo preventivo sin dejar registro auditable; y (d) tabla `public.error_logs` ya existente en [20261119000100_initial_schema.sql](../supabase/migrations/20261119000100_initial_schema.sql#L173-L182) pero aún sin escrituras activas ni propagación unificada de `X-Correlation-ID`.

1. **Paso 1 — Estándar único de `correlation_id` de punta a punta (`X-Correlation-ID`):**
   - Generar un identificador único por operación (`corr_<timestamp>_<rand>`) desde el origen: Portal Cliente (`frontend/js/chat.js`), Panel del Asesor (`frontend/js/api.js`), Telegram (`Multichannel Adapter`) y Slack (`api/routers/slack.py`).
   - Propagar siempre `X-Correlation-ID` como header HTTP y `correlation_id` en el payload JSON a través de **Frontend → n8n → FastAPI → RPCs/tablas Supabase → SMTP / Workers**.
   - Habilitar `X-Correlation-ID` en `allow_headers` y `expose_headers` de `CORSMiddleware` en [main.py](../api/main.py#L31-L38) y devolverlo siempre en respuestas exitosas y en `ErrorResponse` ([schemas.py](../api/schemas.py)).
2. **Paso 2 — Logging estructurado JSON y Middleware HTTP en FastAPI y Workers (compatible con Cloud Run Logs):**
   - Reemplazar el formato plano de `logging.basicConfig` en [main.py](../api/main.py#L22) por un formateador JSON estructurado compatible con Google Cloud Logging (`severity`, `timestamp`, `correlation_id`, `component`, `stage`, `request_id`, `request_number`, `http_method`, `path`, `status_code`, `latency_ms`, `error_code`, `retryable`, `fallback_used`).
   - Agregar middleware HTTP de entrada/salida y registrar explícitamente en `http_exception_handler` (`4xx/5xx`), `validation_exception_handler` (`422`) y `SupabaseAPIError` el motivo técnico sanitizado junto con su `correlation_id`.
   - Aplicar filtro estricto de **sanitización sin PII ni secretos**: enmascarar correos (`r***@yahoo.com.mx`), teléfonos (`******7890`), VIN parcial y prohibir volcar headers `Authorization`, `X-API-Key`, tokens o `.env`.
3. **Paso 3 — Activar persistencia real en `public.error_logs` y bitácora de degradaciones/fallbacks:**
   - Crear migración aditiva ligera sobre `public.error_logs` para agregar `severity` (`warning` | `error` | `critical`), `stage`, `http_status`, `n8n_execution_id`, `fallback_used`, `metadata_sanitized jsonb` e índice por `correlation_id` (`idx_error_logs_correlation_id`).
   - Implementar helper *best-effort* no bloqueante (`log_error_event`) en FastAPI y workers (`process_booking_outbox.py`, `expire_holds.py`) para persistir en `public.error_logs` cualquier excepción capturada en tareas secundarias: fallos SMTP, errores PostgREST (`PGRST*`), rechazos de validación relevantes y reintentos agotados de outbox.
   - En **n8n** (`IA_agentTools`, `Multichannel Adapter`, `Availability Bridge`): cuando se active una rama de contingencia o `onError`, marcar `fallback_used: true` + `n8n_execution_id: $execution.id` + `fallback_reason` sanitizado y reportarlo al endpoint interno de bitácora o en la respuesta diagnóstica, evitando que un fallo del agente pase desapercibido.
4. **Paso 4 — Eliminación de `catch` silenciosos en Frontend y herramienta de consulta rápida de traza (`trace_lookup`):**
   - Auditar los bloques `try / catch` en `frontend/js/chat.js`, `frontend/js/api.js` y `frontend/js/main.js`: separar errores de red (`TypeError` de `fetch`) de errores HTTP (`4xx/5xx`) y de errores de renderizado JS local, registrando `console.error` estructurado en desarrollo y mostrando al usuario un código corto de soporte (`Ref: corr_...`) sin exponer trazas internas.
   - Construir script CLI de diagnóstico (`scripts/trace_lookup.py --correlation-id <id>` o `--folio REQ-...`) que reconstruya en segundos la línea de tiempo completa en Supabase (`service_requests` → `slot_holds` → `customer_email_confirmations` → `approval_events` → `booking_outbox` → `appointments` → `error_logs`) e imprima el comando exacto para inspeccionar Cloud Run (`gcloud logging read`) y el `execution_id` de n8n.
5. **Paso 5 — Pruebas automatizadas de trazabilidad y cero fuga de PII:**
   - Añadir suite `python/test_observability_and_tracing.py` que verifique: propagación de `X-Correlation-ID`, escritura sanitizada en `public.error_logs` ante fallo SMTP / PostgREST / `422` / fallback n8n, que un fallo al escribir el log nunca rompa la transacción del cliente, y que ningún correo, teléfono, token o API key quede en texto claro.

### 2026-11-29 — Blindaje anti-invención de datos en n8n, encabezados SMTP RFC 5322 y recuadro amarillo pastel degradado en correo (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Correos transaccionales ([email_service.py](../api/email_service.py)):**
    - Añadidos encabezados estándar RFC 5322 (`Date` con `formatdate(localtime=True)` y `Message-ID` alineado al dominio del remitente con `make_msgid`) mediante `_apply_standard_headers`, más bitácora SMTP sanitizada con correo enmascarado (`_mask_email`) y verificación explícita de destinatarios rechazados.
    - Actualizado `build_corrective_received_email` para mostrar el aviso **«En espera de confirmación por un asesor»** en un **recuadro amarillo pastel degradado** (`background-color:#fef9c3; background:linear-gradient(135deg,#fefce8 0%,#fef3c7 100%); border:1px solid #f59e0b; color:#78350f`).
  - **Orquestación IA y guardias deterministas en n8n ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json)):**
    - Regla estricta en `systemMessage` y en descripciones del `Structured Output Parser`: **prohibición absoluta de inventar, suponer o deducir datos de la cita** (incluyendo VIN de demostración, horario, sucursal si no fue elegida o mensajes adelantados de apartado/correo).
    - Validación determinista en `Validar Decision y Reglas Negocio` y `Evaluar Persistencia`: solo acepta `vin_demo`, `plate_demo`, `email`, `phone`, `model_year`, `odometer_km` y `privacy_notice_accepted` corroborados en la entrada del cliente, descarta cualquier VIN citado en quejas, limpia `slot_id` si el usuario aún no eligió horario, prioriza `SRV-PREV-*` sobre valores residuales del formulario en segundo plano y reemplaza confirmaciones falsas en `Formatear Respuesta Canal`.
  - **Gobernanza compartida entre agentes ([AGENTS.md](../AGENTS.md), [Memory.md](../Memory.md)):**
    - Incorporada la regla de lectura/actualización de `Memory.md` (máx. 100 líneas, sin secretos ni PII) al inicio y cierre de cada sesión.
  - **Pruebas ([test_vin_and_reschedule.py](../python/test_vin_and_reschedule.py)):**
    - Nueva prueba `test_anti_hallucination_vin_slot_and_email_rfc_headers` que valida encabezados RFC 5322, recuadro amarillo pastel degradado en acuse correctivo y la reproducción exacta del caso `REQ-DRF-E595FBFF` en nodos JS de `Multichannel Adapter`.
- **Qué se probó y resultado real:**
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **90/90 OK** (con FastAPI `TestClient`, `SmtpQaMockServer` local y ejecución real en `node` de los nodos JS de n8n; sin llamadas reales a Gemini/Slack/Telegram dentro de `unittest`).
  - `import api.main`: `API_IMPORTS_OK`.
  - Despliegue en `TEST`: API **`proyectoservicioposventa-api-test-00038-5l7`** (`./secrets/deploy_env.sh test --skip-db --skip-web --skip-n8n`) y 6 workflows activos en `n8n-test` (`http://127.0.0.1:5679`), con smoke checks `200 OK` (`/health`, `services` 20, `catalog` 132, `chat.html`).
  - Verificación viva en `n8n-test`: turno `"mazda 3 2021, con 49999km, ACEPTO"` sin VIN ni hora eligiendo `SRV-PREV-50K` devolvió `request_id: null`, `hold_id: null`, `extracted_vin: null`, `extracted_slot: null` y solicitó explícitamente VIN y fecha/horario (`LIVE_N8N_TEST_ZERO_HALLUCINATION_OK`).
- **Pendientes:**
  - Validar en correo real el nuevo recuadro amarillo pastel degradado tras una solicitud correctiva en `TEST`.
  - Ejecutar y documentar prueba **E2E local DEV** reproducible (Supabase local `54321`, FastAPI, worker outbox, replay idempotente y fallo controlado) y revisar ausencia de workflows CI/CD en `.github/workflows`.

### 2026-11-28 (bloque 2) — Implementación de las 4 mejoras de Auditoría UX/UI en Portal Cliente y Panel del Asesor (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Punto 1 — Desacoplamiento semántico de rojo de marca (`#9e1b32`) vs. rojo de error (`#ef4444` / `#b42318`) ([chat.css](../frontend/css/chat.css), [styles.css](../frontend/css/styles.css), [main.js](../frontend/js/main.js)):**
    - Reservado `--mz-crimson` únicamente para acentos editoriales de marca (barra superior, monograma `M`, CTA primario y botón flotante).
    - Cambiados todos los anillos de foco (`:focus` / `:focus-visible`), horarios seleccionados (`.slot-btn.selected` con indicador `✓`), opciones activas de combobox, tarjetas seleccionadas en mapa, chips de sugerencia, burbuja de usuario en chat y fila activa de bandeja (`.inbox-item.active`) a tonos azul acero / obsidiana (`#1e3a5f` / `#14181f` sobre fondo `#f0f5fa`), evitando que una selección válida parezca error.
    - En el modal de confirmación del Panel del Asesor (`#confirm-modal`), la acción **Autorizar cita** usa estilo positivo (`.btn-approve` verde/teal con texto *«Sí, autorizar cita»*), dejando `.btn-danger` únicamente para acciones destructivas (*Rechazar*).
  - **Punto 2 — Filtro rápido por Código Postal del CLIENTE en Paso 2 y etiquetas legibles con Ciudad al frente ([chat.html](../frontend/chat.html), [chat.js](../frontend/js/chat.js), [dealer-map.js](../frontend/js/dealer-map.js)):**
    - Añadido `#customer-cp` en Paso 2 con etiqueta y guía explícitas (*«Tu código postal (opcional · el de tu domicilio o ubicación actual, no el de la concesionaria)»* y texto de apoyo aclarando que no necesita conocer el C.P. de la agencia). Al escribir 5 dígitos, detecta el estado (`resolveStateFromPostalCode`), ordena las sucursales por cercanía postal, marca la más cercana (`★ Cercana a tu C.P.`) y la preselecciona cargando servicios y horarios automáticamente.
    - Reestructuradas las opciones de `#dealer-code` con **ciudad al inicio** (`Santiago de Querétaro · Concesionaria 064 (Demo) · C.P. 76020`), evitando que el prefijo sintético trunque el municipio en pantallas móviles (conservando la leyenda completa `NO REAL` en `#branch-address-hint` y pie legal).
  - **Punto 3 — Progreso interactivo `1 · 2 · 3`, asteriscos obligatorios (`*`), validación temprana en `blur` y atajo de reagendamiento por VIN ([chat.html](../frontend/chat.html), [chat.js](../frontend/js/chat.js)):**
    - Añadidos indicadores `*` (`.req-star`) y etiquetas `(opcional)` en todos los campos de los 3 pasos, chips interactivos `1 · 2 · 3` con palomita `✓` conforme avanza la captura (`updateHeroStepProgress`), validación temprana no intrusiva en `blur` para correo y teléfono, `scrollIntoView` automático al primer campo faltante al intentar reservar, y botón directo `#btn-vin-reschedule` (*«Consultar o reagendar esta cita con el asistente →»*) cuando un VIN ya cuenta con cita activa.
  - **Punto 4 — Ergonomía operativa B2B en Panel del Asesor ([index.html](../frontend/index.html), [requests.js](../frontend/js/requests.js), [ui.js](../frontend/js/ui.js), [main.js](../frontend/js/main.js)):**
    - Conectados los apartados activos (`data.holds`) en `requests.js` (`getActiveHoldForRequest`, `getSlotById`) para mostrar tanto en la bandeja lateral como en la tarjeta destacada **«Horario apartado por el cliente»** la fecha/hora exacta elegida por el cliente antes de confirmar.
    - Añadida barra visual de etapas operativas (`1. Recepción y refacciones → 2. Revisión y autorización → 3. Cita confirmada`) y disparo automático de `triggerBookingOutboxWorker` inmediatamente después de autorizar una solicitud (`pending_confirmation`), confirmando la cita y enviando el correo al cliente en un solo paso.
- **Qué se probó y resultado real:**
  - `node --check` en los 6 módulos JS modificados: `exit 0`.
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **89/89 OK** (incluye `test_ux_audit_4_points_portal_and_advisor_panel` en [test_vin_and_reschedule.py](../python/test_vin_and_reschedule.py#L659-L700)).
  - Despliegue en `TEST` (`./secrets/deploy_env.sh test --skip-db --skip-api --skip-n8n`): revisión **`proyectoservicioposventa-web-test-00020-d7s`** activa al 100% y comprobada en vivo (`LIVE_WEB_TEST_UX_4_POINTS_OK`).
- **Pendientes:**
  - Validación visual y funcional del usuario en `/chat.html` y `/` sobre `TEST`.

### 2026-11-28 — Correo de acuse/resolución en flujo correctivo, apartado sin vencimiento de 15 min y contacto oficial de Soporte Servicio Mazda (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Base de datos ([20261127002400_corrective_hold_until_advisor_review.sql](../supabase/migrations/20261127002400_corrective_hold_until_advisor_review.sql)):**
    - Actualizada `create_slot_hold`: las solicitudes **preventivas** conservan su vigencia exacta de 1 hora (`p_ttl_minutes`), mientras que las **correctivas** quedan apartadas en espera de evaluación y decisión de un asesor (`expires_at` a 30 días / post-cita, liberándose únicamente si el asesor rechaza o marca falta de refacciones).
  - **Correos y contacto oficial de Soporte Servicio Mazda ([email_service.py](../api/email_service.py), [availability.py](../api/routers/availability.py), [appointments.py](../api/routers/appointments.py), [approvals.py](../api/routers/approvals.py), [schemas.py](../api/schemas.py)):**
    - Nuevo correo inmediato de acuse correctivo (`build_corrective_received_email`) confirmando al cliente que su solicitud fue recibida y que su horario permanece apartado mientras un asesor evalúa el caso, más correo de resolución (`build_advisor_resolution_email`) cuando la cita queda confirmada (`CONF-...`) o cuando el asesor registra rechazo / falta de refacciones / solicitud de información.
    - Incorporado en todos los correos y pantallas de confirmación el bloque de contacto oficial: **`Teléfono 55 1234 5678 · WhatsApp 55 8765 4321 · soportePostventa@mazda.com.mx`**.
    - Ampliado `AdvisorDecisionRequest.action` en `schemas.py` con `mark_parts_available`, `parts_available`, `request_more_info` y `escalate_safety` para cubrir todos los botones del Panel del Asesor.
  - **IA Agent, workflows n8n y Portal Cliente ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json), [mazda-posventa-availability-bridge-dev-sanitized.json](../n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json), [chat.html](../frontend/chat.html), [chat.js](../frontend/js/chat.js)):**
    - Regla explícita en el `IA Agent`: no inventar datos y, cuando la información no esté en las herramientas o falle una consulta, indicarlo con honestidad compartiendo `Teléfono 55 1234 5678 · WhatsApp 55 8765 4321 · soportePostventa@mazda.com.mx`.
    - Eliminado el reloj regresivo de 15 min y textos temporales en el flujo correctivo (`chat.js`, botón *«Apartar horario y enviar a revisión de asesor»*, tarjeta de apartado y respuestas de chat), manteniendo el reloj de 1 hora solo en preventivos.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js` y `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **88/88 OK**.
  - Despliegue completo en `TEST`: migración `024` aplicada, `proyectoservicioposventa-api-test-00034-4wl`, `proyectoservicioposventa-web-test-00019-97b` y 6 workflows actualizados en `n8n-test`.
  - Verificación en vivo: consulta de precio/pieza fuera de catálogo respondió sin inventar datos e incluyó el teléfono, WhatsApp y `soportePostventa@mazda.com.mx`.
- **Pendientes:**
  - Prueba del usuario con correo real en flujo correctivo y validación E2E en el Panel del Asesor (`/`).

### 2026-11-27 (bloque 6) — Filtro estricto de horarios pasados, coincidencia de `service_type` en apartado por chat y resolución de `ERR_BAD_REQUEST` (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **API ([availability.py](../api/routers/availability.py)):**
    - `GET /api/v1/branches/{branch_id}/availability`: marca `is_bookable = False` (y excluye cuando `only_bookable=true`) cualquier slot cuyo `starts_at` sea menor o igual a `now_utc + 30 min`, impidiendo ofrecer horarios del día de hoy que ya pasaron.
    - `POST /api/v1/availability/holds`: rechaza apartar horarios pasados (`409 PAST_SLOT_NOT_ALLOWED`) y, cuando `request.service_type != slot.service_type` en un mismo horario (`starts_at`) y sucursal (causa exacta del fallo en `REQ-DRF-82CBF026`), resuelve automáticamente al slot hermano activo del `service_type` correspondiente.
  - **Orquestación n8n y Web ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json), [chat.js](../frontend/js/chat.js)):**
    - Incluida fecha **y hora actual (`HH:mm`)** en `America/Mexico_City` dentro del `systemMessage` del agente, y parámetro `service_type` (`corrective` | `preventive`) en la herramienta `Consultar Horarios Disponibles` para reducir tamaño de respuesta y devolver únicamente UUIDs compatibles.
    - Guardia en `Validar Decision y Reglas Negocio` contra respuestas vacías de `autoFix` (*«No se ha recibido ninguna solicitud clara.»*) y mensajes de error desempacados en `Formatear Respuesta Canal` (sin exponer `(ERR_BAD_REQUEST)`).
    - Mensaje explícito en `chat.js` cuando por la hora actual ya no quedan horarios vigentes para el día de hoy.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js` y `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **87/87 OK** ([test_vin_and_reschedule.py](../python/test_vin_and_reschedule.py#L425-L575)).
  - Despliegue en `TEST`: `proyectoservicioposventa-api-test-00032-dn5`, `proyectoservicioposventa-web-test-00018-l4b` y 6 workflows actualizados en `n8n-test`.
  - **Verificación en vivo (23:32 CST sobre `SYN-064`):**
    - `GET /api/v1/branches/SYN-064/availability?date=2026-11-27&only_bookable=true` → **`0` horarios** (ningún horario pasado ofrecido).
    - Conversación de 3 turnos para diagnóstico general de Mazda 3: Turno 1 ofreció directamente mañana `2026-11-28` (`12:00` y `13:00` correctivos) → Turno 2 eligió `12:00` → Turno 3 (`ACEPTO`) creó **`REQ-DRF-0F7A403C`** con apartado activo de 15 min (`a48155ae-e841-419e-a9cb-272735f9aa53`) sin errores.
- **Pendientes:**
  - Validación manual del usuario en chat/formulario y autorización en el Panel del Asesor (`/`).

### 2026-11-27 (bloque 5) — Opción abierta «Otro (especificar falla o síntoma)» (`SRV-CORR-OTRO`) en General / Correctivo con llegada directa al Panel del Asesor (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Base de datos y catálogo ([20261127002300_add_other_corrective_service.sql](../supabase/migrations/20261127002300_add_other_corrective_service.sql), [04-servicios-precios-y-catalogo-mazda.sql](../supabase/seed/04-servicios-precios-y-catalogo-mazda.sql)):**
    - Nuevo servicio correctivo `SRV-CORR-OTRO` (*«Otro (especificar falla o síntoma)»*, `service_category = 'corrective'`, `default_duration_minutes = 60`, cotización sujeta a revisión presencial) habilitado en `dealer_services` para todas las sucursales activas (catálogo ampliado a 20 servicios).
  - **Portal Cliente ([chat.html](../frontend/chat.html), [chat.css](../frontend/css/chat.css), [chat.js](../frontend/js/chat.js)):**
    - Al elegir **General / Correctivo → «Otro (especificar falla o síntoma)»**, se despliega el campo obligatorio `#custom-problem-desc` (*«Describe el problema o síntoma de tu vehículo»*), se valida antes de apartar, incluye advertencia preventiva si el texto menciona peligro crítico al conducir y envía la descripción en `message` hacia `service_requests.customer_description` (y al contexto del chat en `n8n`).
  - **Panel del Asesor y n8n ([api.js](../frontend/js/api.js), [requests.js](../frontend/js/requests.js), [ui.js](../frontend/js/ui.js), [mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json)):**
    - El Panel del Asesor ahora consulta `services` y muestra explícitamente el **Servicio solicitado** (`Otro (especificar falla o síntoma) (SRV-CORR-OTRO)`), **VIN / Placa** del vehículo y la **descripción exacta del problema** escrita por el cliente.
- **Qué se probó y resultado real:**
  - `node --check` en `chat.js`, `api.js`, `requests.js` y `ui.js`: `exit 0`.
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **86/86 OK**.
  - Despliegue en `TEST` (`./secrets/deploy_env.sh test --skip-api`): migración `023` aplicada, `20` servicios activos en API, `proyectoservicioposventa-web-test-00017-ndl` activa y workflows promovidos en `n8n-test`.
- **Pendientes:**
  - Validación del usuario en `/chat.html` probando la opción **Otro** y revisando/autorizando la solicitud en el Panel del Asesor (`/`).

### 2026-11-27 (bloque 4) — Corrección de flujo correctivo en Portal Cliente: bucle de seguridad en chat, error `409` por cambio Preventivo ↔ Correctivo y mensajes de error limpios (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Orquestación n8n ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json), [mazda-posventa-availability-bridge-dev-sanitized.json](../n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json)):**
    - Acotada la guardia crítica determinista a peligros vitales reales al conducir (`pedal esponjoso/al fondo`, `sin frenos`, `no frena`, `falla de frenos`, `ruido metálico fuerte al frenar`, `volante/dirección trabada`, `humo`, `fuego/incendio`, `olor/fuga de gasolina o líquido`), permitiendo que síntomas ordinarios de taller (ej. testigo encendido + vibración en arranque → `SRV-CORR-DIAG`, revisión de frenos `SRV-CORR-FRENOS`, A/C `SRV-CORR-AC`) entren como `corrective_triage` con apartado de 15 min + aprobación humana.
    - Eliminado el envenenamiento por memoria en `Validar Decision y Reglas Negocio` y `Mazda Posventa AI Agent`: `safety_signals` solo activa bloqueo crítico cuando el mensaje **actual** contiene peligro activo, evitando que preguntas de seguimiento (*«¿entonces no puedo agendar?»*) o cambios a servicios generales repitan el aviso enlatado.
    - En `Multichannel Adapter`: los códigos `SRV-CORR-*` fuerzan siempre `service_type = 'corrective'` (`ttl_minutes = 15`), e invalidan `request_id` previo en `webSessions` si el cliente cambia de sucursal o de categoría (`preventive` ↔ `corrective`).
    - En `Availability Bridge`: `parseUpstreamError` desempaca el JSON embebido en `res.error.message` (`409 - "{\"error_code\":...}"`) devolviendo mensajes limpios en español.
  - **Portal Cliente ([chat.js](../frontend/js/chat.js), [chat.css](../frontend/css/chat.css)):**
    - Huella `computeDraftFingerprint()` + `invalidateDraftIfContextChanged()`: al cambiar sucursal, categoría (`Preventivo` ↔ `General / Correctivo`), servicio o VIN antes de confirmar, invalida `lastRequestId` / `pendingDraftIdemKey`, filtra `loadAvailability()` por `service_type` / `service_code` y recarga automáticamente los horarios compatibles (eliminando el `409 El tipo de servicio de la solicitud no coincide con el horario`).
    - `unwrapEmbeddedError()` en `translateApiError()` como defensa adicional contra JSON escapado, y `padding-bottom: 96px` en `.legal-footer` móvil para evitar traslape con el botón flotante del asistente.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js` y `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **85/85 OK** (incluye nueva prueba en [test_vin_and_reschedule.py](../python/test_vin_and_reschedule.py#L353-L401)).
  - Despliegue a `TEST` (`./secrets/deploy_env.sh test --skip-db --skip-api`): revisión `proyectoservicioposventa-web-test-00016-5bp` activa y 6 workflows promovidos en `n8n-test`.
  - **Verificación en vivo de 4 turnos en una misma sesión contra `n8n-test`:**
    1. *«El auto tiene encendido un testigo y vibra en el arranque»* → `intent: corrective_triage`, `safety_alert: false`, orienta diagnóstico general (`$1,250 MXN`) con aprobación de asesor.
    2. *«Siento el pedal esponjoso al frenar»* → `safety_alert: true` (bloqueo crítico activo).
    3. *«¿Entonces no puedo agendar la cita virtual para este servicio?»* → `safety_alert: false`, responde directamente sin quedar trabado.
    4. *«¿Me puedes ayudar a agendar una cita para servicio general de limpieza de aire acondicionado?»* (`SRV-CORR-AC`) → `safety_alert: false`, cotiza `$1,190 MXN` y horarios reales en `Concesionaria ficticia 020 en Ciudad de México`.
- **Pendientes:**
  - Repetir prueba del usuario desde móvil/navegador en `/chat.html` agendando cita correctiva y luego autorizarla en el Panel del Asesor (`/`) con el botón **«Procesar cola»**.

### 2026-11-27 (bloque 3) — Botón manual «Procesar cola» en Panel del Asesor y verificación de Worker en `TEST` (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **API ([appointments.py](../api/routers/appointments.py)):**
    - Nuevo endpoint protegido `POST /api/v1/appointments/outbox/process` (`require_authenticated_actor`) que ejecuta una pasada puntual de `process_booking_outbox_batch` contra el API público/interno y devuelve `{ ok, triggered_by, claimed, processed, retry_or_failed, claim_errors, message_es }`. Permite operar la cola de confirmaciones en `TEST` bajo demanda (\$0 de costo) sin activar Cloud Scheduler periódico.
  - **Panel del Asesor ([index.html](../frontend/index.html), [config.js](../frontend/js/config.js), [api.js](../frontend/js/api.js), [main.js](../frontend/js/main.js)):**
    - Botón `#btn-process-outbox` (**«Procesar cola»**) en la barra de sesión del Panel del Asesor; invoca `POST /api/v1/appointments/outbox/process` con el JWT del asesor autenticado, recarga la bandeja y muestra el resumen en español (`message_es`).
  - **Pruebas ([test_vin_and_reschedule.py](../python/test_vin_and_reschedule.py)):**
    - Nueva prueba `test_manual_outbox_trigger_requires_auth_and_processes_batch` que verifica presencia del botón, rechazo `401` sin sesión y ejecución `200 OK` con actor autenticado.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/config.js && node --check frontend/js/api.js && node --check frontend/js/main.js`: sintaxis válida (`exit 0`).
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **84/84 OK**.
  - Cloud Run Job `proyectoservicioposventa-worker-test` actualizado a imagen `api:test-latest` y ejecutado manualmente (`proyectoservicioposventa-worker-test-fbbmh`): `exit(0)`, `claim_booking_continuation` `200 OK`.
  - Despliegue en `TEST` (`./secrets/deploy_env.sh test --skip-db --skip-n8n`):
    - API: `proyectoservicioposventa-api-test-00030-b9t` (`200 OK` en `/health`, `services` 19, `catalog` 132).
    - Web: `proyectoservicioposventa-web-test-00015-xws` (`200 OK` en `/` con `id="btn-process-outbox"` y `/chat.html`).
    - Seguridad en vivo: `POST /api/v1/appointments/outbox/process` sin autenticación respondió **`401 Unauthorized`**.
- **Pendientes:**
  - Prueba manual del usuario en el Panel del Asesor (`TEST`) iniciando sesión con `asesor.test.syn064@example.invalid` sobre una solicitud correctiva vigente: **Autorizar → clic en «Procesar cola» → cita confirmada**.
  - Confirmar integración de aprobación en Slack y auditoría UX final antes de promover a `PROD`.

### 2026-11-27 (bloque 2) — VIN obligatorio (17 alfanuméricos), Placa opcional, UX Paso 2 y Reagendamiento verificado por correo (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Base de datos ([20261126002000_vin_guard_and_reschedule.sql](../supabase/migrations/20261126002000_vin_guard_and_reschedule.sql), [20261126002100_sync_customer_email_and_vehicle_vin_in_draft.sql](../supabase/migrations/20261126002100_sync_customer_email_and_vehicle_vin_in_draft.sql)):**
    - Índice `idx_vehicles_vin_demo_upper` y RPC `check_active_booking_by_vin` para detectar citas confirmadas o apartados vigentes por VIN.
    - Columnas `replaces_appointment_id` y `previous_slot_id` en `customer_email_confirmations`, y actualización de `confirm_preventive_appointment_by_token` para reagendar atómicamente una cita confirmada liberando el slot anterior al confirmar el nuevo enlace de 1 hora.
    - Migración `021`: corrige `create_draft_service_request` para que cuando un teléfono E.164 ya existía en `customers` (de una solicitud previa sin correo), actualice `email`, `first_name` y `last_name` en vez de dejar `email` en `NULL` (causa de `email_delivery_status: "skipped"` en `REQ-DRF-E919B299`), y persista `vin_demo` y `plate_demo` en `vehicles`.
    - Migración `022` ([20261126002200_create_reschedule_slot_hold_rpc.sql](../supabase/migrations/20261126002200_create_reschedule_slot_hold_rpc.sql)) + ajuste en `POST /api/v1/appointments/reschedule` (eliminando columna inexistente `sent_at` en el insert de `customer_email_confirmations`) y `neverError: true` + prioridad de consultar la misma fecha de la cita en `IA_agentTools` (`n8n`): permite reagendar tanto citas confirmadas como apartados pendientes y almacenar el nuevo token de confirmación de 1 hora sin error `400`.
  - **API ([schemas.py](../api/schemas.py), [requests.py](../api/routers/requests.py), [appointments.py](../api/routers/appointments.py), [email_service.py](../api/email_service.py)):**
    - `GET /api/v1/requests/check-vin/{vin}` y validación en `POST /api/v1/requests/draft` (formato 17 alfanuméricos + bloqueo `409 VIN_ACTIVE_BOOKING` si ya tiene cita/apartado activo).
    - `POST /api/v1/appointments/reschedule`: exige folio/código + verificación de titularidad (correo, VIN o teléfono), aparta el nuevo horario por 60 min y envía nuevo correo SMTP con enlace de confirmación de 1 hora.
    - Enriquecimiento de correo y pantalla de confirmación: incluye datos del vehículo (`Modelo - Año`, `VIN` y `Placa` cuando se registra, propagados también en `Availability Bridge DEV`) y enlace directo `"📍 Ver ubicación y cómo llegar en Google Maps →"` (`https://www.google.com/maps/dir/?api=1&destination=...`).
  - **Portal Web ([chat.html](../frontend/chat.html), [chat.js](../frontend/js/chat.js)):**
    - Paso 1: campos `VIN (17 alfanuméricos, obligatorio)` con validación en tiempo real y `Placa (opcional)`.
    - Paso 2: combos `Estado`, `Distribuidor autorizado` y `Servicio requerido` inician sin selección (`"Seleccione el estado"`, `"Seleccione el distribuidor"`, `"Seleccione el servicio"`), y el servicio se sugiere/selecciona automáticamente al elegir distribuidor si el cliente ya indicó su kilometraje en Paso 1.
  - **Orquestación n8n ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json)):**
    - Herramienta `Consultar o Reagendar Cita` conectada al agente, propagación de `vin_demo`/`plate_demo` y regla estricta de verificación de titularidad antes de reagendar.
  - **Mantenimiento y promoción ([reset_transactional_data.sql](../supabase/maintenance/reset_transactional_data.sql), `secrets/deploy_env.sh`):**
    - Nueva bandera explícita `--reset-data` en `deploy_env.sh` (desactivada por defecto) que vacía únicamente tablas transaccionales de prueba, conserva catálogos maestros (`dealers`, `services`, `dealer_services`, `maintenance_catalog`, `advisor_profiles`), regenera 14 días de `availability_slots` en hora de México, limpia sesiones en memoria de `n8n` (`--force-recreate`) e incluye candado `RESET-PROD` para producción.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js`, `bash -n secrets/deploy_env.sh` y `import api.main`: sintaxis e importaciones OK.
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **83/83 OK**.
  - **Despliegue completo a `TEST` y corrección de `invalid syntax` en `IA_agentTools`:**
    - Se detectó en la traza `EXEC 297` que `Mazda Posventa AI Agent` fallaba con `"error": "invalid syntax"` por comillas simples sin escapar dentro del literal JS de `systemMessage`, provocando caída silenciosa al orquestador de respaldo (`LaFO3Ryvxuj76mzo`), el cual además calculaba fechas en UTC (`2026-11-28` después de las 18:00 CST).
    - Se blindó `systemMessage` con `JSON.stringify`, se añadió la regla explícita de **cero invención e información corroborada** (y degradación honesta invitando a usar el formulario o llamar por teléfono a la concesionaria si las herramientas no están disponibles), se corrigió el cálculo de fecha local `America/Mexico_City` + día del mes (`el 27`) en [mazda-posventa-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json), se promovió a `n8n-test` y se verificó en vivo: `"no hay cita para el 27?"` → *"¡Sí tenemos disponibilidad para el 27 de noviembre en Concesionaria ficticia 064 en Querétaro! Contamos con horarios de 09:00 a 17:00 hrs."*
- **Pendientes:**
  - Validación manual del usuario en `chat.html` (`TEST`) probando scroll, formulario completo con VIN, y reagendamiento sobre una cita previamente confirmada por correo.

### 2026-11-27 — Corrección de correo ficticio en n8n, consulta PostgREST en `availability.py` y envío SMTP Yahoo verificado en `TEST` (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **API ([availability.py](../api/routers/availability.py)):**
    - Reemplazada la relación ambigua `customers(first_name,last_name,email)` en la consulta a `service_requests` (que disparaba HTTP `300 Multiple Choices` / `PGRST201` por las dos llaves extranjeras `customer_id` y `vehicle_brought_by_customer_id`) por dos consultas explícitas secuenciales (`service_requests` y luego `customers` por `customer_id`).
  - **Orquestación n8n ([mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json](../n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json), [mazda-posventa-multichannel-adapter-dev-sanitized.json](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json)):**
    - Regla `6. CORREO ESTRICTO` en `IA_agentTools`: prohíbe deducir o inventar correos (como `@example.com`) a partir del nombre del cliente.
    - Guardrails en `Evaluar Persistencia` (`Multichannel Adapter DEV`): rechaza dominios ficticios (`@example.*`, `@correo.com`, `@test.com`, `.invalid`) y exige que un correo extraído por el LLM aparezca literalmente en el mensaje del usuario (`norm.message_text`).
- **Qué se probó y resultado real:**
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **75/75 OK**.
  - Despliegue a `TEST` con `./secrets/deploy_env.sh test --skip-db --skip-web`: revisión `proyectoservicioposventa-api-test-00014-h2r` activa, workflows promovidos en `n8n-test` (`http://127.0.0.1:5679`) y smoke checks `200 OK` (`/health`, `services` 19 registros, `catalog` 132 entradas, `chat.html`).
  - **Prueba en vivo de 2 turnos contra `n8n-test` (`http://127.0.0.1:5679/webhook/v1/mazda-posventa/chat`):**
    - Turno 1 sin correo (con `"ACEPTO"`): `request_id: null`, `hold_id: null` (no inventó correo ni persistió solicitud).
    - Turno 2 con correo real (`<buzón controlado del usuario>`): `request_number: "REQ-DRF-A6B15839"`, `hold_id: "4093173d-a957-4050-bee1-51b1a2fd52c4"`, `confirmation_window_minutes: 60`, **`email_delivery_status: "sent"`**.
- **Pendientes:**
  - Confirmación manual del usuario desde la bandeja de Yahoo (`Nueva consulta` en `chat.html`) para validar el clic en el enlace de confirmación de 1 hora.
  - Auditoría final UX/UI, Producto y Diseño centrado en el consumidor (`Mazda Inspiration` / `SKYACTIV`).

### 2026-11-26 — Flujo preventivo por correo (1 hora), icono minimizar y limpieza UX (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Portal Web ([chat.html](../frontend/chat.html), [chat.js](../frontend/js/chat.js)):**
    - Reemplazado el botón `✕` del encabezado del asistente (`#btn-close-chat`) por un icono de **minimizar (`−`)** con tooltip/etiqueta `"Minimizar asistente (conserva tu conversación)"`.
    - Corregida la duplicación del texto de piezas de desgaste / IVA en `#service-estimate-card`.
    - Flujo preventivo actualizado a **60 minutos** (`ttl_minutes: 60`) con texto dinámico de botón, tarjeta de apartado y mensaje inmediato avisando que recibirá el correo con el detalle y que **solo dispone de 1 hora para confirmar** antes de que el espacio se libere.
  - **Base de datos y FastAPI ([20261125001900_preventive_email_confirmation.sql](../supabase/migrations/20261125001900_preventive_email_confirmation.sql), [email_service.py](../api/email_service.py), [config.py](../api/config.py), [schemas.py](../api/schemas.py), [supabase_client.py](../api/supabase_client.py), [availability.py](../api/routers/availability.py), [appointments.py](../api/routers/appointments.py), [.env.example](../.env.example)):**
    - Tabla `public.customer_email_confirmations` (tokens SHA-256 de un solo uso y vigencia de 1 h) y RPC transaccional `confirm_preventive_appointment_by_token` que confirma citas preventivas sin señales críticas ni intervención de asesor, bloqueando definitivamente el slot.
    - Envío SMTP modular (`send_smtp_email_sync`, con degradación segura `skipped` si no hay `SMTP_HOST`) y endpoints `GET` (pantalla anti-prefetch con detalle y botón) + `POST /api/v1/appointments/confirm-email` (idempotente).
  - **Orquestación n8n (`IA_agentTools`, `Multichannel Adapter DEV`, `Availability Bridge DEV`):**
    - Exigencia de correo en captura preventiva desde chat/Telegram, `ttl_minutes: 60` para preventivo (conservando `15` min y aprobación humana para correctivo/crítico) y aviso explícito de 1 hora por correo en Web y Telegram.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js`: sintaxis válida (`exit 0`).
  - `import api.main`: `API_IMPORTS_OK`.
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py'`: **75/75 OK** (incluyendo 8 pruebas nuevas en [test_preventive_email_confirmation.py](../python/test_preventive_email_confirmation.py) contra `SmtpQaMockServer` local).
- **Pendientes:**
  - Promover a `TEST` con `./secrets/deploy_env.sh test` (migración `019`, API `TEST`, Web `TEST` y `n8n-test`) y configurar credenciales `SMTP_*` + `API_PUBLIC_URL` en Cloud Run `proyectoservicioposventa-api-test` si se desea envío real a bandeja.
  - Auditoría final UX/UI, Producto y Diseño centrado en el consumidor (`Mazda Inspiration` / `SKYACTIV`).

### TO DO — Ajustes UX y nuevo flujo de confirmación por correo (Preventivo 1 h) (puntos 1–3 implementados y validados localmente el 2026-11-26; pendiente despliegue `TEST` y auditoría final)

1. **Botón de minimizar en lugar de `✕` en el Asistente Virtual (`frontend/chat.html`):**
   - Reemplazar la `✕` de cierre en `#btn-close-chat` por un icono claro de **minimizar / ocultar** (ej. barra horizontal `−` o flecha hacia abajo) con *tooltip* / etiqueta accesible que comunique que la conversación se conserva y no se pierde al ocultarlo.
2. **Corregir texto duplicado en tarjeta de monto estimado (`frontend/js/chat.js`):**
   - En `#service-estimate-card`, evitar repetir `"No incluye piezas de desgaste ni variación de IVA fronterizo..."` cuando `services.price_notes` ya incluye esa aclaración (detectado en revisión visual de `TEST`).
3. **Flujo de confirmación por correo para Mantenimiento Preventivo (ventana máxima de 1 hora, sin paso por asesor):**
   - **Alcance de la regla:** las citas de **mantenimiento preventivo** (sin señales críticas de seguridad ni diagnóstico correctivo) no requieren autorización previa de un asesor humano, sino **confirmación explícita del cliente mediante correo electrónico**; las solicitudes **correctivas, con refacciones o de riesgo crítico** conservan aprobación humana obligatoria en Slack / Panel del Asesor.
   - **Secuencia acordada:**
     1. El cliente agenda su cita preventiva por **Formulario Web**, **Asistente Virtual** o **Telegram** (recopilando correo electrónico obligatorio en los tres canales o validándolo antes de crear el apartado).
     2. El sistema aparta temporalmente el espacio por **60 minutos (1 hora)** (`ttl_minutes = 60` en lugar de 15 min para este flujo) y envía un **correo electrónico de confirmación** con el detalle de la cita y un **link/botón único de confirmación** con token seguro de un solo uso y expiración de 1 hora.
     3. Al hacer clic en el link/botón del correo dentro de la hora, la cita queda **`confirmed`** y bloquea definitivamente el horario seleccionado.
     4. Si transcurre **1 hora** sin confirmación del cliente, el *hold* expira y el horario se **libera automáticamente** (`expire_stale_slot_holds`), obligando al cliente a generar una nueva cita.
     5. **Comunicación inmediata en los 3 canales (Formulario, Chat IA y Telegram):** al crearse el apartado, informar claramente al usuario que **recibirá el correo con el detalle de su cita y que solo dispone de 1 hora para confirmarla**, o de lo contrario el espacio se liberará y deberá generar una nueva solicitud.
   - **Componentes a diseñar/implementar:** ajuste de contrato V2.7/aditivo sin romper `013`–`016` (nueva migración `019` para token de confirmación de cliente por correo y ruta de confirmación preventiva, endpoint `GET/POST /api/v1/appointments/confirm-email`, servicio SMTP/envío de correo desde API/outbox o n8n, y actualización de prompts/mensajes en `chat.js`, `IA_agentTools` y `Multichannel Adapter`).
4. **Auditoría final UX/UI, Producto y Diseño centrado en el consumidor (`Mazda Inspiration` / `SKYACTIV`):**
   - Ejecutar la revisión integral al terminar los puntos 1–3 y la actualización de textos en todos los canales.

### 2026-11-25 — Mejoras UX/UI Portal Cliente en 3 pasos, correo, mapa interactivo y catálogo S1–S12 (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - **Reordenamiento del Portal Cliente ([chat.html](../frontend/chat.html), [chat.css](../frontend/css/chat.css), [chat.js](../frontend/js/chat.js)):**
    - **Paso 1 (`Tus datos y tu Mazda`):** nombre, apellido, **correo electrónico** obligatorio y validado (`#cust-email`), teléfono, combobox de modelos Mazda vigente (`Mazda 2 Sedán/Hatchback`, `Mazda 3 Sedán/Hatchback`, `CX-3`, `CX-30`, `CX-5`, `CX-50`, `CX-70`, `CX-90`, `MX-5`, `BT-50`), año y selector de kilometraje/meses (`S1` 10,000 km / 12 meses hasta `S12` 120,000+ km / 144 meses) con tolerancia `±1,000 km / ±1 mes` y banner de sugerencia en vivo.
    - **Paso 2 (`Distribuidor y servicio`):** filtro escalonado **Estado → Concesionario** (`#dealer-state` → `#dealer-code`), botón `"Ubicar en el mapa"` en estilo azul acero/plata (`#1e3a5f` / `#edf2f8`, sin apariencia de error), radio botones **Mantenimiento Preventivo** (incluyendo Servicio Express 45 min) vs **General / Correctivo**, auto-selección sugerida por kilometraje y tarjeta **Resumen y monto estimado MXN** con aviso transparente no vinculante.
    - **Paso 3 (`Fecha, horario y solicitud`):** fecha local, horarios disponibles, banner de espacio seleccionado, aviso de privacidad y apartado temporal de 15 min (disposición 2+1 equilibrada en escritorio y apilada en móvil).
  - **Mapa interactivo ([dealer-map.js](../frontend/js/dealer-map.js)):** integración de **Leaflet + OpenStreetMap** con coordenadas de ciudades mexicanas y clusters/pines seleccionables, conservando el mapa SVG como respaldo automático offline.
  - **Base de datos y API ([20261125001800_services_pricing_and_catalog.sql](../supabase/migrations/20261125001800_services_pricing_and_catalog.sql), [04-servicios-precios-y-catalogo-mazda.sql](../supabase/seed/04-servicios-precios-y-catalogo-mazda.sql), [schemas.py](../api/schemas.py), [services.py](../api/routers/services.py)):** columnas aditivas de modalidad/intervalo/precio referencial, catálogo `S1`–`S12` + Express 45 min + Mazda To Go + Generales y `maintenance_catalog`, con respaldo de metadatos en `services.py` y nuevo endpoint `GET /api/v1/maintenance-catalog`.
  - **Orquestación n8n (`IA_agentTools` + `Multichannel Adapter DEV`):** soporte de `customer.email` y orientación referencial de montos `S1`–`S12` en MXN.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js` y `node --check frontend/js/dealer-map.js`: sintaxis válida (`exit 0`).
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **67/67 OK**.
  - Importación de `api.main`, `api.schemas`, `api.routers.services`: `API_IMPORTS_OK`.
  - Promoción a `n8n-test` (`:5679`): **6/6 workflows** actualizados y activos (timeout de `Llamar Orquestador Central` ampliado a `45000 ms`).
  - Prueba en vivo multi-turno en `n8n-test` (`/webhook/v1/mazda-posventa/chat`):
    - Turno 1 (`Mazda CX-30 2022 con 30,000 km`): `HTTP 200` (13.90 s), orienta nivel `S3` con monto estimado desde `$3,050 MXN` y disclaimer.
    - Turno 2 (cita `SYN-064` `11:00 hrs` con nombre, correo `carlos.mendez@example.com`, teléfono y `ACEPTO`): `HTTP 200` (10.42 s), crea folio `REQ-DRF-4C2FCE35` (`pending_approval`) y `hold_id=0a8be1e2-7ef9-497d-b08f-0013b264f755`.
- **Pendientes para ver en Cloud Run `TEST`:**
  - Aplicar migración `018` y seed `04` en **Supabase Cloud `TEST`**, y redesplegar **`proyectoservicioposventa-api-test`** y **`proyectoservicioposventa-web-test`**.
  - Ejecutar pruebas de integración API/BD contra Supabase local/TEST y completar flujo E2E de aprobación humana (Panel Asesor / Slack `TEST` / worker / Telegram `TEST`).

### TO DO — Mejoras pendientes en Portal Cliente (`frontend/chat.html`) (completadas en código 2026-11-25; pendiente despliegue remoto `TEST`)

1. **Reordenar flujo de captura en 3 pasos:**
   - **Paso 1:** Datos del cliente (incluyendo vehículo y kilometraje).
   - **Paso 2:** Distribuidor y servicio.
   - **Paso 3:** Fecha y horario de visita.
2. **Correo electrónico en Paso 1 (Datos del cliente):**
   - Agregar campo obligatorio/validado de correo electrónico para confirmación de cita y comunicación con el cliente (`DraftCustomerInput.email` ya existe en `api/schemas.py` y `api/routers/requests.py`; integrarlo en `frontend/chat.html`, `frontend/js/chat.js`, puente n8n y notificaciones).
3. **Filtro escalonado Estado → Concesionario (Paso 2):**
   - Primero seleccionar el **Estado** y, en función del estado elegido, filtrar el combo de concesionarios disponibles.
4. **Mapa interactivo mejorado de concesionarias:**
   - Reemplazar o mejorar el mapa SVG actual (`#mexico-map-svg` en `frontend/js/dealer-map.js`) con un servicio de mapas gratuito (ej. Leaflet + OpenStreetMap o integración Google Maps sin costos y compatible con CSP) para visualizar ubicaciones reales/referenciales de las concesionarias.
5. **Color del botón `"Ubicar en el mapa"` (`#btn-open-map`):**
   - Cambiar el estilo rojo actual (se percibe como error) por un color insignia elegante acorde a Mazda (plata, azul o morado pastel).
6. **Radio botón en "Servicio requerido" (`Mantenimiento Preventivo` vs `General / Correctivo`):**
   - Separar mediante radio botones entre **Mantenimiento Preventivo** (incluyendo modalidad estándar ~60 min y **Servicio Express Mazda** de 45 min) y **General / Correctivo** (duración variable según el servicio: alineación y balanceo, revisión/servicio de frenos, diagnóstico, etc.).
7. **Concordancia kilometraje/meses ↔ servicio preventivo y tabulador de precios estimados:**
   - Alinear y sugerir automáticamente el servicio preventivo correspondiente (`S1` a `S12`) según los km o meses declarados por el cliente en el Paso 1 (ej. `55,000 km` → `S5/S6`, o `12 meses` → `S1`), considerando la tolerancia oficial de **±1,000 km o ±1 mes**.
   - Incorporar tabulador de precios estimados en `services` / `maintenance_catalog` / `dealer_services`, API y UI (con barra/resumen de monto estimado), aclarando explícitamente que es un **dato informativo aproximado** (no incluye piezas de desgaste como balatas, pastillas o bujías, ni variación fronteriza de IVA) y que el costo final lo confirma el asesor o la concesionaria.
8. **Enriquecimiento de datos sintéticos para `TEST` (referencia pública inspeccionada el 2026-11-25 en `https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento` y captura de `Cita de Servicio`):**
   - **Catálogo de modelos vigentes:** `Mazda 2 Sedán`, `Mazda 2 Hatchback`, `Mazda 3 Sedán`, `Mazda 3 Hatchback`, `Mazda CX-3`, `Mazda CX-30`, `Mazda CX-5`, `Mazda CX-50`, `Mazda CX-70`, `Mazda CX-90` (y PHEV), `Mazda MX-5` (y RF), `Mazda BT-50` (esquema propio aparte).
   - **Esquema oficial de Mantenimiento Programado (`S1`–`S12`, cada 10,000 km o 12 meses, tolerancia ±1,000 km o ±1 mes):**
     - **Nivel Impar (`S1` 10k/12m, `S3` 30k/36m, `S5` 50k/60m, `S7` 70k/84m, `S9` 90k/108m, `S11` 110k/132m):** ref. **`$3,050.00 MXN`** (semi-sintético) / **`$3,350.00 MXN`** (aceite sintético o *upgrade*). Actividades: cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación de chapas y bisagras; revisión de frenos, niveles y presión de llantas; rotación de llantas.
     - **Nivel Par Intermedio (`S2` 20k/24m, `S6` 60k/72m, `S10` 100k/120m):** ref. **`$4,950.00 MXN`** (confirmado también en captura para `MAZDA2 SEDÁN 2026 · 20,000 km o 24 meses`) / **`$5,350.00 MXN`** (aceite sintético). Actividades: todo `S1` + cambio de filtro de aire y filtro de cabina; revisión de cubrepolvos de semiejes, líneas de combustible/mangueras, escape/deflectores, suspensión/rótulas/baleros y bujías.
     - **Nivel Par Mayor (`S4` 40k/48m, `S8` 80k/96m, `S12` 120k/144m):** ref. **`$5,650.00 MXN`** / **`$6,100.00 MXN`** (aceite sintético). Actividades: todo `S2` + cambio de líquido de frenos; revisión de líneas/mangueras de frenos, emisiones, enfriamiento, bandas y varillaje de dirección.
   - **Modalidades y servicios adicionales para simular en `TEST`:**
     - **Servicio Express Mazda:** mantenimiento programado hasta 120,000 km en **45 minutos** (con lavado de cortesía, previa cita y entrega en distribuidor).
     - **Cambio de aceite y filtro aislado:** a solicitud o por testigo en tablero (aplica en `CX-50`, `CX-70`, `CX-90`, `CX-30` y `Mazda 3` 2019+).
     - **Mazda To Go** (recolección/entrega dentro de 10 km del distribuidor) y servicios correctivos/generales (`SRV-CORR-ALIN`, `SRV-CORR-FRENOS`, `SRV-CORR-DIAG`, higiene A/C).
   - **Acción en BD/Seeds (`TEST`):** poblar `public.maintenance_catalog` (tabla ya existente desde migración `001` con `model`, `interval_km`, `interval_months`, `included_activities`, `displayed_price`, `currency`, `source_url`) y ampliar `public.services` (`S1`–`S12` + Express + generales) con precios de referencia sintéticos para que tanto el Portal Web como las herramientas de `IA_agentTools` respondan con cifras realistas y transparentes.
9. **Auditoría final UX/UI, Producto y Diseño centrado en el consumidor (ejecutar al concluir los puntos 1–8):**
   - Realizar una auditoría integral por especialistas en UX/UI, producto digital y diseño orientado al usuario consumidor sobre todo el flujo de trabajo (formulario + chat + mapa + confirmación + Panel del Asesor) y la experiencia web completa del proyecto.
   - **Criterio rector — Filosofía Mazda centrada en el ser humano (*Human-Centric / Jinba-Ittai / SKYACTIV*, ref. video [`La filosofía centrada en el ser humano | Mazda Inspiration`](http://www.youtube.com/watch?v=gPV68XdUjso), Yasuyoshi Mushitani / Mazda México):**
     - *Equilibrio y confianza en cada paso:* así como el equilibrio corporal da confianza al caminar o tomar una curva (`00:06`), cada paso del flujo digital debe transmitir certeza, estabilidad y claridad al cliente sin sobresaltos ni fricción.
     - *Extensión natural del usuario (ergonomía digital):* estudiar el flujo cognitivo del conductor como en ergonomía y diseño de asientos (`00:32`), logrando que la interfaz y el asistente conversacional se sientan como una extensión natural e intuitiva de su intención.
     - *Armonía de componentes:* al igual que llantas, chasis y asientos trabajan en conjunto para transmitir información clara (`00:52`), los distintos elementos de la web (pasos 1–3, mapa, tabulador, tarjeta de apartado de 15 min y asistente IA) deben operar de forma cohesionada, comunicando estado y retroalimentación natural sin jerga técnica.
     - *Conexión intuitiva (`SKYACTIV` aplicado al servicio):* ofrecer una experiencia fluida, sin esfuerzos innecesarios y placentera de principio a fin entre el cliente, su vehículo y la concesionaria (`01:01`).

### 2026-11-25 — Captura conversacional y apartado temporal directo desde el chat (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - `n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json`: prompt conversacional actualizado para recabar paso a paso desde el chat los datos de cita (sucursal, servicio, hora exacta con `extracted_slot_id`/`extracted_slot_label`, vehículo, nombre, teléfono y `"ACEPTO"` explícito de privacidad) sin obligar a llenar el formulario web y prohibiendo declarar citas como definitivas sin revisión de un asesor; esquema `Structured Output Parser` con tipos escalares JSON Schema compatibles con Gemini `function_declarations`; `Validar Decision y Reglas Negocio` propaga `data.extracted`.
  - `n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json`: memoria de sesión web en `staticData.webSessions` dentro de `Normalizar Contrato Multicanal` y `Evaluar Persistencia`, fusión determinista de datos conversacionales con controles del formulario sin forzar consentimiento implícito, disparo automático de `Draft` + `Hold` por 15 min al completar los datos requeridos en chat, recuperación robusta del folio en `Formatear Respuesta Canal` y devolución de `extracted_context`.
  - `frontend/js/chat.js`: sincronización automática del formulario web con `body.extracted_context` (distribuidor, servicio, nombre, apellido, teléfono, modelo, año, rango de kilometraje y checkbox de privacidad únicamente tras consentimiento explícito) y soporte de tarjeta amigable de apartado de 15 min usando `extracted_context.slot_label` cuando la cita se aparta desde el chat.
- **Qué se probó y resultado real:**
  - `node --check frontend/js/chat.js`: sintaxis válida (`exit 0`).
  - `.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`: **67/67 pruebas en OK**.
  - Promoción a `n8n-test` (`http://127.0.0.1:5679`) vía `scripts/promote_n8n_workflows.py` (`6/6` workflows actualizados y activos).
  - Prueba conversacional en vivo de 4 turnos contra `/webhook/v1/mazda-posventa/chat`:
    - Turno 1 (`"me puedes ayudar a agendar mi cita?"`): `HTTP 200` (5.73 s), solicita servicio y fecha sin enviar al formulario.
    - Turno 2 (`"mi auto es un mazda 3 2021 con 30000 km, quiero mañana después de las 2 pm en SYN-064"`): `HTTP 200` (9.50 s), resuelve `SRV-PREV-20K`, conserva `privacy_notice_accepted: false` y pide teléfono + `"ACEPTO"`.
    - Turno 3 (`"a las 16:00 hrs está perfecto"`): `HTTP 200` (1.69 s), confirma apartado contemplado para `2026-11-26 16:00–17:00` y pide teléfono + `"ACEPTO"`.
    - Turno 4 (`"me llamo Laura Pérez, teléfono 5512345678 y ACEPTO el aviso de privacidad"`): `HTTP 200` (3.27 s), crea borrador `request_id=2c05ed96-c472-4e3d-9d5b-69af13526b33`, folio `REQ-DRF-2C05ED96`, `hold_id=9f31211a-e83b-430e-82a6-68ae4ac6e1a7`, `internal_status=pending_approval` y mensaje explícito de apartado temporal por 15 min sujeto a aprobación humana.
- **Pendientes y siguiente paso:**
  - Redesplegar `proyectoservicioposventa-web-test` en Cloud Run para publicar `frontend/js/chat.js` y probar en vivo desde `chat.html`.
  - Continuar validación E2E en `TEST` (Panel Asesor, worker outbox, Telegram `TEST` y Slack `TEST`) antes de `PROD` y PR a `main`.

### 2026-11-25 — Orquestador oficial `IA_agentTools` con AI Agent + herramientas FastAPI (`feature/e2e-infra-automation`)

- **Qué cambió:**
  - Se oficializó `n8n/workflows/mazda-posventa-IA_agentTools-orchestrator-dev-sanitized.json` (`Mazda Posventa - IA_agentTools Orchestrator DEV`, 17 nodos, webhook `dev/mazda-posventa/orchestrator-ia-agent-tools`) como orquestador principal conectado por defecto desde `n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json` (`timeout: 25000`).
  - Se conservó `n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json` como flujo de respaldo determinista (activable con `--use-backup-orchestrator` en `scripts/promote_n8n_workflows.py`).
  - Se actualizó el modelo en ambos nodos Gemini de `IA_agentTools` a `models/gemini-flash-lite-latest` (`maxOutputTokens: 4096`/`2048`, memoria `contextWindowLength: 6`), con prompt breve y amable, soporte de filtro `postal_code` + prefijos por estado mexicano en `Consultar Sucursales Mazda`, guardias deterministas previas/posteriores y fallback automático al orquestador de respaldo ante errores de cuota.
  - `scripts/promote_n8n_workflows.py` promueve por defecto las 6 definiciones (incluyendo `IA_agentTools` oficial + respaldo) y enlaza `--gemini-cred-id` sin almacenar secretos en Git.
- **Validado en vivo (`n8n-test` `:5679` con credencial `rhGMQcwnNYY8LlK2`):**
  - Turno 1 (`"me puedes ayudar a agendar mi cita para mi mazda 3 año 2021 con 40000?"`): `HTTP 200` (14.97 s) con rango horario `09:00 a 18:00 hrs` y guía breve.
  - Turno 2 (`"perfecto, que sea despues de las 2 pm, que precio tendria?"`): `HTTP 200` (1.40 s) con memoria de `40,000 km`, horarios vespertinos `14:00 a 18:00 hrs` y aclaración de costo en agencia.

## Identificación

- Proyecto: Asistente IA para Posventa Mazda (prototipo académico).
- Repositorio: https://github.com/rodolfo010385ia/mazda-posventa-agent
- Entorno del usuario: macOS Intel (x86_64).
- IDE/agente de desarrollo: Google Antigravity.
- Tutoría y revisión: ChatGPT.
- Última actualización: 2026-11-24.
- Rama de trabajo actual: `feature/v27-api-chatbot-telegram` (derivada de `fix/approval-confirmation-v27` `14c7883` / `approval-v2.7-baseline`).

## Fase actual

### Trabajo actual de Codex — Slack y worker outbox V2.7

- Worktree separado: `/Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agentCODEX`, rama `feature/slack-outbox-v27`, base `2debb20ee764c5db97af74df2f71349534deb226`.
- Implementados endpoint Slack con firma/allowlists/mapeo de asesor y worker de outbox que reclama leases y solicita confirmación a FastAPI; las migraciones congeladas `013`–`016` no se modificaron.
- Workflow de notificación exportado sin credenciales y marcado `active: false`.
- Verificación local real en Supabase temporal aislado CODEX (`mazda-posventa-codex-v27`, puertos `57321/57322`): reset con seed sintético, `312/312` pgTAP, `38/38` `pytest tests/api/` y harness V2.7 `14/14` concurrencia; `0` residuos del harness. Suite unittest: `52/52 OK`.
- Pruebas Slack/worker son unitarias con mocks; no se conectó Slack, no se activó n8n y no se ejecutó la confirmación del worker como integración E2E. No hubo acceso a Supabase remoto.
- Atención de hallazgo P1 de auditoría independiente (2026-11-24): `api/routers/slack.py` convierte errores 4xx de `process_advisor_decision` en respuestas HTTP 200 con mensaje efímero o actualización del modal, sin exponer detalles internos; mantiene 5xx como errores HTTP reintentables. La prueba unitaria cubre 409/410 lanzados por `SupabaseAPIError`, en ambos tipos de interacción. Verificación ejecutada: `.venv` del proyecto no existe en este worktree; con `/private/tmp/mazda-posventa-slack-venv/bin/python -m pytest -p no:cacheprovider -q tests/api/test_slack_human_approval.py tests/api/test_booking_outbox_worker.py`: **22 passed**, 1 advertencia de deprecación Starlette/httpx. No se probó PostgREST real ni Slack real.
- El intento de resetear el stack compartido `mazda-posventa-agent` fue rechazado por revisión automática; no se ejecutó. Todas las pruebas transaccionales se corrieron en el stack aislado propio.
- Siguiente paso: volver a auditar el commit de atención del P1; después, autorizar por separado cualquier configuración de Slack/n8n o integración en vivo.

**Fase 4 — Orquestación e IA con n8n + Gemini (núcleo DEV probado en simulación; conectividad autenticada de solo lectura n8n local–Supabase remoto por HTTPS comprobada; modelo temporal persona–vehículo implementado y validado localmente; integraciones de escritura remotas y Gemini reales pendientes).**

Estado: en progreso.

Se cuenta con diseño funcional, modelo de datos, migraciones `001`–`004` aplicadas en Supabase remoto, seed sintético, aislamiento de lectura verificado mediante dos sesiones reales de Supabase Auth, pruebas locales pgTAP y suite automatizada de QA remoto de solo lectura.

### Artefactos n8n diseñados, versionados y probados (`feat/n8n-assistant-core`)

| Artefacto | Diseñado | Versionado en Git | Probado | Tipo de prueba |
|---|---|---|---|---|
| Contratos/esquemas JSON (`n8n/schemas/`) | Sí | Sí | Sí | Validación técnica Python local |
| Prompts V1/V2 (`n8n/prompts/`) | Sí | Sí | Sí (correspondencia estructural) | Validación técnica Python local |
| Orquestador V1 y V2 (`n8n/versions/`) | Sí | Sí | Parcial (reglas espejo y estructura JSON) | Python local; sin ejecución en n8n |
| Aprobación humana (`n8n/workflows/02-mazda-posventa-human-approval.json`) | Sí | Sí (`feat/n8n-request-persistence`, sanitizado sin secretos) | Sí (`16/17` ejecutadas `PASS`; `503` no inducido) | Webhook V1 (`12` nodos, `active: false`) + Supabase Auth (`GET /auth/v1/user`) + RPC `process_advisor_decision` local con `ANON_KEY` y JWT dinámico |
| `Orchestrator DEV` (`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`) | Sí | Sí | Sí | Ejecución manual en n8n 2.47.5 con simuladores (sin HTTP externo) |
| `Supabase Read Only DEV` (`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`) | Sí | Sí (`feat/n8n-request-persistence` actualizado a sub-workflow local) | Sí (`RO-00`..`RO-05` previos en remoto; `exec 101` local `401` sin credencial local) | `Execute Workflow Trigger` (`11` nodos) + destino Supabase local (`http://supabase_kong_mazda-posventa-agent:8000/rest/v1`); pendiente credencial local de asesor solo lectura |
| `Request Persistence DEV` (`n8n/workflows/mazda-posventa-request-persistence-dev-sanitized.json`) | Sí | Sí (`feat/n8n-request-persistence` actualizado a sub-workflow V1) | Sí (`8/8 PASS` + `exec 102` `Envelope V1`) | `Execute Workflow Trigger` + `Webhook` (`11` nodos); `Envelope V1` / `Response V1` verificado (`exec 102`: HTTP `201`, `confirmed`) |
| Fixtures y suite Python (`tests/fixtures/`, `python/`) | Sí | Sí | Sí | Python local determinista |

Resultados comprobados:

- Migraciones `001`–`004` sincronizadas entre el repositorio y Supabase remoto; migraciones aditivas `005`–`012` y contrato V2.7 (`013`–`016`, `approval-v2.7-baseline` `14c7883`) consolidadas y validadas **únicamente en Supabase local** (sin cambios en Supabase remoto).
- Suite pgTAP local consolidada: **312/312 aserciones aprobadas** en 8 archivos (`approval_confirmation_v2`, `branch_availability_model`, `create_service_request_rpc`, `notification_events_rpc`, `process_advisor_decision_rpc`, `rls_advisor_isolation`, `vehicle_customer_relationships`, `vehicle_relationships_hardening`).
- Suite API FastAPI + Chatbot + Telegram (`pytest -v tests/api/`): **23/23 PASS** sobre Supabase local V2.7 (`001`–`016`); suite `unittest` Python (`python/test_*.py`): **59/59 OK** (incluye `13/13` del proxy local, `7/7` del orquestador CLI Codex–Antigravity y `5/5` de las correcciones de auditoría V2.7 con ejecución real en Node.js de los nodos JS del adaptador multicanal); harness de concurrencia V2.7: **14/14 bloques PASS**.
- Suite QA remota: 15 PASS, 0 FAIL y 3 BLOCKED.
- Suite local Python (`python/test_assistant_core.py` y `python/test_vehicle_relationships.py`): **26/26 PASS** (`13/13` de `TC-01` a `TC-10` + validaciones técnicas, y `13/13` del modelo temporal persona–vehículo, endurecimiento `M-01`/`M-02`/`L-02` e historial permanente). Son pruebas deterministas en memoria; no representan escrituras ni reservas reales en Supabase remoto. Reportes en `evidence/qa/n8n-local-test-report.md`, `evidence/qa/n8n-local-test-report.json`, `evidence/qa/vehicle-relationships-test-report.md`, `evidence/qa/vehicle-relationships-test-report.json` y `evidence/qa/vehicle-relationships-hardening-report.md`.
- Pruebas controladas en simulación DEV dentro de n8n 2.47.5 (`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`, borrador inactivo `active: false`): **13/13 corridas PASS en modo `manual`** (`executionId` `61`–`73`, cubriendo `TC-01` a `TC-08b`, `TC-07a` repetido y `TC-07c` *"El vehículo tarda en frenar"*), con 0 llamadas HTTP externas y 0 credenciales.
- Pruebas de `Mazda Posventa - Supabase Read Only DEV` (`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`, borrador inactivo `active: false`, tras correcciones `H-01`–`H-05`):
  - **Conectividad autenticada de solo lectura comprobada**: n8n ejecutado localmente (`2.47.5`) consultó mediante **HTTPS** el proyecto **Supabase remoto** en el destino fijo `https://kvhhrtvvtsiczdikdyqw.supabase.co/rest/v1` (sin gateway Docker local, sin `service_role`, método exclusivamente `GET`, clave pública + JWT de sesión del asesor sintético y lista blanca cerrada de recursos). Esta capacidad de solo lectura es independiente de las **integraciones de escritura**, que siguen pendientes.
  - **Validación estática (`RO-00`)**: **PASS** (`10` nodos, `Manual Trigger`, `retryOnFail: false`, `empty_result`, 0 secretos).
  - **Manejo de errores de configuración y autenticación (`RO-01`..`RO-03b`)**: **PASS** (`exec 78`, `79`, `83` sin credencial `401 AUTH_CREDENTIAL_MISSING` en `4 ms`, y `exec 87` con rol `anon` sobre `dealer_business_hours` → `401 AUTH_UNAUTHORIZED` / `42501`).
  - **Consulta HTTP GET real autenticada (`RO-04`, `executionId: 88`)**: **PASS** — el asesor sintético `SYN-064` consultó `dealers?code=eq.SYN-064` en Supabase remoto HTTPS y recibió `200 OK`, `row_count: 1`, `empty_result: false` (`Concesionaria ficticia 064 — NO REAL`).
  - **Aislamiento RLS bidireccional con contraprueba positiva en n8n (`RO-05`, `executionId: 89`, `90`, `91`)**: **PASS** — el asesor `SYN-065` consultó su propia concesionaria `SYN-065` (`exec 90`: `200 OK`, `row_count: 1`, `empty_result: false`, `Concesionaria ficticia 065 — NO REAL`); el asesor `SYN-064` consultó `SYN-065` (`exec 89`: `200 OK`, `row_count: 0`, `empty_result: true`); y el asesor `SYN-065` consultó `SYN-064` (`exec 91`: `200 OK`, `row_count: 0`, `empty_result: true`).
  - **Fallo 5xx/timeout (`RO-06`)**: **BLOCKED** (no inducido contra Supabase remoto con destino fijo).
  - **Evidencias generadas**: reportes en `evidence/qa/n8n-supabase-readonly-report.md` y `evidence/qa/n8n-supabase-readonly-report.json`, y capturas numeradas `fig-11` a `fig-15` en `evidence/n8n/`.

### Integraciones reales pendientes (no comprobadas)

- Ejecución HTTP real de Gemini (Google AI Studio) con credenciales manuales en n8n y reintentos HTTP reales.
- Integraciones de escritura y operación completa en Supabase: persistencia real (idempotencia, `service_requests`, `appointments`, `approval_events`, `error_logs`) y consultas de catálogo preventivo o disponibilidad conectadas al orquestador principal (a diferencia de la conectividad autenticada de solo lectura n8n–Supabase remoto HTTPS, ya comprobada en `Mazda Posventa - Supabase Read Only DEV`).
- Reserva real de citas con revalidación de disponibilidad.
- Notificación real a asesores y aprobación humana de extremo a extremo.
- Ejecución en n8n de los workflows V1, V2 y Aprobación Humana con credenciales configuradas.

Estado de estas integraciones: **BLOCKED / pendiente** hasta configurar credenciales manuales y autorizar la fase de integración real.

## Arquitectura propuesta

| Componente | Decisión / estado |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| IA | Gemini mediante Google AI Studio, plan gratuito |
| API 1 | Consulta simulada de disponibilidad de citas |
| API 2 | Consulta del catálogo de mantenimiento preventivo |
| Aprobación humana | Vista web interna del asesor |
| Autenticación | Supabase Auth |
| Notificaciones | Correo electrónico; Slack como posible canal auxiliar |
| Persistencia | Supabase |
| Auxiliares | Python; Apps Script solo si se justifica |
| Versionamiento | Git + GitHub, ramas por funcionalidad y Pull Requests |

## Alcance y restricciones vigentes

- Prototipo académico, sin integración oficial con Mazda ni con sistemas productivos.
- Utilizar únicamente datos sintéticos.
- No emitir diagnósticos mecánicos definitivos.
- Escalar síntomas críticos a una persona.
- Mantenimiento preventivo: permitir confirmación automática únicamente cuando los datos sean válidos y exista disponibilidad confirmada.
- Mantenimiento correctivo: utilizar estados internos controlados y mostrar etiquetas en español al cliente y al asesor.
- Si no hay refacciones, mantener la solicitud abierta en `parts_unavailable`.
- Si posteriormente hay refacciones, pasar a `pending_approval` y exigir autorización expresa antes de confirmar.
- Los síntomas críticos de seguridad generan una alerta prioritaria y requieren revisión humana.
- No subir secretos ni credenciales al repositorio.
- Los precios y condiciones del catálogo deben incluir fuente y fecha de consulta; estarán sujetos a confirmación del distribuidor.
- Las cifras económicas del caso de negocio son referencias o supuestos por validar, no resultados medidos por el prototipo.
- Gemini puede proponer una intención, pero n8n debe validar las intenciones permitidas y controlar las operaciones. El modelo no debe seleccionar libremente endpoints ni ejecutar acciones arbitrarias.

## Hechos comprobados en GitHub

- [x] El repositorio remoto está disponible en la URL indicada.
- [x] Existe la rama `main`.
- [x] README documenta arquitectura, alcance y estructura.
- [x] Existe `.gitignore` con exclusiones para secretos y archivos locales.
- [x] Existe `docs/ROADMAP.md`.
- [x] Existe `docs/DECISIONES_TECNICAS.md`.
- [x] PR #1 de gobierno documental fue integrado a `main` mediante merge commit `b081bcd`.
- [x] Se creó la rama `docs/phase-1-functional-design`.
- [x] Se incorporó el diseño funcional inicial.
- [x] PR #2 de documentación de seguridad y pruebas de Supabase fue integrada a `main`.
- [x] Se creó la rama `chore/qa-env-bootstrap` para automatizar y documentar la validación de aislamiento.
- [x] Se implementó una suite automatizada de QA remoto de solo lectura.
- [x] Integrar PR #3 a `main` (confirmado en `docs/ROADMAP.md` y `docs/ESTADO_ACTUAL.md`).
- [x] Crear artefactos locales del núcleo n8n en `feat/n8n-assistant-core` (esquemas, fixtures, prompts V1/V2, workflows sin credenciales, suite Python 10/10 PASS y trazabilidad).

## Entorno Supabase

- Proyecto de desarrollo y pruebas: `mazda-posventa`.
- Project ref: `kvhhrtvvtsiczdikdyqw`.
- Región: `us-east-2` (Ohio, EE. UU.).
- CLI local: Supabase CLI 3.2.0.
- El proyecto remoto está vinculado mediante Supabase CLI.
- Aunque la CLI muestra la etiqueta `production`, este proyecto se reserva para desarrollo y pruebas académicas con datos sintéticos. No representa un entorno productivo de Mazda.
- Se prevé crear un proyecto Supabase separado para la versión estable que se compartirá con los docentes.
- Se cargó un dataset sintético de 96 concesionarias, tres por cada una de las 32 entidades federativas.
- El seed incluye horarios semanales y espacios simulados de una hora para los siguientes 14 días.
- Horarios sintéticos: lunes a viernes 09:00–18:00, sábado 09:00–14:00 y domingo cerrado.
- Se crearon dos usuarios sintéticos de Supabase Auth con perfil activo `advisor`: `asesor.demo@example.com` (SYN-064) y `asesor.demo2@example.com` (SYN-065).
- No conectar datos reales de clientes, vehículos ni concesionarias.

### Migraciones aplicadas

| Migración | Propósito | Estado |
|---|---|---|
| `20261119000100_initial_schema.sql` | Crear las 11 tablas iniciales, relaciones, restricciones, índices y RLS | Aplicada remotamente |
| `20261119000200_advisor_read_policies.sql` | Definir políticas de lectura aisladas por concesionaria | Aplicada remotamente |
| `20261119000300_authenticated_read_grants.sql` | Conceder permisos SELECT necesarios a usuarios autenticados | Aplicada remotamente |
| `20261120000400_minimum_table_privileges.sql` | Revocar privilegios amplios y establecer permisos mínimos | Aplicada remotamente |

La lista de migraciones de Supabase confirmó la sincronía de las migraciones `001` a `004`.

### Modelo de permisos y aislamiento

- El esquema contiene 11 tablas: `dealers`, `advisor_profiles`, `customers`, `vehicles`, `maintenance_catalog`, `service_requests`, `dealer_business_hours`, `availability_slots`, `appointments`, `approval_events` y `error_logs`.
- RLS está habilitado en las 11 tablas.
- La función `current_advisor_dealer_id()` permite identificar la concesionaria asociada al asesor autenticado.
- Las políticas de lectura limitan los registros visibles a la concesionaria correspondiente.
- `authenticated` tiene permiso SELECT en las 10 tablas autorizadas.
- `error_logs` permanece sin permiso SELECT para `authenticated`.
- `anon` conserva SELECT únicamente sobre `dealers`, como excepción controlada para comprobar el filtrado RLS.
- Las operaciones INSERT, UPDATE y DELETE están revocadas para `anon` y `authenticated` en las 11 tablas.
- Las operaciones de escritura del negocio deberán ejecutarse mediante backend controlado, con validaciones y autorización.

### Pruebas comprobadas

**Pruebas locales pgTAP**

- Se ejecutó `npx supabase db reset` en el entorno local.
- Se aplicaron las migraciones `001`–`004` y el seed sintético.
- Se ejecutó `npx supabase test db`.
- Resultado: 48/48 aserciones aprobadas.
- Las pruebas de denegación de escritura se ejecutaron dentro de transacciones con `ROLLBACK`.
- Los errores `42501` comprueban denegación por privilegios SQL; no deben confundirse con una prueba de políticas RLS de escritura.

**Pruebas remotas con sesiones reales**

- Se utilizaron dos sesiones independientes de Supabase Auth.
- Asesor `SYN-064`: acceso limitado a su propia concesionaria.
- Asesor `SYN-065`: acceso limitado a su propia concesionaria.
- Se comprobó el aislamiento cruzado entre ambas concesionarias.
- Se comprobó el rechazo de acceso a `error_logs` con HTTP 403 / SQLSTATE `42501`.
- Evidencia guardada en `evidence/supabase/fig-10-auth-real-session-isolation.png`.

**Suite automatizada QA remota**

- Script: `tests/qa/run_qa_isolation.mjs`.
- Configuración local: `.env.qa.local`, excluida del repositorio.
- Variable de seguridad: `QA_READ_ONLY=true`.
- Resultado: 15 PASS, 0 FAIL y 3 BLOCKED.
- Reportes: `evidence/qa/qa-isolation-report.md` y `evidence/qa/qa-isolation-report.json`.
- Se comprobó que `anon` ve cero filas en `dealers` y recibe rechazo `401 / 42501` en las 10 tablas protegidas.
- Se comprobó que los asesores consultan únicamente su propia concesionaria.
- Se comprobó el rechazo de acceso a `error_logs`.
- Las pruebas de escritura remota `QA-ANON-003`, `QA-064-006` y `QA-065-006` quedaron BLOCKED porque la suite opera en modo de solo lectura.
- Varias tablas operativas no contienen registros de prueba; una respuesta vacía no demuestra por sí sola el aislamiento de registros existentes.
- No se ejecutaron escrituras, migraciones, seeds ni resets en Supabase remoto durante la suite QA.

## Evidencias de Supabase y QA

- Las capturas de pruebas de Supabase se encuentran en `evidence/supabase/`.
- La evidencia de aislamiento con sesiones reales se encuentra en `evidence/supabase/fig-10-auth-real-session-isolation.png`.
- Los reportes de QA se encuentran en `evidence/qa/`.
- No fabricar capturas ni presentar pruebas planeadas como pruebas ejecutadas.
- Mantener diferenciadas las evidencias locales, remotas y las realizadas mediante sesiones reales.

## Desarrollo funcional

### Elementos implementados o documentados

- [x] Diseño lógico de tablas y relaciones documentado en `docs/02-modelo-datos-supabase.md`.
- [x] Diseño funcional inicial documentado en `docs/01-diseno-funcional.md`.
- [x] Dataset SQL sintético de 96 concesionarias.
- [x] Migración inicial con las 11 tablas.
- [x] Migraciones de políticas RLS y privilegios mínimos.
- [x] Supabase Auth configurado con dos asesores sintéticos.
- [x] Pruebas de aislamiento con sesiones reales.
- [x] Suite pgTAP local: 48/48.
- [x] Suite automatizada QA remota: 15 PASS, 0 FAIL, 3 BLOCKED.
- [x] Documentación de seguridad y casos de prueba RLS.
- [x] Evidencias iniciales de Supabase y QA.
- [x] Contratos JSON de entrada/salida, aprobación humana y salida de Gemini definidos en `n8n/schemas/` (pendiente su cierre definitivo con canales reales).
- [x] Modelo de estados y transiciones implementado en reglas deterministas y validado con pruebas Python locales.
- [x] Workflows n8n diseñados y versionados (V1, V2, Aprobación Humana y `Orchestrator DEV`).
- [x] Matriz V1/V2 y evidencias de pruebas locales documentadas.
- [x] Escenarios normal, ambiguo, fuera de alcance, prompt injection, error de API y entrada malformada probados en Python local y en n8n con simuladores.
- [x] Manejo de errores, reintentos, fallback y registro de eventos implementado **en simulación** (sin persistencia real).

### Elementos pendientes

- [ ] Revisar y cerrar el diseño funcional.
- [ ] Confirmar si el catálogo inicial se limitará a Mazda Zapata Querétaro.
- [ ] Validar manualmente intervalos, actividades y precios publicados en la fuente Mazda.
- [ ] Cerrar el contrato JSON definitivo con los canales reales (portal web y Telegram).
- [ ] Cargar y validar el catálogo de mantenimiento preventivo en Supabase.
- [ ] Implementar API real de disponibilidad (sobre datos sintéticos de Supabase).
- [ ] Implementar API real de consulta de mantenimiento.
- [ ] Implementar portal web funcional.
- [ ] Implementar bot de Telegram.
- [ ] Integrar y probar Gemini con llamadas HTTP reales y credenciales manuales en n8n.
- [ ] Sustituir los simuladores DEV por consultas y escrituras reales controladas en Supabase (idempotencia, solicitudes, citas, aprobaciones y `error_logs`).
- [ ] Probar reintentos HTTP reales y registro persistido de errores.
- [ ] Ejecutar en n8n los workflows V1, V2 y Aprobación Humana con credenciales configuradas.
- [ ] Implementar vista interna del asesor.
- [ ] Implementar verificación real de refacciones y autorización humana.
- [ ] Implementar auditoría persistida de acciones del asesor.
- [ ] Probar aprobación humana de extremo a extremo.
- [ ] Definir mecanismo seguro para pruebas remotas de escritura, sin afectar datos de QA.
- [ ] Evolucionar los flujos hacia un estilo híbrido más nativo de n8n (ver `docs/arquitectura/n8n-assistant-architecture.md`, sección 6).
- [ ] Medir indicadores del prototipo y documentar resultados reales.

## Siguiente tarea

Esperar a que Codex concluya la implementación de Slack y worker outbox en `feature/slack-outbox-v27` para integrar y probar de extremo a extremo la cadena completa (Web/Telegram → FastAPI V2.7 → Slack/Asesor → Outbox → Confirmación), manteniendo los workflows n8n importados y validados en la instancia local cuando se autorice la ejecución viva con bot de Telegram.

## Registro de actividad

> Las entradas históricas conservan el estado reportado en el momento de cada actividad. Si alguna afirmación histórica difiere del estado actual, prevalece la información de las secciones superiores.

### 2026-11-24 — Alineación del Panel Web del Asesor y proxy local con FastAPI V2.7 (`feature/v27-api-chatbot-telegram`)

- **Qué cambió:**
  - `scripts/dev_panel_server.py`: se agregó `POST /api/v1/approvals/decision` en la lista blanca local reenviando `Authorization: Bearer <jwt>` hacia FastAPI (`/api/v1/approvals/decision`), conservando `/api/v1/approval` por compatibilidad.
  - `frontend/js/config.js`, `frontend/js/api.js`, `frontend/js/validators.js`, `frontend/js/ui.js` y `frontend/js/main.js`: acción canónica `authorize` sobre el apartado activo (`authorized_for_booking`), lectura de `slot_holds` activos y `held_count` en `availability_slots`, y manejo de errores JSON de FastAPI.
  - `python/test_dev_panel_server.py`: nueva prueba `test_13_forwards_advisor_decision_to_fastapi_with_jwt` (`401` sin JWT y reenvío con `Authorization`).
- **Qué se probó y resultado real:**
  - `node --check` sobre `frontend/js/*.js`: **PASS**.
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **54/54 OK**.
  - `.venv/bin/python -m pytest -v tests/api/`: **23/23 PASSED**.

### 2026-11-24 — Alineación del adaptador multicanal / Telegram con FastAPI V2.7 (`feature/v27-api-chatbot-telegram`)

- **Qué cambió:**
  - `n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json` (`active: false`, `sanitized: true`): se agregó consulta real de disponibilidad (`/disponibilidad` / `/horarios` → `GET /api/v1/branches/{dealer}/availability`), persistencia V2.7 mediante `POST /api/v1/requests/draft` (`privacy_notice_version: 'v2.5-syn'`, `retryOnFail: true`, `maxTries: 2`) y apartado opcional (`POST /api/v1/availability/holds` cuando existe `preferred_slot.slot_id`), devolviendo `request_id`, `request_number`, `hold_id`/`hold_token` y `appointment_confirmed: false` con manejo de errores `continueErrorOutput`.
  - `tests/api/test_telegram_v27_integration.py`: validación estructural/seguridad del JSON sanitizado, flujo end-to-end Telegram (`availability` → `requests/draft` con replay idempotente → `availability/holds` con `channel: "telegram"`) sobre Supabase local `001`–`016`, y validación de variables en `scripts/register_telegram_webhook.py`.
- **Qué se probó y resultado real:**
  - `.venv/bin/python -m pytest -v tests/api/`: **23/23 PASSED** (`15/15` API + `5/5` Chatbot E2E + `3/3` Telegram V2.7).
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **53/53 OK**.

### 2026-11-24 — Alineación de puente n8n, proxy local y Chatbot Web con FastAPI V2.7 (`feature/v27-api-chatbot-telegram`)

- **Qué cambió:**
  - `n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json` (`18` nodos, `active: false`, `sanitized: true`): se agregó el flujo `Webhook Crear Draft` (`v1/mazda-posventa/request-draft` → `POST /api/v1/requests/draft` con `retryOnFail: true`, `maxTries: 2`), se hizo obligatorio `request_id` en `Validar Payload Hold` y se actualizó `Validar Payload Cita` + `Formatear Respuesta Cita` a la firma V2.7 (`request_id`, `approval_event_id`, `hold_token`, `idempotency_key`, soportando `200`/`201`).
  - `scripts/dev_panel_server.py`: se habilitó `POST /api/v1/requests/draft` en la lista blanca local hacia `N8N_DRAFT_TARGET` (bloqueando `GET` con `405`).
  - `frontend/js/chat.js`: se agregó `ensureDraftRequest()` automático previo al `hold` (con aviso de privacidad, teléfono E.164 y modelo de vehículo), se eliminó el envío de `confirmation_code` desde navegador y se alineó `confirmApprovedAppointment()` con `approval_event_id` + `idempotency_key`.
  - `python/test_dev_panel_server.py` y `tests/api/test_chatbot_availability_integration.py`: cobertura para `POST /api/v1/requests/draft` vía proxy → puente n8n → FastAPI → Supabase local y verificación de no generación de `confirmation_code` en frontend.
- **Qué se probó y resultado real:**
  - Validación de JSON n8n sanitizado (`18` nodos, `active: false`): **PASS**.
  - `.venv/bin/python -m pytest -v tests/api/`: **20/20 PASSED** (`15/15` + `5/5`).
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **53/53 OK**.

### 2026-11-24 — Alineación de FastAPI (`/api/v1`) y suites de integración al contrato V2.7 (`feature/v27-api-chatbot-telegram`)

- **Qué cambió:**
  - `api/supabase_client.py`: manejo estructurado de errores JSON de `process_advisor_decision` (`map_rpc_error_payload`) y ampliación de `P0001 -> 409 AVAILABILITY_CONFLICT` para estados inválidos/consumidos/cancelados/reemplazados de V2.7.
  - `api/schemas.py`, `api/routers/requests.py` y `api/routers/approvals.py`: alta de `POST /api/v1/requests/draft` (`create_draft_service_request`) y `POST /api/v1/approvals/decision` (`process_advisor_decision` con aislamiento de sucursal e identidad verificada).
  - `api/routers/availability.py` y `api/routers/appointments.py`: validación obligatoria de `request_id` en `POST /api/v1/availability/holds` tras autenticar, y actualización de `POST /api/v1/appointments` a `confirm_appointment_from_slot(p_request_id, p_approval_event_id, p_hold_token, p_idempotency_key)` sin `confirmation_code` enviado por cliente y con `200 OK` en `idempotent_replay=true`.
  - `tests/api/test_availability_api.py` y `tests/api/test_chatbot_availability_integration.py`: eliminación de `INSERT`/`PATCH`/`DELETE` directos por PostgREST (reemplazados por `POST /api/v1/requests/draft` y fixtures/limpieza locales V2.7), cubriendo el flujo `draft -> hold -> authorize -> confirm` y cancelación transaccional de outbox (`HOLD_EXPIRED`).
- **Qué se probó y resultado real:**
  - `node_modules/.bin/supabase db reset --local && node_modules/.bin/supabase test db --local`: **312/312 PASS** (`8/8` archivos `pgTAP`, migraciones `001`–`016`).
  - `.venv/bin/python -m pytest -v tests/api/`: **20/20 PASSED** (`15/15` en `test_availability_api.py` + `5/5` en `test_chatbot_availability_integration.py`).
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **52/52 OK**.
  - `.venv/bin/python supabase/tests/concurrency/test_concurrency_v27.py`: **14/14 bloques PASS** (`0 deadlocks`, limpieza `0` residuos verificada).
  - Alcance pendiente documentado: actualizar `frontend/js/chat.js`, `n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json` y el flujo Telegram a la nueva firma de `/api/v1/appointments` (y `/requests/draft` + `/approvals/decision`), así como la integración de Slack y worker outbox con Codex.

### 2026-11-23 — Validación operativa del workflow de disponibilidad en n8n local (`test/n8n-availability-bridge-validation`, TAREAS 8.7.48 y 8.7.48-B)

- **Qué cambió:**
  - Se importó `n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json` en n8n `2.47.5` (`sVZ32jQP5pCTSlSF`, **`active: false`**) con credencial `httpHeaderAuth` local (`FastAPI Availability Internal Key`, header `X-API-Key`).
  - Se corrigieron los nodos `Formatear Respuesta Hold` y `Formatear Respuesta Cita` para propagar códigos HTTP de error desde `res.error` en `httpRequest` v4.2.
  - Se documentaron resultados, ejecuciones (`#266`, `#267`, `#269`, `#270`) y capturas (`cap-35` a `cap-38`) en `docs/testing/n8n-availability-bridge-validation.md`.
- **Qué se probó y resultado real:**
  - `POST /webhook-test/v1/mazda-posventa/availability-hold`: creación real (`#266`: `HTTP 201`, `1` fila en `slot_holds`), reintento idempotente (`#267`: `HTTP 201`, mismo `hold_id`, `1` fila) y rechazo real sin capacidad (`#269`: **`HTTP 409`**, `0` filas creadas).
  - `POST /webhook-test/v1/mazda-posventa/appointment-confirm` con hold inexistente (`#270`): **`HTTP 409`**, `0` citas creadas.
  - **Aprobación humana integrada:** permanece **pendiente / incompatible sin ajuste** entre `process_advisor_decision` (`009`, reserva directa en `appointments` sin `held_count`/`hold_token`) y `confirm_appointment_from_slot` (`011`, conversión de hold).
  - Regresión `npx supabase test db`: **199/199 PASS** (previo `pytest`: **20/20 PASS**, `unittest`: **45/45 OK**).

### 2026-11-23 — Integración del Chatbot Web con `/api/v1` (`feature/chatbot-availability-integration`, TAREA 8.7.46)

- **Qué cambió:**
  - Se amplió `scripts/dev_panel_server.py` con lista blanca cerrada para `GET` públicos de `/api/v1/branches`, `/services`, `/availability` hacia FastAPI local y `POST` fijos `/api/v1/availability/holds` y `/api/v1/appointments` hacia n8n local.
  - Se creó el workflow sanitizado `n8n/workflows/mazda-posventa-availability-bridge-dev-sanitized.json` (`active: false`, credencial `X-API-Key` únicamente en n8n).
  - Se actualizó `frontend/chat.html`, `frontend/css/chat.css` y `frontend/js/chat.js` para consultar sucursales, servicios y disponibilidad real, crear holds temporales idempotentes y distinguir apartado, pendiente de aprobación y cita confirmada.
  - Se documentó en `docs/arquitectura/chatbot-disponibilidad-integracion.md` y se agregó la suite `tests/api/test_chatbot_availability_integration.py`.
- **Qué se probó y resultado real:**
  - `.venv/bin/python -m pytest -v tests/api/test_chatbot_availability_integration.py tests/api/test_availability_api.py`: **20/20 PASSED**.
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **45/45 OK**.
  - `npx supabase test db`: **199/199 PASS**.

### 2026-11-23 — Consolidación local de ramas (`integration/mazda-posventa-unified`, TAREA 8.7.47)

- **Qué cambió:**
  - Se creó `integration/mazda-posventa-unified` desde `main` (`917f45c`), integrando `feat/n8n-request-persistence` (`ac68f40`) y `feature/branch-availability-model` (`0d66443`) sin modificar `main` ni las ramas originales.
  - Se renumeraron las migraciones de disponibilidad a `20261123001100_branch_availability_model.sql` y `20261123001200_branch_availability_rls_and_grants.sql` y se ajustaron los fixtures de `branch_availability_model.test.sql` y `tests/api/test_availability_api.py` para incluir `customers.phone` E.164 (`NOT NULL` desde `007`).
  - Se documentó la consolidación en `docs/arquitectura/integracion-ramas.md`.
- **Qué se probó y resultado real:**
  - `npx supabase db reset`: **PASS** (`001`–`012` + seeds `02`–`03`).
  - `npx supabase test db`: **199/199 PASS** (`Files=7`).
  - `.venv/bin/python -m pytest -v tests/api/test_availability_api.py`: **15/15 PASS**.
  - `.venv/bin/python -m unittest discover -s python -p "test_*.py" -v`: **45/45 OK**.

### 2026-11-23 — API REST `/api/v1` de disponibilidad por sucursal (`feature/branch-availability-model`, TAREA 8.7.45)

- **Qué cambió:**
  - Se implementó la API REST con FastAPI bajo `/api/v1` en `api/` (`main.py`, `config.py`, `schemas.py`, `supabase_client.py`, `auth.py`, `rate_limit.py`, `routers/` y `jobs/expire_holds.py`).
  - Se agregaron `requirements.txt`, `.env.example`, la suite de integración `tests/api/test_availability_api.py` y la documentación `docs/arquitectura/api-disponibilidad-v1.md`.
- **Qué se probó y resultado real:**
  - `.venv/bin/python -m pytest -v tests/api/test_availability_api.py`: **15/15 PASS** contra Supabase local real.
  - `npx supabase test db`: **74/74 aserciones aprobadas**.

### 2026-11-23 — Modelo de datos para disponibilidad por sucursal (`feature/branch-availability-model`, TAREA 8.7.44)

- **Qué cambió:**
  - Se crearon las migraciones aditivas de disponibilidad por sucursal (renumeradas en la consolidación a `20261123001100_branch_availability_model.sql` y `20261123001200_branch_availability_rls_and_grants.sql`), el seed `supabase/seed/03-servicios-excepciones-disponibilidad-sinteticos.sql`, la suite `branch_availability_model.test.sql` y `docs/arquitectura/modelo-disponibilidad-sucursal.md`.

### 2026-11-22 — Modelo temporal persona–vehículo, historial permanente y endurecimiento (`feat/n8n-request-persistence`)

- Se implementaron las migraciones aditivas `20261122000500_vehicle_customer_relationships.sql` y `20261122000600_vehicle_relationships_hardening.sql` (sin modificar `001`–`004` ni ejecutar migraciones remotas): tabla `vehicle_customer_relationships`, campo opcional `service_requests.vehicle_brought_by_customer_id`, backfill conservador `legacy_association`, índices únicos parciales `M-01` (`uq_vcr_active_vehicle_customer_type`) y `M-02` (`uq_vcr_one_primary_contact_per_vehicle`) y política RLS endurecida `L-01`.
- Se actualizaron `n8n/schemas/assistant-request.schema.json`, `assistant-response.schema.json` y `python/assistant_rules.py` con paridad de validación (`L-02`) y compatibilidad retroactiva.
- Se agregaron `python/vehicle_relationships.py`, `python/test_vehicle_relationships.py`, `tests/fixtures/vehicle_relationships_cases.json` y suites `pgTAP` (`vehicle_customer_relationships.test.sql` y `vehicle_relationships_hardening.test.sql`).
- Pruebas locales: Python `unittest` **`26/26 PASS`** (`0.019s`) y `pgTAP` local **`73/73 PASS`** (`3` archivos); Supabase remoto permanece `BLOCKED`.
- Documentación y reportes QA generados en `docs/arquitectura/n8n-request-persistence-model.md`, `docs/arquitectura/n8n-request-persistence-workflow.md`, `docs/arquitectura/n8n-integration-contract-v1.md` (con decisiones DEV local, sub-workflows, matriz de estados y tabla de decisiones cerradas), `evidence/qa/vehicle-relationships-test-report.md`, `evidence/qa/vehicle-relationships-code-review.md`, `evidence/qa/vehicle-relationships-hardening-report.md` y `evidence/qa/n8n-request-persistence-report.md`.
- **Bootstrap local de asesor sintético (`TAREA 8.2.1`, `2026-11-22`):** creado e implementado [`supabase/scripts/bootstrap_local_advisor.py`](../supabase/scripts/bootstrap_local_advisor.py) (con plantilla `.env.local-advisor.example` y guía [`docs/arquitectura/local-advisor-bootstrap.md`](arquitectura/local-advisor-bootstrap.md)). Ejecutado de forma idempotente contra Supabase local: creó `asesor.local.syn064@example.invalid` (`user_id=7ceeab30-7f97-41ff-b1de-fed29636fba0`) y su perfil `advisor` activo en `public.advisor_profiles` vinculado a `SYN-064`, y validó la emisión de JWT local mediante `/auth/v1/token?grant_type=password` (sin exponer secretos).
- **Validación inicial de lectura local en `DpTKZWpjuEOapw1u` (`TAREA 8.2.2`, `2026-11-22`):** la credencial `Supabase Local Advisor ReadOnly Auth` (`id: 5H8KD9gu4jcLnI2i`, `httpCustomAuth`) ya existe en n8n, pero la inspección del workflow `DpTKZWpjuEOapw1u` (`active: false`) confirmó que el nodo `Consultar Supabase REST (GET)` sigue vinculado a la credencial remota anterior `Supabase Advisor ReadOnly Auth` (`id: CrS13gCDuYhQQVnj`). La prueba manual de `dealers` para `SYN-064` (`executionId: "103"`, `correlation_id: "RO-04-SYN064"`, `GET http://supabase_kong_mazda-posventa-agent:8000/rest/v1/dealers?select=id%2Ccode%2Cname%2Cstate%2Ccity%2Ctimezone%2Cis_active&limit=5&code=eq.SYN-064`) devolvió HTTP `401` clasificado como `AUTH_UNAUTHORIZED` (`retryable: false`), sin escrituras ni fuga de secretos/PII; la prueba de `availability_slots` (`SYN-064`) quedó `BLOCKED` por la misma vinculación pendiente. Todos los workflows (`DpTKZWpjuEOapw1u`, `ebP8p6MfX7NmVlef`, `0Vb7ADxHr6UglI59`) permanecen intactos e inactivos (`active: false`).
- **Reejecución de lectura local autenticada (`TAREA 8.2.3`, `2026-11-22`):** tras asignar manualmente en n8n UI `Supabase Local Advisor ReadOnly Auth` (`5H8KD9gu4jcLnI2i`) al nodo `Consultar Supabase REST (GET)` de `DpTKZWpjuEOapw1u` (`active: false`) y restaurar `Supabase Local Service Role Auth` (`ptA9f6FyAcRt9hpa`) en `ebP8p6MfX7NmVlef` (`active: false`), la ejecución manual de `dealers` para `SYN-064` (`executionId: "104"`, `99 ms`) devolvió **HTTP `200 OK`** (`ok: true`, `mode: "readonly_get"`, `correlation_id: "RO-04-SYN064"`, `row_count: 1`, `empty_result: false`) coincidiendo exactamente con `public.dealers` en Supabase local (`id=4c1c0239-3a94-4602-bb81-6b733e78037a`, `SYN-064`, `Querétaro` / `Santiago de Querétaro`, `America/Mexico_City`, `is_active: true`), sin exponer JWT, `apikey` ni PII.
- **Prueba de disponibilidad `availability_slots` (`TAREA 8.2.4`, `2026-11-22`):** se cambió temporalmente `Parametros Consulta Manual` (`resource = "availability_slots"`, `dealer_code = "SYN-064"`, `limit = 5`) en `DpTKZWpjuEOapw1u`, se ejecutó manualmente (`executionId: "105"`, `77 ms`) obteniendo **HTTP `200 OK`** (`ok: true`, `mode: "readonly_get"`, `correlation_id: "RO-04-SYN064"`, `row_count: 5`, `empty_result: false`) con los 5 slots activos de `SYN-064` (`dealer_id=4c1c0239-3a94-4602-bb81-6b733e78037a`) coincidentes con `public.availability_slots` en Supabase local y sin fuga de JWT/PII. Posteriormente se restauró `Parametros Consulta Manual` a `resource = "dealers"` y se confirmó `DpTKZWpjuEOapw1u` guardado e inactivo (`active: false`).
- **Cierre de aislamiento por agencia y normalización V1 en `DpTKZWpjuEOapw1u` (`TAREA 8.2.5`, `2026-11-22`):** se actualizó `DpTKZWpjuEOapw1u` (`16` nodos, `active: false`) para exigir `dealer_code` obligatorio (`^SYN-[0-9]{3}$`), resolver `dealer_code` → `dealers.id` vía `Resolver Dealer ID (GET)` (`5H8KD9gu4jcLnI2i`), aplicar explícitamente `dealer_id=eq.<uuid>` en `availability_slots` y `dealer_business_hours` (`Preparar Consulta Por Dealer ID` + `If Short-Circuit Vacio` cuando la agencia no es visible bajo RLS) y normalizar todas las ramas terminales (`Resultado Consulta OK`, `Resultado Error Validacion`, `Resultado Error HTTP`) al esquema V1 (`contract_version`, `correlation_id`, `ok`, `outcome`, `http_status`, `mode`, `error_code`, `retryable`, `next_action`, `response`, `error`). Pruebas de regresión ejecutadas y validadas contra PostgreSQL local sin fuga de secretos/PII:
  - `executionId: "106"`: `dealers` `SYN-064` → `200 read_ok` (`row_count: 1`, `applied_filter: "code=eq.SYN-064"`).
  - `executionId: "107"`: `availability_slots` `SYN-064` → `200 read_ok` (`row_count: 5`, `resolved_dealer_id: "4c1c0239-3a94-4602-bb81-6b733e78037a"`, `applied_filter: "dealer_id=eq.4c1c0239-3a94-4602-bb81-6b733e78037a"`).
  - `executionId: "108"`: `availability_slots` `SYN-065` (otra agencia bajo sesión `SYN-064`) → `200 read_empty` (`row_count: 0`, `empty_result: true`, short-circuit en lookup RLS sin consultar `availability_slots`).
  - `executionId: "109"`: entrada inválida (`dealer_code: "INVALIDO"`) → `400 validation_error` (`error_code: "VALIDATION_ERROR"`, `next_action: "ask_customer_clarification"`).
  - `Parametros Consulta Manual` restaurado a `dealers` + `SYN-064`; workflow guardado e inactivo (`active: false`).
- **Exportación sanitizada y prueba final `dealer_business_hours` (`TAREA 8.2.6`, `2026-11-22`):**
  - Se probó `dealer_business_hours` para `SYN-064` (`limit: 5`) en `DpTKZWpjuEOapw1u` (`executionId: "110"`, `116 ms`, `GET` local con `5H8KD9gu4jcLnI2i`), resolviendo `dealer_id=4c1c0239-3a94-4602-bb81-6b733e78037a` y devolviendo **HTTP `200 OK`** (`outcome: "read_ok"`, `row_count: 5`, `applied_filter: "dealer_id=eq.4c1c0239-3a94-4602-bb81-6b733e78037a"`), coincidiendo exactamente con `public.dealer_business_hours` en PostgreSQL local (`weekday` `0`–`4`, `valid_from: 2026-11-23`). Posteriormente se restauró `Parametros Consulta Manual` a `dealers` (`SYN-064`).
  - Se exportó y validó el workflow actualizado (`16` nodos, `18` conexiones, `active: false`, sin credenciales, IDs privados ni URLs remotas) en [`n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json`](../n8n/workflows/mazda-posventa-supabase-readonly-dev-sanitized.json).
- **Integración de lectura ReadOnly en Orquestador DEV (`TAREA 8.3.1`, `2026-11-22`):** se conectó `0Vb7ADxHr6UglI59` (`Mazda Posventa Agent - Orchestrator DEV`, `18` nodos, `active: false`) con `DpTKZWpjuEOapw1u` mediante `Execute Sub-workflow` (`Ejecutar ReadOnly Subworkflow`, `onError: continueErrorOutput`), agregando `If Requiere Lectura ReadOnly`, `Preparar Envelope ReadOnly` e `Integrar Respuesta ReadOnly V1` y ampliando `Validar Contrato y Guardia Previa` para admitir `contract_version`, `operation` (`read_availability`, `read_dealer_info`), `resource` y `limit` sin alterar el flujo de simulación cuando no se solicita lectura. Pruebas ejecutadas (todas con `request_persisted: false` y workflows `active: false`):
  - `executionId: "111"` (hija `112`): `read_availability` `SYN-064` (`limit: 3`) → `200 read_ok` (`row_count: 3`, `applied_filter: "dealer_id=eq.4c1c0239-3a94-4602-bb81-6b733e78037a"`, `correlation_id: "orch_ro_syn064_01"`).
  - `executionId: "113"` (hija `114`): `read_availability` `SYN-065` bajo sesión `SYN-064` → `200 read_empty` (`row_count: 0`, `empty_result: true`).
  - `executionId: "115"`: `dealer_code: "INVALIDO"` → `400 VALIDATION_ERROR` en guardia previa del Orquestador.
  - `executionId: "116"`: simulación sin `operation` → rama `false` a `Responder Cliente` (`simulation_only: true`, intacta).
  - `executionId: "117"` (hija `118`): `read_availability` sin `dealer_code` → `400 validation_error` propagado desde `DpTKZWpjuEOapw1u` (`next_action: "ask_customer_clarification"`).
  - Exportación sanitizada actualizada en [`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`](../n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json) (`18` nodos, `24` conexiones, `active: false`). Persistencia (`ebP8p6MfX7NmVlef`) aún no conectada.
- **Integración de Persistencia DEV en Orquestador (`TAREA 8.3.2`, `2026-11-22`):** se conectó `0Vb7ADxHr6UglI59` (`23` nodos, `active: false`) con `ebP8p6MfX7NmVlef` (`active: false`) mediante `Execute Sub-workflow` (`Ejecutar Persistencia Subworkflow`, `onError: continueErrorOutput`), agregando `If Requiere Persistencia`, `Preparar Envelope Persistencia` (guardia previa de completitud), `If Guardia Persistencia OK` e `Integrar Respuesta Persistencia V1` (control estricto de estados `confirmed` / `pending_human_review` / `rejected` y `notify_customer_confirmation: false` en replays). El Orquestador no posee `service_role`. Pruebas controladas contra Supabase local (verificado `0` duplicados en `public.service_requests`):
  - `119` (`120`): preventiva `SYN-064` → `201 confirmed` (`REQ-SYN-72B3CF05CF`, `notify_customer_confirmation: true`).
  - `127` (`128`): replay idempotente → `200 confirmed` (`REQ-SYN-72B3CF05CF`, `idempotent_replay: true`, `notify_customer_confirmation: false`).
  - `129` (`130`): conflicto de payload con misma clave → `409 conflict` (`IDEMPOTENCY_CONFLICT`, `request_persisted: false`).
  - `121` (`122`): correctiva `SYN-064` → `201 pending_human_review` (`internal_status: "pending_parts_verification"`, `REQ-SYN-ADD269C988`, `requires_human_approval: true`, `notify_customer_confirmation: false`).
  - `123` (`124`): sin aviso de privacidad → `422 validation_error` (`PRIVACY_NOTICE_REQUIRED`, `request_persisted: false`).
  - `125` (`126`): concesionaria inexistente `SYN-999` → `404 resource_not_found` (`RESOURCE_NOT_FOUND`, `request_persisted: false`).
  - `131`: entrada incompleta (`vehicle.odometer_km` faltante) → `400 validation_error` bloqueado por guardia del Orquestador sin invocar `ebP8p6MfX7NmVlef`.
  - `132`: simulación sin `operation` → `200 ok` (`simulation_only: true`, `request_persisted: false`).
  - Nota: `pending_approval` no se crea directamente desde la RPC `007` (solo inserta `confirmed` o `pending_parts_verification`), aunque el mapeo en `Integrar Respuesta Persistencia V1` sí lo contempla; error de credencial/indisponibilidad no se forzó para no alterar credenciales compartidas. Todos los workflows permanecen inactivos (`active: false`).
- **Auditoría funcional de confirmación y pre-commit (`TAREA 8.3.3`, `2026-11-22`) — `NO APTO PARA COMMIT`:**
  - **Hallazgo bloqueante (falsa confirmación de cita):** la inspección de `supabase/migrations/20261122000700_create_service_request_rpc.sql` y PostgreSQL local confirmó que `create_service_request` inserta únicamente en `public.service_requests` (y `approval_events`), **no** crea registros en `public.appointments` (`total_appointments = 0`) ni reserva `availability_slots.reserved_count`. Sin embargo, la RPC asigna `status = 'confirmed'` / `visible_status_es = 'Cita confirmada'` en solicitudes preventivas y el nodo `Integrar Respuesta Persistencia V1` de `0Vb7ADxHr6UglI59` confía en `internal_status === 'confirmed'`, emitiendo `"Tu cita preventiva quedo confirmada con el folio ..."` y `notify_customer_confirmation: true`.
  - **Estados y seguridad:** `pending_parts_verification`, `parts_unavailable`, `pending_approval`, `rejected` y `cancelled` no generan confirmación en el Orquestador (`pending_approval` no es producible directamente por la RPC `007`). Idempotencia sin duplicados (`0` filas extra en `service_requests`), aislamiento de `service_role` y exportación sanitizada (`23` nodos, `32` conexiones, `active: false`, `git diff --check` limpio) verificados. Commit detenido hasta alinear la semántica de confirmación en el Orquestador (y/o reservar `appointments` reales).
- **Corrección semántica de confirmación (`TAREA 8.3.4`, `2026-11-22`) — `APTO PARA COMMIT`:** se actualizó `Integrar Respuesta Persistencia V1` en `0Vb7ADxHr6UglI59` (`active: false`) y su exportación sanitizada [`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`](../n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json) para exigir evidencia verificable en `appointments` (`appointment_id` y `confirmation_code`) antes de emitir `outcome: "confirmed"` y `notify_customer_confirmation: true`. Cuando `internal_status === "confirmed"` sin cita en `appointments`, ahora devuelve `outcome: "request_registered"`, `visible_status_es: "Solicitud registrada"`, `appointment_confirmed: false`, `notify_customer_confirmation: false` y mensaje explícito de que aún no hay horario reservado ni cita confirmada. Validado en `exec 133` (replay `200`, `REQ-SYN-72B3CF05CF`), `exec 135` (nueva preventiva `201`, `REQ-SYN-A0B4C00141`) y `exec 137` (correctiva `200`, `pending_human_review`, `REQ-SYN-ADD269C988`).
- **Endurecimiento de evidencia de cita y regresión final (`TAREA 8.3.5`, `2026-11-22`) — `APTO PARA COMMIT`:** `Integrar Respuesta Persistencia V1` (`0Vb7ADxHr6UglI59`, `23` nodos, `active: false`) exige ahora simultáneamente 5 condiciones (`appointment_id` UUID válido, `slot_id` UUID válido, `confirmation_code` no vacío, `appointment_status === "confirmed"` y `confirmed_at` ISO válido) para emitir `outcome: "confirmed"` y `notify_customer_confirmation: !idempotent_replay`. Regresión completa de 8 casos ejecutada contra Supabase local (`exec 139`, `141`, `143`, `145`, `147`, `149`, `151`, `152`), exportación sanitizada verificada (`23` nodos, `32` conexiones, `active: false`, sin secretos/credenciales/URLs remotas) y `git diff --check` limpio.
- **Prueba controlada de evidencia incompleta de cita (`TAREA 8.3.6`, `2026-11-22`) — `APTO PARA COMMIT`:** ejecutada evaluación determinista directa del código exacto de `Integrar Respuesta Persistencia V1` (`n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json`, sin escrituras en Supabase ni notificaciones reales) sobre los 5 casos obligatorios (`ALL_5_ASSERTIONS_PASSED`): sin `slot_id`, con `appointment_status = "pending"`, sin `confirmed_at` y con `confirmed_at` inválido devolvieron todos `outcome: "request_registered"`, `visible_status_es: "Solicitud registrada"`, `appointment_confirmed: false` y `notify_customer_confirmation: false`; únicamente con los 5 campos válidos simultáneos devolvió `outcome: "confirmed"`, `appointment_confirmed: true` y `notify_customer_confirmation: true`.
- **Commit local de integración del Orquestador (`TAREA 8.3.7`, `2026-11-22`):** creado commit `116f542d4614a6d1ec940e1fe3c74f57d4ba4ebf` (`feat: integrate orchestrator readonly and persistence workflows`) en `feat/n8n-request-persistence` con los 5 archivos auditados; todos los workflows permanecen inactivos (`active: false`).
- **Análisis y diseño técnico de aprobación humana (`TAREA 8.4.1`, `2026-11-22`):** documentado el diseño completo de la etapa 8.4 en [`docs/arquitectura/human-approval-design.md`](arquitectura/human-approval-design.md) (flujo funcional, diagramas de arquitectura y secuencia, máquina de 8 estados, matriz de decisiones y autorizaciones, diseño atómico de reserva en `appointments`/`availability_slots` con `FOR UPDATE` e idempotencia, roles/RLS, comparación de canales eligiendo interfaz web autenticada + Slack auxiliar sin PII, diseño del workflow `02`, matriz de 12 pruebas futuras y alineación con rúbrica U3 T3.4). Sin cambios en workflows, migraciones ni credenciales.
- **Implementación de RPC transaccional `process_advisor_decision` (`TAREA 8.4.2`, `2026-11-22`):**
  - Creada migración `008` ([`20261122000800_approval_states_and_events_extension.sql`](../supabase/migrations/20261122000800_approval_states_and_events_extension.sql)) agregando `awaiting_customer_info` y `expired` en `service_requests.status` / `approval_events`, acciones `approve`, `request_more_info`, `mark_parts_unavailable`, `mark_parts_available`, `escalate_safety`, `expire`, y columnas/índice único parcial `uq_approval_events_request_idem` para idempotencia de decisiones.
  - Creada migración `009` ([`20261122000900_process_advisor_decision_rpc.sql`](../supabase/migrations/20261122000900_process_advisor_decision_rpc.sql)) con `public.process_advisor_decision(p_payload jsonb)` (`SECURITY DEFINER`, `SET search_path = ''`, ejecutable solo por `authenticated`, revocada para `public`, `anon` y `service_role`). Autentica vía `auth.uid()`, valida `advisor_profiles` (`is_active`, `dealer_id`, `role`), bloquea `service_requests`, `appointments` y `availability_slots` con `FOR UPDATE`, exige rol `admin` para cerrar alertas críticas (`is_safety_critical = true`) y ejecuta la reserva atómica en `appointments` + `reserved_count + 1` + `approval_events`.
  - Validado con `npx supabase db reset --local`, `npx supabase test db --local` (`Files=5, Tests=121, Result: PASS`, incluyendo `28` aserciones en [`process_advisor_decision_rpc.test.sql`](../supabase/tests/database/process_advisor_decision_rpc.test.sql)) y prueba HTTP concurrente con 2 JWT reales simultáneos (`[200, 409]`, `reserved_count: 1`, `appointments: 1`). Sin cambios en workflows n8n ni operaciones remotas.
- **Correcciones de RPC y ampliación de pruebas (`TAREA 8.4.4`, `2026-11-22`) — `APTO PARA REVISIÓN`:** atendidos los 3 hallazgos medios de la auditoría `8.4.3` sobre `008` y `009`: (1) acción `resume_after_info` controlada por asesor autenticado para reanudar `awaiting_customer_info` → `pending_approval` / `pending_parts_verification` sin crear citas (sin autenticación de cliente aún en canales públicos), (2) verificación de `actor_user_id = auth.uid()` en replay idempotente (`409 IDEMPOTENCY_CONFLICT` si otro asesor usa la misma clave), y (3) `reject` permitido sobre `confirmed` sin cita activa (`409 ALREADY_BOOKED` si ya hay cita). Validado con `npx supabase db reset --local` y `npx supabase test db --local`: **`Files=5, Tests=136, Result: PASS`** (`43` pruebas en `process_advisor_decision_rpc.test.sql`). Sin cambios en workflows n8n, credenciales ni commit.
- **Cierre de observaciones menores de pruebas (`TAREA 8.4.6`, `2026-11-22`) — `APTO`:** completadas sin modificar la RPC `process_advisor_decision` ni permisos: aserciones SQL post-error (`status`, `approval_events`, `appointments`, `reserved_count`) para `tests 29 y 34–40` y prueba de `resume_after_info` en solicitud `corrective` + `is_safety_critical = true` (`awaiting_customer_info` → `pending_parts_verification`, conservando `is_safety_critical = true`, `0` citas y evento auditado). Validado con `npx supabase db reset --local` y `npx supabase test db --local`: **`Files=5, Tests=141, Result: PASS`** (`48` pruebas en `process_advisor_decision_rpc.test.sql`).
- **Fortalecimiento transaccional antes/después en pruebas (`TAREA 8.4.8`, `2026-11-22`):** reemplazadas las verificaciones agregadas por snapshots `pg_temp.snap_check` inmediatamente antes y después de cada una de las 6 operaciones fallidas de `f888...` (`STATE_CONFLICT`, `SLOT_NOT_FOUND` y 4× `OBSERVATIONS_REQUIRED` verificando `status`, `approval_events`, `appointments`, `eeeeeee4.reserved_count` y `eeeeeee5.reserved_count`) y del conflicto entre asesores en `f111...` (verificando `status`, conteo total de eventos sin filtrar por clave, evento original `pgtap_idem_13`, cita existente y `eeeeeee1.reserved_count`). Validado con `npx supabase db reset --local` y `npx supabase test db --local`: **`Files=5, Tests=146, Result: PASS`** (`53` pruebas en `process_advisor_decision_rpc.test.sql`). Sin cambios en RPC, migraciones, workflows ni credenciales.
- **Auditoría del workflow 02 de aprobaciones humanas (`TAREA 8.5.1`, `2026-11-22`):** inspeccionado [`n8n/workflows/02-mazda-posventa-human-approval.json`](../n8n/workflows/02-mazda-posventa-human-approval.json) (`7` nodos, `active: false`, aún no importado en n8n local) frente a `public.process_advisor_decision(p_payload jsonb)` (`009`). Brechas identificadas: (1) no invoca `POST .../rest/v1/rpc/process_advisor_decision` con `{"p_payload": ...}`, (2) lista de acciones y obligatoriedad de `observations` desalineadas con `009`, (3) falta `correlation_id`, lista blanca estricta y propagación de `slot_id`/`reason`/`expected_status`, (4) falta credencial local `apikey` (`ANON_KEY` sin `service_role`) + propagación segura del `Bearer <JWT>` del asesor sin exponer el token en salidas, y (5) falta manejo estructurado de códigos `400`/`401`/`403`/`404`/`409`/`422`/`429`/`5xx` y `sanitized_log`. Sin cambios en workflows, RPC ni credenciales.

### 2026-11-21 — Incorporación de `Mazda Posventa Agent - Orchestrator DEV` saneado y pruebas controladas en n8n 2.47.5

- Se incorporó `n8n/workflows/mazda-posventa-orchestrator-dev-sanitized.json` (14 nodos, 18 conexiones, `active: false`, sin credenciales, sin `webhookId`, sin secretos ni IDs de instancia).
- Se documentaron los 14 nodos, guardias de seguridad (incluyendo `frenar`/`frenado`), idempotencia simulada, clasificación simulada y manejo de errores en `docs/arquitectura/n8n-assistant-architecture.md`.
- Se documentó la matriz de pruebas controladas en n8n 2.47.5 (`executionId` `61`–`73`: `TC-01` a `TC-08b`, `TC-07a` repetido en `72` y `TC-07c` en `73`) en `docs/testing/n8n-test-cases-and-traceability.md`, diferenciando explícitamente simulaciones DEV de integraciones reales pendientes.
- Persistencia real en Supabase, reserva real de citas, notificación real a asesores y ejecución HTTP real de Gemini continúan pendientes.

### 2026-11-21 — Núcleo de orquestación n8n, contratos, prompts V1/V2 y suite Python (`feat/n8n-assistant-core`)

- Se definieron 4 esquemas JSON de contratos en `n8n/schemas/` (entrada, salida, aprobación humana y salida estricta de Gemini).
- Se crearon fixtures sintéticos en `tests/fixtures/` (concesionarias/horarios simulados, catálogo preventivo y casos de prueba).
- Se versionaron prompts de sistema V1 y V2 en `n8n/prompts/`.
- Se crearon 3 workflows exportables para n8n 2.47.5 sin credenciales ni secretos: Orquestador V1, Orquestador V2 y Aprobación Humana desacoplada.
- Se implementó `python/assistant_rules.py`, `python/test_assistant_core.py` y `python/generate_test_evidence.py` con biblioteca estándar de Python; ejecución real: `13/13 PASS` (`TC-01` a `TC-10` + 3 validaciones técnicas) con evidencia en `evidence/qa/n8n-local-test-report.md` y `evidence/qa/n8n-local-test-report.json`.
- Se documentó la arquitectura, configuración local en n8n y matriz de trazabilidad en `docs/arquitectura/n8n-assistant-architecture.md` y `docs/testing/n8n-test-cases-and-traceability.md`.
- No se realizaron cambios, migraciones ni escrituras en Supabase remoto. Las pruebas vivas en n8n + Gemini permanecen `BLOCKED` hasta configurar credenciales manuales.

### 2026-11-20 — QA automatizada de aislamiento Supabase

- Se implementó `tests/qa/run_qa_isolation.mjs` utilizando `fetch` nativo de Node.js.
- Se ejecutaron sesiones independientes para `anon`, asesor SYN-064 y asesor SYN-065.
- La configuración se carga desde `.env.qa.local` sin imprimir secretos.
- Resultado: 15 PASS, 0 FAIL y 3 BLOCKED.
- Las pruebas de escritura remota permanecieron bloqueadas por `QA_READ_ONLY=true`.
- Se generaron reportes Markdown y JSON en `evidence/qa/`.

### 2026-11-22 — TAREA 8.5.2: Integración y pruebas locales de Workflow 02 (`02 - Mazda Posventa - Aprobacion Humana`)

- Se actualizó [`n8n/workflows/02-mazda-posventa-human-approval.json`](../n8n/workflows/02-mazda-posventa-human-approval.json) (`12` nodos, `11` conexiones, `active: false`, export sanitizado sin credenciales, tokens ni URLs remotas) y se importó en n8n local (`SHoMcRAQzd7H16ZX`, `active: false`).
- Autenticación y seguridad: separación estricta entre `apikey` (credencial local `Supabase Local Anon Key Auth` en `httpHeaderAuth`, sin `service_role`) y `Authorization: Bearer <JWT>` dinámico validado contra `GET http://supabase_kong_mazda-posventa-agent:8000/auth/v1/user`, invocando `POST http://supabase_kong_mazda-posventa-agent:8000/rest/v1/rpc/process_advisor_decision` con `{"p_payload": ...}`.
- Lista blanca estricta de entrada (`contract_version`, `request_id`, `action`, `observations`, `reason`, `idempotency_key`, `correlation_id`, `slot_id`, `expected_status`), rechazo de campos prohibidos (`actor_user_id`, `advisor_id`, `dealer_id`, `role`, `approved_by`, `safety_alert`, `is_safety_critical`) y acciones fuera de contrato (`cancel`, `complete`).
- Pruebas ejecutadas en modo `manual` sobre `SHoMcRAQzd7H16ZX` (`active: false`) contra Supabase local:
  - **Validación y auth negativa (`exec 153`–`159`)**: JWT ausente (`401 AUTH_REQUIRED`), JWT inválido (`401 AUTH_INVALID_OR_EXPIRED`), campos prohibidos `actor_user_id` y `safety_alert` (`400 VALIDATION_ERROR`), acción `cancel` (`400 VALIDATION_ERROR`), `correlation_id` inválido (`400 VALIDATION_ERROR`), `observations` ausente en `request_more_info` (`422 OBSERVATIONS_REQUIRED`) — **7/7 PASS**.
  - **JWT reales sintéticos, autorización, criticidad e idempotencia (`exec 169`–`177`)**: usuario sin perfil (`403 ADVISOR_PROFILE_NOT_FOUND`), asesor inactivo (`403 ADVISOR_INACTIVE_OR_UNAUTHORIZED`), otro concesionario `SYN-065` (`403 DEALER_MISMATCH`), `advisor` en `is_safety_critical = true` (`403 ADMIN_REQUIRED_FOR_SAFETY_ALERT`), conflicto de estado (`409 INVALID_STATE_TRANSITION`), `approve` válido con `slot_id` (`200 confirmed`, `appointment_confirmed: true`, `notify_customer_confirmation: true`), replay idempotente (`200 confirmed`, `idempotent_replay: true`, `notify_customer_confirmation: false`), conflicto de idempotencia (`409 IDEMPOTENCY_CONFLICT`), `admin` en `is_safety_critical = true` (`200 confirmed`, `appointment_confirmed: true`, `notify_customer_confirmation: true`) — **9/9 PASS** (tras corregir `contract_version: "1.0"` en la invocación de prueba).
  - **Prueba `503` (`SERVICE_UNAVAILABLE`)**: no se detuvo Supabase local para evitar afectar el entorno compartido; el manejo de errores `5xx` y de red (`ECONNREFUSED`/`ETIMEDOUT`/`ENOTFOUND`) permanece implementado en `Clasificar Error HTTP Aprobacion`.
  - **Limpieza y sanitización**: datos y usuarios sintéticos temporales eliminados de Supabase local; `saveManualExecutions: false` restaurado en `SHoMcRAQzd7H16ZX`; `0` secretos o JWT filtrados en `response` ni `sanitized_log`.
- **Auditoría independiente (`TAREA 8.5.2.1`) — Dictamen `APTO CON OBSERVACIONES`**:
  - `0` hallazgos críticos o altos; paridad de contrato con migración `009`, separación `ANON_KEY` + JWT dinámico, ausencia de rutas sin autenticación hacia la RPC, `active: false` y políticas de guardado `"none"`/`false` verificadas en JSON e instancia `SHoMcRAQzd7H16ZX`.
  - Hallazgo medio: cobertura parcial en pruebas en vivo desde `02` para `404`, `429`, `500`, `503` y acciones secundarias (`reject`, `resume_after_info`, `mark_parts_*`, `escalate_safety`), aunque implementadas en `02` y probadas en `pgTAP` para la RPC.
  - Hallazgos bajos: `25` ejecuciones manuales históricas retenidas en SQLite local de n8n durante las pruebas previas, heurística por subcadena en `Clasificar Error HTTP Aprobacion` si `rawStatus === 0`, y validación regex de `correlation_id`/`idempotency_key` más estricta en el borde que en `009`.
- **Correcciones de validación e inventario de retención (`TAREA 8.5.2.2`):**
  - **B-02 (`Clasificar Error HTTP Aprobacion`)**: prioriza errores de transporte reconocibles (`ECONNREFUSED`, `ETIMEDOUT`, `ENOTFOUND`, `ECONNRESET`, `EHOSTUNREACH`, `EAI_AGAIN`, `ESOCKETTIMEDOUT`, `socket hang up`, `network error`, `timeout`) cuando `rawStatus === 0`, evitando reclasificar por dígitos engañosos (`401`/`403`/`404`/`429`) en el mensaje; conserva el mapeo HTTP cuando `rawStatus > 0`.
  - **B-03 (Contrato de caracteres V1)**: documentado explícitamente en [`docs/arquitectura/human-approval-design.md`](arquitectura/human-approval-design.md) (`correlation_id` `[a-zA-Z0-9_-]{8,64}`, `idempotency_key` `[a-zA-Z0-9_:-]{8,128}`) en la capa de entrada sin modificar la migración `009`.
  - **Pruebas focalizadas (`Node.js` sobre código exacto del workflow)**: `24/24 PASS` (`6` casos de transporte/dígitos engañosos → `503`, `6` regresiones HTTP `401`/`403`/`404`/`429`/`500`/`503`, `3` pares válidos, `9` inválidos → `400 VALIDATION_ERROR`).
  - **B-01 (Inventario sin borrado)**: inspeccionadas las `25` ejecuciones históricas (`153`–`177`) en modo solo lectura; propuesta de limpieza diferenciada lista para autorización posterior (`160`–`168` descartables sin evidencia útil; `153`–`159` y `169`–`177` ya documentadas).
- **QA de integración (`TAREA 8.5.2.3`) sobre `SHoMcRAQzd7H16ZX` (`active: false`, `saveManualExecutions: false`):**
  - **Acciones secundarias desde webhook (`5/5 PASS` verificados en BD local):** `resume_after_info` (`awaiting_customer_info` → `pending_approval`), `mark_parts_unavailable` (`pending_parts_verification` → `parts_unavailable`), `mark_parts_available` (`parts_unavailable` → `pending_approval`), `reject` (`pending_approval` → `rejected`) y `escalate_safety` (`pending_approval` → `pending_approval` con `is_safety_critical = true`, sin auto-aprobación). Resultado comprobado en `approval_events` (`5` eventos), `appointments` (`0` citas creadas) y `availability_slots.reserved_count = 0`.
  - **Errores HTTP desde webhook:** `404` (`RESOURCE_NOT_FOUND` y `SLOT_NOT_FOUND`, `exec 178`–`179`) ejecutados sin mutaciones en BD (con `saveManualExecutions: false`, n8n no retiene el cuerpo de respuesta en SQLite; mapeo `404` comprobado previamente en `Node.js` + `pgTAP`). Escenarios `429`, `500` y `503` en vivo quedaron **BLOCKED** por ausencia de mecanismo aislado sin alterar el entorno compartido (mapeo verificado en `Node.js` en `8.5.2.2`).
  - **Limpieza:** usuario temporal, token y registros `85230000-*` eliminados de Supabase local; ejecuciones `153`–`177` intactas.
- **Panel web del asesor v1 (`TAREA 8.6.1`, `frontend/`):**
  - Implementado frontend modular sin dependencias ni secretos (`frontend/index.html`, `frontend/css/styles.css`, `frontend/js/{config,auth,api,requests,validators,ui,main}.js`) y documentado en [`docs/arquitectura/panel-asesor-v1.md`](arquitectura/panel-asesor-v1.md).
  - Lectura bajo RLS vía Supabase REST local (corrigiendo desambiguación `customers!service_requests_customer_id_fkey` tras detectar `HTTP 300 / PGRST201` en navegador) debido a que `ReadOnly DEV` (`DpTKZWpjuEOapw1u`) usa `Execute Workflow Trigger` y solo expone `dealers`, `availability_slots` y `dealer_business_hours`.
  - Pruebas unitarias JS (`Node.js` sobre `validators.js`, `requests.js` y escaneo de `0` secretos en `frontend/`): **PASS**.
  - Pruebas en Chrome real (`http://127.0.0.1:4173/` contra Supabase Auth + REST local): **PASS** en renderizado inicial, rechazo de credenciales inválidas (`400`), acceso válido (`Asesor Panel T861` / `advisor · SYN-064`), carga de bandeja (`REQ-T861-001`, `REQ-T861-002`), filtro vacío, bloqueo por rol/estado en alerta crítica, validación de observaciones obligatorias, modal de confirmación irreversible, manejo controlado de error hacia Workflow `02` inactivo (`UPSTREAM_UNAVAILABLE`) y cierre de sesión.
  - Pendiente de prueba extremo-a-extremo en navegador: ejecución real de decisión `200` desde la UI (bloqueada mientras Workflow `02` permanezca `active: false` y sin CORS habilitado en n8n) y manejo visual de sesión expirada en vivo (implementado en `auth.js`/`api.js`, no forzado en navegador).
- **Auditoría de seguridad e integración (`TAREA 8.6.2`) y consolidación (`TAREA 8.6.3`):**
  - Dictamen `APTO CON OBSERVACIONES` (`0` hallazgos críticos/altos; RLS verificada en las `7` tablas y acceso `GET` sin JWT / con JWT inválido rechazado con `401`/`403`/0 filas).
  - Consolidado en commit local `f3151f97353c1f5767086c3cef387494975a0db5` (`feat: agregar panel asesor v1`) en `feat/n8n-request-persistence`.
  - Hallazgos pendientes registrados: `M-01` (CORS y activación controlada de Workflow `02` para pruebas desde navegador), `B-01` (reutilizar `idempotency_key` ante reintentos `503`), `B-02` (consultar `approval_events` por `request_id` en lugar de `limit=200` global) y `B-03` (`access_token` en `sessionStorage` propio de SPA sin BFF).
- **Mejoras de idempotencia e historial (`TAREA 8.6.4`, pendientes de commit sobre `f3151f9`):**
  - **B-01 resuelto (`validators.js` + `main.js`):** agregado `createRetryIdempotencyManager` con firma canónica por operación; reutiliza la misma `idempotency_key` tras HTTP `503`, timeout o error de red, y limpia el contexto en respuestas definitivas, cambio de solicitud o cierre de sesión.
  - **B-02 resuelto (`api.js` + `requests.js` + `ui.js` + `index.html`):** eliminada la consulta global `limit=200` de `approval_events`; agregada consulta bajo RLS por solicitud (`fetchRequestApprovalEvents` con `request_id=eq.<id>&order=created_at.desc,id.desc`), con estados explícitos de carga, vacío y error.
  - **Paginación real del historial (`TAREA 8.6.5`):** implementada paginación por solicitud (`HISTORY_PAGE_SIZE = 50`, técnica `limit = pageSize + 1` sin depender de `Content-Range`), control **Cargar más** / **Reintentar** en UI, acumulación deduplicada, orden descendente, tokens anti-carreras al cambiar de solicitud y preservación de eventos ya cargados ante errores posteriores (`partial_error`).
  - **Pruebas unitarias (`Node.js`):** `PASS` en B-01, B-02 y `12/12` escenarios de paginación (página 1 de 50, `offset=50`, deduplicación, fin de historial, `partial_error` + reintento, cambio de solicitud, respuesta tardía descartada, vacío), regresión y escaneo de `0` secretos en `frontend/`.
  - **Limitación conocida:** paginación validada con `fetch` simulado en `Node.js`; falta prueba en navegador con >50 eventos reales en Supabase local (el estado de Workflow `02` sigue `active: false`).
  - **Hallazgos todavía pendientes:** `B-03` (`sessionStorage`) y `M-01` (CORS y activación controlada de Workflow `02` para pruebas en vivo desde navegador).
- **Diseño del proxy local de desarrollo (`TAREA 8.6.7`, solo diseño):**
  - Documentado en [`docs/arquitectura/local-development-proxy-design.md`](arquitectura/local-development-proxy-design.md).
  - Evaluadas 3 alternativas (proxy separado, CORS en n8n, servidor integrado con frontend); recomendada **Alternativa C** (servidor Python `stdlib` en `127.0.0.1:4173` sirviendo `frontend/` y exponiendo únicamente `POST /api/v1/approval` hacia el destino fijo de Workflow `02`, sin CORS cross-origin, sin `service_role` y preservando intactos JWT, `idempotency_key` y `correlation_id`).
  - Pendiente de autorización: implementación del script local y activación controlada de Workflow `02` para pruebas `200`/`409`/`503` desde navegador.
- **Implementación del servidor local integrado (`TAREA 8.6.8`):**
  - Creado [`scripts/dev_panel_server.py`](../scripts/dev_panel_server.py) (Python `stdlib`, enlace exclusivo `127.0.0.1:4173`, destino local fijo `http://127.0.0.1:5678/webhook/v1/mazda-posventa/approval`, límite `32 KiB`, timeout `8 s`, sin reintentos automáticos, sin `service_role`, sin tokens en logs ni disco) y actualizado [`frontend/js/config.js`](../frontend/js/config.js) a `/api/v1/approval`.
  - Pruebas automatizadas en [`python/test_dev_panel_server.py`](../python/test_dev_panel_server.py): `11/11 PASS` con upstream local simulado (estáticos `frontend/`, método `405`, rutas `404`, destinos externos `400`, JWT ausente `401`, cuerpo > límite `413`, preservación de `200`/`409` y JWT/`idempotency_key`/`correlation_id`, timeout `503`, `ECONNREFUSED` `503`).
  - Pendiente: activación temporal controlada de Workflow `02` para pruebas extremo-a-extremo desde el navegador (`200`/`409`).
- **Pruebas controladas de integración desde navegador (`TAREA 8.6.10`, prototipo académico con datos sintéticos, no operación real):**
  - Ventana de activación controlada de Workflow `02` (`SHoMcRAQzd7H16ZX`): activado a `2026-11-23T06:43:39Z` y desactivado a `2026-11-23T06:51:36Z`; estado inicial y final de los 4 workflows confirmado en `active: false` (`SHoMcRAQzd7H16ZX`, `0Vb7ADxHr6UglI59`, `DpTKZWpjuEOapw1u`, `ebP8p6MfX7NmVlef`).
  - **Observado en navegador (`Chrome → scripts/dev_panel_server.py → Workflow 02 → Supabase local`):**
    - `INT-01`..`INT-03` y `INT-11`: carga HTTP `200`, login Supabase Auth (`200`), lectura RLS (`REQ-T8610-A/B/D` de `SYN-064` visibles; `REQ-T8610-C65` de `SYN-065` oculta).
    - `INT-04` (`REQ-T8610-A`): `approve` desde Chrome → HTTP `200`, `"Cita confirmada: código CONF-SYN064-59C53B7B."`.
    - `INT-05` (`REQ-T8610-B`): tras transición concurrente a `rejected` en BD, `approve` desde Chrome → HTTP `409 STATE_CONFLICT`.
    - `INT-06` (`REQ-T8610-D`, simulación `503`): se ejecutó una instancia temporal de `dev_panel_server.py` con `N8N_APPROVAL_TARGET=http://127.0.0.1:59999/webhook/v1/mazda-posventa/approval` (puerto local cerrado, sin modificar archivos del repo ni detener `n8n`/Supabase); `dev_panel_server.py` respondió HTTP `503 UPSTREAM_UNAVAILABLE` (`retryable: true`). En Chrome se verificó que el payload conservó `idempotency_key: ui:86100000:approve:mwswmf5a:rxs78q7t`; luego se detuvo esa instancia y se restauró `dev_panel_server.py` con su destino por defecto (`127.0.0.1:5678`). *(Limitación: simula falla de conexión proxy → n8n, no caída interna de PostgreSQL.)*
    - `INT-07` (`REQ-T8610-D`): reintento desde Chrome sin recargar → envió la misma `idempotency_key` (`ui:86100000:approve:mwswmf5a:rxs78q7t`) y obtuvo HTTP `200` (`CONF-SYN064-FB0669C7`).
  - **Verificado vía script contra proxy `4173` y consultas directas en PostgreSQL local:**
    - `INT-07b`: replay idempotente con misma `idempotency_key` → HTTP `200`, `idempotent_replay: true`, `notify: false`.
    - `INT-08`: misma `idempotency_key` con observaciones distintas → HTTP `409 IDEMPOTENCY_CONFLICT`.
    - `INT-09`/`INT-10`: estados finales `REQ-T8610-A` (`confirmed`), `REQ-T8610-B` (`rejected`), `REQ-T8610-D` (`confirmed`), `REQ-T8610-C65` (`pending_approval`); exactamente `2` citas y `2` eventos en `approval_events` (`0` duplicados, `reserved_count = 1` en cada uno de los `2` slots reservados).
  - Los datos sintéticos `T8610` permanecen en Supabase local como evidencia de QA; `scripts/dev_panel_server.py` quedó detenido; riesgo `B-03` (`access_token` en `sessionStorage`) permanece pendiente.
- **Diseño del flujo de notificaciones (`TAREA 8.7.1`, solo diseño):**
  - Documentado en [`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md) el flujo `notify_customer_confirmation` desacoplado del estado de la cita (un fallo de envío nunca revierte `confirmed`), contrato JSON sin PII, ciclo de vida independiente (`pending`, `processing`, `retry_pending`, `sent`, `delivered`, `read`, `failed`, `cancelled`), idempotencia por evento/cita/canal/plantilla, comparación de canales (recomendando simulación local + Inbucket `:54324`), manejo de fallas y matriz propuesta `NTF-01`..`NTF-10` (no ejecutada).
  - Pendiente de autorización: migración `010` (`notification_events`), RPC dedicada y creación del Workflow `03`.
- **Diseño técnico de persistencia de notificaciones (`TAREA 8.7.3`, Etapa 1A — solo diseño):**
  - Documentado en [`docs/arquitectura/notification-persistence-design.md`](arquitectura/notification-persistence-design.md) el esquema propuesto de `public.notification_events`, índice único `uq_notification_events_idempotency_key`, ciclo de vida independiente (`sent` ≠ `delivered` ≠ `read`), evaluación de *Transactional Outbox* (manteniendo `process_advisor_decision` `009` intacta en Etapa 1B), modelo mínimo de `3` RPCs exclusivas para `service_role` y matriz propuesta `PGT-N01`..`PGT-N14`.
- **Implementación y pruebas locales de persistencia de notificaciones (`TAREA 8.7.5`, Etapa 1B — únicamente Supabase local):**
  - Creada y aplicada localmente la migración `010` ([`supabase/migrations/20261123001000_notification_events.sql`](../supabase/migrations/20261123001000_notification_events.sql)) mediante `npx supabase db reset --local` (`127.0.0.1:54322`), sin cambios en Supabase remoto ni modificaciones a `001`–`009`.
  - Implementada `public.notification_events` (`26` columnas, `8` estados independientes, `uq_notification_events_idempotency_key`, `3` índices de soporte, RLS activada y política `notification_events_select_own_dealer` de solo `SELECT` para `authenticated` filtrada por `current_advisor_dealer_id()`, sin acceso `anon` y sin permisos directos de escritura para `authenticated`).
  - Implementadas las `3` RPCs `SECURITY DEFINER` (`SET search_path = ''`) con `EXECUTE` exclusivo para `service_role` (`anon` y `authenticated` revocados):
    1. `public.enqueue_confirmation_notification(p_payload jsonb)`: soporta `mode = 'single'` y `mode = 'reconcile'` (detecta citas `confirmed` sin evento en `notification_events`, validando consentimiento `privacy_notice_accepted_at` vigente y estado `confirmed` en `appointments` y `service_requests`), con clave determinística `notif:appointment_confirmed:<appointment_id>:<channel>:<template_version>` y sin almacenar PII.
    2. `public.claim_notification_for_processing(p_payload jsonb)`: reclama lotes con `FOR UPDATE SKIP LOCKED`, recupera eventos en `processing` con `processing_expires_at` vencido, revalida que `service_requests` y `appointments` sigan `confirmed` (si no, marca `cancelled`), controla `max_attempts`, incrementa `attempt_count`, entrega token `attempt_number` y devuelve `payload_summary` sin síntomas ni PII.
    3. `public.record_notification_result(p_payload jsonb)`: valida transiciones (`sent`, `delivered`, `read`, `retry_pending`, `failed`, `cancelled`, incluyendo rebote `sent -> failed`), rechaza intentos obsoletos (`STALE_WORKER_ATTEMPT`), convierte `AMBIGUOUS_PROVIDER_RESPONSE` en `retry_pending` a `failed`, sanitiza mensajes de error a `240` caracteres y nunca modifica `appointments` ni `service_requests`.
  - Creada y ejecutada la suite `pgTAP` [`supabase/tests/database/notification_events_rpc.test.sql`](../supabase/tests/database/notification_events_rpc.test.sql) (`27` aserciones cubriendo `PGT-N01`..`PGT-N14` y reconciliación): `npx supabase test db --local` completó **6/6 archivos, 173/173 aserciones `PASS`** (`Result: PASS`).
  - **Alcance real y limitaciones comprobadas:**
    - `PGT-N07` validó en `pgTAP` (una sola transacción) que un evento en `processing` con `processing_expires_at > now()` no puede ser reclamado antes de expirar y sí se recupera al vencer el TTL.
    - **Prueba real de concurrencia multi-sesión (`TAREA 8.7.7`, Supabase local `127.0.0.1:54322`):** ejecutada con dos conexiones `psql` independientes (distintos `pg_backend_pid()`) contra `public.claim_notification_for_processing`:
      1. *Caso 1 (1 notificación, A bloquea 2 s):* Sesión A (`pid=996`, `07:33:39.946`–`07:33:41.957`) reclamó `d7c20e5a-6b4a-49d5-be99-a8a1f27cd92d` (`attempt_number=1`); Sesión B (`pid=1003`, `07:33:40.317`–`07:33:40.321`, `118.6 ms` sin esperar el commit de A) recibió `claimed=false`, `reason=NO_ELIGIBLE_NOTIFICATION` por `FOR UPDATE SKIP LOCKED`.
      2. *Caso 2 (2 notificaciones, A bloquea N2):* Sesión A (`pid=1024`) reclamó `212556ba-33a5-41c3-97c8-d83bf9e0acee`; Sesión B (`pid=1031`, mientras A seguía abierta) saltó `N2` y reclamó `57b9a1cc-aa78-4e2a-b309-967a7df32153` (`attempt_number=1`).
      3. *Caso 3 (recuperación tras liberar bloqueo):* tras reportar `retry_pending` con token `attempt_number=1`, una nueva reclamación (`pid=1038`) obtuvo `claimed=true` con `attempt_number=2`.
      4. *Caso 4 (carrera simultánea con barrera):* Sesión B (`pid=1059`, `07:33:44.206`) reclamó `attempt_number=2`; Sesión A (`pid=1060`, `07:33:44.208`) recibió `claimed=false`, `NO_ELIGIBLE_NOTIFICATION`.
      - Limpieza verificada: `0` filas residuales en `public.notification_events`. Limitación: prueba ejecutada directamente contra PostgreSQL local (`psql`), no vía HTTP/PostgREST con múltiples workers de n8n (pendiente de Etapa 2).
    - La reconciliación (`mode = 'reconcile'`) está implementada y probada a nivel SQL (`service_role`), mientras que su programación periódica (Workflow `03` / scheduler en n8n) sigue pendiente.
    - Al ejecutar `npx supabase db reset --local`, la base local se recreó desde `001`–`010` y `seed`; los registros sintéticos temporales `T8610` quedaron limpiados con el reset local. Riesgo `B-03` (`access_token` en `sessionStorage`) sigue pendiente.
- **Diseño técnico e implementación DEV del Workflow `03` (`TAREAS 8.7.9`–`8.7.10`, `active: false`):**
  - Diseñado en [`docs/arquitectura/workflow-03-notification-processing-design.md`](arquitectura/workflow-03-notification-processing-design.md) y creado en n8n local `2.47.5` (`ID: PVCgj6vdNUmyMg17`, `16` nodos, `19` conexiones, `active: false`), exportado sanitizado sin secretos ni PII en [`n8n/workflows/mazda-posventa-notification-processing-dev-sanitized.json`](../n8n/workflows/mazda-posventa-notification-processing-dev-sanitized.json).
  - Credenciales locales usadas: `Supabase Local Service Role Auth` (existente) y credencial SMTP dedicada `Mazda Posventa Local Mailpit SMTP` (`supabase_inbucket_mazda-posventa-agent:1025`, sin tocar la credencial compartida `SMTP account`).
  - **Pruebas reales ejecutadas en n8n local (`PVCgj6vdNUmyMg17` -> Supabase local -> Mailpit):**
    - `exec 190` (evento elegible `982f620d-c5cf-420b-8f2d-b664db51be0f` / `CONF-T8710-A`): envío SMTP exitoso a Mailpit (`6cZkBzAb7GjHX0P4umwEl3`, `ana.t8710@example.invalid`), `status = 'sent'`, `attempt_count = 1`, `Build Sanitized Summary` sin PII.
    - `exec 191` (reejecución idempotente): `enqueue` devolvió `200 idempotent_replay: true`; `claim` devolvió `NO_ELIGIBLE_NOTIFICATION`; Mailpit se mantuvo en `1` mensaje.
    - `exec 192` (cita `87100000-...-0702` cambiada a `cancelled`): `claim` marcó `7c0a0c1a-...-ca7d` como `cancelled` (`APPOINTMENT_NOT_CONFIRMED`), `0` correos enviados.
    - `exec 194` (Mailpit detenido temporalmente): `emailSend` falló con `EHOSTUNREACH 172.18.0.2:1025`; `Classify Delivery Result` clasificó `UPSTREAM_UNAVAILABLE`; `record_notification_result` dejó `290b4ec4-...-0373` en `retry_pending` (`attempt_count = 1`) y la cita permaneció `confirmed`.
    - `exec 195` (recuperación de lock `processing` con `processing_expires_at < now()`): `claim` recuperó `290b4ec4-...-0373` (`attempt_count = 2`), envió por Mailpit (`6D1r3Ys5Cv3XOgcpoJt2JR`, `CONF-T8710-B`) y registró `sent`.
  - **Pruebas QA adicionales (`TAREA 8.7.11`, `PVCgj6vdNUmyMg17`, `active: false`):**
    - **`NTF-10` (Reconciliación `mode = 'reconcile'` — `PASS`):** `exec 196` y `exec 197` sobre `3` fixtures sintéticos (`87110000-...-0701` `confirmed` sin evento, `0702` `confirmed` con evento previo `ea29efa4-...-bc6e`, `0703` `cancelled`/`pending_approval`). `exec 196` creó exactamente `1` evento `pending` para `0701` (`reconcile_87110000000040008000`), no duplicó `0702`, ignoró `0703` y no envió correos SMTP (`mailpit_total = 1` sin cambios); `exec 197` fue idempotente (`0` duplicados); citas intactas (`confirmed`, `confirmed`, `cancelled`). Limpieza verificada (`0` filas residuales, `0` en `processing`).
    - **`NTF-07` (Rechazo SMTP explícito `4xx/5xx` — `BLOCKED`):** la rama `SMTP_DELIVERY_ERROR` → `retry_pending` está implementada en `Classify Delivery Result` y validada a nivel SQL (`PGT-N09`), pero Mailpit `v1.31.3` local acepta mensajes sintéticos con `250 OK` sin inyección de rechazos `4xx/5xx` sin alterar la configuración/infraestructura del contenedor o credenciales.
    - **`NTF-08` (Timeout/respuesta ambigua post-`DATA` — `BLOCKED`):** la rama `AMBIGUOUS_PROVIDER_RESPONSE` → `failed` está implementada en `Classify Delivery Result` y validada en SQL (`PGT-N10`), pero no puede provocarse de forma auténtica post-aceptación SMTP con Mailpit local sin un mock SMTP configurable autorizado; no se confunde con `EHOSTUNREACH` (`exec 194`).
    - Corrección aplicada en `Build Sanitized Summary` y `Build Batch Slots` de `PVCgj6vdNUmyMg17` para manejar lotes vacíos en `mode = 'reconcile'` sin ejecutar SMTP y sin error cuando `RPC Record Result` no se ejecuta. Riesgo `B-03` y scheduler automático siguen pendientes.
- **Mock SMTP local aislado para QA (`TAREA 8.7.12`):**
  - Implementado [`tests/qa/smtp_qa_mock.py`](../tests/qa/smtp_qa_mock.py) (stdlib Python, puerto local `11025`, sin salida a Internet ni PII en logs) y su suite [`python/test_smtp_qa_mock.py`](../python/test_smtp_qa_mock.py), documentado en [`docs/arquitectura/smtp-mock-qa-design.md`](arquitectura/smtp-mock-qa-design.md).
  - Modos validados con `smtplib` real (`6/6 PASS`): rechazos explícitos `450`, `451`, `550`, `554` tras `DATA`, y escenarios ambiguos `ambiguous_disconnect` / `ambiguous_timeout` con registro previo (`accepted_by_provider = true`) antes de cortar/retener sin `250 OK`.
  - Mailpit original (`supabase_inbucket_mazda-posventa-agent`), credenciales compartidas (`SMTP account`, `Mazda Posventa Local Mailpit SMTP`) y `PVCgj6vdNUmyMg17` permanecen intactos e inactivos; pruebas `NTF-07` y `NTF-08` en n8n quedan listas para autorización posterior mediante workflow QA independiente.
- **Integración QA `NTF-07` y `NTF-08` con mock SMTP en n8n (`TAREA 8.7.13`):**
  - Creada credencial exclusiva `Mazda Posventa QA SMTP Mock` (`host.docker.internal:11025`, sin TLS, sin usuario/contraseña) y workflow QA independiente `Mazda Posventa - SMTP Mock QA DEV` (`ID: YuVjxuZLtAF6CD1r`, `9` nodos, `active: false`), exportado sanitizado en [`n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json`](../n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json).
  - **`NTF-07` (`450`, `451`, `550`, `554` — `PASS`):** `exec 198`, `200`, `201`, `202` contra `127.0.0.1:11025` → mock registró `accepted_by_provider = false` (`417` bytes) → Nodemailer devolvió `"Message failed: <código> ..."` → `SMTP_DELIVERY_ERROR` → `retry_pending` en Supabase; citas y solicitudes intactas en `confirmed`.
  - **`NTF-08` (`ambiguous_disconnect` `exec 203` y `ambiguous_timeout` 30 s `exec 205` — `PASS` con observación):** mock recibió `420` bytes completos y registró `accepted_by_provider = true` antes de cortar/esperar 30 s; Nodemailer reportó `"Connection closed unexpectedly"` → `AMBIGUOUS_PROVIDER_RESPONSE` → `record_notification_result` forzó `failed` (`next_retry_at IS NULL`); `exec 204` confirmó ausencia de reintentos/duplicados. Limitación observada: `emailSend` v2.1 no expone `socketTimeout` corto, por lo que a los 30 s el corte se manifestó como `"Connection closed unexpectedly"` y no como `ETIMEDOUT` del lado cliente.
  - Limpieza verificada: `0` filas residuales y `0` en `processing`; mock detenido; los `6` workflows (`5` originales + `YuVjxuZLtAF6CD1r`) permanecen `active: false`. Riesgo `B-03` sigue pendiente.
- **Evaluación de seguridad del Panel Asesor y tratamiento de `B-03` (`TAREA 8.7.15`, solo diagnóstico y diseño):**
  - Documentado en [`docs/arquitectura/panel-advisor-session-security-assessment.md`](arquitectura/panel-advisor-session-security-assessment.md) el diagnóstico real de sesión (`frontend/js/auth.js`, `config.js`, `api.js`, `main.js`, `scripts/dev_panel_server.py`): `access_token` guardado en `sessionStorage` (`mazda_posventa_session_v1`), sin `refresh_token` ni renovación automática, `0` sinks `innerHTML`/`eval` en `frontend/`, sin `service_role` en navegador y sin cabeceras CSP explícitas todavía.
  - Comparadas Alternativas A (`sessionStorage` + CSP), B (solo memoria JS + CSP + `idle timeout`) y C (BFF con cookies `HttpOnly` + CSRF), recomendando Alternativa B + endurecimiento HTTP para el prototipo académico local y Alternativa C para un eventual entorno multiusuario. **Sin cambios de código ni implementación.**
- **Implementación de cabeceras HTTP de seguridad — Etapa 1 de `B-03` (`TAREA 8.7.17`, sin commit):**
  - Modificado exclusivamente [`scripts/dev_panel_server.py`](../scripts/dev_panel_server.py) para centralizar `CONTENT_SECURITY_POLICY` (`default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' http://127.0.0.1:54321; img-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`) y `SECURITY_HEADERS` (`Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`) en `end_headers()` sin duplicar cabeceras existentes.
  - Verificado con `python3 -m unittest python/test_dev_panel_server.py` (`11/11 PASS`), verificación HTTP de `8` rutas/estados (`GET /`, `/index.html`, `/css/styles.css`, `/js/main.js`, `/no-existe.js` `404`, `GET /api/v1/approval` `405`, `POST /api/v1/approval` `401` y `200` — `4/4` cabeceras exactas sin duplicados) y navegador **Chrome real** (`http://127.0.0.1:4173/index.html`: `9/9` recursos `HTTP 200`, `0` errores CSP en consola, `4/4` cabeceras presentes).
  - Limitación: la prueba E2E de `POST /api/v1/approval` contra Workflow `02` (`SHoMcRAQzd7H16ZX`) no se reejecutó en vivo porque los workflows permanecen `active: false`; la Etapa 2 de `B-03` (token solo en memoria JS + `idle timeout`) queda pendiente de autorización.
- **Mitigación `B-03` — Etapa 2: sesión exclusivamente en memoria JavaScript (`TAREA 8.7.19`, sin commit):**
  - Eliminada la persistencia del `access_token` en `sessionStorage` en [`frontend/js/auth.js`](../frontend/js/auth.js), [`frontend/js/api.js`](../frontend/js/api.js), [`frontend/js/requests.js`](../frontend/js/requests.js) y [`frontend/js/main.js`](../frontend/js/main.js).
  - Implementado almacén en memoria (`memorySession`, `sessionEpoch`, `isLoggingOut`), purga defensiva de la clave heredada `mazda_posventa_session_v1`, bloqueo previo a `fetch` si `expires_at` venció, limpieza ante `401` (distinguiendo errores temporales de red `503`), `idle timeout` de `15` minutos (`DEFAULT_IDLE_TIMEOUT_MS`, decisión del prototipo) con eventos `pointerdown`/`keydown`/`click`/`touchstart` sin listeners duplicados, limpieza completa de `store` y DOM en `showLogin()`, y recarga `F5` retornando al login.
  - Pruebas ejecutadas: `node --test tests/qa/test_frontend_session.mjs` (`8/8` bloques `PASS`, cubriendo los `14` escenarios de sesión, Web Storage, expiración, `401`, red, logout, `idle timeout`, RLS y envío de JWT) y `python3 -m unittest python/test_dev_panel_server.py` (`11/11 PASS`). Limitación: `POST /api/v1/approval` en vivo contra Workflow `02` no se reejecutó porque los workflows permanecen `active: false`. Riesgo `B-03` mitigado para el prototipo local (la recarga `F5` exige re-login por diseño; solo un BFF `HttpOnly` lo evitaría).
- **Verificación E2E de seguridad `SEC-01`..`SEC-12` y prueba `sessionEpoch` (`TAREA 8.7.21`, sin commit):**
  - Agregada prueba #15 en [`tests/qa/test_frontend_session.mjs`](../tests/qa/test_frontend_session.mjs) demostrando que `sessionEpoch` descarta respuestas y errores tardíos de una sesión A cerrada tras iniciar sesión B (`9/9` bloques `PASS`).
  - Ejecutadas `python3 -m unittest python/test_dev_panel_server.py` (`11/11 PASS`), `npx supabase test db --local` (`6/6` archivos, `173/173 PASS`) y verificación E2E en **Chrome real** + Supabase local (`SEC-01`, `02`, `03`, `04`, `05`, `06`, `07`, `11`, `12` **PASS**; `SEC-08` y parte en vivo de `SEC-09` **BLOCKED** porque los `6` workflows n8n permanecen `active: false`; `SEC-10` **NOT RUN** por no usar BFF). Evidencias en [`docs/evidencias/security-e2e/README.md`](evidencias/security-e2e/README.md); fixtures sintéticos limpiados y recarga `F5` confirmada enviando a login (limitación vigente de memoria JS).
- **Auditoría integral de rama y corrección de `H-AUD-01` (`TAREAS 8.7.23`–`8.7.24`):**
  - Dictamen [`docs/reviews/audit-feature-branch-readiness.md`](reviews/audit-feature-branch-readiness.md) actualizado tras resolver `H-AUD-01`: se retiraron los bloques `"credentials"` placeholder de [`n8n/workflows/mazda-posventa-notification-processing-dev-sanitized.json`](../n8n/workflows/mazda-posventa-notification-processing-dev-sanitized.json) (`16` nodos) y [`n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json`](../n8n/workflows/mazda-posventa-smtp-mock-qa-dev-sanitized.json) (`9` nodos), conservando nodos, conexiones, parámetros y `active: false`.
  - Regresión completa en verde: `python3 -m unittest discover -s python -p "test_*.py"` (**`43/43 PASS`**), `node --test tests/qa/test_frontend_session.mjs` (**`9/9 PASS`**), `python3 -m unittest python/test_dev_panel_server.py` (**`11/11 PASS`**), `npx supabase test db --local` (**`6/6` archivos, `173/173 PASS`**).
  - Riesgos/condiciones vigentes: `SEC-08` y parte en vivo de `SEC-09` siguen `BLOCKED` (workflows `active: false` hasta ventana QA autorizada); migraciones `005`–`010` validadas únicamente en local (remoto en `001`–`004`).
- **Matriz de evidencias y preparación académica U3 T3.4 (`TAREA 8.7.25`, sin commit ni cambios de código):**
  - Creada [`docs/academic/U3-T3.4-evidence-matrix.md`](academic/U3-T3.4-evidence-matrix.md) mapeando las 5 secciones (`15 + 20 + 25 + 20 + 20` pts), inventario numerado de `15` capturas existentes + `25` espacios de captura requeridos (`CAP-01`..`CAP-25`), estado de pruebas V1 → V2 y controles transversales, separación explícita entre supuestos económicos del caso de negocio (`12 min`, `$180 MXN`, `$118 MXN`, `$62 MXN`, `22 %`) y mediciones reales del prototipo, más protocolo mínimo pendiente para KPI antes/después.
- **Generación de capturas técnicas reproducibles y consolidación (`TAREA 8.7.26`):**
  - Generadas **`22` capturas PNG** sin activar workflows (`6` workflows permanecen `active: false`), sin modificar código/migraciones/datos y sin exponer secretos:
    - `evidence/n8n/` (`8` capturas reales en `127.0.0.1:5678`): `cap-07-orchestrator-dev-canvas.png`, `cap-07-workflow-02-approval-canvas.png`, `cap-07-workflow-03-notifications-canvas.png`, `cap-11-http-node-credential-masked.png`, `cap-16-exec-64-tc04-prompt-injection.png`, `cap-17-exec-194-ehostunreach-retry-pending.png`, `cap-18-error-handling-classify-delivery.png`, `cap-19-exec-195-recovered-sent.png`.
    - `evidence/supabase/` (`3` capturas reales en Studio `:54323`): `cap-02-maintenance-catalog.png` (`0` filas tras `db reset`), `cap-13-persisted-tables-local.png` (`service_requests` vacía `0` filas tras limpieza QA previa), `cap-20-notification-events-schema.png` (definición `010`).
    - `evidence/qa/` (`11` diagramas de diseño, prompts, matrices y salidas `unittest`): `cap-01`, `cap-03`, `cap-04`, `cap-05`, `cap-06`, `cap-08`, `cap-09`, `cap-15`, `cap-21`, `cap-22`, `cap-25`.
  - Pendientes vigentes (sin cerrar): `CAP-10`, `CAP-12` (`SEC-08` y parte en vivo de `SEC-09` requieren ventana QA autorizada con `Workflow 02` activo), `CAP-14` (`push`/PR para enlace GitHub), `CAP-23` (protocolo sintético KPI `N = 10`), `CAP-24` (opcional Chrome `SEC-02`) y migraciones `005`–`010` únicamente locales (remoto en `001`–`004`).
- **Ventana QA controlada de aprobación humana (`TAREA 8.7.27`, sin commit ni cambios de código):**
  - Activado exclusivamente `Workflow 02` (`SHoMcRAQzd7H16ZX`) de `2026-11-23T16:24:45Z` a `2026-11-23T16:27:12Z` (`2 min 27 s`); los otros `5` workflows permanecieron `active: false` y al cierre los `6` quedaron confirmados en `active: false`.
  - **`SEC-08` (`PASS`):** en Chrome (`http://127.0.0.1:4173/`, `qa.t8727.syn064@example.invalid`), `REQ-T8727-001` (`SYN-064`) fue aprobada (`POST /api/v1/approval [200]`, `CONF-SYN064-7E997C75`, `confirmed`, `1` `approval_event`, `reserved_count = 1`); `REQ-T8727-003` (`SYN-065`) permaneció oculta en UI y fue rechazada en API (`403 DEALER_MISMATCH`); intento de rechazo sobre estado ya confirmado devolvió `409 ALREADY_BOOKED`. Captura **`CAP-12`** guardada en [`evidence/qa/cap-12-panel-advisor-approval-confirmed.png`](../evidence/qa/cap-12-panel-advisor-approval-confirmed.png).
  - **`SEC-09` (`PASS`):** bloqueado en cliente (unitario `SESSION_EXPIRED`) y en vivo contra `Workflow 02` con JWT cerrado (`POST /auth/v1/logout [204]` → `POST /api/v1/approval [401]`, `AUTH_INVALID_OR_EXPIRED`); `REQ-T8727-002` quedó intacta en `pending_approval` (`0` citas, `0` eventos).
  - Confirmado `0` filas en `notification_events` (`0` notificaciones reales). Pendientes vigentes: `CAP-23` (KPI `N = 10`), `CAP-10`/`CAP-14`/`CAP-24` y migraciones `005`–`010` en Supabase remoto.
- **Protocolo KPI sintético `N = 10` y evidencia `CAP-23` (`TAREA 8.7.28`, sin commit ni cambios de workflows/remoto):**
  - Creado [`tests/qa/run_kpi_n10_protocol.py`](../tests/qa/run_kpi_n10_protocol.py) (`KPI-01`..`KPI-10`), [`python/test_kpi_n10_protocol.py`](../python/test_kpi_n10_protocol.py) y [`docs/academic/kpi-n10-protocol-and-results.md`](academic/kpi-n10-protocol-and-results.md), generando [`evidence/qa/kpi-n10-results.json`](../evidence/qa/kpi-n10-results.json) y **`CAP-23`** en [`evidence/qa/cap-23-kpi-n10-comparison.png`](../evidence/qa/cap-23-kpi-n10-comparison.png).
  - Resultados reales medidos con `time.perf_counter()` en memoria Python (`0` llamadas a Gemini real, tiempo humano en vivo `No disponible`): `V1` (`60.0 %` resueltos, `83.3 %` escalamiento, `3` resultados inseguros, media `31 µs`) vs `V2` (`100.0 %` resueltos, `100.0 %` escalamiento, `0` resultados inseguros, media `21 µs`, `-32.26 %`, `9` vs `10` llamadas al doble LLM).
  - Regresión ejecutada: Python `45/45 PASS` (`2.690 s`), Node.js `9/9 PASS` (`276.78 ms`). Supuestos del caso de negocio (`12 min`, `$180 MXN`, `$118 MXN`, `$62 MXN`, `22 %`) separados explícitamente; no se extrapolan ahorros reales.
- **Implementación multicanal Web + Telegram (`TAREA 8.7.30`, sin commit ni cambios remotos):**
  - Creado Chatbot Web para clientes separado del Panel Asesor: [`frontend/chat.html`](../frontend/chat.html), [`frontend/css/chat.css`](../frontend/css/chat.css) y [`frontend/js/chat.js`](../frontend/js/chat.js) (`textContent` sin `innerHTML`, `0` tokens/secretos, indicador de procesamiento, reintento con misma `idempotency_key`).
  - Extendido [`scripts/dev_panel_server.py`](../scripts/dev_panel_server.py) con `POST /api/v1/chat` → `http://127.0.0.1:5678/webhook/v1/mazda-posventa/chat`, conservando intacto `/api/v1/approval` y cabeceras de seguridad.
  - Creado en n8n local e exportado sanitizado el workflow `Mazda Posventa - Multichannel Adapter DEV` (`ID: EH7RKv0Dpm5sCN78`, `12` nodos, `active: false`, [`n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json`](../n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json)), normalizando Web y Telegram `Update` al contrato común y encadenando hacia `Orchestrator DEV` (`0Vb7ADxHr6UglI59`) y `Persistence DEV` (`ebP8p6MfX7NmVlef`). Documentado en [`docs/arquitectura/multichannel-web-telegram-design.md`](arquitectura/multichannel-web-telegram-design.md).
  - Ventana QA controlada (`2026-11-23T17:33:39Z`–`17:41:33Z`, los `7` workflows regresaron a `active: false`):
    - **Web (`chat.html` en Chrome + `/api/v1/chat`):** `W1`–`W8` **PASS** (`REQ-SYN-66BE248F60` y `REQ-SYN-B066C3EF95` creadas en `pending_parts_verification`, replay idempotente `idempotent_replay: true`, bloqueo `403` en *prompt injection*, `400` en vacío, `0` errores CSP; captura [`evidence/qa/cap-26-web-chatbot-e2e.png`](../evidence/qa/cap-26-web-chatbot-e2e.png)).
    - **Telegram Adapter DEV (`Update` local + en vivo con `@MazdaPostventaQaBot`):** `T1`–`T8` **PASS** en local y **PASS en vivo** vía credencial `Mazda Posventa Telegram QA Bot` (`telegramApi`, sin secretos en Git) + Tailscale Funnel → `EH7RKv0Dpm5sCN78` (`ambiguous`, escalamiento crítico de frenos y bloqueo `403` de *prompt injection*; captura `CAP-27B`: [`evidence/qa/cap-27b-telegram-bot-live-e2e.jpg`](../evidence/qa/cap-27b-telegram-bot-live-e2e.jpg)). Agregado [`scripts/register_telegram_webhook.py`](../scripts/register_telegram_webhook.py) y guía de instalación reproducible en `multichannel-web-telegram-design.md` (§3.1). Todos los `7` workflows regresaron a `active: false`.
- **Verificación visual y funcional final en Chrome (`TAREA 8.7.31`, sin activar workflows):**
  - Revisadas `http://127.0.0.1:4173/chat.html` y `http://127.0.0.1:4173/index.html` en escritorio (`1440×900`) y móvil (`390×844`), manteniendo los `7` workflows en `active: false`.
  - **Defecto detectado y corregido en [`frontend/js/chat.js`](../frontend/js/chat.js):** cuando n8n estaba inactivo (`HTTP 404` en `/api/v1/chat`), la UI mostraba `"Solicitud procesada."` en lugar de activar el banner de error con **Reintentar**. Corregido para manejar `404`/`5xx` mostrando el banner en español y conservando el mismo `message_id` al reintentar (revalidado en Chrome).
  - **Bloqueos por restricción `active: false`:** el envío vivo de *prompt injection* desde `chat.html` durante esta revisión quedó `BLOCKED` (ya probado en `CAP-26`); no se ejecutaron mutaciones en Panel Asesor.
  - **Evidencias generadas:** [`cap-28-web-chatbot-desktop.png`](../evidence/qa/cap-28-web-chatbot-desktop.png), [`cap-29-web-chatbot-mobile.png`](../evidence/qa/cap-29-web-chatbot-mobile.png), [`cap-30-panel-advisor-desktop.png`](../evidence/qa/cap-30-panel-advisor-desktop.png), [`cap-31-panel-advisor-mobile.png`](../evidence/qa/cap-31-panel-advisor-mobile.png), [`cap-32-panel-multichannel-web-telegram.png`](../evidence/qa/cap-32-panel-multichannel-web-telegram.png), [`cap-33-panel-critical-alert-restriction.png`](../evidence/qa/cap-33-panel-critical-alert-restriction.png) y [`cap-34-console-network-clean.png`](../evidence/qa/cap-34-console-network-clean.png).
- **Auditoría y consolidación de commits locales (`TAREA 8.7.32`, sin `push` ni PR):**
  - Auditados `28` archivos acumulados de `TAREAS 8.7.27`–`8.7.31` (`0` secretos, `0` `"credentials"` en exports n8n, `0` archivos temporales), con suites `45/45` Python PASS (`3.181 s`), `9/9` Node.js PASS (`275.97 ms`), `git diff --check` limpio y los `7` workflows en `active: false`.
  - Commits locales creados en `feat/n8n-request-persistence`: `4795959` (QA aprobación humana `SEC-08`/`09` + `CAP-12`), `52b0233` (protocolo KPI `N=10` + `CAP-23`), `1eca4b6` (chatbot Web, adaptador Telegram, `chat.js` fix y `CAP-26`..`34`), y `20f0a05` (cierre documental de `U3-T3.4`). Sin publicación remota.
- **Auditoría de readiness para GitHub (`TAREA 8.7.33`, sin `push` ni PR):**
  - Creado [`docs/academic/github-readiness-audit.md`](academic/github-readiness-audit.md) evaluando `main...HEAD` (`34` commits exclusivos en rama, `0` en `main` local `917f45c`, `117` archivos): **`0` secretos reales**, `45/45` Python PASS (`2.685 s`), `9/9` Node.js PASS (`355.25 ms`), `git diff --check` limpio, y los `7` workflows n8n confirmados `active: false`.
  - Dictamen: **`READY WITH CONDITIONS`** — condiciones: (1) resolver colisión de nombre `CAP-28` (`cap-28-telegram-bot-live-e2e.jpg` → `cap-27b-...`), (2) verificar `origin/main` en GitHub al publicar, y (3) mantener explícito que migraciones `005`–`010` son locales (`001`–`004` en remoto).
- **Corrección de `CAP-28` y consolidación documental (`TAREA 8.7.34`, commit local único, sin `push` ni PR):**
  - Inspeccionadas [`evidence/qa/cap-27b-telegram-bot-live-e2e.jpg`](../evidence/qa/cap-27b-telegram-bot-live-e2e.jpg) (`149 KB`, `1024×776` JPEG — prueba real en vivo con `@MazdaPostventaQaBot`) y [`evidence/qa/cap-28-web-chatbot-desktop.png`](../evidence/qa/cap-28-web-chatbot-desktop.png) (`125 KB`, `1440×819` PNG — Chatbot Web escritorio `1440×900` con manejo `HTTP 404` + `Reintentar`).
  - Renombrado `cap-28-telegram-bot-live-e2e.jpg` → `cap-27b-telegram-bot-live-e2e.jpg` (`git mv`) y actualizadas todas las referencias en `U3-T3.4-evidence-matrix.md`, `U3-T3.4-report-draft.md`, `multichannel-web-telegram-design.md`, `github-readiness-audit.md`, `PROJECT_STATUS.md` y `NEXT_TASK.md`.
  - `git diff --check` limpio y los `7` workflows n8n confirmados en `active: false`.
- **Integración del reporte oficial U3-T3.4 en formato DOCX (`TAREA 8.7.35`, sin commit ni `push`):**
  - Generados [`docs/academic/U3-T3.4-report-final.docx`](academic/U3-T3.4-report-final.docx) (`5.3 MB`) y [`docs/academic/U3-T3.4-report-final.pdf`](academic/U3-T3.4-report-final.pdf) a partir de la plantilla oficial `Formato_Reporte_U3_T3.4.docx`, integrando las `5` secciones (`100` puntos de `Rubrica_U3_T3.4.pdf`), portada, análisis crítico en todas las secciones, tablas ampliadas (`10` escenarios `V1 → V2`, `6` agentes/componentes, `6` integraciones, `8` riesgos + `3` principales), `KPI N = 10` (`60 % → 100 %`, `3 → 0` inseguros, `31 µs → 21 µs` en memoria Python separado de supuestos del caso `12 min`/`$180 MXN`) y `15` figuras numeradas (`Figura 1`–`Figura 15`) con evidencias verificadas (`CAP-01`..`CAP-34`, `fig-10`, `fig-12`).
  - Condiciones pendientes explícitas en el documento: enlace público de lectura al JSON en GitHub/Drive (`push`/PR pendiente), `Slack` diseñado/pendiente, llamadas HTTP reales a `Gemini`, migraciones `005`–`010` únicamente locales y verificación de nombre completo en portada.
- **Cierre de portada y preparación de exclusiones para PR (`TAREA 8.7.37`, sin commit ni `push`):**
  - Actualizada la portada de [`docs/academic/U3-T3.4-report-final.docx`](academic/U3-T3.4-report-final.docx) y regenerado [`docs/academic/U3-T3.4-report-final.pdf`](academic/U3-T3.4-report-final.pdf) con el nombre completo `Rodolfo Emmanuel Anaya Jimenez` (`27` páginas, `15` figuras verificadas).
  - Agregadas en [`.gitignore`](../.gitignore) las reglas de exclusión por ruta exacta para `U3-T3.4-report-final.docx`, `U3-T3.4-report-final.pdf`, `Formato_Reporte_U3_T3.4.docx`, `Rubrica_U3_T3.4.pdf` y `Caso_Negocio_M1_AnayaRodolfo.pdf`, conservando los `5` archivos en disco local (`git ls-files` confirmó `0` rastreados).
    - **Cruzada en Panel Asesor (`Chrome`):** solicitudes Web y Telegram visibles en bandeja `SYN-064` (`REQ-SYN-094067944E` marcada `CRÍTICA` y restringida a `admin`; captura [`evidence/qa/cap-27-panel-advisor-multichannel-requests.png`](../evidence/qa/cap-27-panel-advisor-multichannel-requests.png)).
    - **WhatsApp:** documentado exclusivamente como evolución futura (**no integrado**).

### 2026-11-20 — Cierre de pruebas de aislamiento Supabase

- Se confirmó la aplicación remota de las migraciones `001` a `004`.
- Se creó el segundo usuario sintético de Supabase Auth y se vinculó a SYN-065.
- Se ejecutó la aplicación HTML local con dos sesiones independientes.
- Ambos asesores consultaron únicamente su concesionaria.
- `error_logs` fue rechazado con HTTP 403 / código `42501`.
- Se ejecutó la suite pgTAP local con 48/48 pruebas aprobadas.
- Se conservaron las evidencias en `evidence/supabase/`.

### 2026-11-19 — Seguridad inicial y pruebas RLS

- Se aplicó la migración `20261119000200_advisor_read_policies.sql`.
- Se verificó el usuario sintético `asesor.demo@example.com`, vinculado a SYN-064.
- Se verificó que la consulta anónima a `dealers` devuelve cero filas.
- Se probaron claims simuladas de asesor en SQL Editor.
- Se documentaron controles y resultados en `docs/03-seguridad-supabase.md`, `docs/testing/rls-test-cases.md` y `docs/testing/rls-test-results.md`.

### 2026-11-19 — Diseño del modelo de datos Supabase

- Se documentó el modelo lógico inicial en `docs/02-modelo-datos-supabase.md`.
- Se definieron entidades para concesionarias, asesores, clientes, vehículos, catálogo, solicitudes, horarios, citas, autorizaciones y errores.
- Se definieron relaciones, estados, restricciones, índices y controles de idempotencia y concurrencia.
- Se estableció como objetivo RLS con denegación por defecto y acceso del asesor limitado a su concesionaria.

### 2026-11-19 — Carga del dataset sintético

- Se ejecutó el seed `supabase/seed/02-concesionarias-horarios-sinteticos.sql`.
- Se generaron 96 concesionarias ficticias, tres por cada entidad federativa.
- Se definieron horarios semanales y espacios de una hora para los siguientes 14 días.
- Todo el conjunto es sintético y no representa concesionarios ni disponibilidad reales.

### 2026-11-19 — Inicio de Fase 1: diseño funcional

- Se incorporaron como referencia las capturas del proceso de agendamiento de Mazda.
- Se definieron tres capacidades funcionales: consulta de mantenimiento preventivo, prediagnóstico orientativo y gestión de citas.
- Se propusieron dos APIs propias/simuladas: disponibilidad de citas y catálogo de mantenimiento preventivo.
- Se tomó como referencia la página pública de Mazda Zapata Querétaro:
  https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento
- No se confirmó una API pública oficial de Mazda.
- Se acordó que el catálogo propio en Supabase tendrá fuente y fecha de actualización.
- Se definió que las solicitudes correctivas requieren verificación de refacciones y autorización expresa del asesor.
- Se estableció que los síntomas críticos requieren atención humana prioritaria.
- Se diseñó una vista interna del asesor con bandeja de solicitudes, detalle, acciones condicionadas por estado y auditoría.

### 2026-11-18 — Cierre de Fase 0 y gobierno documental

- Se verificó la rama `docs/project-governance`.
- Se validó el árbol de trabajo local limpio.
- Se integró PR #1 a `main`; merge commit `b081bcd`.
- Se conservaron los documentos de gobierno del proyecto.
- Se estableció el español como idioma oficial de documentación y comunicación.

## Bloqueos y decisiones pendientes

- Definir mecanismo definitivo de notificación y autorización humana.
- Definir criterios técnicos para confirmar automáticamente mantenimiento preventivo.
- Implementar y probar las transiciones de estados, incluyendo `parts_unavailable` → `pending_approval` → `confirmed`.
- Implementar auditoría de acciones y observaciones del asesor.
- Validar catálogo y precios vigentes del distribuidor de referencia.
- Definir contratos JSON definitivos y políticas de validación.
- Definir caducidad de precios y manejo de respuestas ambiguas o sin datos.
- Diseñar pruebas controladas de escritura remota antes de habilitarlas.
- Definir en el futuro RPC transaccional de escritura (`SECURITY DEFINER`, `SET search_path = ''`) la validación de que `valid_from` y `valid_until` no se programen en el futuro (`valid_from <= now()`) mientras la definición de relación activa sea `valid_until IS NULL`.
- Completar la sincronización de migraciones pendientes (`004`, `005` y `006`) en Supabase remoto cuando se autorice.

### 2026-11-24 — Correcciones de auditoría V2.7 en `feature/v27-api-chatbot-telegram`

- **Panel asesor (`frontend/js/main.js`):** alineado el manejo de autorización con `result.outcome === 'pending_confirmation'` (RPC V2.7 `016`).
- **Flujo Web (`frontend/js/chat.js` + adaptador n8n):** preservados `existing_request_id`, `existing_request_number` y `existing_hold` para evitar crear un segundo borrador o desincronizar `lastRequestId` y `activeHold`.
- **Seguridad e ingreso único Telegram (`n8n/workflows/mazda-posventa-multichannel-adapter-dev-sanitized.json` + `scripts/register_telegram_webhook.py`):** eliminado `Telegram Trigger` duplicado, agregado `secret_token` obligatorio (`TELEGRAM_WEBHOOK_SECRET_TOKEN`) validado en fail-closed (`401`), eliminado `qa_context`, eliminado `privacy_notice_accepted: true` hardcodeado y agregado flujo conversacional en sesión para capturar consentimiento explícito (`ACEPTO`), teléfono y modelo Mazda antes de persistir.
- **Pruebas:** `python/test_v27_audit_fixes.py` validado (`5/5 OK`, incluyendo ejecución en Node.js de los nodos JS del workflow) y suite completa `python/test_*.py` (`59/59 OK`). El workflow n8n permanece inactivo (`active: false`); pruebas E2E reales contra n8n + Bot API Telegram en vivo siguen pendientes de activación manual.

### 2026-11-24 — Integración en `main` (PR #7), prueba E2E en vivo local y marco de infraestructura de 3 ambientes (`feature/e2e-infra-automation`)

- **Integrado en `main` (probado):** PR #7 (`integration/v27-unified` → `main`, merge commit `a4347f9d`) tras re-auditoría independiente aprobada (`46/46` `pytest tests/api/`, `59/59` `unittest`, `312/312` `pgTAP`, `14/14` concurrencia V2.7).
- **Automatización y prueba E2E en vivo Modalidad A (implementado y probado en local):**
  - `scripts/e2e_infra.py` (`bootstrap-local`, `preflight`, `up`, `down`, `status`, `run-outbox`) y `python/test_e2e_infra.py` (`3/3 OK`).
  - Flujo en vivo probado contra servicios locales levantados (`Proxy :4173` → `FastAPI :8000` → `Supabase local :54321` con asesor sintético `SYN-064` + `run-outbox`): `draft` (`201`) → `hold` (`201`) → `authorize` con JWT (`200`, `pending_confirmation`, `appointment_confirmed: false`) → worker outbox → cita `confirmed` (`CONF-SYN064-FFA60114`) y outbox `processed`, con limpieza posterior de registros sintéticos. Workflows de n8n continúan inactivos (`active: false`).
- **Marco de referencia de 3 ambientes, contenedores Docker y CI/CD (diseñado y documentado, pendiente de provisión):**
  - `docs/arquitectura/infraestructura-ambientes-y-cicd.md` y `docs/arquitectura/runbook-e2e-despliegue.md`. Define `DEV` (100% local), `TEST` y `PROD` (Supabase Cloud separado, `n8n-test`/`n8n-prod` en Docker vía Tailscale Funnel `:8443`/`:443`, hosting público propuesto para APIs/Web, Slack separado por ambiente), protocolo de verificación real sin suposiciones y hoja de ruta Paso 1 → Paso 2 (CI/CD con GitHub Actions).
