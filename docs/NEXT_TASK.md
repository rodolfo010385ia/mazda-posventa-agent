# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `3f0e9179b8890dbe690bf45925cb46ea111b5d3f` (`docs: documentar evaluación de seguridad de sesión del panel asesor`, TAREA 8.7.16).
- **Estado actual del árbol:** Etapa 1 de mitigación `B-03` (`TAREA 8.7.17`) implementada en [`scripts/dev_panel_server.py`](../scripts/dev_panel_server.py) (`Content-Security-Policy` estricta sin `unsafe-inline`/`unsafe-eval`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`) y validada (`11/11` unitarias + Chrome real `0` errores CSP), junto con actualización de `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md` sin commit; sin cambios en `frontend/`, Supabase ni n8n; `6` workflows n8n `active: false`; sin cambios en `main` ni `push`.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Validar y consolidar en commit local la `TAREA 8.7.17` (cabeceras HTTP de seguridad) o avanzar a Etapa 2 de `B-03` (token en memoria + `idle timeout`)**

1. Consolidar en commit local `scripts/dev_panel_server.py`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
2. Autorizar la Etapa 2 de `B-03` en `frontend/js/` (migración de `sessionStorage` a memoria JS + `idle timeout` + limpieza de `store`).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
