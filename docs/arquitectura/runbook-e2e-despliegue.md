# Runbook de infraestructura E2E y despliegue (`local`, `test`, `prod`)

> **Alcance:** Procedimiento reproducible y automatizado para preparar, validar y operar la arquitectura V2.7 en entorno **local** (Modalidad A sin túnel y Modalidad B con Slack/Telegram), **test** (QA/staging) y **producción**. Nunca versionar `.env`, tokens ni llaves privadas en Git.

> **Regla vigente de promoción:** todo cambio se desarrolla y valida primero en `DEV` local. `TEST` es estable y permanece sin modificaciones hasta que DEV pase las validaciones pertinentes, se presente SHA/diff/evidencia/plan de reversa y el usuario autorice esa promoción específica. Un push de una rama no autoriza ni ejecuta un despliegue a TEST. Durante trabajo por turnos/agentes, dejar el relevo actualizado en `Memory.md` y `docs/PROJECT_STATUS.md` según `AGENTS.md`.

---

## Plan vigente para cerrar el E2E integral en DEV (2026-11-30)

**Checkpoint solicitado por usuario.** Se congela la base DEV para relevo al dashboard; consultar primero `docs/relevos/2026-11-30-checkpoint-dev-dashboard-asesor.md` y el inicio de PROJECT_STATUS. El commit que incorpora ese documento es la base exacta entregada para `feature/dashboard-asesor`. No equivale a aprobación final del E2E ni autoriza promoción.

### Configuración unificada por ambiente

**Callback Slack DEV habilitado (2026-11-30, autorización expresa).** Request URL: `https://rodolfo010385ia.taila7fe53.ts.net/api/v1/slack/interactions`. Se agregó con `tailscale funnel --bg --https=443 --set-path=/api/v1/slack/interactions http://127.0.0.1:8000/api/v1/slack/interactions`; preserva raíz DEV y TEST8443. Prueba pública sin firma→401 y firma válida con payload vacío→400, sin decisiones. Reversa exclusiva: `tailscale funnel --https=443 --set-path=/api/v1/slack/interactions off`; no usar reset ni apagar el puerto completo. Interactivity pendiente de guardar en Slack; aviso real y E2E correctivo siguen pendientes.

**Regla de captura vigente.** El usuario confirmó apellido obligatorio para nuevas reservas. Portal, API y workflows validan nombre/apellido antes de crear el draft. La conversación puede recabar datos por turnos; no debe inventarlos. La regla provisional de apellido opcional registrada en `1207f48` queda sustituida.

| Ambiente | Archivo privado de entrada | Carga |
|---|---|---|
| DEV | `secrets/deploy.dev.env` | CLI E2E, API en host y Compose DEV |
| TEST | `secrets/deploy.test.env` | Script de despliegue TEST y preflight de configuración TEST |
| PROD | `secrets/deploy.prod.env` | Script de despliegue PROD y preflight de configuración PROD |

La plantilla versionada `.env.example` prepara DEV. La configuración existente de la raíz se migró a `secrets/deploy.dev.env`; `.env` se conserva como respaldo. Mientras exista el archivo canónico, editar DEV en `secrets/deploy.dev.env`. Los lectores antiguos conservan compatibilidad con `.env` cuando falta el canónico. En Docker y Cloud Run el backend recibe variables de proceso. El preflight valida el archivo elegido y muestra su ruta, sin mezclar valores heredados de otro ambiente.

