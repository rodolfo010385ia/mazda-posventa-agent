# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `de83ed45530ebd89c942feb8c8319b4aeb412d25` (`docs: documentar diseño técnico de persistencia de notificaciones`, TAREA 8.7.4).
- **Estado actual del árbol:** implementación local de Etapa 1B (`TAREA 8.7.5`) completada y validada sin commit: migración `010` ([`supabase/migrations/20261123001000_notification_events.sql`](../supabase/migrations/20261123001000_notification_events.sql)), suite `pgTAP` ([`supabase/tests/database/notification_events_rpc.test.sql`](../supabase/tests/database/notification_events_rpc.test.sql)) aprobada (`6/6` archivos, `173/173` pruebas `PASS`) y documentación actualizada; hallazgo `B-03` (`sessionStorage`) vigente; `4` workflows n8n confirmados `active: false`; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño de notificaciones (`TAREAS 8.7.1`–`8.7.4`):** arquitectura, contrato JSON, máquina de estados independiente, idempotencia, comparación de canales y diseño detallado de `010` documentados en [`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md) y [`docs/arquitectura/notification-persistence-design.md`](arquitectura/notification-persistence-design.md).
- **Persistencia de notificaciones Etapa 1B (`TAREA 8.7.5`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role` (`enqueue_confirmation_notification`, `claim_notification_for_processing`, `record_notification_result`) y pruebas `pgTAP` `PGT-N01`..`PGT-N14` ejecutadas localmente (`27` aserciones nuevas, `173/173` totales `PASS`).

## Siguiente tarea autorizable

**Validar y consolidar en commit local la `TAREA 8.7.5` (migración `010` + `pgTAP`) y avanzar a Etapa 2 (Workflow `03` de notificaciones en n8n)**

1. Revisar y consolidar en commit local `supabase/migrations/20261123001000_notification_events.sql`, `supabase/tests/database/notification_events_rpc.test.sql`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
2. Autorizar la Etapa 2: implementación del Workflow `03` (`notify_customer_confirmation`) en n8n local con simulación / Inbucket (`:54324`), scheduler de reconciliación y pruebas `NTF-01`..`NTF-10` (incluyendo contención multi-sesión real).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
