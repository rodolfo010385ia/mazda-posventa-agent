# Memory.md — Relevo compartido

## Cierre y relevo: 2026-12-02 (main b04078e + PR de cierre)
- Relevo completo en docs/relevos/2026-12-02-claude-cierre-y-relevo.md; leer su sección 1: borradores exigen la lista de api/booking_requirements.py (422 MISSING_REQUIRED_FIELDS), el test_03 viejo de tests/api borraba el webhook Telegram DEV, migraciones 027–031 aplicadas solo en DEV.
- Integrados el 2026-12-01: PR #11/#14 consola de auditoría y worker --loop; #12 CSP chat; #13 servicio↔agencia; #16 guardia crítica con variantes; #17 verificación de servicio antes del agente, calendario en español, respaldo retirado; #18 contacto ficticio; #19 sesión Telegram, crítico → SRV-CORR-DIAG con is_safety_critical, datos homologados.
- Usuario: la app solo agenda mantenimiento; «escalar» crítico/correctivo = valoración de asesor como cita con datos mínimos; la compuerta de Telegram (ACEPTO, teléfono, modelo) es correcta.
- DEV al cierre: api-dev/worker-dev y n8n = main; webhook Telegram registrado; consola sin hallazgos abiertos; matriz del agente 8/8 (docs/evidencias/matriz-agente/). TEST/PROD sin cambios.
- Mapa: Leaflet 1.9.4 alojado en frontend/vendor/leaflet (CSP solo abre imágenes OSM y data:); el selector nunca fue Google Maps.
- Monitoreo (feature/monitoreo-kpi, DEV): migración 032 KPI/series/agente, pestaña «Monitoreo y KPI», agente Python+Gemini cada MONITORING_AGENT_EVERY_HOURS h (DEV 5; GEMINI_API_KEY y MONITORING_AGENT_ENABLED en el archivo privado; une por métrica, no reabre descartados). Definiciones en docs/KPI_MONITOREO.md.
- Sábados: corregido en fix/agente-sabados (DEV 3/3).
- Hallazgos del agente (02-12): los 2 abiertos (p95 web, tiempo a decisión) se revisaron y quedaron `revisado` con nota (casos atípicos de prueba). fix/agente-etiqueta-criticas: el agente ya no llama «críticas» a todas las correctivas (prompt + filtro determinista).
- fix/cierre-pendientes-02-12 (PR #23; publicado en DEV el 02-12: 033 registrada, Adapter, api/worker; respaldos :pre-cierre-pendientes): `/horarios` por modalidad, migración 033 canal `api` (REQ-DRF-4CF44913 de prueba), suite QA omitida sin .env.qa.local, rutas relativas en docs y revisión de credenciales n8n (docs/arquitectura/credenciales-n8n-minimo-privilegio.md: el Funnel :443 publica toda la raíz de n8n DEV y el webhook del orquestador IA no tiene autenticación).
- 13 hallazgos «Error de JavaScript en chat.html» (CSP del mapa, 02-12 05:47–05:57; 0 errores desde 06:00) marcados `revisado`. El 404 de «Consultar Horarios Disponibles» era el caso SYN-999 de la matriz (revisado). El agente ya solo acepta métricas medidas (citó `hallazgos_abiertos` y reabrió un hallazgo ajeno); publicado en `worker-dev` (`fd5dce3`), corrida forzada sin reabrir nada; consola con 0 abiertos.
- H1/H2 en DEV (02-12): Funnel :443 solo con webhook Telegram y /api/v1/slack/interactions; orquestador IA exige X-Orchestrator-Key (credencial n8n «Orquestador Interno»; promote_n8n_workflows.py --orchestrator-cred-id). Prueba en vivo OK: Telegram → REQ-DRF-41F18AA4 → Panel refacciones → Slack Autorizar → CONF-SYN065-51B29F34 + correos.
- Reagendar (02-12, DEV, PR #23): folio solo real (known_folios del Adapter + escritos por el cliente), new_slot_id solo con hora escrita + requested_hour validado en la API (409 SLOT_HOUR_MISMATCH), canal real, data.reschedule desde la respuesta verificada (returnIntermediateSteps). Respaldo infra-api-dev:pre-folio-reprogramacion. Prueba: python/test_folio_reprogramacion.py.
- Adapter publicado en DEV (02-12): horario solo con elección explícita del cliente (chosen_by_customer, hora coincidente, uso único) y folio único por caso en Telegram (request_hold_active, camino «If Apartar Folio Existente»). Causa del folio: Formatear dependía de leer el nodo del borrador, vacío en el task runner. Pruebas python/test_horario_consentimiento.py y test_telegram_folio.py. Commits 461f348 y c4b4389 en PR #23. Prueba en vivo del caso crítico OK: REQ-DRF-4F354B71 (único folio, 13:00 pedido) → CONF-SYN065-6FA50290.
- fix/reagendar-fecha-nombre-servicio (02-12, DEV): reagendar valida también la fecha (requested_date, 409 SLOT_DATE_MISMATCH); «Me llamo X Y» gana al nombre del perfil de Telegram; un caso crítico queda SRV-CORR-DIAG salvo un correctivo específico pedido en ese mensaje (ya no hereda SRV-CORR-OTRO). Respaldo infra-api-dev:pre-fecha-nombre-servicio. Prueba: python/test_fecha_nombre_servicio.py. Caso crítico con «quiero cita mañana a las 12:00» en el mismo mensaje: nodo «Buscar Horario Pedido Critico» toma solo ese horario (prueba test_critico_horario_pedido.py; en vivo REQ-DRF-F0B9A129).
- H4–H6 descartados por decisión del usuario (02-12).
- TEST Adapter en 0f7eab0 (03-12, autorizado; respaldos /tmp/mazda-before-test-adapter-{bfcfdfa,69770bd,0f7eab0}-*.json), verificado igual al repo. Incluye confirmaciones falsas, pedido previo, año/km/VIN/fecha validados y correctivo de la conversación que no pasa a preventivo por el km y descripción del caso con los mensajes del cliente (PR #26, #27 y #28). Pruebas sintéticas TEST 7700031/7700032 OK; en las corridas en vivo Gemini no propuso preventivo, así que esa regla solo está probada por unittest. Pendiente: casos 2 y 3 en Telegram TEST por el usuario; Gemini dice «hemos seleccionado/tenemos registrado el horario» sin guardarlo.
- Telegram TEST por el usuario (03-12): caso 2 REQ-DRF-E95A0A62 correctivo OK y caso 3 REQ-DRF-522813BC crítico OK (apartados del horario pedido, correo enviado). Falla previa: la descripción era el último mensaje. fix/descripcion-telegram (DEV, sin commit) usa case_messages como descripción; probado en vivo (REQ-DRF-D4EA256D). Pendiente: km del turno crítico no se guarda.
- fix/confirmacion-falsa-y-pedido-previo (03-12, DEV, sin commit): caso 2 de Telegram TEST dio confirmación falsa y perdió el síntoma. Adapter: más frases de confirmación falsa, pending_request entregado una vez al orquestador, VIN con etiqueta de 17 exactos, año/km de Gemini solo si están escritos y en rango, horario solo del día pedido. Prueba test_confirmacion_falsa_pedido_previo.py; suites 235/123/40. Publicado en DEV y probado en vivo (chat sintético 7700022). Pendiente: Gemini dice días de la semana erróneos y «he registrado tu correo» sin guardarlo; promover a TEST con autorización y repetir los casos 2 y 3.
- TEST promovido a main 6d53fcc (02-12, autorizado): 10 migraciones por psql (2450, 025–033), API 00041 (imagen api:6d53fcc, AUDIT_PAYLOAD_MODE=masked), job worker api:6d53fcc, Web 00021, n8n-test con «Orquestador Interno» y 3 workflows (IA, Adapter, Bridge), :8443 solo telegram-adapter y chat. Respaldo /tmp/mazda-before-test-promo-20261202230355 (REVERSA.txt). Verificado: humo, 403 sin llave, chat sintético (crítico 12:00 encontrado en API TEST). Pendiente: Telegram TEST por el usuario; asesor TEST pasado a admin (autorizado); CLI Supabase 3.2.0 por npm ci (db push --remote funciona); MCP supabase-test local, solo lectura, OAuth del usuario; TEST sin colector/purga. Slack en TEST desde 03-12: app propia «Mazda Posventa TEST», canal propio, variables en Cloud Run (revisión api 00042-8x9; reversa a 00041-q42). Probado de punta a punta: REQ-DRF-AAA5BC07 aprobado en Slack → CONF-SYN064-8DD4B670 (requirió «Procesar cola»: en TEST el worker no corre solo).

## Consola de auditoría (detalle técnico): 2026-12-01
- Consola en localhost:4175 contra :8000 (solo admin). Worker DEV en `--loop`: colector n8n, hallazgos, quemadas y purga corren solos. AUDIT_PAYLOAD_MODE recomendado `masked` fuera de DEV.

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

## Menores del PR #9 (integrado y publicado en DEV): 2026-12-01
- Replay por POST solo para servicio interno (asesor 403); telemetría `replay_short_circuit` sin IDs de Telegram. Relevo en `docs/relevos/2026-11-30-claude-dashboard-asesor.md`.

## Integración del dashboard autorizada: 2026-11-30
- Checkout separado `/private/tmp/mazda-dashboard-asesor`, rama `feature/dashboard-asesor`; primer padre del merge `e9e27047cf7a9e6fbd7ab1125bfb282e77eaa01a`, segundo `35df34abdb7a3f26cd16fbe588459bd7d79ecf72` (Claude). Obtener el HEAD exacto con `git rev-parse HEAD`. PR #9 con base `feature/e2e-infra-automation`; PR #8 mantiene el checkpoint hacia main.
- Implementado: Panel HOTL, contacto en detalle, Modalidad combinable en bandeja y cola, migraciones 025/026 con reversas, API y workflows de telemetría. Adapter conserva consulta de replay antes de Gemini y agrega telemetría en paralelo a la respuesta normal/de error, sin credenciales.
- Probado en este checkout: unittest 107/107, pytest focalizado 52/52, Node 25/25; pgTAP DEV 20/20 multiagencia y 22/22 bitácoras dentro de transacciones revertidas.
- Chrome DEV `:4175` con Auth/Supabase real: indicadores, solo SYN-064/065, detalle del folio sintético confirmado en SYN-065 con teléfono/correo, partición de bandeja por modalidad y limpieza al cerrar sesión. Se comprobó worker activo y HTTP 200 en Supabase, n8n, API :8000/:8001 y web :4173/:4174.
- Pendiente: publicación coordinada de API/worker y Adapter con telemetría en DEV compartido; comprobar replay y telemetría vivos después de publicar. Panel :4173/8000 aún tiene API anterior para decisiones multiagencia según relevo; no promover TEST/PROD ni integrar main. E2E integral sigue abierto.
- Indicadores sobre filas RLS cargadas (hasta 100 solicitudes); reservas pendientes separadas de citas confirmadas. Umbrales de 24 h y 16:00 siguen siendo criterios provisionales. Queda la revisión de servicio no habilitado que Gemini ofreció en SYN-065.

## Estado DEV del checkpoint previo
- Supabase local REST :54321, Studio :54323; API :8000; n8n DEV :5678; portal/proxy :4173; worker/outbox running.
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
- Suites: 103/103 unittest (`.venv/bin/python -m unittest discover -s python -p 'test_*.py' -q`); 29/29 pytest Slack/notificaciones/worker. Avisos de deprecación Starlette/httpx preexistentes.
- API y Adapter publicados solo DEV; credenciales/sesiones preservadas. Últimos respaldos privados n8n `/tmp/mazda-before-replay-status-601b1d27a595.json` y `/tmp/mazda-before-replay-lookup-4b765d124f57.json`.

## Dashboard (integrado en PR #9): límites vigentes
- Métricas reales de datos autorizados por agencia; no inventar KPI ni quitar autenticación, idempotencia o aislamiento. Mantener estados pendientes distintos de confirmed.
- Datos sintéticos de pruebas se conservan. No resetear ni limpiar citas para fabricar una demo.
- Preventivo ordinario confirma cliente por correo en60min; correctivo requiere humano; crítico se escala sin diagnóstico definitivo. Nombre y apellido obligatorios.

## Pendientes al congelar
- E2E integral no declarado completo: revisar matriz final, escalamiento prioritario real de críticos y evidencia de recuperación de proveedores/fallback; la fixture SQL no prueba scheduling automático de expiración ni enlace vencido por HTTP.
- Verificar aislación/canal api en create_draft_service_request; no ocultar ese defecto usando otra etiqueta en pruebas de contrato.
- Notificaciones Slack no tienen outbox durable; fallo de entrega se muestra sin revertir decisión. Actualización visual usa chat.update posterior al ACK.
- Horarios Telegram iguales necesitan etiqueta de modalidad. Observabilidad transversal y CI/CD siguen pendientes en ROADMAP.
- Mantener fuera del commit el whitespace preexistente de requirements.txt; único cambio local ajeno al checkpoint. Ningún secreto se versiona.
- Actualizar esta memoria (máximo100 líneas), PROJECT_STATUS y el relevo al terminar dashboard; PR revisable, sin merge ni promoción no autorizados.
