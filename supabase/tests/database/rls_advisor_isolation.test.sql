-- Suite pgTAP de aislamiento RLS y permisos para asesores de concesionarias.
-- Ejecutar localmente con: npx supabase test db
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final para no alterar datos.

begin;

create extension if not exists pgtap;

select plan(48);

-- 1. Fixtures deterministas y reversibles (solo existen dentro de esta transacción).
do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_slot_064 uuid;
  v_slot_065 uuid;
  v_user_064 uuid := '11111111-1111-4111-8111-111111111064';
  v_user_065 uuid := '22222222-2222-4222-8222-222222222065';
  v_cust_064 uuid := '33333333-3333-4333-8333-333333333064';
  v_cust_065 uuid := '33333333-3333-4333-8333-333333333065';
  v_veh_064  uuid := '44444444-4444-4444-8444-444444444064';
  v_veh_065  uuid := '44444444-4444-4444-8444-444444444065';
  v_req_064  uuid := '55555555-5555-4555-8555-555555555064';
  v_req_065  uuid := '55555555-5555-4555-8555-555555555065';
  v_appt_064 uuid := '66666666-6666-4666-8666-666666666064';
  v_appt_065 uuid := '66666666-6666-4666-8666-666666666065';
  v_cat_glb  uuid := '77777777-7777-4777-8777-777777777000';
  v_cat_064  uuid := '77777777-7777-4777-8777-777777777064';
  v_cat_065  uuid := '77777777-7777-4777-8777-777777777065';
begin
  -- Asegurar que SYN-064 y SYN-065 existan y estén activas (idempotente si ya corrió el seed).
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true),
    ('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true)
  on conflict (code) do nothing;

  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';

  -- Asegurar al menos un horario y un espacio por concesionaria si no se cargó el seed.
  insert into public.dealer_business_hours (dealer_id, weekday, opens_at, closes_at, is_closed, valid_from)
  values
    (v_dealer_064, 1, '09:00', '18:00', false, date '2026-11-01'),
    (v_dealer_065, 1, '09:00', '18:00', false, date '2026-11-01')
  on conflict (dealer_id, weekday, valid_from) do nothing;

  insert into public.availability_slots (dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
  values
    (v_dealer_064, 'preventive', timestamptz '2026-12-01 09:00:00-06', timestamptz '2026-12-01 10:00:00-06', 1, 0, true),
    (v_dealer_065, 'preventive', timestamptz '2026-12-01 09:00:00-06', timestamptz '2026-12-01 10:00:00-06', 1, 0, true)
  on conflict (dealer_id, service_type, starts_at, ends_at) do nothing;

  select id into v_slot_064
  from public.availability_slots
  where dealer_id = v_dealer_064
    and service_type = 'preventive'
    and starts_at = timestamptz '2026-12-01 09:00:00-06'
    and ends_at = timestamptz '2026-12-01 10:00:00-06';

  if v_slot_064 is null then
    raise exception 'No se encontró el espacio de prueba 2026-12-01 09:00-10:00 (preventive) para SYN-064';
  end if;

  select id into v_slot_065
  from public.availability_slots
  where dealer_id = v_dealer_065
    and service_type = 'preventive'
    and starts_at = timestamptz '2026-12-01 09:00:00-06'
    and ends_at = timestamptz '2026-12-01 10:00:00-06';

  if v_slot_065 is null then
    raise exception 'No se encontró el espacio de prueba 2026-12-01 09:00-10:00 (preventive) para SYN-065';
  end if;

  -- Usuarios ficticios en auth.users (solo existen en esta transacción local).
  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    (v_user_064, 'pgtap.asesor.064@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_user_065, 'pgtap.asesor.065@example.invalid', 'authenticated', 'authenticated', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_064, v_dealer_064, 'advisor', 'Asesor pgTAP SYN-064', true),
    (v_user_065, v_dealer_065, 'advisor', 'Asesor pgTAP SYN-065', true)
  on conflict (user_id) do update
    set dealer_id = excluded.dealer_id,
        role = excluded.role,
        is_active = excluded.is_active;

  -- Catálogo de mantenimiento: global (dealer_id NULL) + específico por concesionaria.
  insert into public.maintenance_catalog (id, dealer_id, model, service_code, service_name, is_active)
  values
    (v_cat_glb, null, 'Mazda3', 'PGTAP-GLOBAL', 'Servicio Global Prueba pgTAP', true),
    (v_cat_064, v_dealer_064, 'Mazda3', 'PGTAP-064', 'Servicio Exclusivo SYN-064', true),
    (v_cat_065, v_dealer_065, 'CX-5', 'PGTAP-065', 'Servicio Exclusivo SYN-065', true);

  -- Datos sintéticos vinculados a cada concesionaria para probar aislamiento transversal.
  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values
    (v_cust_064, 'Cliente', 'Sintetico 064', 'cliente.064@example.invalid', '+524420000064', 'web'),
    (v_cust_065, 'Cliente', 'Sintetico 065', 'cliente.065@example.invalid', '+524420000065', 'web');

  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo, odometer_km)
  values
    (v_veh_064, v_cust_064, 'Mazda', 'Mazda3', 2023, 'SYN064A', 'JM1SYNTHETIC00064', 20000),
    (v_veh_065, v_cust_065, 'Mazda', 'CX-5', 2024, 'SYN065B', 'JM1SYNTHETIC00065', 10000);

  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values
    (v_req_064, 'REQ-PGTAP-064', v_cust_064, v_veh_064, v_dealer_064, 'preventive', 'pending_approval', 'web'),
    (v_req_065, 'REQ-PGTAP-065', v_cust_065, v_veh_065, v_dealer_065, 'corrective', 'pending_approval', 'telegram');

  insert into public.appointments (id, request_id, slot_id, status, confirmation_code, confirmed_at)
  values
    (v_appt_064, v_req_064, v_slot_064, 'confirmed', 'CONF-PGTAP-064', now()),
    (v_appt_065, v_req_065, v_slot_065, 'confirmed', 'CONF-PGTAP-065', now());

  update public.service_requests
  set status = 'confirmed'
  where id = v_req_064;

  insert into public.approval_events (request_id, actor_user_id, actor_type, action, previous_status, new_status, observations)
  values
    (v_req_064, null, 'system', 'preventive_auto_confirm', 'draft', 'confirmed', 'Prueba pgTAP 064'),
    (v_req_065, v_user_065, 'advisor', 'parts_available', 'pending_parts_verification', 'pending_approval', 'Prueba pgTAP 065');
end;
$$;

-- ============================================================================
-- BLOQUE A: Usuario anónimo (anon) — 4 aserciones
-- ============================================================================
set local role anon;
select set_config('request.jwt.claim.sub', '', true);
select set_config('request.jwt.claims', '{"role":"anon"}', true);

select is(
  (select count(*)::int from public.dealers),
  0,
  'Filtrado RLS (con GRANT SELECT en dealers para anon, sin política para anon): 0 filas visibles'
);

select throws_ok(
  'select * from public.advisor_profiles',
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): anon no tiene permiso SELECT sobre public.advisor_profiles'
);

select throws_ok(
  'select * from public.service_requests',
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): anon no tiene permiso SELECT sobre public.service_requests'
);

