# Memory.md — Relevo compartido

## Servicio no habilitado y escalado sin folio: 2026-12-01
- Rama `fix/servicio-habilitado-sin-escalamiento` (base `ca251b5`). API valida `dealer_services` antes del borrador → 409 `SERVICE_NOT_ENABLED` con alternativas; P0001 del borrador mapeado igual; disponibilidad con `service_code` devuelve `service_enabled`/`service_notice_es`/`service_alternatives`.
- Orquestador: herramienta de horarios exige `service_code` y regla 12 del prompt. Adapter: sin folio ni alerta, nunca `escalated_to_human` (`service_not_enabled`/`draft_rejected` + `error_code`, o `clarification_required`/`ok`).
- Probado: test_service_enablement 19 (14 fallan sin el cambio), unittest 149/149, pytest 52/52, Node 25/25. DEV vía API de la rama en :8002 (detenida): ALIN/SYN-065 → 409 con SYN-064/066/001, 0 filas.
- Pendiente con autorización: reconstruir api-dev, importar Orquestador y Adapter en n8n DEV (con respaldo) y repetir por Telegram. Abierto: «situación crítica» con safety_alert=false (2026-11-30).

## Consola de auditoría integrada en main: 2026-12-01
- Consola de auditoría integrada en main (PR #11, merge deedf2f; migraciones 027–029 SOLO en DEV). DEV api-dev/worker-dev reconstruidos desde deedf2f (respaldo :pre-deedf2f); consola en localhost:4175 contra :8000. Worker DEV ahora en `--loop` (rama fix/worker-loop-auditoria, reconstruido, respaldo :pre-worker-loop): colector n8n, hallazgos, quemadas y purga corren solos. Pendientes: rotar secreto webhook Telegram DEV, PR #12 (CSP chat.html) y #13 (servicio por agencia), promoción a TEST.

## Bloqueos PR #8 corregidos: 2026-12-01
- Migración `20261127002450` revoca el DML directo de service_role en 10 tablas protegidas (lo abría la 017). Aplicada en DEV con psql y registrada; approval_confirmation_v2 110/110.
- Correo personal fuera de pruebas y docs (sigue en el historial). notification_events_rpc #17 depende de los datos de DEV.
- PR #8 (`2920502`) y PR #9 (`bf15e9e`) fusionados en main con autorización del usuario. Pendiente: `git pull` en Documents y promoción a TEST/PROD con autorización concreta (migraciones 20261127002450, 025 y 026).

## Sesión Telegram 149cd2a: 2026-12-01
- Adapter en DEV reinicia la sesión con /start, /nueva, «nueva consulta» o 12 h sin actividad; un nombre nuevo no hereda el apellido; reconoce «Soy Ana Prueba». Respaldo `/tmp/mazda-before-149cd2a-*.json`. unittest 130/130. Telegram real: REQ-DRF-C4A9F435 como Ana Prueba, VIN ...066, apartado de las 11:00 (pending_parts_verification).
- SMTP real envía correos: en pruebas usar solo el buzón controlado del usuario, nunca dominios públicos inventados (ocurrió con un yahoo.com.mx sintético).

## Multiagencia viva y Adapter 2635ffc: 2026-12-01
- Comprobado: el asesor de SYN-064 con asignación a SYN-065 decidió REQ-DRF-E7E36BA4 vía `:4174`→`:8000`; Slack sent → autorización humana → CONF-SYN065-64FF80F8.
- Adapter `2635ffc` en n8n DEV (respaldo `/tmp/mazda-before-2635ffc-*.json`): VIN en sesión Telegram y bloqueo de registros falsos. Turno 2 vivo persistió con el VIN de la sesión y recibió 409 VIN_ACTIVE_BOOKING correcto.
- Abierto: replay crítico vivo sin ejecutar (la identidad heredada se corrigió en 149cd2a).

## DEV publicado con 9af7da7: 2026-12-01
- api-dev y worker-dev se construyen desde un worktree de 9af7da7 (respaldo `infra-*-dev:pre-9af7da7`). El Adapter y el IA_agentTools vivos son iguales a 9af7da7. Exportes previos en n8n en `/tmp/mazda-before-9af7da7-*.json`.
- Comprobado en vivo: replay POST (#348/#349) sin orquestador ni escrituras, telemetría `replay_short_circuit` sin IDs de Telegram, fallback con API caída (#350→#351), GET 405, asesor 403.
- Panel de esta rama en `:4174` contra `:8000`; `:8001` detenida; `:4173` sigue sirviendo el frontend anterior desde la carpeta original.
- Pendiente: decisión multiagencia SYN-065 con sesión del usuario, Telegram real y replay crítico (no hay solicitudes críticas en DEV). No reconstruir desde la carpeta original sin coordinar.

## Observación A del PR #9: 2026-12-01
- Replay crítico cerrado conserva `safety_alert` sin pedir intervención; abierto informa escalamiento prioritario. Pruebas: unittest 119/119, pytest 52/52, Node 25/25. Falta publicar en DEV.

## Menores del PR #9: 2026-12-01
- Rama `feature/dashboard-asesor`, checkout `/private/tmp/mazda-dashboard-asesor` sincronizado por avance rápido desde `21223fd26a4eeb35b8e3732ada0d79f0f4678a23` como base de la corrección. Obtener el SHA nuevo con `git rev-parse HEAD`. El espacio preexistente de `requirements.txt` sigue en el checkout de infraestructura.
- Replay por POST JSON solo para servicio interno; un asesor recibe 403 antes de consultar Supabase. Se conserva la alerta crítica y la orientación humana. Adapter mantiene timeout y ruta de error; registra `outcome=replay_short_circuit` en la telemetría existente, sin IDs de Telegram ni migración.
- Se precisó el alcance multiagencia de la validación en ROADMAP, se unificó el relevo en `docs/relevos/2026-11-30-claude-dashboard-asesor.md` y la interfaz aclara que Modalidad filtra la cola.
- Probado localmente: 117/117 unittest, 52/52 pytest focalizadas, 25/25 Node, JSON válido y workflows sin credenciales exportadas.
- No se tocó DEV compartido, TEST, PROD ni main. Pendiente publicación coordinada de API y Adapter en DEV y prueba viva del POST, telemetría, fallback y decisión multiagencia.

## Integración del dashboard autorizada: 2026-11-30
- Checkout separado `/private/tmp/mazda-dashboard-asesor`, rama `feature/dashboard-asesor`; primer padre del merge `e9e27047cf7a9e6fbd7ab1125bfb282e77eaa01a`, segundo `35df34abdb7a3f26cd16fbe588459bd7d79ecf72` (Claude). Obtener el HEAD exacto con `git rev-parse HEAD`. PR #9 con base `feature/e2e-infra-automation`; PR #8 mantiene el checkpoint hacia main.
- Usuario autorizó incluir tablero, multiagencia y bitácoras. Relevo de Claude en `docs/relevos/2026-11-30-claude-dashboard-asesor.md`. Checkout original y su espacio preexistente en `requirements.txt` preservados.
- Implementado: Panel HOTL, contacto en detalle, Modalidad combinable en bandeja y cola, migraciones 025/026 con reversas, API y workflows de telemetría. Adapter conserva consulta de replay antes de Gemini y agrega telemetría en paralelo a la respuesta normal/de error, sin credenciales.
- Probado en este checkout: unittest 107/107, pytest focalizado 52/52, Node 25/25; pgTAP DEV 20/20 multiagencia y 22/22 bitácoras dentro de transacciones revertidas.
- Chrome DEV `:4175` con Auth/Supabase real: indicadores, solo SYN-064/065, detalle del folio sintético confirmado en SYN-065 con teléfono/correo, partición de bandeja por modalidad y limpieza al cerrar sesión. Se comprobó worker activo y HTTP 200 en Supabase, n8n, API :8000/:8001 y web :4173/:4174.
- Pendiente: publicación coordinada de API/worker y Adapter con telemetría en DEV compartido; comprobar replay y telemetría vivos después de publicar. Panel :4173/8000 aún tiene API anterior para decisiones multiagencia según relevo; no promover TEST/PROD ni integrar main. E2E integral sigue abierto.
- Indicadores sobre filas RLS cargadas (hasta 100 solicitudes); reservas pendientes separadas de citas confirmadas. Umbrales de 24 h y 16:00 siguen siendo criterios provisionales. Queda la revisión de servicio no habilitado que Gemini ofreció en SYN-065.

## Estado DEV del checkpoint previo
- Supabase local REST :54321, Studio :54323; API :8000; n8n DEV :5678; portal/proxy :4173; worker/outbox running.
- Último `scripts/e2e_infra.py status`: cuatro HTTP 200 y worker activo.
- Migraciones 001–024 ya estaban aplicadas localmente; este checkpoint no añade migraciones ni resetea datos.
- Configuración privada canónica `secrets/deploy.dev.env`; TEST/PROD conservan `deploy.test.env`/`deploy.prod.env`. Nunca mostrar ni versionar valores.
- Credenciales privadas de asesor DEV en `.env.local-advisor`; asesor SYN-064 UUID sintético `d42a50e0-f24c-49c6-a2b9-215f06184e81`.
- Slack app DEV con chat:write, canal privado y mapeo humano comprobados. Interactivity HTTPS activo; Socket Mode desactivado por usuario.
- Funnel 443 raíz → n8n DEV5678 y solo `/api/v1/slack/interactions` → misma ruta API8000; 8443 raíz → n8n TEST5679. No asumir que 443 es PROD.
- Telegram DEV tiene identidad/webhook distintos de TEST; usuario probó inicialmente bot TEST por error, sin intervención del agente en ese ambiente.
- SMTP real y Gemini real comprobados. No guardar buzón controlado, tokens, chat IDs ni nombres personales en documentos.
- Legacy `mazda-posventa-n8n-dev-legacy` comparte n8n_data, sin puertos; inventario previo no detectó Mazda con triggers autónomos. No detenerlo ni duplicar consumidores sin revisar.

## Evidencia positiva y rechazo
- Web preventivo REQ-DRF-50F1890C: cliente confirmó correo; CONF-SYN064-8612338B; replay mantuvo una cita.
- Telegram preventivo REQ-DRF-CA1F5EBD: Gemini/SMTP y confirmación por cliente; CONF-SYN064-BF945049. Caso anterior a regla obligatoria de apellido, subsanado por autorización específica.
- Web correctivo REQ-DRF-F5C6BDBF: Panel → aviso automático Slack → aprobación humana → outbox → una cita CONF-SYN064-78BB5BD8 → correo final recibido.
- Telegram correctivo REQ-DRF-B18CFD19, request `b18cfd19-7994-4e04-974c-9fb179d760ed`: identidad sintética, Mazda 3/2021/50000 km/VIN SYNDEV20261130008 correctos en BD y correo final recibido.
- Adapter #328/Gemini #329; autorización `632f7027-794d-417a-8a30-c899e972247e`; cita única `4843e217-fa31-443c-9607-7b4859a0417e`, CONF-SYN064-625A1D28; hold convertido.
- Rechazo humano Slack REQ-DRF-66125C0C: evento `ee72b4a1-45e4-4796-9b96-97a8ac8a47c2`, actor/motivo verificados, rejected, hold released, slot capacity1/reserved0/held0, cero outbox/citas.
- REQ-DRF-06DDEA35 conserva datos erróneos de una corrida anterior; no modificarlo ni presentarlo como prueba válida de integridad. La corrección se validó con B18CFD19.

## Último incremento de código y validación
- API draft permite replay propio antes del bloqueo de VIN; la RPC sigue verificando hash. Original→200/replay/confirmed; payload distinto→409 DUPLICATE_CONFLICT; clave nueva mismo VIN→409 VIN_ACTIVE_BOOKING.
- Nuevo GET autenticado `/api/v1/requests/replay`: estado mínimo, aislamiento por dealer, verifica cita confirmed; sin contacto ni hold_token.
- Adapter consulta clave persistida antes de Gemini: replay #336 devolvió confirmed sin orquestador/Draft/Hold; una consulta nueva #337 sí usó orquestador y no persistió.
- Replay exacto del update Telegram conservó 1 hold/2 eventos/1 outbox/1 cita. Replay API de confirmación conservó mismo ID y una cita.
- Seguridad viva DEV: Slack firmas inválida/vencida 401; workspace/miembro/canal ajenos 403; asesor SYN064 sobre SYN043 403; sin consentimiento/apellido 422 y cero solicitudes negativas.
- Consulta crítica Web: escalated_to_human, safety_alert=true, requires_human_approval=true, cero request/cita; orientación humana. No acredita despacho prioritario real a un humano.
- Fixture reversible `supabase/tests/manual/preventive_expiry_fixture.sql`: token vencido rechazado, job libera capacidad, cero citas/outbox, ROLLBACK. Primer intento con canal api falló en restricción de customers; se repitió con web. Contrato api sigue pendiente.
- Recuperación real acotada: outbox B18CFD19 `ceb50a2b-3ff1-4434-b95d-3e3193fb9d2d` estaba processed/intento1; sin otras filas activas, worker pausado, lease vencido simulado y timeout local inducido → retry_pending/intento2.
- Se respetó backoff real de 60 s; segundo proceso llamó API real con MISMA clave → processed/intento3, MISMA cita y conteo1. Worker reanudado, salud DEV aprobada. No hubo nueva aprobación humana simulada.
- Suites: 103/103 unittest (`.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`); 29/29 pytest Slack/notificaciones/worker. Avisos de deprecación Starlette/httpx preexistentes.
- API y Adapter publicados solo DEV; credenciales/sesiones preservadas. Últimos respaldos privados n8n `/tmp/mazda-before-replay-status-601b1d27a595.json` y `/tmp/mazda-before-replay-lookup-4b765d124f57.json`.

## Dashboard: alcance autorizado y límites
- Reutilizar `frontend/index.html`, CSS existente y `frontend/js/{main,api,auth,requests,ui,validators,config}.js`.
- Mostrar teléfono/email del cliente en detalle y filtro Modalidad (Todas/Preventivo/Correctivo) combinado con filtros actuales, solicitados por usuario.
- api.js ya consulta customers anidado pero omite phone/email; revisar permisos/RLS al agregarlos. service_type ya está disponible para modalidad.
- Métricas reales de datos autorizados por agencia; no inventar KPI ni quitar autenticación, idempotencia o aislamiento. Mantener estados pendientes distintos de confirmed.
- Clon nuevo puede reutilizar dependencias privadas existentes; no clonar secretos desde Git. Usar proxy frontend separado, p.ej. PANEL_PORT=4174 y PROXY_TIMEOUT_SEC=120; no levantar otro Compose con los mismos nombres/volúmenes.
- Preventivo ordinario confirma cliente por correo en60min; correctivo requiere humano; crítico se escala sin diagnóstico definitivo. Nombre y apellido obligatorios.

## Pendientes al congelar
- E2E integral no declarado completo: revisar matriz final, escalamiento prioritario real de críticos y evidencia de recuperación de proveedores/fallback; la fixture SQL no prueba scheduling automático de expiración ni enlace vencido por HTTP.
- Verificar aislación/canal api en create_draft_service_request; no ocultar ese defecto usando otra etiqueta en pruebas de contrato.
- Notificaciones Slack no tienen outbox durable; fallo de entrega se muestra sin revertir decisión. Actualización visual usa chat.update posterior al ACK.
- Horarios Telegram iguales necesitan etiqueta de modalidad. Observabilidad transversal y CI/CD siguen pendientes en ROADMAP.
- Datos sintéticos de pruebas se conservan. No resetear ni limpiar citas para fabricar una demo.
- Mantener fuera del commit el whitespace preexistente de requirements.txt; único cambio local ajeno al checkpoint. Ningún secreto se versiona.
- Actualizar esta memoria (máximo100 líneas), PROJECT_STATUS y el relevo al terminar dashboard; PR revisable, sin merge ni promoción no autorizados.
