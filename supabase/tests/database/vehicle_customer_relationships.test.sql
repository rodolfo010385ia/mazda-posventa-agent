-- Suite pgTAP para modelo temporal persona–vehículo, backfill conservador, historial permanente, RLS y privilegios mínimos.
-- Ejecutar localmente con: npx supabase test db
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final.

begin;

create extension if not exists pgtap;

select plan(16);

do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_user_064 uuid := '11111111-1111-4111-8111-111111112064';
  v_user_065 uuid := '22222222-2222-4222-8222-222222222065';
  v_padre    uuid := '33333333-3333-4333-8333-333333332001';
  v_madre    uuid := '33333333-3333-4333-8333-333333332002';
  v_compradora uuid := '33333333-3333-4333-8333-333333332003';
  v_cliente_065 uuid := '33333333-3333-4333-8333-333333332065';
  v_veh_a    uuid := '44444444-4444-4444-8444-444444442001';
  v_veh_b    uuid := '44444444-4444-4444-8444-444444442002';
  v_veh_065  uuid := '44444444-4444-4444-8444-444444442065';
  v_req_1    uuid := '55555555-5555-4555-8555-555555552001';
  v_req_2    uuid := '55555555-5555-4555-8555-555555552002';
  v_req_3    uuid := '55555555-5555-4555-8555-555555552003';
  v_req_065  uuid := '55555555-5555-4555-8555-555555552065';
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
    (v_user_064, 'pgtap.vcr.064@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_user_065, 'pgtap.vcr.065@example.invalid', 'authenticated', 'authenticated', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_064, v_dealer_064, 'advisor', 'Asesor pgTAP VCR 064', true),
    (v_user_065, v_dealer_065, 'advisor', 'Asesor pgTAP VCR 065', true)
  on conflict (user_id) do update
    set dealer_id = excluded.dealer_id, role = excluded.role, is_active = excluded.is_active;

  insert into public.customers (id, first_name, last_name, phone, preferred_contact_channel)
  values
    (v_padre, 'Padre', 'Sintetico', '+524420001111', 'web'),
    (v_madre, 'Madre', 'Sintetica', '+524420001112', 'telegram'),
    (v_compradora, 'Compradora', 'Nueva', '+524420002222', 'web'),
    (v_cliente_065, 'Cliente', 'OtroDealer', '+524420003333', 'web');

  -- Dos vehículos inicialmente asociados al padre (mismo teléfono compartido con madre permitido).
  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo, vin_demo)
  values
    (v_veh_a, v_padre, 'Mazda', 'Mazda3', 2023, 'VCR-001', 'JM1SYNTHVCR000001'),
    (v_veh_b, v_padre, 'Mazda', 'CX-30', 2024, 'VCR-002', 'JM1SYNTHVCR000002'),
    (v_veh_065, v_cliente_065, 'Mazda', 'CX-5', 2024, 'VCR-065', 'JM1SYNTHVCR000065');

  -- Relaciones múltiples iniciales y backfill conservador simulado.
  insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
  values
    (v_veh_a, v_padre, 'owner', '2024-01-01T00:00:00Z', true),
    (v_veh_a, v_madre, 'family_member', '2024-01-01T00:00:00Z', false),
    (v_veh_b, v_padre, 'legacy_association', '2024-06-01T00:00:00Z', false),
    (v_veh_065, v_cliente_065, 'owner', '2024-06-01T00:00:00Z', true);

  -- Solicitudes: padre solicita y madre lleva; misma persona; quien lleva desconocido; otro dealer.
  insert into public.service_requests (id, request_number, customer_id, vehicle_brought_by_customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values
    (v_req_1, 'REQ-VCR-001', v_padre, v_madre, v_veh_a, v_dealer_064, 'preventive', 'completed', 'web'),
    (v_req_2, 'REQ-VCR-002', v_madre, v_madre, v_veh_a, v_dealer_064, 'preventive', 'completed', 'telegram'),
    (v_req_3, 'REQ-VCR-003', v_padre, null, v_veh_b, v_dealer_064, 'corrective', 'pending_approval', 'web'),
    (v_req_065, 'REQ-VCR-065', v_cliente_065, null, v_veh_065, v_dealer_065, 'preventive', 'pending_approval', 'web');

  -- Venta de v_veh_a a v_compradora: cerrar relaciones anteriores y crear nueva relación vigente.
  update public.vehicle_customer_relationships
  set valid_until = '2026-01-15T12:00:00Z',
      is_primary_contact = false
  where vehicle_id = v_veh_a
    and valid_until is null;

  insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact)
  values (v_veh_a, v_compradora, 'owner', '2026-01-15T12:00:00Z', true);