select throws_ok(
  'select public.current_advisor_dealer_id()',
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): anon no tiene permiso EXECUTE sobre public.current_advisor_dealer_id()'
);

-- ============================================================================
-- BLOQUE B: Asesor de SYN-064 (authenticated) — 15 aserciones
-- ============================================================================
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111064', true);
select set_config(
  'request.jwt.claims',
  '{"sub":"11111111-1111-4111-8111-111111111064","role":"authenticated"}',
  true
);

select is(
  public.current_advisor_dealer_id(),
  (select id from public.dealers where code = 'SYN-064'),
  'current_advisor_dealer_id() devuelve el UUID de SYN-064 para el asesor de SYN-064'
);

select is(
  (select count(*)::int from public.dealers where code = 'SYN-064'),
  1,
  'Asesor SYN-064 puede consultar su propia concesionaria'
);

select is(
  (select count(*)::int from public.dealers where code = 'SYN-065'),
  0,
  'Asesor SYN-064 no puede consultar SYN-065'
);

select is(
  (select count(*)::int from public.dealers where code <> 'SYN-064'),
  0,
  'Asesor SYN-064 no puede consultar ninguna otra concesionaria'
);

select ok(
  (select count(*) from public.dealer_business_hours) > 0,
  'Asesor SYN-064 ve horarios de su concesionaria'
);

select is(
  (
    select count(*)::int
    from public.dealer_business_hours
    where dealer_id <> public.current_advisor_dealer_id()
  ),
  0,
  'Asesor SYN-064 no ve horarios de otras concesionarias'
);

select ok(
  (select count(*) from public.availability_slots) > 0,
  'Asesor SYN-064 ve espacios disponibles de su concesionaria'
);