Las variables comunes de aplicación son `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `API_INTERNAL_TOKEN`, `API_BASE_URL`, `API_PUBLIC_URL`, `SMTP_*` y `SLACK_*`. `API_BASE_URL` es el destino de servicio usado por el worker; `API_PUBLIC_URL` es la dirección accesible desde el navegador para confirmar por correo. Los valores se preparan por ambiente. Los parámetros `GCP_*`, `CLOUD_RUN_*`, `IMAGE_TAG`, `SUPABASE_DB_URL` y las referencias de credenciales n8n pertenecen al despliegue remoto. Los archivos técnicos `.env.n8n-test` y `.env.n8n-prod` siguen seleccionados por `N8N_ENV_FILE`; revisar su concordancia con el ambiente antes de promover.

**Continuación DEV.** Completar en `secrets/deploy.dev.env` los campos SMTP, el bot Telegram y Slack real de pruebas. El secreto de webhook Telegram DEV ya está generado. Las credenciales Gemini y Telegram de los nodos se almacenan en n8n DEV. Identificar primero bot/canal/buzón y comprobar que sus webhooks y destinos permiten pruebas DEV. Definir la URL HTTPS entrante en `N8N_PUBLIC_WEBHOOK_BASE` y, cuando corresponda, `API_PUBLIC_URL` al preparar la exposición concreta. Después ejecutar:

```bash
.venv/bin/python scripts/e2e_infra.py preflight --env dev --require-slack --require-telegram --require-smtp --check-services
.venv/bin/python scripts/e2e_infra.py up
```

El preflight de proveedores comprueba campos y formato. Se completa con autenticación real, recepción de mensajes/correos y recorridos Web/Telegram. Tras cambiar configuración, `up` aplica las variables a los servicios Compose DEV; si el proxy ya corre, verificar sus opciones efectivas antes de reiniciarlo. Registrar webhook o ampliar exposición requiere revisar el cambio concreto con el usuario.

**Promoción.** Cerrar la matriz DEV con el mismo código candidato, registrar SHA y revisar diff, migraciones, pruebas y reversa. Preparar en el archivo destino los nombres comunes con sus valores propios y comprobar que las variables inyectadas en Cloud Run y las referencias n8n coinciden. El script privado actual actualiza SMTP y `API_PUBLIC_URL`; las demás variables de backend se verifican en la configuración del servicio. `preflight --env test` y `--env prod` seleccionan sus archivos propios y reportan faltantes, incluso si esas variables existen en el shell DEV. Ejecutar los scripts del destino y verificar proveedores solo después de la autorización concreta de promoción. TEST/PROD no se desplegaron durante esta uniformización.

Estado base en `feature/e2e-infra-automation`, HEAD `b203c36`. Supabase local tiene registradas las migraciones `001`–`024`. El backend tiene evidencia previa de aprobación, outbox, replay, rechazo y recuperación. Web completó una consulta de disponibilidad. El Bridge publicado rechaza entradas inválidas con 422 y, tras sincronizar su credencial, devuelve `404 SLOT_NOT_FOUND` con identificadores ficticios desde n8n y el proxy. Las etapas siguientes están planeadas y requieren evidencia nueva.

1. **Cerrar preflight y aislamiento.** Revisar Git, configuración efectiva de cada proceso y destinos HTTP, comprobar salud con `.venv/bin/python scripts/e2e_infra.py status`, confirmar migraciones por lectura y registrar conteos iniciales. Usar un identificador de corrida, claves idempotentes y sesiones independientes, agencias SYN y contactos sintéticos. Mantener el cambio previo de `requirements.txt` fuera del alcance. Conservar registros de prueba para auditoría. El contenedor `mazda-posventa-n8n-dev-legacy` observado requiere identificar volumen, procesos y consumidores antes de intervenir. Confirmar que no hay dos consumidores de los mismos eventos.
2. **Completar conexiones DEV.** Revisar credenciales y condiciones de las ramas Draft/Hold del Adapter, destino del orquestador, aprobación del Panel y continuidad outbox. Identificar la ruta de persistencia realmente usada y habilitar únicamente sus dependencias. El Adapter versionado usa FastAPI Draft/Hold, por lo que publicar Request Persistence requiere demostrar una dependencia concreta. Probar primero payloads inválidos e identificadores inexistentes.
3. **Recorrido Web correctivo.** Crear desde navegador una solicitud sintética completa con consentimiento y un horario válido. Verificar un draft y un hold persistidos, estado pendiente y cero citas antes de autorización. Comprobar visibilidad en el Panel del Asesor autenticado. La aprobación humana debe quedar ligada a sucursal, solicitud y hold. Verificar outbox procesado, una cita confirmada y trazabilidad en eventos y transiciones. Reutilizar la clave original para demostrar idempotencia.
4. **Gemini real desde Web.** Completar conversación en lenguaje natural usando el orquestador oficial y herramientas locales. Guardar IDs de ejecución que demuestren invocación real de Gemini y consultas de catálogo/disponibilidad. Verificar solicitud de datos faltantes, ausencia de datos inventados y escalamiento de síntomas críticos. Si se usa respaldo, registrarlo como tal y comprobar por separado una ejecución satisfactoria del agente principal.
5. **Proveedores reales dedicados a DEV.** Verificar bot Telegram, app/canal Slack, usuario asesor y buzones de prueba. Confirmar que sus identificadores y webhooks no se comparten con TEST. Preparar HTTPS solo para los endpoints entrantes requeridos y verificar firmas, secretos de webhook y allowlists. Revisar el cambio concreto y su autorización antes de registrar webhooks o cambiar exposición. Una modificación del webhook de un bot compartido puede interrumpir TEST. Probar SMTP hacia destinatarios controlados y conservar evidencia de recepción.
6. **Recorridos integrales Web y Telegram.** En cada canal ejecutar (a) preventivo ordinario con apartado de 60 minutos, correo real y confirmación del cliente mediante enlace, sin aprobación de asesor, y (b) correctivo con aviso en Slack, decisión de un humano identificado y worker que confirma después de aprobar. Comprobar respuestas al canal de origen, visibilidad en Panel, recepción de correos y persistencia. El usuario realiza decisiones humanas de aprobación y la confirmación del enlace recibido. Si la ruta preventiva entra en conflicto con una regla general antigua de aprobación de todas las citas, aplicar la política específica de autonomía aprobada y alinear la documentación.
7. **Casos negativos y recuperación.** Repetir mensaje, decisión y confirmación con la misma clave y, en Telegram, el mismo identificador de actualización. Verificar cero duplicados. Probar rechazo correctivo con cero citas, escalamiento crítico, petición sin consentimiento/datos completos, firma Slack inválida y acceso de asesor de otra sucursal. Probar enlace preventivo vencido y reutilizado. Inducir un fallo transitorio solo en una operación sintética acotada y demostrar reintento con la misma clave y una sola cita. La expiración y fallos se prueban con reloj/fixture aislados o espera real, sin alterar globalmente fechas, cuotas o conectividad del stack compartido. Verificar liberación efectiva de capacidad al expirar.
8. **Cierre reproducible.** Elaborar matriz de escenarios con resultado observado, IDs de ejecución n8n, solicitud, aprobación, outbox y cita, además de evidencia sanitizada de mensajes/correos. Ejecutar las suites existentes afectadas por las correcciones. Actualizar estado, roadmap solo donde haya evidencia y memoria de máximo 100 líneas. Revisar diff y secretos, preparar commit/push y PR con SHA y limitaciones reales. La promoción a TEST requiere autorización específica posterior al cierre DEV.

**Criterio de aprobación integral.** Ambos canales deben completar preventivo y correctivo con proveedores reales identificados, persistencia local comprobada, aprobación humana correctiva previa, una sola cita por operación, rechazo sin cita, recuperación demostrada y trazabilidad reproducible. Cada uso de mock o fallback queda explícito en la matriz. Cualquier caso obligatorio bloqueado mantiene abierto el E2E integral.

### Evidencia de la corrida Web DEV del 2026-11-30

| Escenario | Evidencia | Resultado |
|---|---|---|
| Decisión multiagencia por API compartida | REQ-DRF-E7E36BA4 (SYN-065) con un asesor de SYN-064 asignado; Panel `:4174` → `:8000` | mark_parts_available → Slack sent → autorización humana → cita única CONF-SYN065-64FF80F8. Sin violación de aislamiento. |
| Telegram dos turnos con Adapter `2635ffc` | Turno 1 con VIN y turno 2 solo con la hora | El VIN se conserva en la sesión (`should_persist=true`); el draft responde 409 VIN_ACTIVE_BOOKING por la cita existente. Sin registro falso. |
| Publicación DEV `9af7da7` (PR #9) | API/worker reconstruidos (respaldo `pre-9af7da7`); Adapter e IA_agentTools importados con credenciales y sesiones vivas; ejecuciones #348–#351 | Replay POST: confirmed/rejected sin orquestador ni escrituras; telemetría `replay_short_circuit` sin IDs de Telegram; fallback con API detenida → orquestador. GET 405, asesor 403. Pendiente: decisión multiagencia por `:8000` y Telegram real. |
| Replay Telegram determinista | #336 sobre update original de B18CFD19 | confirmed, sin Gemini/Draft/Hold; conserva 1 hold/2 eventos/1 outbox/1 cita. Consulta nueva #337 mantiene orquestador sin persistir. |
| Seguridad viva DEV | Firmas Slack inválida/vencida, workspace/miembro/canal ajenos, asesor SYN064 sobre SYN043, consentimiento/apellido ausentes | 401/403/422 según caso, cero nuevas solicitudes negativas. Draft original200; payload distinto409; clave nueva con VIN reservado409. |
| Expiración aislada | supabase/tests/manual/preventive_expiry_fixture.sql con psql ON_ERROR_STOP | Token vencido rechazado, job libera cupo, cero citas/outbox, ROLLBACK. No acredita scheduling ni enlace HTTP vencido. |
| Recuperación acotada real de B18CFD19 | Outbox ceb50a2b-3ff1-4434-b95d-3e3193fb9d2d: lease vencido simulado y timeout local | retry_pending/intento2; backoff real60s; API real con misma clave → processed/intento3, misma cita/conteo1. Worker DEV reanudado, otras continuaciones activas0 al comenzar. |
| Crítico Web al checkpoint | Consulta sintética de humo/olor a gasolina | escalated_to_human, safety_alert=true, requiere humano, sin request/cita. Orientación humana comprobada; despacho prioritario real pendiente. |
| Rechazo humano real en Slack DEV | REQ-DRF-66125C0C, evento ee72b4a1-45e4-4796-9b96-97a8ac8a47c2 con asesor autorizado y motivo obligatorio | rejected, hold released, capacidad 1/reservados 0/apartados 0; cero outbox y citas. Rechazo comprobado por lectura tras acción humana. |
| Telegram correctivo tras corrección de datos | Adapter #328, Gemini/herramienta #329; REQ-DRF-B18CFD19, autorización humana 632f7027-794d-417a-8a30-c899e972247e y outbox processed intento 1 | Una cita 4843e217-fa31-443c-9607-7b4859a0417e, CONF-SYN064-625A1D28. Cliente aportó correo final recibido con identidad sintética, modelo 2021, VIN y horario correctos. Caso positivo comprobado; rechazo y matriz negativa pendientes. |
| Correctivo Telegram con Gemini, Slack y correo recibido | Adapter #326, IA_agentTools #327; REQ-DRF-06DDEA35; autorización humana; outbox processed en un intento; captura del correo recibido | Una cita CONF-SYN064-9925C2E6. Transporte y HITL comprobados, pero nombre/año no coinciden con lo declarado: normalizador corregido y 98/98 pruebas locales, pendiente repetir integridad de datos en corrida real. Registro anterior conservado como evidencia del defecto. |
| Correctivo Web con Slack real y correo recibido | REQ-DRF-F5C6BDBF, autorización humana 1c98cbb6-ac23-4254-8cbe-2c9ea5d9a475, outbox processed intento 1; captura del correo aportada por usuario | Una cita cf9d179c-9263-48bf-96fb-2054e92669a7, CONF-SYN064-78BB5BD8, recepción SMTP comprobada. Tarjeta Slack actualizada sin botones. Este caso usó formulario; Gemini dentro de la misma transacción y Telegram correctivo siguen pendientes. |
| Preflight y aislamiento | `scripts/e2e_infra.py status`, `docker inspect`, SQL en solo lectura | Cuatro servicios HTTP 200, worker activo y 24 migraciones. Legacy corre n8n, comparte `n8n_data` y no publica puertos. Los workflows Mazda activos usan webhooks HTTP. Compose atiende `:5678` y TEST tiene volumen separado. |
| Correctivo Web antes de decisión | Bridge #292/#293, `REQ-DRF-7DB65355`, hold `a7b429a4-af73-41b7-978a-5e9fe83d51fa` | `pending_parts_verification`, hold activo, cero decisiones, outbox y citas. Pendiente decisión humana en Panel DEV de SYN-064. |
| Correctivo Web autorizado por humano | Evento `99437d20-ddd9-4c0a-9870-6752691626e7`, outbox `2f047892-4868-43b6-850a-093547231cdd` | Worker automático procesó en 1 intento. Una cita `81ef2841-31df-4085-9d4b-35296881150d`, código `CONF-SYN064-16961D94`, estado `confirmed`. Correo y Slack reales pendientes. El procesamiento manual del Panel requiere agregar su ruta al proxy DEV. |
| Gemini con herramienta local | Adapter #294, IA_agentTools #295 | Gemini y `Consultar Sucursales Mazda` ejecutados en la consulta Web. Sin persistencia. |
| Síntoma crítico | Adapter #296, IA_agentTools #297 | Gemini, orientación a asistencia humana, `escalated_to_human`, sin persistencia ni cita. `safety_alert=false` en Adapter. Pendiente validar señal prioritaria y aviso a una persona. |
| Preventivo Web y consentimiento | Bridge #298/#299, `REQ-DRF-17C46071` | Intento sin consentimiento bloqueado en UI. Tras consentir se comprobó hold de 60 minutos y cero citas. Correo `skipped`. |
| Mensaje de correo y replay de apartado | Bridge #300/#301/#302, `REQ-DRF-E4333813`, hold `0b293eea-92d5-436e-b628-f4910a161e9a` | La tarjeta y el chat mostraron que el correo no se envió. Mismo hold en el replay, un solo draft, cero citas y cero tokens de correo. |
| Firma Slack inválida | POST local a `/api/v1/slack/interactions` | `401 SLACK_SIGNATURE_INVALID`. Flujo con Slack real pendiente. |
| Replay de confirmación correctiva | Misma clave original del outbox de `REQ-DRF-7DB65355` | HTTP 200, `idempotent_replay=true`, mismo ID de cita y una sola cita. |
| Preventivo Web con SMTP real y confirmación del cliente | Bridge #304/#305, `REQ-DRF-50F1890C`, correo `sent`, cliente recibió y confirmó el enlace | Una cita `77189fd0-13bc-4250-af75-6fbfbabfd01c`, código `CONF-SYN064-8612338B`, solicitud/cita `confirmed`, hold convertido, registro de correo confirmado y cero eventos de asesor. Replay del enlace pendiente. |
| Replay del enlace preventivo | Cliente reabrió el correo de `REQ-DRF-50F1890C`; consulta SQL posterior | Mensaje de confirmación previa y mismo código `CONF-SYN064-8612338B`. Una sola cita en BD. |
| Preventivo Telegram con Gemini y SMTP | Entrada real #314/#315 bloqueada por apellido; regla opcional corregida; reintento controlado con mismos IDs → #316/#317 | `REQ-DRF-CA1F5EBD`, hold 60 min y correo sent; respuesta enviada al chat. Apellido null, un hold y cero citas. Pendiente recepción y confirmación del cliente. |
| Confirmación preventiva Telegram por el cliente | Usuario recibió y confirmó el enlace de `REQ-DRF-CA1F5EBD`; SQL posterior | Una cita `eadb5377-ba9a-4dff-8842-d27cffa6cc03`, confirmed, código `CONF-SYN064-BF945049`. Se completó el apellido sintético «Prueba» por autorización del usuario al confirmar la regla obligatoria. Validación obligatoria aplicada después a portal/API/workflows y probada por separado. |
| Ruta manual de cola DEV corregida | Proxy y cliente actualizados; proxy reiniciado | 14/14 pruebas proxy y 9/9 sesión. Endpoint vivo rechaza ausencia de JWT y JWT inválido con 401. Pendiente clic autenticado en navegador. |
| Slack, SMTP y Telegram reales | Inventario efectivo de DEV | Falta verificar app/canal Slack dedicado y publicar su workflow de aviso. SMTP no configurado en API DEV. Secreto Telegram ausente en n8n DEV. Pendientes proveedores dedicados y autorización concreta para registro de webhooks o exposición. |

El siguiente paso es que el asesor sintético de SYN-064 abra `REQ-DRF-7DB65355` en `http://127.0.0.1:4173/`, revise refacciones y registre la decisión humana. Después, verificar el evento, la continuación outbox, una sola cita y el replay. El aprobado de esta prueba por Panel deja pendiente el recorrido con Slack real.

