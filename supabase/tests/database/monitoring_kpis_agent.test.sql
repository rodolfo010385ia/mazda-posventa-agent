-- Suite pgTAP de la migración 032: KPI, series y agente de monitoreo.
-- Los datos sintéticos se insertan en enero de 2030 para medir un periodo aislado de los datos de DEV.
-- Todo ocurre dentro de una transacción con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(16);

insert into auth.users (id, email, aud, role, created_at, updated_at)
values
  ('eeeeeeee-0000-4000-8000-0000000000a1', 'pgtap.monitoreo.admin@example.invalid', 'authenticated', 'authenticated', now(), now()),
  ('eeeeeeee-0000-4000-8000-0000000000a2', 'pgtap.monitoreo.advisor@example.invalid', 'authenticated', 'authenticated', now(), now());
insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
values
  ('eeeeeeee-0000-4000-8000-0000000000a1', (select id from public.dealers order by code limit 1), 'admin', 'Admin pgTAP monitoreo', true),
  ('eeeeeeee-0000-4000-8000-0000000000a2', (select id from public.dealers order by code limit 1), 'advisor', 'Asesor pgTAP monitoreo', true);

-- Dos conversaciones web (3 turnos) y una de Telegram (1 turno), con una alerta crítica y un error.
insert into public.conversation_turn_logs (channel, session_hash, correlation_id, intent, outcome, source, safety_alert, llm_latency_ms, created_at)
values
  ('web', repeat('a', 64), 'corr_pgtap_mon_1', 'preventive_maintenance', 'ok', 'ia_agent_tools', false, 1000, '2030-01-15 10:05+00'),
  ('web', repeat('a', 64), 'corr_pgtap_mon_2', 'preventive_maintenance', 'clarification_required', 'ia_agent_tools', false, 3000, '2030-01-15 10:10+00'),
  ('web', repeat('b', 64), 'corr_pgtap_mon_3', 'corrective_triage', 'escalated_to_human', 'deterministic_guard', true, null, '2030-01-15 11:00+00'),
  ('telegram', repeat('c', 64), 'corr_pgtap_mon_4', 'ambiguous', 'error_handled', null, false, null, '2030-01-15 11:30+00');

-- Telemetría de flujos y Gemini en la misma ventana.
insert into public.audit_events (component, direction, level, operation, duration_ms, correlation_id, metadata, occurred_at, expires_at)
values
  ('n8n', 'inbound', 'info', 'flujo: Mazda Posventa - Multichannel Adapter DEV', 2000, 'corr_pgtap_mon_1', '{"collector":"n8n"}', '2030-01-15 10:05+00', '2030-03-01+00'),
  ('n8n', 'inbound', 'info', 'flujo: Mazda Posventa - Multichannel Adapter DEV', 4000, 'corr_pgtap_mon_2', '{"collector":"n8n"}', '2030-01-15 10:10+00', '2030-03-01+00'),
  ('gemini', 'outbound', 'info', 'gemini.generate · Google Gemini Chat Model', 900, 'corr_pgtap_mon_1', '{"collector":"n8n","total_tokens":1500}', '2030-01-15 10:05+00', '2030-03-01+00'),
  ('gemini', 'outbound', 'error', 'gemini.generate · Google Gemini Chat Model', 300, 'corr_pgtap_mon_2', '{"collector":"n8n","total_tokens":500}', '2030-01-15 10:10+00', '2030-03-01+00'),
  ('web', 'outbound', 'info', 'respuesta enviada', null, 'corr_pgtap_mon_2', '{"collector":"n8n"}', '2030-01-15 10:10+00', '2030-03-01+00');
update public.audit_events set payload_out = '{"text":"Alineación y balanceo no está habilitado en Concesionaria ficticia 065"}'
where correlation_id = 'corr_pgtap_mon_2' and operation = 'respuesta enviada';

-- A. Permisos
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"eeeeeeee-0000-4000-8000-0000000000a2","role":"authenticated"}', true);
select throws_ok($$select public.monitoring_kpis('2030-01-15', '2030-01-16')$$, '42501', null, 'un asesor sin rol admin no ve KPI');
select throws_ok($$select public.monitoring_timeseries('2030-01-15', '2030-01-16', 'hour')$$, '42501', null, 'un asesor sin rol admin no ve series');
select throws_ok($$select public.monitoring_agent_runs_list(5)$$, '42501', null, 'un asesor sin rol admin no ve ejecuciones del agente');
select throws_ok($$select count(*) from public.monitoring_agent_runs$$, '42501', null, 'authenticated no lee la tabla de ejecuciones');
select throws_ok($$select public.audit_agent_upsert_finding('x', 'y', 'z', 'media', '{}')$$, '42501', null, 'authenticated no puede proponer hallazgos de agente');

-- B. Administrador: valores medidos en la ventana aislada
reset role;
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"eeeeeeee-0000-4000-8000-0000000000a1","role":"authenticated"}', true);
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'embudo'->>'conversaciones')::int, 3, 'conversaciones = sesiones distintas');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'embudo'->>'turnos')::int, 4, 'turnos del periodo');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'ia'->>'alertas_criticas')::int, 1, 'alertas críticas');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'ia'->>'errores')::int, 1, 'turnos con error');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'ia'->>'tokens')::int, 2000, 'tokens de Gemini');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'ia'->>'errores_gemini')::int, 1, 'llamadas a Gemini con error');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'ia'->>'servicio_no_habilitado')::int, 1, 'respuestas de servicio no habilitado');
select is((public.monitoring_kpis('2030-01-15', '2030-01-16')->'respuesta'->'flujo_canal_ms'->>'p50')::numeric, 3000::numeric, 'p50 del flujo del canal');
select is(jsonb_array_length(public.monitoring_timeseries('2030-01-15 00:00+00', '2030-01-15 23:59+00', 'hour')), 24, 'una fila por hora');
select is(
  (select (b->>'mensajes_web')::int + (b->>'errores')::int
   from jsonb_array_elements(public.monitoring_timeseries('2030-01-15 00:00+00', '2030-01-15 23:59+00', 'hour')) b
   where (b->>'desde')::timestamptz = '2030-01-15 10:00+00'),
  1,
  'la hora 10 cuenta el error de Gemini'
);

-- C. Servicio (psql local sin token): hallazgo del agente con origen y sin reabrir uno descartado
reset role;
select set_config('request.jwt.claims', '', true);
select public.audit_agent_upsert_finding('Latencia alta en web (pgTAP)', 'detalle', 'recomendación', 'media', '{"metricas":["respuesta.flujo_canal_ms"]}');
update public.audit_findings set status = 'descartado' where title = 'Latencia alta en web (pgTAP)';
select is(
  public.audit_agent_upsert_finding('Latencia alta en web (pgTAP)', 'detalle 2', 'recomendación', 'alta', '{}')->>'status',
  'descartado',
  'un hallazgo descartado por un humano no se reabre'
);

select * from finish();
rollback;
