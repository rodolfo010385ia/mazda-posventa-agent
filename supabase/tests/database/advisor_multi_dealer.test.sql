-- Suite pgTAP de la migración 025: asesor vinculado a varias concesionarias.
-- Ejecutar localmente con: npx supabase test db
-- Todo ocurre dentro de una transacción con ROLLBACK: no deja datos ni usuarios.

begin;

create extension if not exists pgtap;

select plan(20);

-- 1. Fixtures sintéticos (tres agencias de prueba, dos asesores, una solicitud por agencia).
do $$
declare
  v_d1 uuid;
  v_d2 uuid;
  v_d3 uuid;
  v_multi  uuid := 'aaaaaaaa-0000-4000-8000-0000000000a1';
  v_single uuid := 'aaaaaaaa-0000-4000-8000-0000000000a2';
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-9M1', 'Concesionaria ficticia 9M1 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true),
    ('SYN-9M2', 'Concesionaria ficticia 9M2 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true),
    ('SYN-9M3', 'Concesionaria ficticia 9M3 — NO REAL', 'Querétaro', 'Querétaro', 'America/Mexico_City', true);
  select id into v_d1 from public.dealers where code = 'SYN-9M1';
  select id into v_d2 from public.dealers where code = 'SYN-9M2';
  select id into v_d3 from public.dealers where code = 'SYN-9M3';

  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    (v_multi, 'pgtap.multi@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_single, 'pgtap.single@example.invalid', 'authenticated', 'authenticated', now(), now());

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_multi, v_d1, 'advisor', 'Asesor pgTAP multiagencia', true),
    (v_single, v_d1, 'advisor', 'Asesor pgTAP una agencia', true);

  -- Asesor multiagencia: principal 9M1, asignación activa 9M2 e inactiva 9M3.
  insert into public.advisor_dealer_assignments (user_id, dealer_id, is_active)
  values
    (v_multi, v_d1, true),
    (v_multi, v_d2, true),
    (v_multi, v_d3, false),
    (v_single, v_d1, true);

  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values ('aaaaaaaa-0000-4000-8000-0000000000c1', 'Cliente', 'Multiagencia', 'pgtap.multi.cliente@example.invalid', '+524420009901', 'web');

  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo, odometer_km)
  values ('aaaaaaaa-0000-4000-8000-0000000000e1', 'aaaaaaaa-0000-4000-8000-0000000000c1', 'Mazda', 'Mazda3', 2023, 'SYN9M01', 'JM1SYNTHETIC009M1', 15000);

  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values
    ('aaaaaaaa-0000-4000-8000-0000000000f1', 'REQ-PGTAP-9M1', 'aaaaaaaa-0000-4000-8000-0000000000c1', 'aaaaaaaa-0000-4000-8000-0000000000e1', v_d1, 'corrective', 'pending_approval', 'web'),
    ('aaaaaaaa-0000-4000-8000-0000000000f2', 'REQ-PGTAP-9M2', 'aaaaaaaa-0000-4000-8000-0000000000c1', 'aaaaaaaa-0000-4000-8000-0000000000e1', v_d2, 'corrective', 'pending_approval', 'web'),
    ('aaaaaaaa-0000-4000-8000-0000000000f3', 'REQ-PGTAP-9M3', 'aaaaaaaa-0000-4000-8000-0000000000c1', 'aaaaaaaa-0000-4000-8000-0000000000e1', v_d3, 'corrective', 'pending_approval', 'web');
end;
$$;

-- ============================================================================
-- BLOQUE A: estructura y privilegios
-- ============================================================================
select has_table('public', 'advisor_dealer_assignments', 'existe advisor_dealer_assignments');

select is(
  (select relrowsecurity from pg_class where oid = 'public.advisor_dealer_assignments'::regclass),
  true,
  'advisor_dealer_assignments tiene RLS habilitado'
);

select is(
  (select count(*)::int from pg_policies
   where schemaname = 'public'
     and coalesce(qual, '') || coalesce(with_check, '') like '%current_advisor_dealer_id()%'),
  0,
  'ninguna política conserva la comparación de agencia única'
);

select ok(
  position('advisor_user_can_access_dealer' in pg_get_functiondef('public.process_advisor_decision(jsonb)'::regprocedure)) > 0,
  'process_advisor_decision valida agencia con advisor_user_can_access_dealer'
);

-- ============================================================================
-- BLOQUE B: asesor con agencia principal 9M1 + asignación activa 9M2
-- ============================================================================
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-0000-4000-8000-0000000000a1', true);
select set_config('request.jwt.claims', '{"sub":"aaaaaaaa-0000-4000-8000-0000000000a1","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.current_advisor_dealer_ids()),
  2,
  'current_advisor_dealer_ids() devuelve principal + asignación activa'
);

select is(
  (select array_agg(code order by code) from public.dealers where code like 'SYN-9M%'),
  array['SYN-9M1', 'SYN-9M2']::text[],
  'el asesor multiagencia ve sus dos agencias y no la asignación inactiva'
);