## 1. Topología de componentes

1. **Base de datos y Auth (`Supabase`):** migraciones `001`–`016` + datos semilla sintéticos en `local`/`test`.
2. **API transaccional (`FastAPI`):** `uvicorn api.main:app` (`/health`, `/api/v1/branches`, `/requests/draft`, `/availability/holds`, `/approvals/decision`, `/appointments`, `/slack/interactions`).
3. **Worker Outbox (`api.jobs.process_booking_outbox`):** reclama eventos en `booking_continuation_outbox` y confirma citas llamando a `POST /api/v1/appointments` con `X-API-Key`.
4. **Proxy y Portal Web (`scripts/dev_panel_server.py` en local / reverse proxy TLS en test-prod):** sirve `frontend/chat.html` y `frontend/index.html`.
5. **Orquestación (`n8n`):** `n8n-dev` local en `:5678`, ligado solo a loopback y gestionado por `infra/docker-compose.dev.yml`; reutiliza el volumen `n8n_data`. `n8n-test` vive aparte en `:5679` con volumen y compose independientes. Los workflows versionados empiezan inactivos (`active: false`) y se prueban primero en DEV mediante webhook de prueba o se activan solo en DEV para una prueba local controlada.

---

## 2. Matriz de configuración por entorno

| Variable | `local` (Modalidad A) | `test` (QA) | `prod` |
|---|---|---|---|
| `SUPABASE_URL` | `http://127.0.0.1:54321` | `https://<proyecto-test>.supabase.co` | `https://<proyecto-prod>.supabase.co` |
| `SUPABASE_ANON_KEY` | Generada por `supabase status` | Anon key de `test` | Anon key de `prod` |
| `SUPABASE_SERVICE_ROLE_KEY` | Generada por `supabase status` | Secret manager `test` | Secret manager `prod` |
| `API_INTERNAL_TOKEN` | Aleatorio local (`bootstrap-local`) | Secreto rotado QA (`>= 32` chars) | Secreto rotado Prod (`>= 32` chars) |
| `API_BASE_URL` | `http://127.0.0.1:8000` | URL interna HTTPS/VPC API `test` | URL interna HTTPS/VPC API `prod` |
| `SLACK_*` | Opcional (solo Modalidad B) | App Slack QA dedicada | App Slack Producción dedicada |
| `TELEGRAM_WEBHOOK_SECRET_TOKEN` | Opcional (solo Modalidad B) | Token `[A-Za-z0-9_-]{16,256}` | Token `[A-Za-z0-9_-]{16,256}` |

