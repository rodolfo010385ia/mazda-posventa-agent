# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `f66c737a4a5961f247d8461b523633dcf3ab4aa3` (`fix: corregir sanitizacion de exports n8n`, TAREA 8.7.24).
- **Estado actual del árbol:** generadas `22` capturas técnicas (`CAP-01`..`CAP-09`, `CAP-11`, `CAP-13`, `CAP-15`..`CAP-22`, `CAP-25`) en `evidence/n8n/`, `evidence/supabase/` y `evidence/qa/` y actualizados [`docs/academic/U3-T3.4-evidence-matrix.md`](academic/U3-T3.4-evidence-matrix.md) y READMEs de evidencias (`TAREA 8.7.26`); `SEC-08`/`SEC-09` siguen `BLOCKED` (workflows `active: false`), `CAP-23` (KPI `N=10`) pendiente, y migraciones `005`–`010` son únicamente locales (remoto `001`–`004`); sin cambios en `main` ni `push`.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Ventana QA controlada (`SEC-08`/`SEC-09` + `CAP-12`), protocolo KPI (`CAP-23`) e integración a `main`**

1. **Con autorización de ventana QA (`Workflow 02` activo temporalmente):** cerrar `SEC-08`/`SEC-09`, capturar `CAP-12` (Panel Asesor confirmando cita) y `CAP-10`/`CAP-13` con registros sintéticos activos si aplica.
2. **Medición KPI (`CAP-23`):** ejecutar el protocolo sintético mínimo (`N = 10` solicitudes) documentado en [`docs/academic/U3-T3.4-evidence-matrix.md`](academic/U3-T3.4-evidence-matrix.md) (§4.C).
3. **Integración:** revisar [`docs/reviews/audit-feature-branch-readiness.md`](reviews/audit-feature-branch-readiness.md) y autorizar `git push` + Pull Request de `feat/n8n-request-persistence` hacia `main` para habilitar enlace de lectura de los JSON sanitizados (`CAP-14`).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
