# Checkpoint DEV y relevo para dashboard del asesor

Fecha: 2026-11-30, America/Mexico_City. Repositorio: `https://github.com/rodolfo010385ia/mazda-posventa-agent`.

## Punto de partida y autorización

El usuario pidió cerrar el trabajo actual en un checkpoint, respaldarlo en GitHub y entregar instrucciones a otro agente para desarrollar el dashboard en `feature/dashboard-asesor`. La rama base es `feature/e2e-infra-automation`, **desde el SHA exacto del checkpoint entregado al usuario**. Esta elección de base es una instrucción expresa del usuario; no partir de main ni modificar la rama de infraestructura.

El commit que incorpora por primera vez este documento contiene el checkpoint. Puede localizarse con `git log --diff-filter=A --format=%H -- docs/relevos/2026-11-30-checkpoint-dev-dashboard-asesor.md`; cotejarlo con el SHA facilitado por el usuario. El último commit anterior era `1b715547da5bababa46aeab8ef48e83e327a8f0d`. PR #8: `https://github.com/rodolfo010385ia/mazda-posventa-agent/pull/8`, abierto en borrador hacia main. No se ha autorizado merge ni promoción TEST/PROD.

## Lectura inicial obligatoria

Leer `AGENTS.md`, `Memory.md`, el checkpoint al inicio de `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md`, `docs/DECISIONES_TECNICAS.md` y `docs/arquitectura/runbook-e2e-despliegue.md`. Las entradas antiguas de PROJECT_STATUS son una bitácora: sus pendientes intermedios no invalidan la evidencia más reciente.

## Qué está implementado y comprobado

- Portal HTML y Panel del Asesor existentes; Supabase Auth, permisos por agencia y decisiones humanas.
- Supabase local con migraciones001–024; FastAPI8000, n8n DEV5678, proxy4173 y worker. Último estado: cuatro HTTP200 y worker running.
- Preventivo ordinario: apartado60min, correo real, clic del cliente y cita única; replay de enlace previo comprobado.
- Correctivo Web: formulario → revisión de refacciones en Panel → notificación mínima Slack → autorización humana → outbox → cita única → correo final recibido.
- Correctivo Telegram: Gemini y herramienta de horarios reales → draft/hold → Panel/Slack → cita única → correo recibido. Último caso íntegro REQ-DRF-B18CFD19, CONF-SYN064-625A1D28, modelo2021, 50000km y VIN sintético terminado en0008.
- Rechazo Slack con motivo obligatorio: REQ-DRF-66125C0C, rejected, apartado liberado, cupo recuperado y cero citas/outbox.
- Corrección Telegram: nombre/apellido explícitos prevalecen sobre perfil; año contextual frente a fecha de visita; teléfono no se extrae del VIN; kilometraje admite separadores. La corrida anterior REQ-DRF-06DDEA35 se conserva como evidencia de fallo y no se subsanó silenciosamente.
- Slack retira botones con chat.update tras decisión registrada; fallos visuales no repiten la RPC. Notificaciones de entrada salen desde backend al marcar refacciones, no desde el workflow n8n Slack inactivo.
- API draft: mismo payload/clave devuelve200 idempotente; payload distinto con misma clave409; clave nueva para VIN reservado409.
- Nuevo GET autenticado `/api/v1/requests/replay`: estado mínimo con aislamiento por agencia, sin datos de contacto ni token de hold. Adapter consulta antes de Gemini; replay #336 respondió confirmed sin llamar a Gemini, Draft o Hold. Consulta nueva #337 conservó ruta normal y no persistió.
- Negativos vivos: firmas Slack inválida/vencida401; workspace/miembro/canal ajenos403; asesor de otra agencia403; sin consentimiento/apellido422 y cero registros nuevos.
- Consulta crítica: escalated_to_human y safety_alert=true, sin reserva; orientación humana, sin acreditar todavía despacho prioritario real a una persona.
- Fixture SQL de expiración con BEGIN/ROLLBACK: token vencido rechazado, job libera capacidad y cero citas/outbox. No prueba por sí sola scheduling automático ni HTTP de enlace vencido.
- Recuperación acotada de la continuación ya autorizada B18CFD19: lease vencido + timeout local inducido → retry_pending/intento2 → backoff real60s → API real, misma clave y cita → processed/intento3. Worker DEV reanudado; ninguna autorización nueva simulada.

## Validación reproducible

Desde el checkout, con las dependencias privadas instaladas:

```bash
.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q
.venv/bin/python -m pytest -q tests/api/test_slack_human_approval.py tests/api/test_slack_notifications.py tests/api/test_booking_outbox_worker.py -p no:cacheprovider
.venv/bin/python scripts/e2e_infra.py status
```

Resultado del checkpoint: **103/103 unittest, 29/29 pytest y salud DEV aprobada**. Las suites usan mocks cuando lo indican; no equipararlas a toda la evidencia externa. La fixture manual fue ejecutada con:

```bash
docker exec -i supabase_db_mazda-posventa-agent psql -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/tests/manual/preventive_expiry_fixture.sql
```

