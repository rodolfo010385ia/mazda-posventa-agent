# Siguiente Tarea — `mazda-posventa-agent`

## Último punto de control

- **Rama:** `feature/v27-api-chatbot-telegram` (derivada de `fix/approval-confirmation-v27` `14c7883` / tag `approval-v2.7-baseline`)
- **Últimas tareas completadas localmente:** Alineación completa de consumidores en `feature/v27-api-chatbot-telegram` sobre el contrato V2.7 (`013`–`016`): FastAPI (`/api/v1`), puente n8n (`mazda-posventa-availability-bridge-dev-sanitized.json`), proxy local (`scripts/dev_panel_server.py`), Chatbot Web (`frontend/js/chat.js`) y adaptador multicanal/Telegram (`mazda-posventa-multichannel-adapter-dev-sanitized.json`).
- **Estado actual del árbol:** `23/23` `pytest` (`tests/api/`) PASS sobre Supabase local `001`–`016`, `53/53` `unittest` PASS, `312/312` `pgTAP` PASS, `14/14` concurrencia V2.7 PASS; sin cambios en `main`, sin cambios en `fix/approval-confirmation-v27` y sin cambios en Supabase remoto.

## Trabajo terminado en esta unidad

- Migraciones `005`–`010` aplicadas y validadas localmente (`npx supabase db reset --local` + `npx supabase test db --local`: `6/6` archivos, `173/173` aserciones `PASS`).
- **Panel del Asesor v1 + proxy local + E2E (`TAREAS 8.6.1`–`8.6.11`):** frontend modular, mejoras `B-01`/`B-02`, servidor/proxy local `scripts/dev_panel_server.py`, validación E2E en Chrome real (`INT-01`..`INT-11` `PASS`) y cierre documental en `a6df25c`.
- **Diseño, implementación y QA completo de Workflow `03` (`TAREAS 8.7.1`–`8.7.4`, `8.7.9`–`8.7.13`):** `PVCgj6vdNUmyMg17` (`16` nodos, `active: false`, Mailpit `:1025`/`:54324`), mock SMTP `127.0.0.1:11025` (`6/6 PASS`) y workflow QA `YuVjxuZLtAF6CD1r` (`active: false`) validando `NTF-01`..`NTF-10` en n8n local sin PII ni secretos.
- **Persistencia de notificaciones Etapa 1B (`TAREAS 8.7.5`–`8.7.8`):** tabla `public.notification_events`, RLS por concesionaria, privilegios mínimos, reconciliación (`mode = 'reconcile'`), `3` RPCs `SECURITY DEFINER` exclusivas de `service_role`, pruebas `pgTAP` (`173/173 PASS`) y prueba real de concurrencia multi-sesión (`FOR UPDATE SKIP LOCKED` verificado, `0` filas residuales).

## Siguiente tarea autorizable

**Commit final de exclusiones/estado, publicación en GitHub (`git push` / PR hacia `main`) y cierre de enlace público en `U3-T3.4-report-final.docx`**

1. **Publicación GitHub:** una vez autorizado por el propietario, confirmar `.gitignore` + `PROJECT_STATUS.md` + `NEXT_TASK.md`, verificar `origin/main` y publicar `feat/n8n-request-persistence` mediante `git push` y Pull Request hacia `main` (habilitando el enlace público de los JSON sanitizados `CAP-14`).
2. **Cierre final del entregable académico:** actualizar en [`docs/academic/U3-T3.4-report-final.docx`](academic/U3-T3.4-report-final.docx) el enlace público de lectura al JSON una vez publicado (portada ya cerrada con `Rodolfo Emmanuel Anaya Jimenez`) antes de subir a la plataforma.

## Pendiente / Bloqueado

- **Pendiente de autorización:** `push` / `PR` de `feat/n8n-request-persistence` hacia `main`.
- **`BLOCKED` (sin autorización remota):** aplicación y verificación de las migraciones `004`, `005` y `006` en Supabase remoto y pruebas de escritura reales.
