# KPI y monitoreo del prototipo

Indicadores de la pestaña **Monitoreo y KPI** de la Consola de auditoría (`frontend/auditoria.html#monitoreo`, solo admin). Los calcula `public.monitoring_kpis(p_from, p_to)` (migración `20261202003200`) sobre las bitácoras existentes. Las series de tendencia salen de `public.monitoring_timeseries(p_from, p_to, 'hour'|'day')`.

## Cómo leerlos

- **Son medidos, no estimados.** Cada valor sale de registros reales del periodo elegido y la tarjeta muestra su muestra (`n`).
- **En DEV los datos son sintéticos.** Pruebas manuales y automatizadas describen el prototipo, no la operación de un taller. No deben presentarse como línea base de negocio.
- **Muestras pequeñas.** Con pocas decenas de casos, un solo evento mueve mucho los porcentajes. Interpreta junto con `n`.
- **Percentiles.** p50 es la mediana y p95 el valor bajo el cual queda el 95 % de los casos.
- **Umbrales de resaltado.** Son orientativos y no son metas: tasa de error mayor al 10 %, p95 del bot mayor a 10 s, entregas fallidas o solicitudes pendientes.

## Definiciones

### 1. Conversión del embudo

| KPI | Definición | Fuente |
|---|---|---|
| Conversaciones | Sesiones distintas con al menos un turno (`coalesce(session_hash, correlation_id)`). | `conversation_turn_logs` |
| Turnos | Mensajes procesados por el Adapter. | `conversation_turn_logs` |
| Solicitudes registradas | Solicitudes creadas en el periodo y % sobre conversaciones. | `service_requests` |
| Citas confirmadas | Solicitudes del periodo con cita confirmada y % sobre solicitudes (cohorte). | `appointments` |
| Por canal y por tipo | El mismo embudo separado por web/Telegram y por preventivo/correctivo. | Idem |

### 2. Tiempo de respuesta

| KPI | Definición | Fuente |
|---|---|---|
| Respuesta del bot p50/p95 | Duración de la ejecución del Adapter en n8n, de recibir el mensaje a responder. | `audit_events` (colector n8n) |
| Agente IA p50/p95 | Duración del nodo del agente con Gemini. | `audit_events` |
| IA por canal p50/p95 | Latencia de la IA registrada por turno, por canal. | `conversation_turn_logs.llm_latency_ms` |

### 3. Ciclo del asesor

Cohorte: solicitudes **correctivas** creadas en el periodo.

| KPI | Definición | Fuente |
|---|---|---|
| Tiempo a la decisión p50/p95 | Minutos entre la creación y la primera autorización o rechazo de un asesor. | `approval_events` |
| Primera acción p50 | Minutos hasta la primera acción del asesor (incluye «refacciones disponibles»). | `approval_events` |
| Autorizadas / rechazadas | Sobre las decididas. | `approval_events` |
| Pendientes | En `draft`, `pending_parts_verification` o `pending_approval`. | `service_requests` |
| Críticas | Con `is_safety_critical = true` (migración 030). | `service_requests` |

### 4. Calidad y costo de IA

| KPI | Definición | Fuente |
|---|---|---|
| Tasa de error | Turnos `error_handled` o con `llm_error_code`, sobre los turnos. | `conversation_turn_logs` |
| Respuestas deterministas | % de turnos resueltos por guardias sin llamar a Gemini. | `conversation_turn_logs.source` |
| Alertas críticas, bloqueos | Turnos con `safety_alert`, `security_blocked` y `out_of_scope_blocked`. | `conversation_turn_logs` |
| Servicio no habilitado | Respuestas que informaron un servicio no habilitado (texto «no está habilitado en»). | `audit_events` |
| Tokens por conversación | Tokens de Gemini divididos entre conversaciones que lo usaron. | `audit_events.metadata.total_tokens` |
| Errores de Gemini | Llamadas a Gemini con nivel error. | `audit_events` |
| Entregas fallidas | Correo, Slack y Telegram con `status = failed`. | `delivery_logs` |

## Método para una línea base real (pendiente)

1. Fijar un periodo de operación con usuarios reales en `TEST` o en un piloto, mínimo 2–4 semanas o 200 conversaciones, y registrar el periodo exacto.
2. Exportar `monitoring_kpis` de ese periodo como fotografía inicial, guardando fecha, versión (`git` SHA) y tamaño de muestra.
3. Definir metas solo después de esa medición. Por ejemplo: % de citas confirmadas, p95 del bot o tiempo a la decisión.
4. Comparar periodos equivalentes después de cada cambio relevante y nunca mezclar datos sintéticos con reales.

## Agente de monitoreo

- **Ejecución:** `api/monitoring_agent.py`, ejecutado por el worker cada `MONITORING_AGENT_EVERY_HOURS` horas (1–168; por defecto 5, y DEV arranca con 5 desde `infra/docker-compose.dev.yml`, que toma el valor del archivo privado si existe). La primera corrida es 5 min después de arrancar. Manual: `python -m api.jobs.monitoring_agent [--force] [--horas N]`.
- **Activación:** `MONITORING_AGENT_ENABLED=1` y `GEMINI_API_KEY` en el archivo de configuración privado; modelo `MONITORING_AGENT_MODEL` (por defecto `gemini-flash-lite-latest`).
- **Qué ve Gemini:** KPI, serie por hora, errores principales agrupados, hallazgos abiertos y los cerrados en los últimos 14 días con su nota. Solo agregados. Antes de enviarlos se limpian correos, teléfonos, VIN, UUID y credenciales. La llave viaja en cabecera.
- **Qué guarda:** hasta 5 hallazgos con severidad válida y métricas que existan en el resumen. Se unen por métrica principal, porque Gemini cambia la redacción entre corridas, y uno descartado por una persona no se reabre.
- **Bitácoras:** cada ejecución queda en `monitoring_agent_runs` (estado, tokens, error) y la llamada en `audit_events` (`agente de monitoreo · Gemini`).
- **Límite:** no ejecuta acciones. Sus hallazgos son propuestas para revisión humana y pueden equivocarse, por ejemplo al llamar «críticas» a solicitudes correctivas.