---

## 3. Procedimiento automatizado en `local` (Modalidad A — E2E completo)

Desde la raíz del repositorio en una rama de trabajo `feature/*`, `fix/*` o `docs/*` (nunca desde `main`):

```bash
# 1. Asegurar Supabase local arriba (sin resetear si ya tiene datos válidos)
./node_modules/.bin/supabase status

# 2. Generar secrets/deploy.dev.env (sin imprimir secretos) y preparar asesor sintético
.venv/bin/python scripts/e2e_infra.py bootstrap-local

# 3. Construir/levantar API, worker y n8n DEV en Compose; el script inicia el Proxy + Portal Web (:4173)
.venv/bin/python scripts/e2e_infra.py up

# 4. Verificar Supabase, FastAPI, worker/outbox, Proxy/Portal y n8n DEV
.venv/bin/python scripts/e2e_infra.py preflight --env local --check-services
```

`up` y `down` se limitan a `api-dev`, `worker-dev`, `n8n-dev` y el proxy local. Supabase local se administra con Supabase CLI. No usan `infra/docker-compose.n8n-env.yml`, no llaman a `secrets/deploy_env.sh` y no modifican `n8n-test`.

#### Estado operativo del perfil local DEV

- `infra/docker-compose.dev.yml` administra `mazda-posventa-n8n-dev` en `127.0.0.1:5678` y reutiliza `n8n_data`; el perfil TEST es independiente (`n8n-test`, `:5679`, `infra_n8n_test_data`). No copiar volúmenes ni variables entre perfiles.
- En n8n DEV están publicados `Mazda Posventa - Multichannel Adapter DEV`, `Mazda Posventa - IA_agentTools Orchestrator DEV` y Availability Bridge. El estado publicado vive en la base local de n8n y persiste en su volumen; los JSON sanitizados versionados conservan `active: false` para no activar workflows automáticamente al importar.
- La consulta sintética `/horarios SYN-043 2026-12-01` desde el chat del portal comprobó Web → Adapter → FastAPI local y devolvió disponibilidad. No creó draft/hold/cita. Esta evidencia no cubre Gemini, Telegram, Slack, SMTP ni el flujo transaccional.
- Availability Bridge rechaza entradas inválidas con HTTP 422 antes de llamar a FastAPI. Antes del E2E de escritura, confirmar que su credencial Header Auth corresponde al token interno de API DEV. Un hold con UUID ficticios debe devolver el error de horario inexistente. Request Persistence permanece sin publicar. La confirmación correctiva requiere un evento de aprobación vigente vinculado al apartado.
- Para volver a publicar/despublicar workflows, hacerlo solo en la instancia `http://127.0.0.1:5678` y documentar el estado; verificar que el puerto del navegador sea `5678`, nunca `5679`. Nunca usar despliegue TEST como método de sincronización de DEV.

