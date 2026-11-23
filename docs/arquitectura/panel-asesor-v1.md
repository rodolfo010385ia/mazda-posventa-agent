# Mazda Posventa — Panel del Asesor (v1)

> Prototipo académico (`frontend/`). Interfaz web en HTML, CSS y JavaScript modular (ES Modules, sin dependencias externas ni secretos).

## 1. Arquitectura y módulos (`frontend/`)

- [`frontend/index.html`](../../frontend/index.html): estructura semántica en español (vista de acceso, bandeja con filtros, detalle de solicitud, acciones humanas, historial y modal de confirmación irreversible).
- [`frontend/css/styles.css`](../../frontend/css/styles.css): diseño sobrio adaptable a escritorio y móvil, sin imágenes decorativas.
- [`frontend/js/config.js`](../../frontend/js/config.js): URLs públicas locales (`supabaseUrl`, `n8nApprovalWebhookUrl`, `supabaseAnonKey` configurable en runtime sin `service_role`).
- [`frontend/js/auth.js`](../../frontend/js/auth.js): inicio/cierre de sesión y verificación de JWT contra Supabase Auth local (`/auth/v1/token`, `/auth/v1/user`, `/auth/v1/logout`).
- [`frontend/js/api.js`](../../frontend/js/api.js): consultas de solo lectura bajo RLS vía Supabase REST (`/rest/v1/*`) y envío de decisiones al webhook de Workflow `02` (`POST /webhook/v1/mazda-posventa/approval`).
- [`frontend/js/requests.js`](../../frontend/js/requests.js): estado de bandeja, filtros (`folio`, `status`, `priority`, `date`, `dealerId` condicional) y selección.
- [`frontend/js/validators.js`](../../frontend/js/validators.js): reglas de acciones por estado/rol, formato V1 de `correlation_id` e `idempotency_key`, obligatoriedad de `observations`, acciones irreversibles y verificación de las 5 condiciones de confirmación de cita.
- [`frontend/js/ui.js`](../../frontend/js/ui.js) y [`frontend/js/main.js`](../../frontend/js/main.js): renderizado DOM seguro (`textContent`, sin `innerHTML` con datos externos) y coordinación de eventos.

## 2. Contratos utilizados y limitaciones conocidas

1. **Autenticación:** Supabase Auth local con `ANON_KEY` pública (sin `service_role`).
2. **Lectura de bandeja y detalle:**
   - **Limitación documentada de `ReadOnly DEV` (`DpTKZWpjuEOapw1u`):** este workflow usa `Execute Workflow Trigger` (no tiene webhook HTTP) y solo expone `dealers`, `availability_slots` y `dealer_business_hours`.
   - Por ello, siguiendo [`human-approval-design.md`](human-approval-design.md) §3.1 y las migraciones `002`–`004`, el panel consulta `advisor_profiles`, `dealers`, `service_requests` (desambiguado con `customers!service_requests_customer_id_fkey`), `availability_slots`, `appointments` y `approval_events` directamente en Supabase REST local bajo **RLS** con el JWT del asesor.
3. **Decisiones humanas (Workflow `02`):**
   - Envía `POST` a `/webhook/v1/mazda-posventa/approval` con `contract_version: "1.0"`, `Authorization: Bearer <JWT>`, `correlation_id`, `idempotency_key`, `expected_status` y campos permitidos.
   - **Limitación actual:** mientras Workflow `02` permanezca inactivo (`active: false`) y sin configuración CORS en n8n para otro origen local, el navegador recibe un error controlado (`UPSTREAM_UNAVAILABLE`) al pulsar confirmar.
   - La acción `expire` no se expone en el panel porque `process_advisor_decision` (`009`) y Workflow `02` no la soportan en V1.
4. **Confirmación de cita:** solo muestra cita confirmada cuando concurren `appointment_id`, `slot_id`, `confirmation_code`, `appointment_status === "confirmed"` y `confirmed_at`. No envía notificaciones reales.
