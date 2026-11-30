# Memory.md - Continuidad compartida entre agentes

## -- Estado actual
- Rama vigente: `feature/e2e-infra-automation`; consultar `git rev-parse HEAD` al tomar cada relevo para conocer el SHA vigente.
- **2026-11-30 — DEV preparado:** Compose administra `n8n-dev` en `127.0.0.1:5678` con el volumen histórico `n8n_data`; `n8n-test` sigue en `:5679` con volumen separado. Publicados en n8n DEV el Multichannel Adapter, `IA_agentTools` y Availability Bridge; no se tocó TEST. `scripts/e2e_infra.py status` pasó Supabase REST, FastAPI, portal, n8n y worker.
- **Causa del 404 anterior:** los webhooks del Adapter en el JSON sanitizado no tenían `webhookId`; se agregaron UUID estables también a Availability Bridge y Request Persistence. Tras importar el Adapter en n8n DEV, publicar el workflow habilitó el endpoint de producción.
- **Smoke comprobado desde el portal:** `http://127.0.0.1:4173/chat.html` cargó sucursales, servicios y horarios sintéticos; el chat consultó `/horarios SYN-043 2026-12-01` y devolvió 18 horarios vía n8n DEV → FastAPI, `appointment_confirmed=false`. No creó solicitud, hold ni cita. No se probó Gemini en esta llamada, Telegram, Slack ni SMTP.
- **Archivos de este cambio:** `AGENTS.md`, `Memory.md`, `docs/DECISIONES_TECNICAS.md`, `docs/PROJECT_STATUS.md`, `docs/arquitectura/runbook-e2e-despliegue.md`, `infra/docker-compose.dev.yml`, 3 workflows JSON sanitizados y `scripts/e2e_infra.py`. `requirements.txt` conserva un cambio whitespace previo y debe quedar fuera del commit.
- **Bridge DEV publicado y validado:** se corrigieron los tres IF con un operador booleano explícito. Con JSON vacío, los tres webhooks y sus tres rutas en el proxy respondieron `422 VALIDATION_ERROR`. Un hold con identificadores ficticios llegó a FastAPI y devolvió `401 INVALID_API_KEY`. Sincronizar Header Auth con el token de API DEV, repetir la prueba sin escritura y continuar el E2E sintético. Request Persistence sigue sin publicar. Las pruebas no crearon registros de negocio y TEST quedó intacto.
- **Validador:** `python3 -m py_compile scripts/e2e_infra.py`, `docker compose -f infra/docker-compose.dev.yml config -q`, preflight local y consulta de lectura Web aprobados. No se ejecutó reserva, workflow de persistencia, outbox, ni pruebas automatizadas.
- **Handoff:** cambios de DEV documentados, comprometidos y enviados a `origin/feature/e2e-infra-automation`; consultar `git log -1` para SHA vigente. Leer `AGENTS.md`, `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md`, `docs/DECISIONES_TECNICAS.md` y revisar `git status`. `requirements.txt` mantiene una modificación whitespace local ajena a este commit: preservarla y excluirla. No tocar `TEST`. Próxima etapa: E2E sintético de escritura con aislamiento, asesor autenticado, aprobación y revisión de rechazo/idempotencia/recuperación.
- **E2E backend DEV ejecutada:** migrations `017`–`024` aplicadas solo local; seed `04` ejecutado. Sin reset. Proyecto local empezó con cero datos transaccionales.
- Verificado: aprobación sintética con `mark_parts_available` + `authorize` → outbox procesado/cita confirmada; replay de confirmación devolvió mismo ID e `idempotent_replay=true`. Rechazo → estado `rejected`, cero citas. Recuperación ante fallo de conexión → outbox procesado y cita confirmada en intento 2.
- Limitación: E2E cubrió FastAPI, Supabase Auth/PostgREST/PostgreSQL local y worker; no navegador, workflows n8n, Slack, Telegram, Gemini ni SMTP externo. Datos sintéticos permanecen en DEV para auditoría; no se hizo limpieza/reset.
- API y worker se reconstruyeron desde este checkout porque sus contenedores previos eran del 2026-11-25. Al cierre API healthy (`/health` 200) y worker running.
- 2026-11-30: prueba sintética Web en n8n local: ejecución Adapter #271 y orquestador #272. El portal respondió solo «Solicitud procesada»; Adapter registró `outcome=clarification_required`, `intent=ambiguous`, `message_es` vacío y `can_persist=false`. La ejecución #272 recibió el webhook (122 ms), pero solo muestra `Webhook Entrada`; validación, Gemini, herramientas y persistencia no quedaron comprobados. No se vio ejecución del nodo de persistencia; no se verificó la BD por consulta independiente.
- Limpieza de prueba: `Llamar Orquestador Central` quedó restaurado a `/webhook/dev/mazda-posventa/orchestrator-ia-agent-tools`, verificado tras recargar el editor. Workflow no publicado (`Publish` visible), Telegram Trigger desactivado y proxy temporal `:4174` detenido.
- 2026-11-30, comparación de TEST vs DEV: los workflows publicados en `n8n-test` y los JSON versionados incluyen ramas que faltaban en los dos workflows vivos locales. TEST usa API Cloud Run; DEV debe usar `host.docker.internal:8000` y webhook n8n local. El desfase estructural no prueba por sí solo la causa de la ejecución #272 detenida en `Webhook Entrada`.
- Actualización n8n DEV previa al smoke: importados por sus IDs existentes `Mazda Posventa - Multichannel Adapter DEV` (15→22 nodos) y `Mazda Posventa - IA_agentTools Orchestrator DEV` (17→20). Se conservaron referencias de credenciales locales. En ese punto ambos seguían inactivos; el estado operativo actual aparece al inicio de esta sección.
- Respaldo previo a importar: `/private/tmp/mazda-dev-workflows-before-compare.json` (export de los 12 workflows locales, sin secretos descifrados). Verificación posterior: mismos IDs, 12 workflows total, ambos `active=false`, endpoints API locales y credenciales asociadas; editor mostró las ramas añadidas.
- Siguiente paso en ese momento: repetir prueba Web con solicitud sintética y trazar ejecución downstream; no activar/publicar ni usar Telegram externo mientras la causa del 404 no estuviera identificada.
- 2026-11-30: `IA_agentTools` sí pasó una consulta sintética de solo lectura en webhook-test: HTTP 200, `outcome=ok`, `intent=appointment_availability`; se invocó Gemini y `Consultar Sucursales Mazda` devolvió SYN-043 ficticia desde FastAPI local. `request_persisted=false`, sin número de solicitud ni notificación; ejecución ~66 s. Evidencia limitada a esta consulta, no valida persistencia ni flujo completo.
- 2026-11-30: la primera prueba del Adapter Web devolvió HTTP 404 `webhook ... is not registered`; logs mostraron `unknown webhook`. Diagnóstico posterior: faltaba `webhookId` en los nodos de webhook sanitizados. El listener de prueba se detuvo; la causa se corrigió con IDs estables y publicación controlada exclusivamente en DEV local, seguida de smoke Web de solo lectura.
- Hallazgo pendiente: draft con `channel="api"` responde 422 por `customers_preferred_contact_channel_check`; transacción no crea fila. Escenario ejecutado con `channel="web"`. Revisar normalización del canal API.
- Rama activa: `feature/e2e-infra-automation`. Todo el trabajo reciente se encuentra en esta rama (prohibido commit directo a `main`).
- Implementado y validado en pruebas unitarias/deterministas (90/90 `unittest` OK, 2026-11-29):
  - `api/email_service.py`: encabezados RFC 5322 (`Date`, `Message-ID`), bitácora SMTP enmascarada y recuadro amarillo pastel degradado en acuse correctivo.
  - Workflows n8n (`IA_agentTools-orchestrator` y `Multichannel Adapter`): candados anti-invención en prompt, esquema JSON y validación determinista de VIN, placas, correo, teléfono y horario elegido, evitando confirmaciones falsas.
  - `python/test_vin_and_reschedule.py`: prueba `test_anti_hallucination_vin_slot_and_email_rfc_headers` ejecutando `node` sobre nodos JS del adaptador.
