# Revisión de credenciales de n8n con mínimo privilegio (DEV, 2026-12-02)

Pendiente del ROADMAP (Fase 4): «Configurar credenciales de mínimo privilegio en n8n». Esta revisión es de **solo lectura**: no se cambió ninguna credencial, workflow ni ruta. Las recomendaciones de la sección 4 requieren autorización del usuario.

## 1. Método

- Copia de `database.sqlite` del contenedor `mazda-posventa-n8n-dev` (n8n 2.47.5) en una carpeta temporal, abierta en modo solo lectura y borrada al terminar.
- Solo se leyeron nombre, tipo e id de cada credencial y las referencias de los nodos. **No se descifró ni se mostró ningún valor.**
- Se buscaron llaves escritas dentro de los nodos de los workflows Mazda activos con patrones de llaves de Supabase, Google, Slack y Telegram, sin imprimir coincidencias.
- Se revisó la autenticación de cada webhook activo y la exposición del Funnel con `tailscale funnel status`.

## 2. Inventario

| Credencial | Tipo | Uso en workflows activos | Uso en inactivos |
|---|---|---|---|
| Google Gemini(PaLM) Api account | `googlePalmApi` | Orquestador IA (2 nodos) **y «Escuela Horizonte»** (3 nodos, otro proyecto) | 2 |
| FastAPI Availability Internal Key | `httpHeaderAuth` (`X-API-Key`) | Adapter (draft, hold, replay, telemetría) y Availability Bridge (draft, hold, cita) | 0 |
| Mazda Posventa Telegram QA Bot | `telegramApi` | Adapter: «Enviar Respuesta Telegram» | 0 |
| Supabase Local Service Role Auth | `httpCustomAuth` | — | 8 (Request Persistence, Notification Processing, SMTP Mock QA) |
| Supabase Local Advisor ReadOnly Auth | `httpCustomAuth` | — | 2 (Supabase Read Only) |
| Supabase Local Anon Key Auth | `httpHeaderAuth` | — | 2 (Aprobación Humana 02) |
| Slack account / SMTP account | `slackApi` / `smtp` | Solo «Escuela Horizonte» | 0 |
| Mailpit SMTP / QA SMTP Mock | `smtp` | — | 1 cada una |
| Custom Auth SYN-065, Supabase Advisor ReadOnly Auth, n8n Assistant model | varios | — | **0 (sin uso)** |

Workflows activos: Multichannel Adapter DEV, IA_agentTools Orchestrator DEV, Availability Bridge DEV, «Registro de errores» y «Escuela Horizonte».

## 3. Lo que ya cumple

- Los workflows Mazda activos **no usan `service_role`**. Escriben solo a través de FastAPI, que aplica validación, idempotencia y aislamiento por agencia.
- Ningún nodo activo tiene llaves escritas: la llave interna está en una credencial `httpHeaderAuth`, y la consulta pública de disponibilidad no lleva autenticación.
- El webhook de Telegram valida `TELEGRAM_WEBHOOK_SECRET_TOKEN` antes de procesar.
- Las decisiones humanas no pueden tomarse con `X-API-Key` (`api/routers/approvals.py`): requieren JWT de asesor o Slack verificado.
- Ninguna referencia apunta a una credencial inexistente.

## 4. Hallazgos y recomendaciones (no ejecutadas)

| # | Severidad | Hallazgo | Recomendación |
|---|---|---|---|
| H1 | Alta | El Funnel `:443` publica **toda la raíz** de n8n DEV (`/ → 127.0.0.1:5678`): el editor, la API REST y todos los webhooks quedan accesibles desde Internet. | Publicar solo lo que necesita una entrada externa: `/webhook/v1/mazda-posventa/telegram-adapter` (n8n) y `/api/v1/slack/interactions` (API). El portal web y el Panel ya llegan por el proxy local `127.0.0.1`. Cambio de red: requiere autorización y una prueba viva de Telegram y Slack después. |
| H2 | Alta | El webhook del orquestador IA (`dev/mazda-posventa/orchestrator-ia-agent-tools`) no tiene autenticación. Por H1, cualquiera puede invocarlo sin pasar por las validaciones del Adapter y consumir la cuota de Gemini. | Además de H1, autenticación `headerAuth` con una credencial nueva («Orquestador Interno»), usada en el webhook y en «Llamar Orquestador Central» del Adapter. |
| H3 | Media | Los webhooks del Availability Bridge (`request-draft`, `availability-hold`, `appointment-confirm`) no tienen autenticación y adjuntan la llave interna: quien llega a ellos actúa como servicio ante FastAPI. Los límites del negocio siguen en la API (consentimiento, `hold_token`, aprobación humana de correctivos). | H1 los deja solo en local. A futuro: llaves internas separadas por propósito (canales frente a replay y telemetría); hoy la API acepta un solo `API_INTERNAL_TOKEN`. |
| H4 | Media | «Escuela Horizonte», otro proyecto en el mismo n8n DEV, comparte la credencial de Gemini con el orquestador Mazda. Mezcla cuota y costo, y una rotación afecta a ambos. | Una llave de Gemini propia para Mazda. |
| H5 | Baja | `Supabase Local Service Role Auth` sigue guardada para 3 workflows inactivos, ya reemplazados por la API y el worker. | Archivar esos workflows y borrar la credencial. Es un borrado permanente: requiere confirmación. |
| H6 | Baja | Hay 3 credenciales sin uso: Custom Auth SYN-065, Supabase Advisor ReadOnly Auth y n8n Assistant model (OpenRouter). | Borrarlas, con confirmación. |
| H7 | Informativa | El colector de auditoría usa `N8N_API_KEY`. En esta edición de n8n la llave de API no tiene alcances: da acceso completo a la API REST. | Mantenerla solo en el archivo privado de la API y rotarla si se expone. Con H1 aplicado, la API de n8n deja de ser pública. |

## 5. Estado

- **Revisado y documentado:** inventario, uso y exposición (2026-12-02).
- **H1 y H2 aplicados en DEV (2026-12-02, autorizados por el usuario):**
  - El Funnel `:443` publica solo `/webhook/v1/mazda-posventa/telegram-adapter` y `/api/v1/slack/interactions`; el resto recibe el 404 de Tailscale.
  - El orquestador exige `X-Orchestrator-Key` (credencial «Orquestador Interno»): 403 sin llave y llamada correcta desde el Adapter.
  - Prueba en vivo de Telegram y Slack completa (folio `REQ-DRF-41F18AA4` → `CONF-SYN065-51B29F34`). Detalle en `docs/PROJECT_STATUS.md`.
- **Descartados por decisión del usuario (2026-12-02):** H4, H5 y H6 no se atenderán. Ningún cambio en TEST ni en PROD; el `:8443` (TEST) publica también su raíz y requiere el mismo cambio cuando se promueva.