select is(
  (
    select count(*)::int
    from public.availability_slots
    where dealer_id <> public.current_advisor_dealer_id()
  ),
  0,
  'Asesor SYN-064 no ve espacios disponibles de otras concesionarias'
);

select is(
  (select count(*)::int from public.advisor_profiles),
  1,
  'Asesor SYN-064 solo ve su propio perfil en advisor_profiles'
);

select is(
  (select array_agg(request_number order by request_number) from public.service_requests where request_number like 'REQ-PGTAP-%'),
  array['REQ-PGTAP-064'],
  'Asesor SYN-064 solo ve solicitudes de su concesionaria'
);

select is(
  (select array_agg(confirmation_code order by confirmation_code) from public.appointments where confirmation_code like 'CONF-PGTAP-%'),
  array['CONF-PGTAP-064'],
  'Asesor SYN-064 solo ve citas de su concesionaria'
);

select is(
  (select array_agg(email order by email) from public.customers where email like 'cliente.06%@example.invalid'),
  array['cliente.064@example.invalid'],
  'Asesor SYN-064 solo ve clientes vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(plate_demo order by plate_demo) from public.vehicles where plate_demo in ('SYN064A', 'SYN065B')),
  array['SYN064A'],
  'Asesor SYN-064 solo ve vehículos vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(observations order by observations) from public.approval_events where observations like 'Prueba pgTAP %'),
  array['Prueba pgTAP 064'],
  'Asesor SYN-064 solo ve eventos de aprobación vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(service_code order by service_code) from public.maintenance_catalog where service_code like 'PGTAP-%'),
  array['PGTAP-064', 'PGTAP-GLOBAL'],
  'Asesor SYN-064 solo ve catálogo global activo y el de SYN-064'
);

-- ============================================================================
-- BLOQUE C: Asesor de SYN-065 (authenticated, simétrico) — 15 aserciones
-- ============================================================================
select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222065', true);
select set_config(
  'request.jwt.claims',
  '{"sub":"22222222-2222-4222-8222-222222222065","role":"authenticated"}',
  true
);

select is(
  public.current_advisor_dealer_id(),
  (select id from public.dealers where code = 'SYN-065'),
  'current_advisor_dealer_id() devuelve el UUID de SYN-065 para el asesor de SYN-065'
);

select is(
  (select count(*)::int from public.dealers where code = 'SYN-065'),
  1,
  'Asesor SYN-065 puede consultar su propia concesionaria'
);

select is(
  (select count(*)::int from public.dealers where code = 'SYN-064'),
  0,
  'Asesor SYN-065 no puede consultar SYN-064'
);

select is(
  (select count(*)::int from public.dealers where code <> 'SYN-065'),
  0,
  'Asesor SYN-065 no puede consultar ninguna otra concesionaria'
);

select ok(
  (select count(*) from public.dealer_business_hours) > 0,
  'Asesor SYN-065 ve horarios de su concesionaria'
);

select is(
  (
    select count(*)::int
    from public.dealer_business_hours
    where dealer_id <> public.current_advisor_dealer_id()
  ),
  0,
  'Asesor SYN-065 no ve horarios de otras concesionarias'
);

select ok(
  (select count(*) from public.availability_slots) > 0,
  'Asesor SYN-065 ve espacios disponibles de su concesionaria'
);

select is(
  (
    select count(*)::int
    from public.availability_slots
    where dealer_id <> public.current_advisor_dealer_id()
  ),
  0,
  'Asesor SYN-065 no ve espacios disponibles de otras concesionarias'
);

select is(
  (select count(*)::int from public.advisor_profiles),
  1,
  'Asesor SYN-065 solo ve su propio perfil en advisor_profiles'
);

select is(
  (select array_agg(request_number order by request_number) from public.service_requests where request_number like 'REQ-PGTAP-%'),
  array['REQ-PGTAP-065'],
  'Asesor SYN-065 solo ve solicitudes de su concesionaria'
);

select is(
  (select array_agg(confirmation_code order by confirmation_code) from public.appointments where confirmation_code like 'CONF-PGTAP-%'),
  array['CONF-PGTAP-065'],
  'Asesor SYN-065 solo ve citas de su concesionaria'
);