end $$;

-- 1. Estructura y constraints
select has_table('public', 'vehicle_customer_relationships', 'Debe existir la tabla vehicle_customer_relationships');
select has_column('public', 'service_requests', 'vehicle_brought_by_customer_id', 'service_requests debe incluir vehicle_brought_by_customer_id');
select has_column('public', 'vehicles', 'customer_id', 'vehicles.customer_id debe conservarse por compatibilidad');

-- 2. Relaciones múltiples y venta conservando vehicle_id e historial
select is(
  (select count(*)::int from public.vehicle_customer_relationships where customer_id = '33333333-3333-4333-8333-333333332001'::uuid),
  2,
  'Una persona puede estar relacionada con dos vehículos'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444442001'::uuid and valid_until is not null),
  2,
  'Al vender el vehículo se cierran las relaciones anteriores con valid_until'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444442001'::uuid and valid_until is null),
  1,
  'Solo queda vigente la relación de la nueva compradora'
);

select is(
  (select count(*)::int from public.service_requests where vehicle_id = '44444444-4444-4444-8444-444444442001'::uuid),
  2,
  'Las solicitudes históricas siguen asociadas al mismo vehicle_id tras la venta'
);

select is(
  (select customer_id from public.service_requests where id = '55555555-5555-4555-8555-555555552001'::uuid),
  '33333333-3333-4333-8333-333333332001'::uuid,
  'La solicitud histórica conserva quién la realizó (padre)'
);

select is(
  (select vehicle_brought_by_customer_id from public.service_requests where id = '55555555-5555-4555-8555-555555552001'::uuid),
  '33333333-3333-4333-8333-333333332002'::uuid,
  'La solicitud histórica conserva quién llevó físicamente el vehículo (madre)'
);

select is(
  (select vehicle_brought_by_customer_id from public.service_requests where id = '55555555-5555-4555-8555-555555552003'::uuid),
  null::uuid,
  'vehicle_brought_by_customer_id puede permanecer nulo cuando aún no se conoce'
);

-- 3. Rechazo de vigencia inválida (valid_until <= valid_from)
select throws_ok(
  $$insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type, valid_from, valid_until)
    values ('44444444-4444-4444-8444-444444442002'::uuid, '33333333-3333-4333-8333-333333332002'::uuid, 'contact', '2026-05-01T10:00:00Z', '2026-05-01T09:00:00Z')$$,
  '23514',
  null,
  'Debe rechazar valid_until anterior a valid_from'
);

-- 4. Aislamiento RLS y privilegios mínimos para asesores autenticados y anon
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"11111111-1111-4111-8111-111111112064","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444442001'::uuid),
  2,
  'Asesor SYN-064 ve solo las relaciones de clientes vinculados a solicitudes de su concesionaria (sin ver compradora ajena)'
);

select is(
  (select count(*)::int from public.vehicle_customer_relationships where vehicle_id = '44444444-4444-4444-8444-444444442065'::uuid),
  0,
  'Asesor SYN-064 no ve relaciones de vehículos de SYN-065'
);

select is(
  (select count(*)::int from public.customers where id = '33333333-3333-4333-8333-333333332002'::uuid),
  1,
  'Asesor SYN-064 puede consultar a quien lleva el vehículo dentro de su concesionaria'
);

select throws_ok(
  $$insert into public.vehicle_customer_relationships (vehicle_id, customer_id, relationship_type)
    values ('44444444-4444-4444-8444-444444442001'::uuid, '33333333-3333-4333-8333-333333332003'::uuid, 'contact')$$,
  '42501',
  null,
  'authenticated no tiene privilegio INSERT directo en vehicle_customer_relationships'
);

set local role anon;
select throws_ok(
  $$select count(*) from public.vehicle_customer_relationships$$,
  '42501',
  null,
  'anon no tiene privilegio SELECT en vehicle_customer_relationships'
);

select * from finish();

rollback;
