-- Suite pgTAP para el modelo de disponibilidad por sucursal (TAREA 8.7.44).
-- Verifica integridad referencial, prevención de sobre-cupo/duplicados, holds,
-- excepciones de calendario, vista unificada y aislamiento RLS/mínimo privilegio.
-- Ejecutar localmente con: npx supabase test db

begin;

create extension if not exists pgtap;

select plan(26);

-- ============================================================================
-- 1. Fixtures deterministas y reversibles dentro de la transacción
-- ============================================================================
do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_user_064   uuid := '11111111-1111-4111-8111-111111111064';
  v_user_065   uuid := '22222222-2222-4222-8222-222222222065';
  v_cust_064   uuid := '88888888-8888-4888-8888-888888888064';
  v_veh_064    uuid := '99999999-9999-4999-8999-999999999064';
  v_req_a      uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001';
  v_req_b      uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002';
  v_srv_prev   uuid;
  v_srv_alin   uuid;
  v_slot_open  uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001';
  v_slot_close uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb002';
  v_slot_065   uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb003';
begin
  -- Asegurar sucursales SYN-064 y SYN-065
  insert into public.dealers (code, name, state, city, timezone, is_active, phone, email)
  values
    ('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true, '+52-442-555-0064', 'posventa.syn064@example.invalid'),
    ('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true, '+52-427-555-0065', 'posventa.syn065@example.invalid')
  on conflict (code) do nothing;

  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';

  -- Usuarios asesores sintéticos
  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    (v_user_064, 'pgtap.avail.064@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_user_065, 'pgtap.avail.065@example.invalid', 'authenticated', 'authenticated', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_064, v_dealer_064, 'advisor', 'Asesor Avail 064', true),
    (v_user_065, v_dealer_065, 'advisor', 'Asesor Avail 065', true)
  on conflict (user_id) do update
    set dealer_id = excluded.dealer_id,
        role = excluded.role,
        is_active = excluded.is_active;

  -- Servicios de prueba
  insert into public.services (code, name, service_category, default_duration_minutes, is_active)
  values
    ('PGTAP-PREV', 'Preventivo pgTAP', 'preventive', 60, true),
    ('PGTAP-ALIN', 'Alineación pgTAP', 'corrective', 60, true)
  on conflict (code) do nothing;

  select id into v_srv_prev from public.services where code = 'PGTAP-PREV';
  select id into v_srv_alin from public.services where code = 'PGTAP-ALIN';

  insert into public.dealer_services (dealer_id, service_id, is_active, max_concurrent_capacity)
  values
    (v_dealer_064, v_srv_prev, true, 1),
    (v_dealer_064, v_srv_alin, false, 1),
    (v_dealer_065, v_srv_prev, true, 1)
  on conflict (dealer_id, service_id) do update
    set is_active = excluded.is_active;

  -- Excepción de cierre para SYN-064 en 2026-12-25 y para SYN-065 en 2026-12-26
  insert into public.dealer_calendar_exceptions (dealer_id, exception_date, is_closed, reason)
  values
    (v_dealer_064, date '2026-12-25', true, 'Cierre navideño sintético pgTAP'),
    (v_dealer_065, date '2026-12-26', true, 'Cierre sintético SYN-065 pgTAP')
  on conflict (dealer_id, exception_date) do update
    set is_closed = excluded.is_closed,
        reason = excluded.reason;

  -- Slots dedicados para las pruebas (fechas fijas futuras)
  insert into public.availability_slots (id, dealer_id, service_type, service_id, starts_at, ends_at, capacity, reserved_count, held_count, is_active)
  values
    (v_slot_open,  v_dealer_064, 'preventive', v_srv_prev, timestamptz '2026-12-24 10:00:00-06', timestamptz '2026-12-24 11:00:00-06', 1, 0, 0, true),
    (v_slot_close, v_dealer_064, 'preventive', v_srv_prev, timestamptz '2026-12-25 10:00:00-06', timestamptz '2026-12-25 11:00:00-06', 1, 0, 0, true),
    (v_slot_065,   v_dealer_065, 'preventive', v_srv_prev, timestamptz '2026-12-24 10:00:00-06', timestamptz '2026-12-24 11:00:00-06', 1, 0, 0, true);

  -- Cliente, vehículo y dos solicitudes de prueba en SYN-064
  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values (v_cust_064, 'Cliente', 'Disponibilidad', 'avail.064@example.invalid', '+524420009964', 'web');

  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo)
  values (v_veh_064, v_cust_064, 'Mazda', 'Mazda3', 2024, 'AVAIL64');

  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values
    (v_req_a, 'REQ-AVAIL-001', v_cust_064, v_veh_064, v_dealer_064, 'preventive', 'draft', 'web'),
    (v_req_b, 'REQ-AVAIL-002', v_cust_064, v_veh_064, v_dealer_064, 'preventive', 'draft', 'telegram');
end;
$$;

-- ============================================================================
-- 2. Integridad referencial y restricciones declarativas (7 aserciones)
-- ============================================================================
select throws_ok(
  $$insert into public.dealer_calendar_exceptions (dealer_id, exception_date, is_closed, opens_at, closes_at, reason)
    values ((select id from public.dealers where code = 'SYN-064'), date '2026-12-28', false, '14:00', '10:00', 'Rango inválido')$$,
  '23514',
  null,
  'Check constraint rechaza excepción con closes_at <= opens_at'
);

select throws_ok(
  $$insert into public.dealer_services (dealer_id, service_id, is_active)
    values (
      (select id from public.dealers where code = 'SYN-064'),
      (select id from public.services where code = 'PGTAP-PREV'),
      true
    )$$,
  '23505',
  null,
  'Unique constraint rechaza duplicar el mismo servicio en la misma sucursal'
);

select throws_ok(
  $$update public.availability_slots
    set held_count = 2
    where id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001'$$,
  '23514',
  null,
  'Check constraint chk_availability_slots_capacity_total impide held_count + reserved_count > capacity'
);

select throws_ok(
  $$insert into public.slot_holds (slot_id, dealer_id, channel, hold_token, expires_at)
    values (
      'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
      (select id from public.dealers where code = 'SYN-065'),
      'web',
      'HOLD-MISMATCH-DEALER',
      now() + interval '10 minutes'
    )$$,
  '23503',
  null,
  'FK compuesta fk_slot_holds_slot_dealer rechaza hold con dealer_id distinto al del slot'
);

select throws_ok(
  $$select public.create_slot_hold(
      'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb002',
      'web',
      'HOLD-CLOSED-DAY',
      (select id from public.services where code = 'PGTAP-PREV'),
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
      15
    )$$,
  'P0001',
  null,
  'create_slot_hold rechaza apartar horario en fecha con excepción de cierre'
);

select throws_ok(
  $$select public.create_slot_hold(
      'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
      'web',
      'HOLD-DISABLED-SRV',
      (select id from public.services where code = 'PGTAP-ALIN'),
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
      15
    )$$,
  'P0001',
  null,
  'create_slot_hold rechaza servicio deshabilitado o incompatible en la sucursal'
);

select is(
  (select is_bookable from public.v_branch_availability where slot_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb002'),
  false,
  'v_branch_availability marca is_bookable = false en fecha con excepción de cierre'
);

-- ============================================================================
-- 3. Ciclo completo de holds, expiración y confirmación sin sobre-cupo (11 aserciones)
-- ============================================================================
select ok(
  public.create_slot_hold(
    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
    'web',
    'HOLD-TOKEN-001',
    (select id from public.services where code = 'PGTAP-PREV'),
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
    15
  ) is not null,
  'create_slot_hold crea apartado temporal válido en slot disponible'
);

select is(
  (select held_count from public.availability_slots where id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001'),
  1,
  'create_slot_hold incrementa held_count del slot a 1'
);

select is(
  (select available_capacity::int from public.v_branch_availability where slot_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001'),
  0,
  'v_branch_availability descuenta held_count y muestra available_capacity = 0'
);

select is(
  public.create_slot_hold(
    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
    'web',
    'HOLD-TOKEN-001',
    (select id from public.services where code = 'PGTAP-PREV'),
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
    15
  ),
  (select id from public.slot_holds where hold_token = 'HOLD-TOKEN-001'),
  'create_slot_hold es idempotente cuando recibe el mismo hold_token activo'
);

select throws_ok(
  $$select public.create_slot_hold(
      'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
      'telegram',
      'HOLD-TOKEN-COMPETING',
      (select id from public.services where code = 'PGTAP-PREV'),
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002',
      15
    )$$,
  'P0001',
  null,
  'create_slot_hold impide sobre-reservar capacidad cuando el slot ya tiene un hold activo'
);

select is(
  public.release_slot_hold('HOLD-TOKEN-001'),
  true,
  'release_slot_hold libera el hold activo'
);

select is(
  (select available_capacity::int from public.v_branch_availability where slot_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001'),
  1,
  'v_branch_availability restaura available_capacity = 1 tras liberar el hold'
);

-- Nuevo hold que luego se autoriza y convierte en cita confirmada (contrato V2)
select ok(
  public.create_slot_hold(
    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001',
    'web',
    'HOLD-TOKEN-002',
    (select id from public.services where code = 'PGTAP-PREV'),
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
    15
  ) is not null,
  'Segundo hold creado tras liberación del primero'
);

update public.service_requests
set service_id = (select id from public.services where code = 'PGTAP-PREV')
where id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001';

set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select pg_catalog.set_config(
  'pgtap.avail_ev_id',
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Autorización V2 en branch_availability_model',
    'idempotency_key', 'idem-branch-avail-auth-01'
  ))->'data'->>'decision_event_id'),
  true
);
select set_config('request.jwt.claim.role', '', true);
reset role;

select is(
  (public.confirm_appointment_from_slot(
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001',
    current_setting('pgtap.avail_ev_id')::uuid,
    'HOLD-TOKEN-002',
    'idem-avail-conf-01'
  )->>'status'),
  'confirmed',
  'confirm_appointment_from_slot convierte hold en cita confirmada'
);

select is(
  (select row(reserved_count, held_count)::text from public.availability_slots where id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001'),
  '(1,0)',
  'Slot queda con reserved_count = 1 y held_count = 0 tras conversión del hold'
);

select throws_ok(
  $$select public.confirm_appointment_from_slot(
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002',
      current_setting('pgtap.avail_ev_id')::uuid,
      'HOLD-TOKEN-002',
      'idem-avail-conf-dup'
    )$$,
  'P0001',
  null,
  'confirm_appointment_from_slot rechaza segunda cita sobre el mismo slot sin capacidad'
);

-- ============================================================================
-- 4. Seguridad: mínimo privilegio y aislamiento RLS (8 aserciones)
-- ============================================================================
set local role anon;
select set_config('request.jwt.claim.sub', '', true);
select set_config('request.jwt.claims', '{"role":"anon"}', true);

select throws_ok(
  'select * from public.services',
  '42501',
  null,
  'anon no tiene permiso SELECT sobre public.services'
);

select throws_ok(
  'select * from public.v_branch_availability',
  '42501',
  null,
  'anon no tiene permiso SELECT sobre public.v_branch_availability'
);

select throws_ok(
  $$select public.create_slot_hold('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb003', 'web', 'ANON-HOLD')$$,
  '42501',
  null,
  'anon no tiene permiso EXECUTE sobre public.create_slot_hold'
);

reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111064', true);
select set_config(
  'request.jwt.claims',
  '{"sub":"11111111-1111-4111-8111-111111111064","role":"authenticated"}',
  true
);

select is(
  (select count(*)::int from public.dealer_services where dealer_id <> public.current_advisor_dealer_id()),
  0,
  'Asesor SYN-064 no ve dealer_services de otras concesionarias'
);

select is(
  (select count(*)::int from public.dealer_calendar_exceptions where dealer_id <> public.current_advisor_dealer_id()),
  0,
  'Asesor SYN-064 no ve excepciones de calendario de otras concesionarias'
);

select is(
  (select count(*)::int from public.v_branch_availability where dealer_id <> public.current_advisor_dealer_id()),
  0,
  'Asesor SYN-064 solo ve disponibilidad de su concesionaria en v_branch_availability'
);

select throws_ok(
  $$select public.create_slot_hold('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb003', 'web', 'AUTH-HOLD')$$,
  '42501',
  null,
  'authenticated no tiene permiso EXECUTE sobre public.create_slot_hold (solo service_role)'
);

select throws_ok(
  $$insert into public.dealer_calendar_exceptions (dealer_id, exception_date, is_closed, reason)
    values (public.current_advisor_dealer_id(), date '2026-12-30', true, 'Intento directo')$$,
  '42501',
  null,
  'authenticated no tiene permiso INSERT sobre public.dealer_calendar_exceptions'
);

reset role;

select * from finish();

rollback;