### Flujo de prueba E2E (Modalidad A)

1. Abrir **Chatbot Web**: `http://127.0.0.1:4173/chat.html`
   - Consultar disponibilidad (`SYN-064`), seleccionar horario (crea 1 borrador + 1 apartado temporal) y enviar solicitud (reutiliza `existing_request_id` y `existing_hold`, `appointment_confirmed = false`).
2. Abrir **Panel del Asesor**: `http://127.0.0.1:4173/`
   - Iniciar sesión con el asesor sintético (`SYN-064`) y autorizar la solicitud (`outcome = pending_confirmation`).
3. El **Worker Outbox** de Compose procesa la continuación de manera continua. Para inspección puntual, solo si el worker Compose está detenido, se puede ejecutar el modo de una sola vez:
   ```bash
   .venv/bin/python scripts/e2e_infra.py run-outbox
   ```
4. Verificar en Supabase local (`appointments` + `booking_continuation_outbox`) que la cita quedó `confirmed` con `confirmation_code` y el outbox en `processed`.
5. Al terminar, apagar los servicios DEV administrados (Supabase local y TEST permanecen intactos):
   ```bash
   .venv/bin/python scripts/e2e_infra.py down
   ```

---

## 4. Extensión a Modalidad B (Slack y/o Telegram reales en local)

