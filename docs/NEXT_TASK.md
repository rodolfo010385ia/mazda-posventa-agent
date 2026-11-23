# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `7ee29ff825abb4d1c4753294cb397446512a0890` (`security: migrar sesión del panel asesor a memoria`, TAREA 8.7.20).
- **Estado actual del árbol:** auditoría de rama (`TAREA 8.7.23`) y corrección de `H-AUD-01` (`TAREA 8.7.24`) consolidadas para commit local: suites `43/43` Python, `9/9` Node.js, `11/11` servidor local y `173/173` `pgTAP` en verde; `SEC-08`/`SEC-09` siguen `BLOCKED` (workflows inactivos) y migraciones `005`–`010` son únicamente locales (remoto `001`–`004`); `6` workflows n8n `active: false`; sin cambios en `main` ni `push`.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Autorizar `git push` de `feat/n8n-request-persistence` y apertura de Pull Request hacia `main`**

1. Revisar el dictamen [`docs/reviews/audit-feature-branch-readiness.md`](reviews/audit-feature-branch-readiness.md) y confirmar si se integra con `SEC-08` pendiente de ventana QA o si se autoriza activación temporal de `Workflow 02` antes del merge.
2. Autorizar `git push` y creación del Pull Request hacia `main`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
