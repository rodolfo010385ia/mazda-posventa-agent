# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `a6df25c7c79dea9d909e13eb3c019e3c8f4b5039` (`docs: cerrar evidencia de integración E2E 8.6.10`, TAREA 8.6.11).
- **Estado de `HEAD`:** diseño técnico del flujo `notify_customer_confirmation` ([`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md), `TAREA 8.7.1`) y actualización documental pendientes de commit; sin código ni workflows nuevos implementados; hallazgo `B-03` (`sessionStorage`) vigente; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`009` aplicadas y validadas localmente (`pgTAP` `146/146 PASS` en etapa 8.4).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño de notificaciones (`TAREA 8.7.1`):** arquitectura, contrato JSON, máquina de estados independiente, idempotencia, comparación de canales y matriz `NTF-01`..`NTF-10` documentados en [`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md).

## Siguiente tarea autorizable

**Autorizar implementación por etapas de `notify_customer_confirmation` (migración `010` + Workflow `03` simulado) o consolidar commit documental de `TAREA 8.7.1`**

1. Revisar y consolidar en commit local [`docs/arquitectura/notification-flow-design.md`](arquitectura/notification-flow-design.md), `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
2. Autorizar la Etapa 1 del diseño de notificaciones (tabla/RPC `notification_events` en migración local `010` con pruebas `pgTAP`) o preparar Pull Request de `feat/n8n-request-persistence` hacia `main`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