1. Exponer con túnel HTTPS:
   - `:8000` → URL pública para Slack Interactivity (`https://<tu-tunel-api>/api/v1/slack/interactions`).
   - `:5678` → URL pública (`N8N_PUBLIC_WEBHOOK_BASE`) para Telegram (`https://<tu-tunel-n8n>/webhook/v1/mazda-posventa/telegram-adapter`).
2. Completar `SLACK_*` en `secrets/deploy.dev.env` (con `SLACK_ADVISOR_MAPPING` apuntando al `user_id` del asesor sintético) y validar:
   ```bash
   .venv/bin/python scripts/e2e_infra.py preflight --env local --require-slack --require-telegram --check-services
   ```
3. Registrar webhook Telegram con `secret_token` obligatorio:
   ```bash
   .venv/bin/python scripts/register_telegram_webhook.py
   ```
4. Activar manualmente los workflows en n8n solo durante la ventana de prueba y desactivarlos al concluir.

---

## 5. Replicación en `test` y `producción`

1. **Base de datos:** aplicar migraciones `001`–`016` en orden mediante pipeline controlado (nunca ejecutar seeds sintéticos en `prod`).
2. **Secretos:** inyectar variables mediante gestor de secretos del entorno (GitHub Actions / Vault / Cloud Secret Manager), nunca con `.env` en el repositorio.
3. **Pre-vuelo obligatorio antes de abrir tráfico:**
   ```bash
   python scripts/e2e_infra.py preflight --env test --require-slack --require-telegram
   # o para producción:
   python scripts/e2e_infra.py preflight --env prod --require-slack --require-telegram
   ```
