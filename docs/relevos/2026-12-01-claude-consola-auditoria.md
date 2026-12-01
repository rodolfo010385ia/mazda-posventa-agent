# Relevo 2026-12-01 — Claude: Consola de auditoría, Fase 1

> Rama `feature/tablero-log-monitoreo-telemetria` (desde `main` `ca251b5`), sin commit ni push al escribir esto. TEST/PROD sin cambios.

## Cambios en el ambiente DEV compartido
1. **Supabase local:** migración `20261201002700_audit_events_console` aplicada y registrada en `supabase_migrations.schema_migrations`. Tu carpeta no tiene el archivo hasta integrar la rama; no hagas `db reset` sin coordinar. Reversa: `supabase/maintenance/rollback_027_audit_events_console.sql`.
2. **Datos:** el asesor DEV (SYN-064 + SYN-065) ahora tiene **rol `admin`** por decisión del usuario. Efecto: puede autorizar/rechazar casos críticos de seguridad en el Panel y en Slack. Reversible con `update public.advisor_profiles set role='advisor' where ...`.
3. **Procesos temporales de esta rama:** API en `127.0.0.1:8002` y consola en `localhost:4175`. No se tocaron `api-dev`/`worker-dev` (`:8000`), n8n, `:4173` ni `:4174`.
4. **Ejecutar `pytest tests/api` escribe en Supabase DEV** (pruebas de integración): ahora también deja eventos sintéticos en `audit_events`.

## Qué hace
- `audit_events` guarda entrada y salida completas (JSON, recorte 64 KB, retención 30 días) de cada petición a la API, de los correos y de los avisos de Slack. Credenciales siempre ocultas. `AUDIT_PAYLOAD_MODE=full|masked|off` (PROD por decidir).
- Lectura solo admin mediante `audit_list_events`, `audit_get_event`, `audit_summary` y `audit_trace` (une auditoría, `service_request_events`, `approval_events`, `delivery_logs`, `error_logs` y `conversation_turn_logs`).
- Consola `frontend/auditoria.html` con inicio de sesión propio: Resumen, Eventos y Traza.

## Para integrar (con autorización del usuario)
1. Revisar el PR de la rama cuando exista.
2. Integrar a `main` y reconstruir una vez `api-dev`/`worker-dev` para que n8n y Telegram (que llaman a `:8000`) también queden auditados.
3. Fase 2 ya resuelta sin tocar workflows (ver abajo): basta configurar `N8N_API_KEY` de solo lectura en el ambiente donde corra el worker.

## Fase 2 (misma rama)
- Migración `20261201002800_audit_n8n_collector` aplicada en DEV (estado del colector, `event_key`, lecturas por conversación). Reversa en `supabase/maintenance/`.
- Colector `python -m api.jobs.collect_n8n_executions` con `N8N_API_KEY` de **solo lectura** (en `secrets/deploy.dev.env`). Lee ejecuciones; no modifica workflows. El worker lo corre cada 60 s si hay llave.
- **Rotar `TELEGRAM_WEBHOOK_SECRET_TOKEN` de DEV:** su valor se imprimió en la sesión local de Claude al inspeccionar una ejecución (no salió del equipo ni está en Git).

## Fase 3 (misma rama)
- Migración `20261201002900_audit_findings_rules` aplicada en DEV: `audit_findings` y 10 reglas (`audit_detect_findings`), revisión solo admin. Reversa en `supabase/maintenance/`.
- Nuevo endpoint público `POST /api/v1/client-errors` y `frontend/js/error-reporter.js` cargado en `index.html`, `chat.html` y `auditoria.html`. El proxy `dev_panel_server.py` permite esa ruta sin JWT.
- Falla preexistente: `chat.html` tiene 5 `style=""` bloqueados por la CSP (`style-src 'self'`).
