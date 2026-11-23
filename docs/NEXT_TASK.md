# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `0d3c8ae043ba2b99c8855f3672360e372c8f08b8` (`docs: documentar prueba de concurrencia de notificaciones`, TAREA 8.7.8).
- **Estado actual del árbol:** diseño (`TAREA 8.7.9`), implementación DEV local del Workflow `03` (`TAREA 8.7.10`, `ID: PVCgj6vdNUmyMg17`, `active: false`), QA `NTF-10` (`TAREA 8.7.11`: `PASS`), mock SMTP aislado (`TAREA 8.7.12`: `6/6 PASS`) e integración QA `NTF-07`/`NTF-08` en workflow independiente (`TAREA 8.7.13`, `YuVjxuZLtAF6CD1r`, `active: false`, `exec 198`–`205`, `NTF-07` `4/4 PASS`, `NTF-08` `PASS` con observación de timeout) completados sin commit; migración `010`, `pgTAP` (`173/173 PASS`) y prueba multi-sesión (`TAREA 8.7.7`) ya consolidadas; hallazgo `B-03` (`sessionStorage`) vigente; `6` workflows n8n (`5` originales + `YuVjxuZLtAF6CD1r`) `active: false`; sin cambios en `main`, sin `push` ni migraciones remotas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Validar y consolidar en commit local los entregables del Workflow `03` y QA SMTP (`TAREAS 8.7.9`–`8.7.13`)**

1. Consolidar en commit local los documentos, el mock SMTP QA y los JSON sanitizados de `PVCgj6vdNUmyMg17` y `YuVjxuZLtAF6CD1r`.
2. Autorizar la integración controlada desde Workflow `02` (`SHoMcRAQzd7H16ZX`) o el scheduler periódico de reconciliación.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