select is(
  (select array_agg(email order by email) from public.customers where email like 'cliente.06%@example.invalid'),
  array['cliente.065@example.invalid'],
  'Asesor SYN-065 solo ve clientes vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(plate_demo order by plate_demo) from public.vehicles where plate_demo in ('SYN064A', 'SYN065B')),
  array['SYN065B'],
  'Asesor SYN-065 solo ve vehículos vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(observations order by observations) from public.approval_events where observations like 'Prueba pgTAP %'),
  array['Prueba pgTAP 065'],
  'Asesor SYN-065 solo ve eventos de aprobación vinculados a solicitudes de su concesionaria'
);

select is(
  (select array_agg(service_code order by service_code) from public.maintenance_catalog where service_code like 'PGTAP-%'),
  array['PGTAP-065', 'PGTAP-GLOBAL'],
  'Asesor SYN-065 solo ve catálogo global activo y el de SYN-065'
);

-- ============================================================================
-- BLOQUE D: Diferenciación de políticas RLS vs privilegios SQL — 14 aserciones
-- ============================================================================
-- 1) Inspección de políticas RLS: no existen políticas INSERT/UPDATE/DELETE/ALL.
select is(
  (
    select count(*)::int
    from pg_policies
    where schemaname = 'public'
      and cmd in ('INSERT', 'UPDATE', 'DELETE', 'ALL')
  ),
  0,
  'Inspección RLS: no existen políticas INSERT, UPDATE, DELETE ni ALL en el esquema public'
);

-- 2) Inspección de privilegios SQL: authenticated carece de escritura en las 11 tablas.
select is(
  (
    select count(*)::int
    from (
      values
        ('dealers'),
        ('advisor_profiles'),
        ('customers'),
        ('vehicles'),
        ('maintenance_catalog'),
        ('service_requests'),
        ('dealer_business_hours'),
        ('availability_slots'),
        ('appointments'),
        ('approval_events'),
        ('error_logs')
    ) as t(tbl)
    where has_table_privilege('authenticated', 'public.' || t.tbl, 'INSERT')
       or has_table_privilege('authenticated', 'public.' || t.tbl, 'UPDATE')
       or has_table_privilege('authenticated', 'public.' || t.tbl, 'DELETE')
  ),
  0,
  'Privilegios SQL: authenticated carece de INSERT, UPDATE y DELETE en las 11 tablas'
);

-- 3) Inspección de privilegio SQL de lectura sobre error_logs.
select is(
  has_table_privilege('authenticated', 'public.error_logs', 'SELECT'),
  false,
  'Privilegios SQL: authenticated carece de SELECT sobre public.error_logs'
);

-- 4) Pruebas de rechazo en ejecución: el SQLSTATE 42501 actual proviene de falta de
--    privilegios SQL (PostgreSQL los evalúa antes que RLS); no demuestra evaluación de
--    una política RLS de escritura.
select throws_ok(
  'select * from public.error_logs',
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede consultar public.error_logs'
);

select throws_ok(
  $$insert into public.dealers (code, name, state, city) values ('SYN-999', 'Ilegal', 'Qro', 'Qro')$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede insertar en public.dealers'
);

select throws_ok(
  $$update public.dealers set name = 'Modificado' where code = 'SYN-065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede actualizar public.dealers'
);

select throws_ok(
  $$delete from public.dealers where code = 'SYN-065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede eliminar en public.dealers'
);

select throws_ok(
  $$insert into public.customers (first_name, email) values ('No', 'no@example.invalid')$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede insertar en public.customers'
);

select throws_ok(
  $$update public.service_requests set status = 'confirmed' where request_number = 'REQ-PGTAP-065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede actualizar public.service_requests'
);

select throws_ok(
  $$delete from public.service_requests where request_number = 'REQ-PGTAP-065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede eliminar en public.service_requests'
);

select throws_ok(
  $$update public.availability_slots set reserved_count = 1 where capacity = 1$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede actualizar public.availability_slots'
);

select throws_ok(
  $$update public.appointments set status = 'cancelled' where confirmation_code = 'CONF-PGTAP-065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede actualizar public.appointments'
);

select throws_ok(
  $$insert into public.approval_events (request_id, actor_user_id, actor_type, action, new_status) values ('55555555-5555-4555-8555-555555555065', '22222222-2222-4222-8222-222222222065', 'advisor', 'authorize', 'confirmed')$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede insertar en public.approval_events'
);

select throws_ok(
  $$update public.advisor_profiles set role = 'admin' where user_id = '22222222-2222-4222-8222-222222222065'$$,
  '42501',
  null,
  'Privilegio SQL (42501, no política RLS): authenticated no puede actualizar public.advisor_profiles'
);

select * from finish();

rollback;
