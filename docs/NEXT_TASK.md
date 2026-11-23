# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `0214bf2e9a5e78f31f255129dafffdb20cc17fc0` (`feat: agregar proxy local para panel asesor`, TAREA 8.6.9).
- **Estado de `HEAD`:** **TAREA 8.6.10 terminada** (integración E2E controlada en navegador `INT-01`..`INT-11` `PASS`, Workflow `02` y los otros 3 workflows confirmados en `active: false`); hallazgo aún pendiente: `B-03` (`access_token` en `sessionStorage`); las notificaciones de confirmación al cliente (`notify_customer_confirmation`) aún no están implementadas ni probadas; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`009` aplicadas y validadas localmente (`pgTAP` `146/146 PASS` en etapa 8.4).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.10`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py` (`11/11` pruebas Python `PASS`) y validación E2E en Chrome real (`INT-01`..`INT-11` `PASS` para `200`, `409`, `503`, reintento con misma `idempotency_key` y aislamiento RLS).

## Siguiente tarea autorizable

**Diseño de notificaciones controladas al cliente (`notify_customer_confirmation`) — sujeto a autorización independiente**

1. Diseñar el flujo controlado de notificación al cliente únicamente cuando `notify_customer_confirmation === true` (sin activar integraciones externas ni enviar mensajes reales hasta contar con autorización).
2. Evaluar y autorizar posteriormente `push` / Pull Request de `feat/n8n-request-persistence` hacia `main`.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
