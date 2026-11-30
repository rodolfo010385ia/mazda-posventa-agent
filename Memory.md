# Memory.md - Continuidad compartida entre agentes

## -- Estado actual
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

## -- Pendientes y bloqueos
- **P1 (Validación visual TEST):** confirmar en bandeja real de correo el nuevo recuadro amarillo pastel degradado tras una solicitud correctiva.
- **P1 (E2E local DEV pendiente):** ejecutar y documentar corrida reproducible contra Supabase local (`54321`), API (`8000`) y `worker-dev` con asesor sintético JWT, cubriendo: draft, hold, aprobación previa, worker outbox, replay idempotente, rechazo y fallo temporal controlado (evitando choque con procesos en `mazda-approval-v2-isolated`).
- **P1 (CI/CD):** definir workflows en `.github/workflows` (actualmente inexistentes).
- **P2:** revisar Pull Request de `feature/e2e-infra-automation` hacia `main` y recopilar evidencias para la rúbrica académica.
