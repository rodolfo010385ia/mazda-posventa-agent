# Hoja de ruta del proyecto

## Decisiones confirmadas

| Componente | Decisión |
|---|---|
| Canales | Portal web HTML + Telegram |
| Orquestación | n8n local |
| Modelo IA | Gemini vía Google AI Studio, plan gratuito |
| Aprobación humana | Slack como opción inicial de aprobación humana |
| Persistencia | Supabase |
| Apoyo | Python y Apps Script, solo cuando se justifique |
| Control de versiones | Git + GitHub desde el inicio |
| Identidad de vehículos | Identidad permanente por `vehicles.id`; relaciones persona–vehículo múltiples y temporales |

## Estado por fases

### Fase 0 — Preparación y control de versiones
- [x] Crear repositorio remoto en GitHub.
- [x] Inicializar repositorio local y rama `main`.
- [x] Agregar README, `.gitignore` y estructura base.
- [x] Realizar commits iniciales y validar árbol de trabajo limpio.
- [x] Documentar URL del repositorio y estrategia de ramas/PR.

**Estado:** completada. PR #1, #2 y #3 fueron integradas a `main`.

### Fase 1 — Definición funcional y datos sintéticos
- [x] Delimitar los casos de uso de mantenimiento preventivo, prediagnóstico orientativo y gestión de citas.
- [x] Definir reglas de escalamiento y aprobación humana para acciones sensibles.
- [x] Definir entidades de datos y preparar datos sintéticos de distribuidores, horarios y disponibilidad.
- [ ] Cerrar contrato JSON común de entrada/salida para web, Telegram y n8n.
- [x] Definir KPI y método de medición de línea base: definiciones y método en `docs/KPI_MONITOREO.md`, medidos en DEV con la pestaña «Monitoreo y KPI» (2026-12-02). La línea base real requiere un periodo con usuarios reales.
- [x] Acordar identidad permanente del vehículo y relaciones persona–vehículo temporales.
- [x] Incorporar al contrato (`assistant-request.schema.json`) la distinción opcional entre quien solicita y quien lleva el vehículo (`vehicle_brought_by`), manteniendo compatibilidad.

**Estado:** diseño funcional y datos de prueba avanzados; contrato de integración para canales reales y KPI pendientes. La ampliación persona–vehículo ya está reflejada en contrato JSON y reglas locales.

### Fase 2 — Diseño de datos y persistencia
- [x] Diseñar y crear el esquema inicial de 11 tablas en Supabase.
- [x] Definir políticas RLS y permisos de mínimo privilegio.
- [x] Separar configuración local de secretos y excluir archivos sensibles de Git.
- [x] Ejecutar pruebas locales pgTAP: 48/48 assertions aprobadas.
- [x] Ejecutar QA remoto de solo lectura: 15 PASS, 0 FAIL, 3 BLOCKED.
- [x] Diseñar migración aditiva para `vehicle_customer_relationships` y `vehicle_brought_by_customer_id` (`supabase/migrations/20261122000500_vehicle_customer_relationships.sql`).
- [x] Definir backfill conservador desde `vehicles.customer_id` como `legacy_association`, sin inferir propiedad.
- [x] Revisar políticas RLS y privilegios mínimos para la nueva tabla.
- [x] Probar relaciones múltiples, cierre de relaciones y transferencia de vehículo en entorno local (`unittest` + `pgTAP`).
- [ ] Validar operaciones de escritura controladas con datos sintéticos y permisos explícitos en Supabase remoto.

**Estado:** esquema, migración aditiva y pruebas locales de relación persona–vehículo implementados; pendiente aplicación y validación en Supabase remoto (no ejecutar migraciones remotas hasta autorización explícita).

### Fase 3 — Prototipo web y canal Telegram
- [x] Construir formulario web HTML.
- [x] Cerrar contrato JSON de entrada/salida.
- [x] Crear bot de Telegram para pruebas.
- [x] Conectar los canales al flujo de n8n.
- [x] Despliegue en `TEST` del Portal Cliente v2 (`chat.html`: 3 pasos, correo electrónico, Estado → Concesionario, mapa Leaflet + SVG, radio Preventivo/General, concordancia `S1`–`S12` y precios referenciales en Supabase `TEST` + Cloud Run `TEST`, 2026-11-25).
- [x] UX y flujo Preventivo por correo implementado en código y pruebas locales (2026-11-26): icono de **minimizar/ocultar** en el Asistente (`−`), limpieza de disclaimer duplicado en tarjeta de precio, migración `019` + SMTP + endpoints `GET/POST /api/v1/appointments/confirm-email` (vigencia 1 h para preventivo sin paso por asesor; correctivos/críticos mantienen HITL) y aviso de 1 hora en Web, Chat y Telegram (`75/75 unittest OK`).
- [ ] Despliegue en `TEST` de migración `019` + flujo preventivo por correo (incl. `SMTP_*` en Cloud Run) y **auditoría final UX/UI centrada en el ser humano** (`Mazda Inspiration` / `SKYACTIV`). Ver detalle en `docs/PROJECT_STATUS.md`.