4. **Servicios continuos:**
   - Proceso web/API (`uvicorn api.main:app` detrás de TLS/reverse proxy).
   - Servicio/cron del worker outbox (`python -m api.jobs.process_booking_outbox` o `scripts/e2e_infra.py run-outbox --loop --interval 5`).
   - Instancia n8n con credencial `httpHeaderAuth` (`X-API-Key` = `API_INTERNAL_TOKEN` del entorno) y `TELEGRAM_WEBHOOK_SECRET_TOKEN` único por entorno.

---

## 6. Prerrequisitos y guía paso a paso para promover a `TEST` y `PROD` (`secrets/deploy_env.sh`)

Para automatizar migraciones, compilación Docker (`linux/amd64`), despliegue en Google Cloud Run y promoción de workflows en `n8n`, los archivos privados de configuración y el script de despliegue local se guardan dentro de `secrets/` (excluido de Git en `.gitignore`), junto con `.env.n8n-test` y `.env.n8n-prod` en la raíz (también ignorados por Git).

> **Regla de seguridad:** nunca escribas contraseñas, API keys ni `SUPABASE_DB_URL` dentro de `docs/` o archivos versionados en Git; colócalos únicamente en `secrets/` o `.env.n8n-*`.

### 6.1 Prerrequisitos previos en tu Mac (`macOS Intel / x86_64`)

1. **Docker Desktop** activo y con `buildx` funcionando para compilar imágenes `linux/amd64`.
2. **Google Cloud CLI (`gcloud`)** autenticado y autorizado contra Artifact Registry y Cloud Run:
   ```zsh
   gcloud auth login
   gcloud auth configure-docker us-central1-docker.pkg.dev
   ```
3. **Dependencias del proyecto instaladas:**
   - Node/Supabase CLI (`v3.2+` en `./node_modules/.bin/supabase`): `npm install`
   - Entorno virtual Python (`.venv/bin/python`) con dependencias de `requirements.txt`.
4. **Proyectos remotos aprovisionados previamente en `TEST` y `PROD`:**
   - Proyectos separados en Supabase Cloud (`TEST` y `PROD`).
   - Servicios Cloud Run (`api` y `web`) creados con sus variables de entorno ya configuradas en Cloud Run (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `API_INTERNAL_TOKEN`, `CORS_ALLOWED_ORIGINS`, `WEB_API_BASE_URL`, `WEB_CHAT_WEBHOOK_URL`, `WEB_SUPABASE_URL`).
   - Repositorio Docker en Artifact Registry (`us-central1-docker.pkg.dev/<GCP_PROJECT_ID>/mazda-posventa`).
   - Contenedores locales `n8n-test` (`:5679`) / `n8n-prod` (`:5680`) definidos en `infra/docker-compose.n8n-env.yml`.

---

### 6.2 Paso a paso: cómo obtener cada dato requerido

#### A. Archivo `.env.n8n-test` / `.env.n8n-prod` (basado en `.env.n8n-test.example` y `.env.n8n-prod.example`)

| Variable | Cómo obtenerla |
|---|---|
| `N8N_ENCRYPTION_KEY` | Genera una cadena aleatoria de 32+ caracteres (ej. `openssl rand -hex 24`). Debe conservarse fija por instancia para no perder credenciales guardadas en n8n. |
| `N8N_API_KEY` | Entra a la UI de tu n8n (`http://127.0.0.1:5679` en `test` o `:5680` en `prod`) → **Settings → n8n API → Create an API key**. |
| `TELEGRAM_WEBHOOK_SECRET_TOKEN` | Genera un token propio de 16 a 256 caracteres `[A-Za-z0-9_-]` distinto por ambiente (`openssl rand -hex 24`) y regístralo al configurar el bot con `scripts/register_telegram_webhook.py`. |
| `API_BASE_URL` | URL pública del servicio FastAPI en Cloud Run de ese ambiente (`https://proyectoservicioposventa-api-<env>-...run.app`). |
| `GEMINI_API_KEY` | Google AI Studio (`https://aistudio.google.com/apikey`) → **Create API key** (plan gratuito). |
| `GEMINI_API_URL` | `https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent` (o modelo activo configurado). |

