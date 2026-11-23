# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `e0123b2fd56394e21b7eebfbc5af4120903ddd88` (`feat: persistir eventos de notificacion en supabase`, TAREA 8.7.6).
- **Estado actual del árbol:** prueba real de concurrencia multi-sesión (`TAREA 8.7.7`) ejecutada y aprobada (`PASS`) con dos conexiones PostgreSQL locales independientes (`pg_backend_pid()` distintos) demostrando `FOR UPDATE SKIP LOCKED` y ausencia de doble reclamo; `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md` actualizados sin commit; migración `010` y `pgTAP` (`6/6` archivos, `173/173` `PASS`) ya consolidadas en `e0123b2`; hallazgo `B-03` (`sessionStorage`) vigente; `4` workflows n8n `active: false`; sin cambios en `main`, sin `push` ni migraciones remotas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño de notificaciones (`TAREAS 8.7.1`–`8.7.4`):** arquitectura, contrato JSON, máquina de estados independiente, idempotencia, comparación de canales y diseño detallado de `010` documentados en [`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md) y [`docs/arquitectura/notification-persistence-design.md`](arquitectura/notification-persistence-design.md).
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.7`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión con `2` conexiones PostgreSQL independientes (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Consolidar documentación de `TAREA 8.7.7` en commit local y avanzar a Etapa 2 (Workflow `03` de notificaciones en n8n)**

1. Consolidar en commit documental `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md` (y opcionalmente versionar el script de concurrencia si el usuario lo autoriza).
2. Autorizar la Etapa 2: implementación del Workflow `03` (`notify_customer_confirmation`) en n8n local con simulación / Inbucket (`:54324`), scheduler de reconciliación y pruebas `NTF-01`..`NTF-10`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
