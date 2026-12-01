-- Suite pgTAP de la migración 028: colector n8n de la Consola de auditoría.
-- Requiere la 027. Todo ocurre dentro de una transacción con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(12);

insert into auth.users (id, email, aud, role, created_at, updated_at)
values
  ('dddddddd-0000-4000-8000-0000000000a1', 'pgtap.collector.admin@example.invalid', 'authenticated', 'authenticated', now(), now()),
  ('dddddddd-0000-4000-8000-0000000000a2', 'pgtap.collector.advisor@example.invalid', 'authenticated', 'authenticated', now(), now());
insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
values
  ('dddddddd-0000-4000-8000-0000000000a1', (select id from public.dealers order by code limit 1), 'admin', 'Admin pgTAP colector', true),
  ('dddddddd-0000-4000-8000-0000000000a2', (select id from public.dealers order by code limit 1), 'advisor', 'Asesor pgTAP colector', true);

insert into public.audit_events (component, direction, operation, correlation_id, n8n_execution_id, payload_in, payload_out, metadata, event_key)
values
  ('telegram', 'inbound', 'mensaje recibido', 'corr_pgtap_col_1', '901', '{"text":"Quiero cita mañana"}', null, '{"collector":"n8n","orden":1}', 'n8n:901:canal:in'),
  ('gemini', 'outbound', 'gemini.generate #1', 'corr_pgtap_col_1', '902', '{"messages":["System: …","Human: Quiero cita mañana"]}', '{"text":"¿En qué agencia?"}', '{"collector":"n8n","orden":2,"total_tokens":4340}', 'n8n:902:gemini:0'),
  ('gemini', 'outbound', 'herramienta: Consultar Horarios Disponibles', 'corr_pgtap_col_1', '902', '{"date":"2026-12-02"}', '{"total_slots":7}', '{"collector":"n8n","orden":3}', 'n8n:902:tool:0'),
  ('telegram', 'outbound', 'respuesta enviada', 'corr_pgtap_col_1', '901', null, '{"text":"¿En qué agencia te atendemos?"}', '{"collector":"n8n","orden":4}', 'n8n:901:canal:out');

-- A. Estructura y privilegios
select has_table('public', 'audit_collector_state', 'existe audit_collector_state');
select is((select last_execution_id from public.audit_collector_state where source = 'n8n') >= 0, true, 'estado inicial del colector');
select throws_ok(
  $$insert into public.audit_events (component, direction, operation, metadata, event_key) values ('n8n', 'inbound', 'duplicado', '{"collector":"n8n"}', 'n8n:901:canal:in')$$,
  '23505', null, 'event_key evita duplicados del colector'
);

select public.audit_collector_checkpoint('n8n', 500);
select public.audit_collector_checkpoint('n8n', 400);
select is((select last_execution_id from public.audit_collector_state where source = 'n8n') >= 500, true, 'el punto de control nunca retrocede');

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"dddddddd-0000-4000-8000-0000000000a2","role":"authenticated"}', true);
select throws_ok('select count(*) from public.audit_collector_state', '42501', null, 'authenticated no lee el estado del colector');
select throws_ok($$select public.audit_conversation_list()$$, '42501', null, 'asesor no admin no lista conversaciones');
select throws_ok($$select public.audit_conversation('corr_pgtap_col_1')$$, '42501', null, 'asesor no admin no abre conversaciones');
select throws_ok($$select public.audit_collector_checkpoint('n8n', 1)$$, '42501', null, 'authenticated no mueve el punto de control');

-- B. Administrador
reset role;
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"dddddddd-0000-4000-8000-0000000000a1","role":"authenticated"}', true);
select is(
  (select c->>'inbound_text' from jsonb_array_elements(public.audit_conversation_list(now() - interval '1 hour', now() + interval '1 minute')) c where c->>'correlation_id' = 'corr_pgtap_col_1'),
  'Quiero cita mañana',
  'la lista muestra el mensaje del cliente'
);
select is(
  (select (c->>'gemini_calls')::int || '/' || (c->>'tool_calls')::int || '/' || (c->>'total_tokens')::int from jsonb_array_elements(public.audit_conversation_list(now() - interval '1 hour', now() + interval '1 minute')) c where c->>'correlation_id' = 'corr_pgtap_col_1'),
  '1/1/4340',
  'la lista cuenta llamadas a Gemini, herramientas y tokens'
);
select is(jsonb_array_length(public.audit_conversation('corr_pgtap_col_1')), 4, 'la conversación trae todos sus eventos');
select is(public.audit_conversation('corr_pgtap_col_1')->0->>'operation', 'mensaje recibido', 'la conversación empieza con el mensaje recibido');

select * from finish();
rollback;