**Estado:** prototipo desplegado en `TEST` (`91fa735` / `fa9f859` / `8ea2434`); nuevo flujo de confirmación preventiva por correo (1 h) y ajustes UX documentados en `TO DO`.

### Fase 4 — Orquestación e IA con n8n + Gemini
- [x] Uniformar la entrada de configuración DEV en `secrets/deploy.dev.env` con la convención TEST/PROD, seleccionar archivo por ambiente en preflight y comprobar carga efectiva en DEV (2026-11-30, 95/95 unittest y servicios saludables). Proveedores reales y promoción remota pendientes.
- [x] Reutilizar la instancia n8n local existente y comprobar acceso a su interfaz.
- [x] Conectar el contenedor n8n a la red Docker de Supabase.
- [x] Comprobar resolución DNS del servicio PostgreSQL desde n8n.
- [x] Comprobar respuesta HTTP 200 del API REST de Supabase desde n8n.
- [x] Crear y guardar el workflow principal: Adapter multicanal e IA_agentTools versionados en `n8n/workflows/` sin credenciales y publicados en n8n DEV (evidencia en `docs/PROJECT_STATUS.md`, 2026-12-01).
- [ ] Configurar credenciales de mínimo privilegio en n8n. Revisión documentada el 2026-12-02 en `docs/arquitectura/credenciales-n8n-minimo-privilegio.md` (H1–H7). H1 (Funnel `:443` limitado) y H2 (orquestador con `X-Orchestrator-Key`) aplicados en DEV el 2026-12-02 con prueba en vivo. H4–H6 descartados por decisión del usuario (2026-12-02). Falta la promoción a `TEST`.
- [x] Validar una consulta REST autenticada: herramientas del agente y borradores con `X-API-Key` contra FastAPI DEV; un borrador incompleto responde 422 y uno completo 201 (2026-12-02).
- [x] Validar y normalizar entradas: `Normalizar Contrato Multicanal`, contrato del orquestador (incluye `service_code`) y lista única de datos obligatorios en la API (`api/booking_requirements.py`); entrada malformada → 400 (matriz 2026-12-02).
- [x] Incorporar Gemini para clasificación y orientación inicial: intents preventivo, correctivo, ambiguo y fuera de alcance clasificados en DEV (`docs/evidencias/matriz-agente/2026-12-02-matriz-casos-agente.md`).
- [x] Implementar límites, escalamiento y manejo de errores: guardias deterministas (síntomas críticos con variantes, prompt injection 403, servicio no habilitado), caso crítico como solicitud correctiva prioritaria, límite de consultas de horarios y error manejado sin respaldo obsoleto (PR #16, #17 y #19).
- [ ] **TO DO transversal — Observabilidad, bitácora estructurada y trazabilidad E2E contra errores silenciosos** (avance 2026-11-30 en `feature/dashboard-asesor`, solo DEV: `X-Correlation-ID` en FastAPI, `error_logs` activa, eventos de ciclo de vida, telemetría y entregas persistidas — migración 026; pendiente n8n DEV, frontend `Ref:` y `trace_lookup`): propagación unificada de `X-Correlation-ID` (Web/Telegram/Asesor → n8n → FastAPI → Supabase → SMTP/Workers), logs JSON estructurados en Cloud Run, activación real de `public.error_logs` (incluyendo auditoría de fallbacks en n8n con `$execution.id`), eliminación de bloques `catch` mudos en frontend y CLI `scripts/trace_lookup.py` sin exposición de PII ni secretos (detalle de 5 pasos en `docs/PROJECT_STATUS.md`). Avance 2026-12-01: Consola de auditoría Fases 1–3 integradas en `main` y DEV (migraciones 027–029: entradas/salidas de API, correo, Slack, n8n y Gemini; errores del navegador; hallazgos por reglas). Fase 4 (2026-12-02, DEV): KPI, tablero «Monitoreo y KPI» y agente de monitoreo con Gemini (migración 032). Pendiente: promoción a `TEST`.

**Estado:** orquestación con n8n + Gemini comprobada en DEV por web y Telegram (2026-12-02). El horario solo se aparta con elección explícita del cliente, cada caso de Telegram conserva un solo folio, y reagendar exige folio real y hora pedida (PR #23). Reagendar valida también la fecha pedida. Pendiente: promoción a `TEST`.

### Fase 5 — Aprobación humana
- [x] Configurar canal/app de pruebas Slack DEV: autenticación, canal privado y callback HTTPS comprobados (2026-11-30).
- [x] Enviar solicitud de aprobación con resumen y datos mínimos: aviso automático recibido para REQ-DRF-F5C6BDBF (2026-11-30).
- [x] Capturar decisiones humanas aprobar y rechazar en Slack DEV: rechazo con motivo y cero citas para REQ-DRF-66125C0C; aprobaciones Web/Telegram registradas (2026-11-30).
- [x] Ejecutar confirmación del prototipo DEV únicamente después de aprobación humana: Web y Telegram comprobados con cita única y correo final recibido (2026-11-30).
- [x] Registrar quién decidió, cuándo y resultado: approval_events con actor autorizado, fecha y transición comprobados en DEV (2026-11-30).

**Estado:** aprobación y rechazo humanos reales comprobados en DEV; confirmación posterior con cita única/correo y liberación de hold al rechazar verificadas. La matriz transversal restante mantiene abierto el E2E integral; TEST/PROD pendientes de promoción autorizada.

### Fase 6 — Pruebas, mejora y evidencias

Checkpoint 2026-11-30: 103/103 unittest y 29/29 pytest focalizadas; expiración SQL reversible y negativos vivos documentados. E2E integral sigue abierto por pendientes explícitos del relevo. Nuevo objetivo autorizado: dashboard del asesor en `feature/dashboard-asesor` desde el SHA del checkpoint de `feature/e2e-infra-automation`, con contacto del cliente y filtro Modalidad; ver `docs/relevos/2026-11-30-checkpoint-dev-dashboard-asesor.md`.
- [x] Comprobar en DEV el dashboard del asesor con contacto, filtro Modalidad y lectura multiagencia mediante el Panel temporal `:4175` y la API paralela `:8001`. Ese SHA no se verificó con la API compartida `:8000` ni se repitió la decisión multiagencia. La publicación en el stack compartido y el E2E integral siguen abiertos.
- [ ] Conservar versión V1.
- [x] Ejecutar casos normal, ambiguo, fuera de alcance, prompt injection, error API y entrada malformada: 8/8 conforme en DEV, más servicio no habilitado y caso crítico (`docs/evidencias/matriz-agente/2026-12-02-matriz-casos-agente.md`). Observación abierta: el agente omitió un sábado con horarios.
- [ ] Aplicar mejoras controladas para V2.
- [x] Probar recuperación y evitar duplicados por reintentos en DEV: replay de update Telegram sin Gemini/escrituras y recuperación de lease/timeout con misma clave y cita única (checkpoint 2026-11-30).
- [ ] Probar historial de vehículo antes y después de transferencia de propietario.
- [ ] Guardar capturas numeradas con datos sintéticos.

**Estado:** matriz de casos del agente y homologación de datos obligatorios comprobadas en DEV (2026-12-02); pendientes V1/V2 formal, historial de transferencia de propietario, capturas numeradas y E2E integral.

### Fase 7 — Reporte académico y entrega
- [ ] Completar el formato `Formato_Reporte_U3_T3.4.docx`.
- [ ] Verificar cada requisito de la rúbrica.
- [ ] Publicar JSON de workflow sin credenciales con acceso de lectura.
- [ ] Revisar capturas, KPI, riesgos y análisis crítico.
- [ ] Entregar enlaces y reporte final.

**Estado:** pendiente.

## Reglas transversales
- Usar datos sintéticos y ocultar cualquier dato sensible en capturas.
- No subir `.env`, tokens, API keys, contraseñas ni credenciales exportadas.
- Versionar workflows y prompts; etiquetar versiones V1 y V2.
- No presentar métricas estimadas como resultados medidos.
- Los valores del caso de negocio son referencias del caso, no resultados medidos del prototipo.
- No conectar sistemas productivos de Mazda ni permitir diagnósticos mecánicos definitivos.
- No trabajar directamente en `main`; usar ramas de funcionalidad y pull requests.
- El historial técnico pertenece al vehículo; los datos personales de clientes anteriores no se transfieren automáticamente.