- Desplegado en ambiente remoto `TEST` (verificado por smoke HTTP y prueba viva en `n8n-test`, 2026-11-28/29):
  - Web `proyectoservicioposventa-web-test-00020-d7s` y API `proyectoservicioposventa-api-test-00038-5l7` (`200 OK` en `/health`, `services` 20, `catalog` 132, `chat.html`).
  - `n8n-test` (`http://127.0.0.1:5679`) con 6 workflows activos; verificado que `"mazda 3 2021, con 49999km, ACEPTO"` sin VIN ni hora devuelve `request_id: null` y solicita datos reales.
- Simulado / Mock en `unittest`: se usa FastAPI `TestClient` y `SmtpQaMockServer` local (no sustituyen una corrida E2E completa con Supabase+Worker reales).
- Entorno local Docker verificado: `docker Desktop x86_64 29.9.3` vía socket `/Users/rodolfoemmanuelanaya/.docker/run/docker.sock`; activos `supabase_*_mazda-posventa-agent` (54321/54322), `supabase_*_mazda-approval-v2-isolated`, `mazda-posventa-api-dev` (8000), `mazda-posventa-worker-dev`, `n8n` (5678) y `mazda-posventa-n8n-test` (5679).
- Migraciones versionadas en `supabase/migrations/`: 24 archivos (última `20261127002400_corrective_hold_until_advisor_review.sql`).
- Contraste Antigravity 2026-11-29: BD local tiene aplicadas solo `001`–`016`, mientras el repositorio tiene `001`–`024`; falta aplicar localmente `017`–`024` y seed `04` para el escenario E2E completo. La BD se reporta vacía de requests/apartados/outbox/citas. Estos datos provienen del reporte del agente; requieren verificación de solo lectura en Codex antes de usarlos.
- Archivo fuera de alcance preservado sin editar: `requirements.txt` (espacio suelto al final en disco, no incluido en commit).

