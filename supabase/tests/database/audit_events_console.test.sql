-- Suite pgTAP de la migración 027: auditoría de entradas y salidas (Consola de auditoría).
-- Ejecutar localmente con: npx supabase test db
-- Todo ocurre dentro de una transacción con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(18);

do $$
declare
  v_d uuid;
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values ('SYN-9A1', 'Concesionaria ficticia 9A1 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true);
  select id into v_d from public.dealers where code = 'SYN-9A1';

  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    ('cccccccc-0000-4000-8000-0000000000a1', 'pgtap.audit.admin@example.invalid', 'authenticated', 'authenticated', now(), now()),
    ('cccccccc-0000-4000-8000-0000000000a2', 'pgtap.audit.advisor@example.invalid', 'authenticated', 'authenticated', now(), now());
  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    ('cccccccc-0000-4000-8000-0000000000a1', v_d, 'admin', 'Admin pgTAP auditoría', true),
    ('cccccccc-0000-4000-8000-0000000000a2', v_d, 'advisor', 'Asesor pgTAP auditoría', true);

  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values ('cccccccc-0000-4000-8000-0000000000c1', 'Cliente', 'Auditoria', 'pgtap.audit.cliente@example.invalid', '+524420009921', 'web');
  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo, odometer_km)
  values ('cccccccc-0000-4000-8000-0000000000e1', 'cccccccc-0000-4000-8000-0000000000c1', 'Mazda', 'CX-30', 2023, 'SYN9A01', 'JM1SYNTHETIC009A1', 12000);
  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values ('cccccccc-0000-4000-8000-0000000000f1', 'REQ-PGTAP-9A1', 'cccccccc-0000-4000-8000-0000000000c1', 'cccccccc-0000-4000-8000-0000000000e1', v_d, 'corrective', 'pending_parts_verification', 'web');

  insert into public.audit_events (component, direction, level, operation, http_status, duration_ms, correlation_id, request_id, request_number, payload_in, payload_out)
  values
    ('api', 'inbound', 'info', 'POST /api/v1/requests/draft', 201, 160, 'corr_pgtap_audit_1', 'cccccccc-0000-4000-8000-0000000000f1', 'REQ-PGTAP-9A1',
     '{"message":"ruido en suspensión"}', '{"request_number":"REQ-PGTAP-9A1"}'),
    ('slack', 'outbound', 'error', 'slack_pending_approval', null, 210, 'corr_pgtap_audit_2', 'cccccccc-0000-4000-8000-0000000000f1', 'REQ-PGTAP-9A1',
     '{"text":"Solicitud requiere revisión"}', '{"ok":false,"error":"invalid_auth"}'),
    ('api', 'inbound', 'error', 'POST /api/v1/requests/draft', 409, 70, 'corr_pgtap_audit_3', null, null,
     '{"service_code":"SRV-CORR-ALIN"}', '{"error_code":"AVAILABILITY_CONFLICT"}');

  insert into public.audit_events (component, direction, operation, expires_at)
  values ('api', 'inbound', 'GET /viejo', now() - interval '1 minute');
end;
$$;

-- A. Estructura y privilegios
select has_table('public', 'audit_events', 'existe audit_events');
select is((select relrowsecurity from pg_class where oid = 'public.audit_events'::regclass), true, 'audit_events tiene RLS');

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"cccccccc-0000-4000-8000-0000000000a2","role":"authenticated"}', true);
select throws_ok('select count(*) from public.audit_events', '42501', null, 'authenticated no lee la tabla directamente');
select throws_ok($$select * from public.audit_list_events()$$, '42501', null, 'un asesor sin rol admin no usa la consola');
select throws_ok($$select public.audit_summary()$$, '42501', null, 'un asesor sin rol admin no ve el resumen');
select throws_ok($$select public.audit_trace('REQ-PGTAP-9A1', null)$$, '42501', null, 'un asesor sin rol admin no ve trazas');
select is(public.is_active_admin(), false, 'is_active_admin() es falso para asesor');

-- B. Administrador
reset role;
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"cccccccc-0000-4000-8000-0000000000a1","role":"authenticated"}', true);
select is(public.is_active_admin(), true, 'is_active_admin() es verdadero para admin');
select ok((select count(*) from public.audit_list_events(now() - interval '1 hour', now() + interval '1 minute')) >= 3, 'admin lista eventos del periodo');
select is((select count(*)::int from public.audit_list_events(now() - interval '1 hour', now() + interval '1 minute', 'slack')), 1, 'filtro por componente');
select is((select count(*)::int from public.audit_list_events(now() - interval '1 hour', now() + interval '1 minute', null, 'error', 'AVAILABILITY_CONFLICT')), 1, 'búsqueda en contenido y filtro por nivel');
select is(
  (select public.audit_get_event(id)->>'payload_out' from public.audit_list_events(now() - interval '1 hour', now() + interval '1 minute', 'slack') limit 1)::jsonb->>'error',
  'invalid_auth',
  'audit_get_event devuelve el contenido completo'
);
select ok((public.audit_summary(now() - interval '1 hour', now() + interval '1 minute')->>'errors')::int >= 2, 'resumen cuenta errores');
select is((public.audit_trace('REQ-PGTAP-9A1', null)->>'found')::boolean, true, 'traza por folio encontrada');
select ok(jsonb_array_length(public.audit_trace('REQ-PGTAP-9A1', null)->'items') >= 2, 'traza une eventos de la solicitud');
select is((public.audit_trace(null, 'corr_pgtap_audit_3')->>'found')::boolean, true, 'traza por correlation_id sin folio');
select is((public.audit_trace('REQ-NO-EXISTE', null)->>'found')::boolean, false, 'traza inexistente responde found=false');

-- C. Retención
reset role;
select is(public.purge_expired_audit_events() >= 1, true, 'la purga elimina eventos vencidos');

select * from finish();
rollback;
