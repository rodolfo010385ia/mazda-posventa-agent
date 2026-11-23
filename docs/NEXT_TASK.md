# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commits locales consolidados (`TAREA 8.7.32`):** `4795959`, `52b0233`, `1eca4b6` y commit documental final de `U3-T3.4`.
- **Estado actual del árbol:** consolidados todos los entregables de `TAREAS 8.7.27`–`8.7.31` en commits locales verificados (`45/45` Python PASS, `9/9` Node.js PASS, `7` workflows `active: false`, `0` archivos pendientes); migraciones `005`–`010` únicamente locales (remoto `001`–`004`); sin cambios en `main` ni `push`.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**`TAREA 8.7.33` — Revisión de readiness para GitHub (`git push` / PR hacia `main`) y entrega académica `U3-T3.4`**

1. **Readiness GitHub (`TAREA 8.7.33`):** ejecutar auditoría final de la rama frente a `main` antes de autorizar `git push` y Pull Request hacia `main` (habilitando el enlace público de los JSON sanitizados `CAP-14`).
2. **Entrega académica:** trasladar el borrador [`docs/academic/U3-T3.4-report-draft.md`](academic/U3-T3.4-report-draft.md) al archivo `Formato_Reporte_U3_T3.4.docx` una vez proporcionado.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