select is(
  (select array_agg(request_number order by request_number) from public.service_requests where request_number like 'REQ-PGTAP-9M%'),
  array['REQ-PGTAP-9M1', 'REQ-PGTAP-9M2']::text[],
  've solicitudes de ambas agencias asignadas y no de la inactiva'
);

select is(
  (select count(*)::int from public.customers where id = 'aaaaaaaa-0000-4000-8000-0000000000c1'),
  1,
  've al cliente a través de solicitudes de sus agencias'
);

select is(
  (select count(*)::int from public.advisor_dealer_assignments),
  3,
  've solo sus propias asignaciones (activas e inactiva)'
);

select throws_ok(
  $$insert into public.advisor_dealer_assignments (user_id, dealer_id) values ('aaaaaaaa-0000-4000-8000-0000000000a1', (select id from public.dealers where code = 'SYN-9M3'))$$,
  '42501',
  null,
  'authenticated no puede asignarse agencias'
);

select throws_ok(
  $$select public.advisor_user_can_access_dealer('aaaaaaaa-0000-4000-8000-0000000000a1'::uuid, gen_random_uuid())$$,
  '42501',
  null,
  'authenticated no puede ejecutar la función interna de alcance'
);

-- ============================================================================
-- BLOQUE C: asesor con una sola agencia (9M1)
-- ============================================================================
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-0000-4000-8000-0000000000a2', true);
select set_config('request.jwt.claims', '{"sub":"aaaaaaaa-0000-4000-8000-0000000000a2","role":"authenticated"}', true);

select is(
  (select array_agg(request_number order by request_number) from public.service_requests where request_number like 'REQ-PGTAP-9M%'),
  array['REQ-PGTAP-9M1']::text[],
  'el asesor de una agencia sigue aislado a su agencia'
);

select is(
  (select count(*)::int from public.advisor_dealer_assignments),
  1,
  'no ve asignaciones de otros asesores'
);

-- ============================================================================
-- BLOQUE D: anon
-- ============================================================================
reset role;
set local role anon;
select set_config('request.jwt.claim.sub', '', true);
select set_config('request.jwt.claims', '{"role":"anon"}', true);

select throws_ok(
  'select count(*) from public.advisor_dealer_assignments',
  '42501',
  null,
  'anon no tiene SELECT sobre advisor_dealer_assignments'
);

select throws_ok(
  'select * from public.current_advisor_dealer_ids()',
  '42501',
  null,
  'anon no puede ejecutar current_advisor_dealer_ids()'
);

-- ============================================================================
-- BLOQUE E: RPC de decisiones con actor_user_id (como FastAPI/Slack)
-- ============================================================================
reset role;
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);

select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', 'aaaaaaaa-0000-4000-8000-0000000000f2',
    'actor_user_id', 'aaaaaaaa-0000-4000-8000-0000000000a1',
    'action', 'request_more_info',
    'observations', 'Falta confirmar kilometraje del vehículo',
    'idempotency_key', 'idem-multi-9m2-info'
  ))->>'ok'),
  'true',
  'el asesor multiagencia decide en su agencia asignada'
);

select is(
  (select status from public.service_requests where id = 'aaaaaaaa-0000-4000-8000-0000000000f2'),
  'awaiting_customer_info',
  'la decisión en la agencia asignada cambia el estado'
);

select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', 'aaaaaaaa-0000-4000-8000-0000000000f3',
    'actor_user_id', 'aaaaaaaa-0000-4000-8000-0000000000a1',
    'action', 'request_more_info',
    'observations', 'Intento sobre asignación inactiva',
    'idempotency_key', 'idem-multi-9m3-info'
  ))->'error'->>'code'),
  'DEALER_MISMATCH',
  'una asignación inactiva no autoriza decisiones'
);

select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', 'aaaaaaaa-0000-4000-8000-0000000000f2',
    'actor_user_id', 'aaaaaaaa-0000-4000-8000-0000000000a2',
    'action', 'request_more_info',
    'observations', 'Intento cruce de sucursal',
    'idempotency_key', 'idem-single-9m2-info'
  ))->'error'->>'code'),
  'DEALER_MISMATCH',
  'el asesor de una agencia recibe DEALER_MISMATCH en otra'
);

-- Perfil desactivado: pierde todo el alcance aunque conserve asignaciones.
reset role;
update public.advisor_profiles set is_active = false where user_id = 'aaaaaaaa-0000-4000-8000-0000000000a1';
set local role authenticated;
select set_config('request.jwt.claim.role', '', true);
select set_config('request.jwt.claim.sub', 'aaaaaaaa-0000-4000-8000-0000000000a1', true);
select set_config('request.jwt.claims', '{"sub":"aaaaaaaa-0000-4000-8000-0000000000a1","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.service_requests where request_number like 'REQ-PGTAP-9M%'),
  0,
  'un perfil desactivado no ve solicitudes de sus asignaciones'
);

select * from finish();
rollback;
