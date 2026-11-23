# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feat/n8n-request-persistence`
- **Commit:** `003c6737d3122c9c425ecfd05d4fe7d46fb355d2` (`fix: mejorar idempotencia y paginacion del historial de aprobaciones`, TAREA 8.6.6).
- **Estado de `HEAD`:** diseño e implementación del servidor local integrado (`scripts/dev_panel_server.py`, `python/test_dev_panel_server.py` `11/11 PASS`) y ruta `/api/v1/approval` en `frontend/js/config.js` (`TAREA 8.6.7` + `8.6.8`) pendientes de commit junto con documentación; hallazgos aún pendientes: `B-03` (`sessionStorage`) y activación temporal controlada de Workflow `02` para pruebas en vivo desde navegador; sin cambios en `main`, sin `push` ni migraciones remotas ejecutadas.

## Trabajo terminado en esta unidad

- Migraciones `005`–`009` aplicadas y validadas localmente (`pgTAP` `146/146 PASS` en etapa 8.4).
- **TAREA 8.6.1 completada localmente (Panel del Asesor v1):** implementado [`frontend/`](../frontend/index.html) en HTML/CSS/JS modular sin secretos ni `service_role`, documentado en [`docs/arquitectura/panel-asesor-v1.md`](arquitectura/panel-asesor-v1.md) y validado en Chrome real contra Supabase Auth y REST local bajo RLS (`7/7` pasos de navegador `PASS`, `0` secretos en `frontend/`).

## Siguiente tarea autorizable

**Habilitar prueba controlada extremo-a-extremo del Panel del Asesor con Workflow 02 (CORS / activación controlada) y consolidar commit local**

1. Revisar `git diff` y crear commit local en `feat/n8n-request-persistence` para `frontend/`, `docs/arquitectura/panel-asesor-v1.md`, `docs/PROJECT_STATUS.md` y `docs/NEXT_TASK.md`.
2. Evaluar CORS local en n8n y activación controlada de Workflow `02` (o proxy local de desarrollo) para probar decisiones `200`/`409` desde el navegador, o conectar el flujo de notificación controlada (`notify_customer_confirmation`).

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
