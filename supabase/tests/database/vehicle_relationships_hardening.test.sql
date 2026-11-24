-- Suite pgTAP de endurecimiento (M-01, M-02 y L-01) para relaciones persona–vehículo.
-- Ejecutar localmente con: npx supabase test db
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final.

begin;

create extension if not exists pgtap;

select plan(9);

do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_user_064 uuid := '11111111-1111-4111-8111-111111113064';
  v_user_065 uuid := '22222222-2222-4222-8222-222222223065';
  v_cust_a   uuid := '33333333-3333-4333-8333-333333333001';
  v_cust_b   uuid := '33333333-3333-4333-8333-333333333002';
  v_veh      uuid := '44444444-4444-4444-8444-444444443001';
  v_req_064  uuid := '55555555-5555-4555-8555-555555553064';
  v_req_065  uuid := '55555555-5555-4555-8555-555555553065';
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true),
    ('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true)
  on conflict (code) do nothing;

  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';

  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    (v_user_064, 'pgtap.hard.064@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_user_065, 'pgtap.hard.065@example.invalid', 'authenticated', 'authenticated', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_064, v_dealer_064, 'advisor', 'Asesor Hardening 064', true),
    (v_user_065, v_dealer_065, 'advisor', 'Asesor Hardening 065', true)
  on conflict (user_id) do update
    set dealer_id = excluded.dealer_id, role = excluded.role, is_active = excluded.is_active;

  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel)
  values
    (v_cust_a, 'ClienteA', 'Hardening', 'clientea.hard@example.invalid', '+524420003001', 'web'),
    (v_cust_b, 'ClienteB', 'Hardening', 'clienteb.hard@example.invalid', '+524420003002', 'web');

  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo)
  values
    (v_veh, v_cust_a, 'Mazda', 'Mazda3', 2024, 'HRD-001', 'JM1SYNTHHARD00001');

  -- Relación inicial activa con is_primary_contact = true
  insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
  values (v_veh, v_cust_a, 'owner', '2024-01-01T00:00:00Z', true);

  -- Solicitud de Cliente A en SYN-064
  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values (v_req_064, 'REQ-HRD-064', v_cust_a, v_veh, v_dealer_064, 'preventive', 'completed', 'web');
end $$;

-- 1. M-01: Rechazo de relación activa duplicada (mismo vehicle_id, customer_id, relationship_type)
select throws_ok(
  $$insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
    values ('44444444-4444-4444-8444-444444443001'::uuid, '33333333-3333-4333-8333-333333333001'::uuid, 'owner', '2024-06-01T00:00:00Z', false)$$,
  '23505',
  null,
  'M-01: Debe rechazar una relación activa duplicada'
);

-- 2. M-02: Rechazo de dos contactos principales activos para el mismo vehículo
select throws_ok(
  $$insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
    values ('44444444-4444-4444-8444-444444443001'::uuid, '33333333-3333-4333-8333-333333333002'::uuid, 'family_member', '2024-06-01T00:00:00Z', true)$$,
  '23505',
  null,
  'M-02: Debe rechazar un segundo contacto principal activo para el mismo vehículo'
);

-- 3. Cerrar relación anterior y permitir nueva relación equivalente + nuevo contacto principal + solicitud en SYN-065
do $$
declare
  v_dealer_065 uuid;
begin
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';

  update public.vehicle_customer_relationships
  set valid_until = '2025-01-01T00:00:00Z',
      is_primary_contact = false
  where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid
    and customer_id = '33333333-3333-4333-8333-333333333001'::uuid
    and valid_until is null;

  -- M-01: Permitir relación nueva tras cerrar la anterior
  insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
  values ('44444444-4444-4444-8444-444444443001'::uuid, '33333333-3333-4333-8333-333333333001'::uuid, 'owner', '2025-02-01T00:00:00Z', false);

  -- M-02: Permitir que Cliente B sea el nuevo contacto principal activo
  insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
  values ('44444444-4444-4444-8444-444444443001'::uuid, '33333333-3333-4333-8333-333333333002'::uuid, 'family_member', '2025-02-01T00:00:00Z', true);

  -- Solicitud de Cliente B con el mismo vehículo en SYN-065
  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values ('55555555-5555-4555-8555-555555553065'::uuid, 'REQ-HRD-065', '33333333-3333-4333-8333-333333333002'::uuid, '44444444-4444-4444-8444-444444443001'::uuid, v_dealer_065, 'preventive', 'pending_approval', 'web');
end $$;

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and valid_until is null),
  2,
  'M-01: Permite nueva relación tras cerrar la anterior y múltiples integrantes activos'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and is_primary_contact = true and valid_until is null),
  1,
  'M-02: Solo existe un contacto principal activo tras el relevo'
);

select is(
  (select count(*)::int from public.service_requests where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid),
  2,
  'Historial de solicitudes del mismo vehicle_id permanece intacto'
);

-- 4. L-01: Aislamiento entre concesionarias aunque compartan vehicle_id
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"22222222-2222-4222-8222-222222223065","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and customer_id = '33333333-3333-4333-8333-333333333001'::uuid),
  0,
  'L-01: Asesor SYN-065 no ve relaciones de Cliente A (atendido solo en SYN-064) aunque compartan vehicle_id'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and customer_id = '33333333-3333-4333-8333-333333333002'::uuid),
  1,
  'L-01: Asesor SYN-065 sí ve la relación de Cliente B atendido en su propia concesionaria'
);

select set_config('request.jwt.claims', '{"sub":"11111111-1111-4111-8111-111111113064","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and customer_id = '33333333-3333-4333-8333-333333333002'::uuid),
  0,
  'L-01: Asesor SYN-064 no ve la relación de Cliente B atendido solo en SYN-065'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444443001'::uuid and customer_id = '33333333-3333-4333-8333-333333333001'::uuid),
  2,
  'L-01: Asesor SYN-064 conserva lectura legítima de las relaciones (cerrada y nueva) de Cliente A en su concesionaria'
);

select * from finish();

rollback;
