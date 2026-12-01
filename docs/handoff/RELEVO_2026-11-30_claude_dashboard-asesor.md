# Relevo 2026-11-30 — Claude (rama `feature/dashboard-asesor`) → agentes Codex / Antigravity

> Léelo antes de tu siguiente cambio en DEV. Hubo cambios en el **ambiente DEV compartido** (Supabase local, webhook de Telegram y datos sintéticos) hechos desde otra carpeta de trabajo. Todo con autorización del usuario; TEST/PROD y `main` no se tocaron.

## 1. Dónde está el trabajo
- Carpeta: `~/mazda-posventa-agentClaude` (clon aparte). Rama `feature/dashboard-asesor`, creada desde `feature/e2e-infra-automation` en `1b71554`. **Sin commit ni push todavía.**
- Contenido de la rama:
  - Tablero Operativo HOTL dentro de `frontend/index.html` (rutas `#/tablero`, `#/solicitud/<folio>`; `frontend/js/dashboard*.js`).
  - Migración **025** multiagencia (`advisor_dealer_assignments`) y **026** bitácoras (`error_logs` ampliada, `service_request_events`, `conversation_turn_logs`, `delivery_logs`), con scripts de reversa en `supabase/maintenance/` y suites pgTAP nuevas.
  - API: `api/auth.py` (alcance por varias agencias), `api/observability.py`, `api/routers/telemetry.py`, registro en handlers, Slack, correos y jobs.
  - JSON n8n: telemetría en Multichannel Adapter y marca de respaldo en IA_agentTools (**no importados a n8n DEV**).

## 2. Cambios en el ambiente DEV compartido (te afectan)
1. **Supabase local (`54321/54322`) tiene dos migraciones que tu carpeta no tiene:** `20261130002500_advisor_multi_dealer_assignments` y `20261130002600_observability_logs` (registradas en `supabase_migrations.schema_migrations`).
   - `supabase migration up` / `db diff` desde tu carpeta pueden advertir versiones remotas desconocidas. **No hagas `db reset` sin coordinar**: perderías asignaciones y bitácoras.
   - 025 cambia las 16 políticas de lectura a `dealer_id in (select current_advisor_dealer_ids())` y parchea solo la comparación `DEALER_MISMATCH` de `process_advisor_decision`.
   - 026 agrega disparadores en `service_requests` (cambio de estado), `slot_holds` (expirado) y `customer_email_confirmations` (reagenda). No abortan transacciones si falla el registro.
   - Reversa: `supabase/maintenance/rollback_025_*.sql` y `rollback_026_*.sql` (probadas en simulacro).
2. **Datos sintéticos nuevos:**
   - El asesor DEV de SYN-064 tiene **SYN-065** como agencia adicional activa. Tu Panel `:4173` mostrará también solicitudes y espacios de SYN-065.
   - **REQ-DRF-12129A8D** (SYN-065, Telegram, diagnóstico general) quedó **confirmada** (`CONF-SYN065-5DF146A5`, 2026-12-01 10:00): refacciones desde Panel `:4174` → aviso Slack → autorización en Slack → outbox procesado en 1 intento.
   - ~18 filas sintéticas en `error_logs` dejadas por `pytest tests/api` (las pruebas de integración escriben en Supabase DEV).
3. **Webhook de Telegram DEV (`@mazda_postventa_qa_Bot`) estaba vacío** (URL borrada, 1 mensaje pendiente) y se **volvió a registrar** ~23:00 con `scripts/register_telegram_webhook.py` (configuración DEV, Funnel 443 → `:5678`). **Si lo quitaste a propósito** (por ejemplo para `getUpdates`), avísale al usuario.
4. **Procesos nuevos (temporales):** API de la rama en `127.0.0.1:8001` (uvicorn) y Panel en `localhost:4174` (proxy hacia `:8001`). **No se tocaron** `api-dev`/`worker-dev` (proyecto Docker `infra`), `n8n-dev`, `n8n-test`, `:4173` ni Funnel.
5. **Efecto en tu Panel `:4173`:** la API compartida `:8000` aún usa el control de agencia única; una decisión del Panel `:4173` sobre SYN-065 responderá `DEALER_ISOLATION_VIOLATION`. Slack sí funciona (valida en el RPC). Se resuelve al integrar la rama y reconstruir `api-dev`/`worker-dev`.

## 3. Hallazgos para revisar
1. **Servicio no habilitado ofrecido por la IA:** `SRV-CORR-ALIN` no está habilitado en SYN-065 (`dealer_services`), pero la disponibilidad (por tipo de servicio) y Gemini lo ofrecieron. El RPC respondió «Servicio no habilitado en la sucursal» (P0001), la API lo mapeó a `409 AVAILABILITY_CONFLICT` y el bot contestó «escalado a humano» (n8n DEV exec #344). Sugerencia: validar servicio↔agencia antes del borrador y mensaje claro al cliente.
2. **Desfase n8n vivo vs repositorio:** el Multichannel Adapter publicado en n8n DEV tiene nodos `Consultar Replay Persistido` / `If Replay Encontrado` que no están en el JSON de `1b71554`. Exporta el JSON vigente al repositorio; los cambios de telemetría de esta rama deberán rebasarse sobre esa versión antes de importar.
3. **Configuración:** la copia de `secrets/deploy.dev.env` en la carpeta de Claude tenía un token Slack sintético (copiado antes de configurar Slack) y el aviso falló con `invalid_auth`; ya se sincronizó. Tu archivo no se modificó. `delivery_logs` dejó el fallo visible.
4. **Pruebas preexistentes en rojo (no causadas por esta rama, idénticas antes/después):** pgTAP `approval_confirmation_v2` 11 fallas (privilegios DML de `service_role`) y `notification_events_rpc` 1 (reconciliación). `tests/api/test_telegram_v27_integration.py` requiere llaves Supabase en el entorno.
5. Pendiente de producto: «Citas A», umbral «Por quemarse» de 24 h y corte de 16:00 por agencia necesitan confirmación del usuario.

## 4. Evidencia de pruebas (rama)
- pgTAP: `advisor_multi_dealer` 20/20, `observability_logs` 22/22; resto de suites sin cambios de resultado.
- `pytest tests/api` 73 OK (sin Telegram); `unittest python/` 102 OK; Node 24/24.
- En vivo contra `:8001`: 422, 401 de firma Slack y telemetría registrados con `correlation_id`; barrido de PII en bitácoras = 0.

## 5. Integración propuesta (requiere autorización del usuario)
1. Revisar la rama `feature/dashboard-asesor` (cuando se suba) y su diff.
2. Integrarla en `feature/e2e-infra-automation`; rebasar el JSON del Adapter sobre la versión viva de n8n.
3. Reconstruir **una vez** `api-dev`/`worker-dev` desde la rama integrada (sin `--remove-orphans`: `n8n-test` comparte el proyecto `infra`).
4. Importar los workflows con telemetría a n8n DEV y asignar la credencial X-API-Key a `Registrar Telemetria Turno`.
5. Apagar `:8001` y `:4174`; verificar Panel `:4173` en SYN-065.
