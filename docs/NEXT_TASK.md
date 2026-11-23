# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `bf5932be8694dd12bdee7737cb1a1cdca8d77cb5` (etapa 8.4 consolidada en local) + cambios locales pendientes de commit para `TAREA 8.5.2`.
- **Estado de `HEAD`:** cambios locales en `n8n/workflows/02-mazda-posventa-human-approval.json`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`009` aplicadas y validadas localmente (`pgTAP` `146/146 PASS` en etapa 8.4).
- **TAREA 8.5.2, auditoría 8.5.2.1, correcciones 8.5.2.2 y QA de integración 8.5.2.3 completadas localmente:** [`n8n/workflows/02-mazda-posventa-human-approval.json`](../n8n/workflows/02-mazda-posventa-human-approval.json) (`12` nodos, `11` conexiones, `active: false`) validado end-to-end contra Supabase local en `approve`, replay idempotente, alerta crítica `admin`, las `5` acciones secundarias (`reject`, `resume_after_info`, `mark_parts_unavailable`, `mark_parts_available`, `escalate_safety`), `0` citas indebidas, `reserved_count = 0`, correcciones `B-02`/`B-03` (`24/24` pruebas Node.js `PASS`) e inventario `B-01` sin borrar SQLite. Escenarios en vivo `429`/`500`/`503` documentados como `BLOCKED` (sin mecanismo aislado sin afectar el servicio compartido).

## Siguiente tarea autorizable

**Autorizar limpieza selectiva B-01 (opcional) y consolidar commit local de `TAREA 8.5.2` + `8.5.2.2`**

1. (Opcional, bajo autorización expresa) Purgar las `25` ejecuciones manuales históricas de prueba (`153`–`177`) en n8n local (priorizando `160`–`168` y las que contienen headers JWT sintéticos `154`, `169`–`177`).
2. Revisar `git diff` y crear commit local en `feat/n8n-request-persistence` para `n8n/workflows/02-mazda-posventa-human-approval.json`, `docs/arquitectura/human-approval-design.md`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
3. Conectar `notify_customer_confirmation` / `next_action` con el flujo de notificación controlada o continuar con el panel interno del asesor.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
