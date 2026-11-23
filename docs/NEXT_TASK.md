# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `7ee29ff825abb4d1c4753294cb397446512a0890` (`security: migrar sesión del panel asesor a memoria`, TAREA 8.7.20).
- **Estado actual del árbol:** verificación E2E de seguridad `SEC-01`..`SEC-12` y prueba unitaria `sessionEpoch` (`TAREA 8.7.21`) completadas sin commit (`node --test` `9/9 PASS`, `test_dev_panel_server.py` `11/11 PASS`, `pgTAP` `173/173 PASS`; Chrome real `SEC-01`, `02`, `05`, `07`, `11`, `12` `PASS`; `SEC-06` `403` tras logout `PASS`; `SEC-08`/`09` `BLOCKED` por `Workflow 02` inactivo; `SEC-10` `NOT RUN`), con evidencias en [`docs/evidencias/security-e2e/README.md`](evidencias/security-e2e/README.md); `F5` requiere re-login por uso de memoria JS; `6` workflows n8n `active: false`; sin cambios en `main` ni `push`.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Consolidar en commit local los entregables de `TAREA 8.7.21` y preparar Pull Request hacia `main`**

1. Consolidar en commit local `tests/qa/test_frontend_session.mjs`, `docs/evidencias/security-e2e/README.md`, `docs/arquitectura/panel-advisor-session-security-assessment.md`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
2. Revisar diferencias y pruebas acumuladas para Pull Request de `feat/n8n-request-persistence` hacia `main` (o autorizar activación temporal de `Workflow 02` si se requiere ejecutar `SEC-08` en vivo).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
