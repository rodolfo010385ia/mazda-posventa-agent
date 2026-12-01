-- Suite pgTAP de la migración 029: hallazgos por reglas. Requiere 027 y 028.
-- Todo ocurre dentro de una transacción con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(12);

delete from public.audit_findings;

insert into auth.users (id, email, aud, role, created_at, updated_at)
values
  ('eeeeeeee-0000-4000-8000-0000000000a1', 'pgtap.findings.admin@example.invalid', 'authenticated', 'authenticated', now(), now()),
  ('eeeeeeee-0000-4000-8000-0000000000a2', 'pgtap.findings.advisor@example.invalid', 'authenticated', 'authenticated', now(), now());
insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
values
  ('eeeeeeee-0000-4000-8000-0000000000a1', (select id from public.dealers order by code limit 1), 'admin', 'Admin pgTAP hallazgos', true),
  ('eeeeeeee-0000-4000-8000-0000000000a2', (select id from public.dealers order by code limit 1), 'advisor', 'Asesor pgTAP hallazgos', true);

insert into public.audit_events (component, direction, level, operation, http_status, correlation_id, payload_in, payload_out, metadata)
values
  ('api', 'inbound', 'warning', 'POST /api/v1/requests/draft', 409, 'corr_pgtap_f1',
   '{"dealer_code":"SYN-9F1","service_code":"SRV-PGTAP"}', '{"error_code":"AVAILABILITY_CONFLICT","message":"Servicio no habilitado en la sucursal"}', '{}'),
  ('n8n', 'inbound', 'error', 'flujo: Adapter pgTAP', null, 'corr_pgtap_f2', null, null,
   '{"collector":"n8n","workflow":"Adapter pgTAP","nodos":[{"nodo":"Enviar Respuesta Telegram","estado":"error","error":"Bad request pgTAP"}]}'),
  ('web', 'error', 'error', 'error JS: chat.html', null, 'corr_pgtap_f3', '{"page":"chat.html","message":"TypeError pgTAP"}', null, '{}'),
  ('api', 'inbound', 'error', 'POST /api/v1/pgtap', 500, 'corr_pgtap_f4', null, null, '{}');

-- A. Detección
select is(public.audit_detect_findings(24) >= 4, true, 'detecta los hallazgos sintéticos');
select is((select count(*)::int from public.audit_findings where rule_code in ('SERVICE_NOT_ENABLED', 'FLOW_NODE_ERROR', 'CLIENT_JS_ERROR', 'HTTP_5XX') and (detail ilike '%pgtap%' or title ilike '%pgtap%' or detail ilike '%SYN-9F1%' or recommendation is not null and dedup_key like 'http5xx:POST /api/v1/pgtap')), 4, 'una fila por regla aplicable');
select is((select severity from public.audit_findings where dedup_key = 'service:SYN-9F1:SRV-PGTAP'), 'alta', 'servicio no habilitado es severidad alta');
select ok((select recommendation from public.audit_findings where title = 'Falla en el nodo «Enviar Respuesta Telegram»' and detail ilike '%pgTAP%') ilike '%Telegram%', 'recomendación específica para Telegram');

select public.audit_detect_findings(24);
select is((select count(*)::int from public.audit_findings where dedup_key = 'service:SYN-9F1:SRV-PGTAP'), 1, 'volver a detectar no duplica');

select set_config('test.finding_id', (select id::text from public.audit_findings where dedup_key = 'service:SYN-9F1:SRV-PGTAP'), true);

-- B. Permisos
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"eeeeeeee-0000-4000-8000-0000000000a2","role":"authenticated"}', true);
select throws_ok('select count(*) from public.audit_findings', '42501', null, 'authenticated no lee la tabla');
select throws_ok($$select public.audit_findings_list()$$, '42501', null, 'asesor no admin no lista hallazgos');
select throws_ok($$select public.audit_detect_findings(24)$$, '42501', null, 'asesor no admin no ejecuta reglas');

-- C. Administrador: lista y estado
reset role;
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"eeeeeeee-0000-4000-8000-0000000000a1","role":"authenticated"}', true);
select ok(jsonb_array_length(public.audit_findings_list('abierto')) >= 4, 'admin lista hallazgos abiertos');
select is(
  public.audit_finding_set_status(current_setting('test.finding_id')::uuid, 'revisado', 'Se habilitará en dealer_services')->>'status',
  'revisado', 'admin marca un hallazgo como revisado con nota'
);
select throws_ok($$select public.audit_finding_set_status(gen_random_uuid(), 'cerrado', null)$$, '22023', null, 'estado no permitido');

-- D. Recurrencia: un hallazgo revisado vuelve a abrirse si aparece de nuevo.
reset role;
select set_config('request.jwt.claims', '', true);
update public.audit_findings set status_changed_at = now() - interval '1 hour' where dedup_key = 'service:SYN-9F1:SRV-PGTAP';
insert into public.audit_events (component, direction, level, operation, http_status, payload_in, payload_out)
values ('api', 'inbound', 'warning', 'POST /api/v1/requests/draft', 409, '{"dealer_code":"SYN-9F1","service_code":"SRV-PGTAP"}', '{"message":"Servicio no habilitado en la sucursal"}');
select public.audit_detect_findings(24);
select is((select status from public.audit_findings where dedup_key = 'service:SYN-9F1:SRV-PGTAP'), 'abierto', 'un hallazgo revisado se reabre si se repite');

select * from finish();
rollback;