#### B. Archivo local `secrets/deploy.test.env` / `secrets/deploy.prod.env`

| Variable | Dónde y cómo obtenerla |
|---|---|
| `ENV_NAME` | Literal `test` o `prod`. |
| `GCP_PROJECT_ID` | Ejecuta `gcloud projects list` y copia exactamente la columna **`PROJECT_ID`** (en minúsculas, ej. `agenciaescolarservicioposventa`). También aparece en Google Cloud Console en el selector superior de proyecto. |
| `GCP_REGION` | Región donde viven Artifact Registry y Cloud Run (ej. `us-central1`). Confirma con `gcloud run services list`. |
| `CLOUD_RUN_API_SERVICE` / `CLOUD_RUN_WEB_SERVICE` | Nombres exactos de tus servicios en Cloud Run (`gcloud run services list --region us-central1`). |
| `IMAGE_TAG` | Etiqueta de imagen a publicar (`test-latest` o `prod-latest`). |
| `API_URL` / `WEB_URL` | Ejecuta `gcloud run services describe <NOMBRE_SERVICIO> --region us-central1 --format='value(status.url)'`. |
| `SUPABASE_DB_URL` | **Supabase Dashboard** (del proyecto `test` o `prod`) → botón superior **Connect** → pestaña **URI** → **Method: Session pooler** (puerto `5432`, compatible con IPv4 en macOS). Sustituye `[YOUR-PASSWORD]` por la contraseña de BD (**Project Settings → Database → Database password**). **Importante:** escribir sin sintaxis `${...:-}`, p. ej. `SUPABASE_DB_URL="postgresql://postgres.<ref>:<pass>@aws-0-<region>.pooler.supabase.com:5432/postgres"`. |
| `SEED_SQL_FILES` | En `test`, rutas separadas por espacio de seeds idempotentes (ej. `supabase/seed/04-servicios-precios-y-catalogo-mazda.sql`). Todo SQL que vaya a ejecutarse con `supabase db query --file` debe venir envuelto en un único bloque `DO $seed$ BEGIN ... END $seed$;` (requisito de sentencias preparadas en Postgres). En `prod`, **nunca usar seeds sintéticos** (dejar `""` o usar solo catálogos aprobados). |
| `N8N_URL` / `N8N_ENV_FILE` | `http://127.0.0.1:5679` + `.env.n8n-test` (para `test`) o `http://127.0.0.1:5680` + `.env.n8n-prod` (para `prod`). |
| `N8N_HTTP_HEADER_CRED_ID` | En la UI de n8n (`Credentials`) abre tu credencial **Header Auth** (`X-API-Key` con el valor de `API_INTERNAL_TOKEN` de ese ambiente) y copia el ID al final de la URL del navegador (`/credentials/<ID>`), o consulta `GET /api/v1/credentials` con tu `N8N_API_KEY`. |
| `N8N_TELEGRAM_CRED_ID` | En n8n (`Credentials`) abre la credencial **Telegram API** del bot de ese ambiente y copia su `<ID>`. |
| `N8N_GEMINI_CRED_ID` | En n8n (`Credentials`) abre la credencial **Google Gemini (PaLM) API** y copia su `<ID>`. |

---

### 6.3 Ejecución y banderas de `secrets/deploy_env.sh`

1. **Simulación previa (sin cambios remotos):**
   ```zsh
   ./secrets/deploy_env.sh test --dry-run
   ```
2. **Despliegue completo a `TEST`:**
   ```zsh
   ./secrets/deploy_env.sh test
   ```
3. **Despliegue selectivo (solo lo que necesites):**
   - Solo BD y verificación: `./secrets/deploy_env.sh test --skip-api --skip-web --skip-n8n`
   - Solo API y Web (sin BD ni n8n): `./secrets/deploy_env.sh test --skip-db --skip-n8n`
   - Recrear contenedor n8n si editaste `.env.n8n-test`: `./secrets/deploy_env.sh test --recreate-n8n`
4. **Promoción controlada a `PROD` (exige escribir `PROD` o pasar `--yes-prod`):**
   ```zsh
   ./secrets/deploy_env.sh prod --dry-run
   ./secrets/deploy_env.sh prod
   ```