Solo DEV y transacción reversible. No ejecutarla contra un ambiente remoto. El primer intento usó channel=api y falló; el segundo usó web y pasó. El contrato de canal api continúa como pendiente explícito.

## Crear el checkout del dashboard

Clonar en un directorio nuevo; si ya existe, inspeccionarlo y no sobrescribirlo. Sustituir `SHA_CHECKPOINT` por el SHA exacto facilitado al usuario:

```bash
git clone --single-branch --branch feature/e2e-infra-automation https://github.com/rodolfo010385ia/mazda-posventa-agent.git mazda-posventa-agent-dashboard-asesor
cd mazda-posventa-agent-dashboard-asesor
git cat-file -e SHA_CHECKPOINT^{commit}
git switch --create feature/dashboard-asesor SHA_CHECKPOINT
git status --short
git rev-parse HEAD
```

El HEAD inicial debe ser exactamente el checkpoint. No hacer reset destructivo, force-push, merge a main ni desplegar por el hecho de crear esta rama. Seguir la política de PR hacia main de AGENTS y declarar la dependencia del PR #8 mientras siga pendiente.

## Dashboard: alcance autorizado

Desarrollar el dashboard sobre el Panel actual. Requisitos expresos ya registrados:

1. Mostrar teléfono y email del cliente en el detalle de la solicitud.
2. Agregar filtro Modalidad: Todas / Preventivo / Correctivo, combinado con folio, estado, prioridad y fecha.
3. Mantener funcionamiento de login, carga de bandeja, detalle, eventos, refacciones, decisión humana y procesamiento de cola. No interpretar pending_approval como cita confirmada.

Revisar primero `frontend/index.html`, `frontend/styles.css` si existe y los estilos enlazados por el HTML; `frontend/js/main.js`, `api.js`, `requests.js`, `ui.js`, `auth.js`, `validators.js`, `config.js` y `runtime-config.js`.

`fetchAdvisorWorkspaceData` en api.js consulta `service_requests` con `customers` y `vehicles` anidados y trae holds/appointments. El select actual de customers omite phone/email: ampliar solo lo necesario y comprobar permisos/RLS. `service_type` ya está disponible para el filtro. Las métricas deben derivarse de los datos que el asesor está autorizado a ver; no inventar KPI, cifras de ahorro ni series históricas.

Para decisiones y cola, reutilizar `/api/v1/approvals/decision` y `/api/v1/appointments/outbox/process`. El proxy migra la ruta antigua guardada `/api/v1/approval`; no reintroducir el webhook n8n antiguo. No pasar service_role ni secretos al navegador.

## Convivencia con el ambiente existente

La instalación original está en `/Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent`. Sus archivos privados no viajan con Git: `secrets/deploy.dev.env` y `.env.local-advisor`. Revisar existencia y reutilizar localmente sin imprimir valores. El único cambio ajeno preservado allí es whitespace al final de requirements.txt, excluido del checkpoint.

Para trabajo de frontend, reutilizar el backend DEV existente y servir el clon en otro puerto, por ejemplo:

```bash
PANEL_PORT=4174 PROXY_TIMEOUT_SEC=120 /Users/rodolfoemmanuelanaya/Documents/cursoIA/ProyectoIntegrador/mazda-posventa-agent/.venv/bin/python scripts/dev_panel_server.py
```

El comando se ejecuta desde el clon y usa su propio script/frontend. Verificar que4174 esté libre. No lanzar `e2e_infra.py up` ni un segundo Compose desde el clon sin revisar los nombres fijos de contenedores y volúmenes: podrían reemplazar el stack compartido. Coordinar cualquier cambio de backend/n8n y probarlo únicamente en DEV.

La ruta pública443 existente atiende n8n DEV y el callback exacto Slack;8443 atiende n8n TEST. No cambiar Funnel, bot, credenciales, volúmenes ni workflows TEST/PROD para desarrollar el dashboard.

## Pendientes que no deben declararse cerrados

El checkpoint es una base funcional DEV comprobada, **no una aprobación final del E2E integral**. Restan revisión de matriz final, despacho prioritario real de críticos, scheduling/HTTP de expiración, recuperación/fallback de proveedores según alcance, observabilidad y CI/CD. Slack no tiene outbox durable de notificaciones. Horarios Telegram repetidos necesitan etiqueta de modalidad. Contrato channel=api en customers continúa pendiente.

No convertir estos pendientes de infraestructura en alcance automático del dashboard ni reescribir reglas de negocio: preventivo ordinario confirma por correo en60min, correctivo exige humano, síntomas críticos se escalan y nombre/apellido son obligatorios. Conservar evidencia y datos sintéticos; no resetear la base.

Al entregar: validación visual del dashboard y pruebas pertinentes de filtros/contacto/aislamiento, commit y push de la rama nueva, PR revisable, PROJECT_STATUS y Memory actualizados (máximo100 líneas), secretos fuera de Git y límites no probados declarados.
