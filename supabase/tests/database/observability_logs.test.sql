-- Suite pgTAP de la migración 026: bitácoras de observabilidad.
-- Ejecutar localmente con: npx supabase test db
-- Todo ocurre dentro de una transacción con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(22);

do $$
declare
  v_d1 uuid;
  v_d2 uuid;
  v_slot_past uuid;
  v_slot_future uuid;
  v_adv uuid := 'bbbbbbbb-0000-4000-8000-0000000000b1';
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-9O1', 'Concesionaria ficticia 9O1 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true),
    ('SYN-9O2', 'Concesionaria ficticia 9O2 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true);
  select id into v_d1 from public.dealers where code = 'SYN-9O1';
  select id into v_d2 from public.dealers where code = 'SYN-9O2';

  insert into public.availability_slots (dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
  values (v_d1, 'corrective', now() - interval '3 hours', now() - interval '2 hours', 1, 0, true)
  returning id into v_slot_past;
  insert into public.availability_slots (dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
  values (v_d1, 'corrective', now() + interval '2 days', now() + interval '2 days 1 hour', 1, 0, true)
  returning id into v_slot_future;

  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values (v_adv, 'pgtap.observability@example.invalid', 'authenticated', 'authenticated', now(), now());
  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values (v_adv, v_d1, 'advisor', 'Asesor pgTAP observabilidad', true);

  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values ('bbbbbbbb-0000-4000-8000-0000000000c1', 'Cliente', 'Bitacora', 'pgtap.obs.cliente@example.invalid', '+524420009911', 'web');
  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo, odometer_km)
  values ('bbbbbbbb-0000-4000-8000-0000000000e1', 'bbbbbbbb-0000-4000-8000-0000000000c1', 'Mazda', 'CX-5', 2022, 'SYN9O01', 'JM1SYNTHETIC009O1', 30000);

  -- f1: espera al asesor con horario vencido (quemada). f2: horario futuro. f3: otra agencia, vencida.
  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel, preferred_slot_start)
  values
    ('bbbbbbbb-0000-4000-8000-0000000000f1', 'REQ-PGTAP-9O1', 'bbbbbbbb-0000-4000-8000-0000000000c1', 'bbbbbbbb-0000-4000-8000-0000000000e1', v_d1, 'corrective', 'pending_parts_verification', 'web', null),
    ('bbbbbbbb-0000-4000-8000-0000000000f2', 'REQ-PGTAP-9O2', 'bbbbbbbb-0000-4000-8000-0000000000c1', 'bbbbbbbb-0000-4000-8000-0000000000e1', v_d1, 'corrective', 'pending_approval', 'web', null),
    ('bbbbbbbb-0000-4000-8000-0000000000f3', 'REQ-PGTAP-9O3', 'bbbbbbbb-0000-4000-8000-0000000000c1', 'bbbbbbbb-0000-4000-8000-0000000000e1', v_d2, 'corrective', 'pending_approval', 'web', now() - interval '1 day');

  insert into public.slot_holds (id, slot_id, dealer_id, request_id, channel, hold_token, status, expires_at)
  values
    ('bbbbbbbb-0000-4000-8000-0000000000a1', v_slot_past, v_d1, 'bbbbbbbb-0000-4000-8000-0000000000f1', 'web', 'HOLD-PGTAP-9O1', 'active', now() + interval '30 days'),
    ('bbbbbbbb-0000-4000-8000-0000000000a2', v_slot_future, v_d1, 'bbbbbbbb-0000-4000-8000-0000000000f2', 'web', 'HOLD-PGTAP-9O2', 'active', now() + interval '30 days');
end;
$$;

-- ============================================================================
-- A. Estructura y privilegios
-- ============================================================================
select has_column('public', 'error_logs', 'severity', 'error_logs tiene severity');
select has_column('public', 'error_logs', 'metadata_sanitized', 'error_logs tiene metadata_sanitized');
select has_table('public', 'service_request_events', 'existe service_request_events');
select has_table('public', 'conversation_turn_logs', 'existe conversation_turn_logs');
select has_table('public', 'delivery_logs', 'existe delivery_logs');
select ok(
  (select bool_and(relrowsecurity) from pg_class
   where oid in ('public.service_request_events'::regclass, 'public.conversation_turn_logs'::regclass, 'public.delivery_logs'::regclass)),
  'las tablas nuevas tienen RLS habilitado'
);

-- ============================================================================
-- B. Disparadores de ciclo de vida
-- ============================================================================
update public.service_requests set status = 'awaiting_customer_info' where id = 'bbbbbbbb-0000-4000-8000-0000000000f2';
select is(
  (select metadata_sanitized->>'to' from public.service_request_events
   where request_id = 'bbbbbbbb-0000-4000-8000-0000000000f2' and event_type = 'status_changed'),
  'awaiting_customer_info',
  'un cambio de estado registra status_changed con from/to'
);
update public.service_requests set status = 'pending_approval' where id = 'bbbbbbbb-0000-4000-8000-0000000000f2';

update public.slot_holds set status = 'expired', released_at = now() where id = 'bbbbbbbb-0000-4000-8000-0000000000a2';
select is(
  (select count(*)::int from public.service_request_events
   where request_id = 'bbbbbbbb-0000-4000-8000-0000000000f2' and event_type = 'hold_expired'),
  1,
  'un apartado expirado registra hold_expired'
);
update public.slot_holds set status = 'active', released_at = null where id = 'bbbbbbbb-0000-4000-8000-0000000000a2';

-- ============================================================================
-- C. Citas quemadas
-- ============================================================================
select is(public.detect_burned_requests() >= 2, true, 'detect_burned_requests registra al menos las dos quemadas sintéticas');
select is(
  (select array_agg(sr.request_number order by sr.request_number)
   from public.service_request_events e join public.service_requests sr on sr.id = e.request_id
   where e.event_type = 'burned_detected' and sr.request_number like 'REQ-PGTAP-9O%'),
  array['REQ-PGTAP-9O1', 'REQ-PGTAP-9O3']::text[],
  'quemadas: apartado vencido y horario preferido vencido; no la de horario futuro'
);
select is(
  (select count(*)::int from public.service_request_events e join public.service_requests sr on sr.id = e.request_id
   where e.event_type = 'burned_detected' and sr.request_number = 'REQ-PGTAP-9O1'),
  1,
  'la quemada registra una sola fila'
);
select is(
  (select count(*)::int from (select public.detect_burned_requests()) x),
  1,
  'segunda corrida se ejecuta'
);
select is(
  (select count(*)::int from public.service_request_events e join public.service_requests sr on sr.id = e.request_id
   where e.event_type = 'burned_detected' and sr.request_number like 'REQ-PGTAP-9O%'),
  2,
  'detect_burned_requests es idempotente'
);
select is(
  (select dealer_id from public.service_request_events where request_id = 'bbbbbbbb-0000-4000-8000-0000000000f3' and event_type = 'burned_detected'),
  (select id from public.dealers where code = 'SYN-9O2'),
  'el evento guarda la agencia de la solicitud'
);

-- ============================================================================
-- D. Lectura del asesor (RLS por agencia) y privilegios
-- ============================================================================
set local role authenticated;
select set_config('request.jwt.claim.sub', 'bbbbbbbb-0000-4000-8000-0000000000b1', true);
select set_config('request.jwt.claims', '{"sub":"bbbbbbbb-0000-4000-8000-0000000000b1","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.service_request_events where request_id = 'bbbbbbbb-0000-4000-8000-0000000000f3'),
  0,
  'el asesor no ve eventos de otra agencia'
);
select ok(
  (select count(*)::int from public.service_request_events where request_id = 'bbbbbbbb-0000-4000-8000-0000000000f1') >= 1,
  'el asesor ve eventos de su agencia'
);
select throws_ok(
  'select count(*) from public.delivery_logs', '42501', null,
  'authenticated no lee delivery_logs'
);
select throws_ok(
  'select count(*) from public.conversation_turn_logs', '42501', null,
  'authenticated no lee conversation_turn_logs'
);
select throws_ok(
  $$insert into public.service_request_events (request_id, event_type) values ('bbbbbbbb-0000-4000-8000-0000000000f1', 'burned_detected')$$,
  '42501', null,
  'authenticated no puede escribir eventos'
);
select throws_ok(
  'select public.detect_burned_requests()', '42501', null,
  'authenticated no puede ejecutar detect_burned_requests'
);

-- ============================================================================
-- E. Validaciones de las bitácoras internas
-- ============================================================================
reset role;
select throws_ok(
  $$insert into public.conversation_turn_logs (channel, session_hash) values ('web', 'telefono-5512345678')$$,
  '23514', null,
  'session_hash solo acepta sha256 (evita guardar identificadores en claro)'
);
select lives_ok(
  $$insert into public.delivery_logs (channel, kind, status, recipient_masked) values ('email', 'reschedule', 'failed', 'c***@example.invalid')$$,
  'delivery_logs acepta un registro válido'
);

select * from finish();
rollback;