## -- Decisiones y por qué
- **Alcance congelado (2026-11-29):** diseño empresarial ampliable para múltiples agencias; demostración académica con datos sintéticos preservando FastAPI, Supabase, n8n, worker/outbox y canales (sin ERP ni sistemas productivos Mazda).
- **Autonomía graduada obligatoria por riesgo (Rúbrica U3-T3.4):**
  - Nivel 1 preventivo ordinario = HOTL; con consentimiento, disponibilidad, deduplicación e idempotencia, confirmación por correo (1 h) sin HITL innecesario.
  - Nivel 2 correctivo no crítico = IA recopila síntomas y clasifica preliminarmente; apartado queda pendiente de evaluación y autorización de asesor humano.
  - Nivel 3 correctivo crítico = escalamiento humano prioritario; sin diagnóstico definitivo ni autorización irreversible por IA.
- **Anti-invención estricta en IA + n8n:** nunca fiarse solo del prompt; `Evaluar Persistencia` exige procedencia literal del usuario para VIN/contacto/horario y `Formatear Respuesta Canal` bloquea textos de confirmación falsa cuando `hasHold` es falso.
- **Continuidad transversal (`AGENTS.md` + `Memory.md`):** máximo 100 líneas, sin secretos ni PII, aplicable a Codex y Antigravity.

## -- Aprendizaje y errores a evitar
- En casos como `REQ-DRF-E595FBFF`, si el formulario web enviaba `service_code` correctivo de fondo junto con un turno preventivo en chat, el código residual del formulario ganaba sobre la intención del chat; ya se corrigió dando prioridad al servicio extraído compatible.
- No equiparar `unittest` con mocks o `TestClient` a una prueba E2E real contra Postgres + Auth + Worker locales.
- Nunca volcar `supabase status`, `.env*` ni `secrets/deploy.*.env` completos (contienen llaves/contraseñas).
- `secrets/deploy_env.sh test` apunta a recursos remotos TEST; no usarlo para pruebas locales DEV.
- No aplicar migraciones ni seed para E2E hasta autorización: cambia el esquema/datos locales aunque el estado reportado no tenga transacciones. Docker requiere acceso aprobado al socket del usuario.

## -- Pendientes y bloqueos
- **P1 (Validación visual TEST):** confirmar en bandeja real de correo el nuevo recuadro amarillo pastel degradado tras una solicitud correctiva.
- **P1 (E2E local DEV pendiente):** ejecutar y documentar corrida reproducible contra Supabase local (`54321`), API (`8000`) y `worker-dev` con asesor sintético JWT, cubriendo: draft, hold, aprobación previa, worker outbox, replay idempotente, rechazo y fallo temporal controlado (evitando choque con procesos en `mazda-approval-v2-isolated`).
- **E2E backend parcialmente demostrado:** flujo de aprobación, hold, worker, replay, rechazo y retry controlado probados el 2026-11-29; falta navegador/portal y n8n/canales para considerarlo integral. Ver `docs/PROJECT_STATUS.md`.
- Revisar/fijar compatibilidad de `channel="api"` en `create_draft_service_request`; no ocultar el 422 usando otra etiqueta de canal en una futura prueba de contrato.
- **P1 (CI/CD):** definir workflows en `.github/workflows` (actualmente inexistentes).
- **P2:** revisar Pull Request de `feature/e2e-infra-automation` hacia `main` y recopilar evidencias para la rúbrica académica.
