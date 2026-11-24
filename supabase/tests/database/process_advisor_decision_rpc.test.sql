-- Suite pgTAP para migraciones 008 y 009: estados extendidos y RPC process_advisor_decision.
-- Ejecutar localmente con: npx supabase test db
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final.

begin;

create extension if not exists pgtap;

select plan(54);

create temp table pg_temp.snap_check (
  tag text primary key,
  val text not null
);

-- 1. Fixtures deterministas y reversibles dentro de la transacción.
do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_user_adv_064  uuid := 'aaaaaaaa-1111-4111-8111-111111111064';
  v_user_adv2_064 uuid := 'aaaaaaaa-5555-4555-8555-111111111064';
  v_user_adm_064  uuid := 'aaaaaaaa-2222-4222-8222-222222222064';
  v_user_inact   uuid := 'aaaaaaaa-3333-4333-8333-333333333064';
  v_user_noprof  uuid := 'aaaaaaaa-4444-4444-8444-444444444064';
  v_user_adv_065 uuid := 'bbbbbbbb-1111-4111-8111-111111111065';
  v_cust_id      uuid := 'cccccccc-1111-4111-8111-111111111064';
  v_veh_id       uuid := 'dddddddd-1111-4111-8111-111111111064';
  v_srv_prev     uuid;
  v_srv_corr     uuid;
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true),
    ('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true)
  on conflict (code) do nothing;

  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';
  select id into v_srv_prev from public.services where service_category = 'preventive' and is_active = true order by code limit 1;
  select id into v_srv_corr from public.services where service_category = 'corrective' and is_active = true order by code limit 1;

  insert into public.dealer_services (dealer_id, service_id, is_active)
  values
    (v_dealer_064, v_srv_prev, true),
    (v_dealer_064, v_srv_corr, true)
  on conflict (dealer_id, service_id) do update set is_active = true;

  insert into auth.users (id, instance_id, aud, role, email, encrypted_password, email_confirmed_at, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values
    (v_user_adv_064, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.adv064@example.invalid', 'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now()),
    (v_user_adv2_064, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.adv2064@example.invalid', 'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now()),
    (v_user_adm_064, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.adm064@example.invalid', 'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now()),
    (v_user_inact,   '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.inact@example.invalid',  'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now()),
    (v_user_noprof,  '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.noprof@example.invalid', 'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now()),
    (v_user_adv_065, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.adv065@example.invalid', 'x', now(), '{"provider":"email","providers":["email"]}', '{}', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_adv_064, v_dealer_064, 'advisor', 'Asesor 064', true),
    (v_user_adv2_064, v_dealer_064, 'advisor', 'Asesor 2 064', true),
    (v_user_adm_064, v_dealer_064, 'admin',   'Gerente 064', true),
    (v_user_inact,   v_dealer_064, 'advisor', 'Asesor Inactivo', false),
    (v_user_adv_065, v_dealer_065, 'advisor', 'Asesor 065', true)
  on conflict (user_id) do update set dealer_id = excluded.dealer_id, role = excluded.role, is_active = excluded.is_active;

  insert into public.customers (id, first_name, last_name, phone, privacy_notice_accepted_at)
  values (v_cust_id, 'Cliente', 'Test', '+524429990001', now())
  on conflict (id) do nothing;

  insert into public.vehicles (id, customer_id, make, model, model_year, odometer_km)
  values (v_veh_id, v_cust_id, 'Mazda', 'Mazda3', 2024, 20000)
  on conflict (id) do nothing;

  insert into public.availability_slots (id, dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
  values
    ('eeeeeee1-1111-4111-8111-111111111064', v_dealer_064, 'preventive', '2027-01-10T15:00:00Z', '2027-01-10T16:00:00Z', 1, 0, true),
    ('eeeeeee2-1111-4111-8111-111111111064', v_dealer_064, 'corrective', '2027-01-10T16:00:00Z', '2027-01-10T17:00:00Z', 1, 1, true),
    ('eeeeeee3-1111-4111-8111-111111111064', v_dealer_064, 'corrective', '2027-01-10T17:00:00Z', '2027-01-10T18:00:00Z', 1, 0, true),
    ('eeeeeee4-1111-4111-8111-111111111064', v_dealer_064, 'preventive', '2027-01-10T18:00:00Z', '2027-01-10T19:00:00Z', 1, 0, true),
    ('eeeeeee5-1111-4111-8111-111111111065', v_dealer_065, 'preventive', '2027-01-10T15:00:00Z', '2027-01-10T16:00:00Z', 1, 0, true)
  on conflict (id) do nothing;

  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, service_id, status, channel, customer_description, is_safety_critical, idempotency_key)
  values
    ('f1111111-1111-4111-8111-111111111064', 'REQ-PGTAP-01', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'pending_approval', 'web', 'Preventivo para aprobar', false, 'idem_pgtap_req_01'),
    ('f2222222-1111-4111-8111-111111111064', 'REQ-PGTAP-02', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'pending_parts_verification', 'web', 'Ruido menor', false, 'idem_pgtap_req_02'),
    ('f3333333-1111-4111-8111-111111111064', 'REQ-PGTAP-03', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'pending_approval', 'web', 'Pedal esponjoso', true, 'idem_pgtap_req_03'),
    ('f4444444-1111-4111-8111-111111111064', 'REQ-PGTAP-04', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'rejected', 'web', 'Rechazada', false, 'idem_pgtap_req_04'),
    ('f5555555-1111-4111-8111-111111111064', 'REQ-PGTAP-05', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'expired', 'web', 'Expirada', false, 'idem_pgtap_req_05'),
    ('f6666666-1111-4111-8111-111111111064', 'REQ-PGTAP-06', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'cancelled', 'web', 'Cancelada', false, 'idem_pgtap_req_06'),
    ('f7777777-1111-4111-8111-111111111064', 'REQ-PGTAP-07', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'pending_parts_verification', 'web', 'Para rechazo/info', false, 'idem_pgtap_req_07'),
    ('f8888888-1111-4111-8111-111111111064', 'REQ-PGTAP-08', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'pending_parts_verification', 'web', 'Para refacciones', false, 'idem_pgtap_req_08'),
    ('f9999999-1111-4111-8111-111111111064', 'REQ-PGTAP-09', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'pending_approval', 'web', 'Crítica para admin reject', true, 'idem_pgtap_req_09'),
    ('faaaaaaa-1111-4111-8111-111111111064', 'REQ-HIST-10', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'pending_approval', 'web', 'Preventiva confirmed histórica', false, 'idem_pgtap_req_10'),
    ('fbbbbbbb-1111-4111-8111-111111111064', 'REQ-HIST-11', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'pending_approval', 'web', 'Preventiva confirmed histórica', false, 'idem_pgtap_req_11'),
    ('fccccccc-1111-4111-8111-111111111064', 'REQ-PGTAP-12', v_cust_id, v_veh_id, v_dealer_064, 'preventive', v_srv_prev, 'pending_approval', 'web', 'Para request_more_info y resume', false, 'idem_pgtap_req_12'),
    ('fddddddd-1111-4111-8111-111111111064', 'REQ-PGTAP-13', v_cust_id, v_veh_id, v_dealer_064, 'corrective', v_srv_corr, 'awaiting_customer_info', 'web', 'Correctiva crítica en awaiting_customer_info', true, 'idem_pgtap_req_13')
  on conflict (id) do nothing;

  -- Holds activos requeridos por V2 antes de autorizar
  perform public.create_slot_hold('eeeeeee1-1111-4111-8111-111111111064', 'web', 'HOLD-PGTAP-F111', v_srv_prev, 'f1111111-1111-4111-8111-111111111064', 15);
  perform public.create_slot_hold('eeeeeee3-1111-4111-8111-111111111064', 'web', 'HOLD-PGTAP-F333', v_srv_corr, 'f3333333-1111-4111-8111-111111111064', 15);
  perform public.create_slot_hold('eeeeeee4-1111-4111-8111-111111111064', 'web', 'HOLD-PGTAP-FCCC', v_srv_prev, 'fccccccc-1111-4111-8111-111111111064', 15);

  insert into public.appointments (id, request_id, slot_id, status, confirmation_code, confirmed_at)
  values
    (gen_random_uuid(), 'faaaaaaa-1111-4111-8111-111111111064', 'eeeeeee5-1111-4111-8111-111111111065', 'confirmed', 'CONF-HIST-FAAA', now()),
    (gen_random_uuid(), 'fbbbbbbb-1111-4111-8111-111111111064', 'eeeeeee5-1111-4111-8111-111111111065', 'confirmed', 'CONF-HIST-FBBB', now());

  update public.service_requests
  set status = 'confirmed'
  where id in ('faaaaaaa-1111-4111-8111-111111111064', 'fbbbbbbb-1111-4111-8111-111111111064');
end $$;

-- 2. Permisos de ejecución (authenticated y service_role sí, anon no).
select ok(has_function_privilege('authenticated', 'public.process_advisor_decision(jsonb)', 'EXECUTE'), 'authenticated puede ejecutar process_advisor_decision');
select ok(not has_function_privilege('anon', 'public.process_advisor_decision(jsonb)', 'EXECUTE'), 'anon NO puede ejecutar process_advisor_decision');
select ok(has_function_privilege('service_role', 'public.process_advisor_decision(jsonb)', 'EXECUTE'), 'service_role puede ejecutar process_advisor_decision con actor_user_id');

-- 3. Llamada sin sesión JWT -> 401
set local role authenticated;
select set_config('request.jwt.claim.sub', '', true);
select is(
  (public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_01","idempotency_key":"pgtap_idem_01"}'::jsonb)->>'http_status')::int,
  401,
  'Sin auth.uid() devuelve 401 AUTH_REQUIRED'
);

-- 4. Rechazo de campos de autoridad enviados por el cliente (prompt injection / spoofing)
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  (public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","role":"admin","correlation_id":"pgtap_corr_02","idempotency_key":"pgtap_idem_02"}'::jsonb)->>'http_status')::int,
  400,
  'Rechaza intento de inyectar role en payload con 400'
);

-- 5. Usuario sin perfil de asesor -> 403
select set_config('request.jwt.claim.sub', 'aaaaaaaa-4444-4444-8444-444444444064', true);
select is(
  (public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_03","idempotency_key":"pgtap_idem_03"}'::jsonb)->>'http_status')::int,
  403,
  'Usuario sin advisor_profile recibe 403'
);

-- 6. Asesor inactivo -> 403
select set_config('request.jwt.claim.sub', 'aaaaaaaa-3333-4333-8333-333333333064', true);
select is(
  (public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_04","idempotency_key":"pgtap_idem_04"}'::jsonb)->>'http_status')::int,
  403,
  'Asesor inactivo recibe 403'
);

-- 7. Asesor de otra agencia (SYN-065) -> 403
select set_config('request.jwt.claim.sub', 'bbbbbbbb-1111-4111-8111-111111111065', true);
select is(
  (public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_05","idempotency_key":"pgtap_idem_05"}'::jsonb)->>'http_status')::int,
  403,
  'Asesor de otra concesionaria recibe 403 DEALER_MISMATCH'
);

-- 8. Asesor normal intenta aprobar alerta crítica (f333...) -> 403 ADMIN_REQUIRED_FOR_SAFETY_ALERT
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f3333333-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee3-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_06","idempotency_key":"pgtap_idem_06"}'::jsonb)#>>'{error,code}',
  'ADMIN_REQUIRED_FOR_SAFETY_ALERT',
  'Asesor no puede cerrar/aprobar alerta crítica'
);

-- 9. Asesor sí puede documentar y escalar alerta crítica (escalate_safety) sin cerrarla ni crear cita
select is(
  public.process_advisor_decision('{"request_id":"f2222222-1111-4111-8111-111111111064","action":"escalate_safety","observations":"Cliente reporta vibración severa en frenos","correlation_id":"pgtap_corr_07","idempotency_key":"pgtap_idem_07"}'::jsonb)->>'outcome',
  'safety_escalated',
  'escalate_safety mantiene revisión humana pendiente sin cerrar alerta'
);

-- 10. Admin autorizado autoriza alerta crítica (f333...) -> 200 pending_confirmation (sin cita aún)
select set_config('request.jwt.claim.sub', 'aaaaaaaa-2222-4222-8222-222222222064', true);
select is(
  public.process_advisor_decision('{"request_id":"f3333333-1111-4111-8111-111111111064","action":"approve","observations":"Inspección presencial aprobada por gerente","correlation_id":"pgtap_corr_08","idempotency_key":"pgtap_idem_08"}'::jsonb)->>'outcome',
  'pending_confirmation',
  'Admin autorizado registra aprobación crítica sin confirmar cita directamente'
);

-- 11. Solicitudes rejected, expired y cancelled bloquean aprobación -> 409
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  (public.process_advisor_decision('{"request_id":"f4444444-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_09","idempotency_key":"pgtap_idem_09"}'::jsonb)->>'http_status')::int,
  409,
  'Solicitud rejected no puede aprobarse'
);
select is(
  (public.process_advisor_decision('{"request_id":"f5555555-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_10","idempotency_key":"pgtap_idem_10"}'::jsonb)->>'http_status')::int,
  409,
  'Solicitud expired no puede aprobarse'
);
select is(
  (public.process_advisor_decision('{"request_id":"f6666666-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee1-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_11","idempotency_key":"pgtap_idem_11"}'::jsonb)->>'http_status')::int,
  409,
  'Solicitud cancelled no puede aprobarse'
);

-- 12. Solicitud sin hold activo (f888 en pending_parts_verification) -> 409 STATE_CONFLICT / HOLD_REQUIRED_OR_EXPIRED
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"approve","correlation_id":"pgtap_corr_12","idempotency_key":"pgtap_idem_12"}'::jsonb)#>>'{error,code}',
  'STATE_CONFLICT',
  'Solicitud fuera de pending_approval devuelve 409 STATE_CONFLICT'
);

-- 13. Autorización válida en f111... -> pending_confirmation + outbox (0 citas y 0 reserved_count aún); luego confirm_appointment_from_slot confirma
select is(
  public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","observations":"Cita autorizada","correlation_id":"pgtap_corr_13","idempotency_key":"pgtap_idem_13"}'::jsonb)#>>'{data,appointment_confirmed}',
  'false',
  'Asesor autorizado registra decisión V2 sin crear cita directamente'
);
reset role;
select ok(
  (public.confirm_appointment_from_slot(
    'f1111111-1111-4111-8111-111111111064',
    (select id from public.approval_events where request_id = 'f1111111-1111-4111-8111-111111111064' and action = 'authorize'),
    'HOLD-PGTAP-F111',
    'pgtap_booking_f111'
  )->>'status') = 'confirmed',
  'confirm_appointment_from_slot confirma la cita autorizada'
);
select is(
  (select reserved_count from public.availability_slots where id = 'eeeeeee1-1111-4111-8111-111111111064'),
  1,
  'reserved_count aumentó exactamente una vez'
);
select is(
  (select count(*)::int from public.appointments where request_id = 'f1111111-1111-4111-8111-111111111064' and status = 'confirmed'),
  1,
  'Se creó exactamente una cita en appointments'
);
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);

-- 14. Replay idempotente (misma clave y misma decisión, distinto correlation_id) -> 200 idempotent_replay=true sin duplicar
select is(
  public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","observations":"Cita autorizada","correlation_id":"pgtap_corr_13_replay","idempotency_key":"pgtap_idem_13"}'::jsonb)->>'idempotent_replay',
  'true',
  'Replay idempotente devuelve idempotent_replay=true'
);
select is(
  (select count(*)::int from public.appointments where request_id = 'f1111111-1111-4111-8111-111111111064'),
  1,
  'Replay no duplica cita'
);
select is(
  (select reserved_count from public.availability_slots where id = 'eeeeeee1-1111-4111-8111-111111111064'),
  1,
  'Replay no incrementa reserved_count dos veces'
);

-- 15. Conflicto de idempotencia (misma clave con decisión diferente) -> 409 IDEMPOTENCY_CONFLICT
select is(
  public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"reject","observations":"Cambio de parecer","correlation_id":"pgtap_corr_14","idempotency_key":"pgtap_idem_13"}'::jsonb)#>>'{error,code}',
  'IDEMPOTENCY_CONFLICT',
  'Misma clave con decisión distinta devuelve 409 IDEMPOTENCY_CONFLICT'
);

-- 16. Refacciones no disponibles bloquean reserva; luego mark_parts_available permite continuar
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"mark_parts_unavailable","observations":"Sin balatas en almacén","correlation_id":"pgtap_corr_15","idempotency_key":"pgtap_idem_15"}'::jsonb)#>>'{data,internal_status}',
  'parts_unavailable',
  'mark_parts_unavailable pasa a parts_unavailable'
);
select is(
  (public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee3-1111-4111-8111-111111111064","correlation_id":"pgtap_corr_16","idempotency_key":"pgtap_idem_16"}'::jsonb)->>'http_status')::int,
  409,
  'parts_unavailable bloquea reserva con 409'
);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"mark_parts_available","observations":"Refacción recibida","correlation_id":"pgtap_corr_17","idempotency_key":"pgtap_idem_17"}'::jsonb)#>>'{data,internal_status}',
  'pending_approval',
  'mark_parts_available habilita pending_approval'
);

-- 17. request_more_info y reject no crean citas
select is(
  public.process_advisor_decision('{"request_id":"f7777777-1111-4111-8111-111111111064","action":"request_more_info","observations":"Falta precisar kilometraje exacto","correlation_id":"pgtap_corr_18","idempotency_key":"pgtap_idem_18"}'::jsonb)#>>'{data,internal_status}',
  'awaiting_customer_info',
  'request_more_info pasa a awaiting_customer_info sin cita'
);
select is(
  public.process_advisor_decision('{"request_id":"f7777777-1111-4111-8111-111111111064","action":"reject","observations":"Cliente no respondió aclaración","correlation_id":"pgtap_corr_19","idempotency_key":"pgtap_idem_19"}'::jsonb)#>>'{data,internal_status}',
  'rejected',
  'reject pasa a rejected sin cita'
);
select is(
  (select count(*)::int from public.appointments where request_id = 'f7777777-1111-4111-8111-111111111064'),
  0,
  'request_more_info y reject no crean citas'
);

-- 18. Estado esperado obsoleto -> 409 STATE_CONFLICT (con verificación antes/después)
reset role;
insert into pg_temp.snap_check (tag, val)
select 'state_conflict',
       sr.status || '|' ||
       (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"approve","slot_id":"eeeeeee4-1111-4111-8111-111111111064","expected_status":"pending_parts_verification","correlation_id":"pgtap_corr_20","idempotency_key":"pgtap_idem_20"}'::jsonb)#>>'{error,code}',
  'STATE_CONFLICT',
  'expected_status obsoleto devuelve 409 STATE_CONFLICT'
);
reset role;
select is(
  (select sr.status || '|' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'state_conflict'),
  'Invariante post-error STATE_CONFLICT: estado, eventos, citas y slots sin cambios'
);
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);

-- 19. Admin rechaza alerta crítica (f999...)
select set_config('request.jwt.claim.sub', 'aaaaaaaa-2222-4222-8222-222222222064', true);
select is(
  public.process_advisor_decision('{"request_id":"f9999999-1111-4111-8111-111111111064","action":"reject","observations":"Falla crítica requiere grúa directa a taller","correlation_id":"pgtap_corr_21","idempotency_key":"pgtap_idem_21"}'::jsonb)#>>'{data,internal_status}',
  'rejected',
  'Admin puede rechazar solicitud con alerta crítica'
);

-- 20. Solicitudes en estado terminal confirmed (faaa...) rechazan mutaciones -> 409 TERMINAL_STATE
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"faaaaaaa-1111-4111-8111-111111111064","action":"approve","observations":"Intento en terminal","correlation_id":"pgtap_corr_22","idempotency_key":"pgtap_idem_22"}'::jsonb)#>>'{error,code}',
  'TERMINAL_STATE',
  'approve sobre confirmed devuelve 409 TERMINAL_STATE'
);
select is(
  public.process_advisor_decision('{"request_id":"faaaaaaa-1111-4111-8111-111111111064","action":"request_more_info","observations":"Intento degradar terminal","correlation_id":"pgtap_corr_23","idempotency_key":"pgtap_idem_23"}'::jsonb)#>>'{error,code}',
  'TERMINAL_STATE',
  'request_more_info sobre confirmed devuelve 409 TERMINAL_STATE'
);
select is(
  (select count(*)::int from public.appointments where request_id = 'faaaaaaa-1111-4111-8111-111111111064'),
  1,
  'Estado terminal confirmed conserva exactamente 1 cita sin generar citas nuevas al rechazarse mutación'
);

-- 21. Solicitud en pending_approval sin hold activo (f888...) -> 409 HOLD_REQUIRED_OR_EXPIRED (con verificación antes/después)
reset role;
insert into pg_temp.snap_check (tag, val)
select 'slot_not_found',
       sr.status || '|' ||
       (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"approve","correlation_id":"pgtap_corr_24","idempotency_key":"pgtap_idem_24"}'::jsonb)#>>'{error,code}',
  'HOLD_REQUIRED_OR_EXPIRED',
  'Autorizar sin hold vigente devuelve 409 HOLD_REQUIRED_OR_EXPIRED'
);
reset role;
select is(
  (select sr.status || '|' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'slot_not_found'),
  'Invariante post-error SLOT_NOT_FOUND: estado, eventos, citas y slots sin cambios'
);
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);

-- 22. Observaciones vacías o solo espacios -> 422 OBSERVATIONS_REQUIRED (con verificación antes/después individual)
reset role;
insert into pg_temp.snap_check (tag, val)
select 'obs_reject',
       sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"reject","observations":"   ","correlation_id":"pgtap_corr_25","idempotency_key":"pgtap_idem_25"}'::jsonb)#>>'{error,code}',
  'OBSERVATIONS_REQUIRED',
  'reject sin observaciones devuelve 422 OBSERVATIONS_REQUIRED'
);
reset role;
select is(
  (select sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'obs_reject'),
  'Invariante post-error reject sin observaciones: sin cambios'
);

insert into pg_temp.snap_check (tag, val)
select 'obs_req_info',
       sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"request_more_info","observations":"","correlation_id":"pgtap_corr_26","idempotency_key":"pgtap_idem_26"}'::jsonb)#>>'{error,code}',
  'OBSERVATIONS_REQUIRED',
  'request_more_info sin observaciones devuelve 422 OBSERVATIONS_REQUIRED'
);
reset role;
select is(
  (select sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'obs_req_info'),
  'Invariante post-error request_more_info sin observaciones: sin cambios'
);

insert into pg_temp.snap_check (tag, val)
select 'obs_parts',
       sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"mark_parts_unavailable","observations":"  ","correlation_id":"pgtap_corr_27","idempotency_key":"pgtap_idem_27"}'::jsonb)#>>'{error,code}',
  'OBSERVATIONS_REQUIRED',
  'mark_parts_unavailable sin observaciones devuelve 422 OBSERVATIONS_REQUIRED'
);
reset role;
select is(
  (select sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'obs_parts'),
  'Invariante post-error mark_parts_unavailable sin observaciones: sin cambios'
);

insert into pg_temp.snap_check (tag, val)
select 'obs_safety',
       sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f8888888-1111-4111-8111-111111111064","action":"escalate_safety","observations":"","correlation_id":"pgtap_corr_28","idempotency_key":"pgtap_idem_28"}'::jsonb)#>>'{error,code}',
  'OBSERVATIONS_REQUIRED',
  'escalate_safety sin observaciones devuelve 422 OBSERVATIONS_REQUIRED'
);
reset role;
select is(
  (select sr.status || '|' || (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee4-1111-4111-8111-111111111064') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee5-1111-4111-8111-111111111065')
   from public.service_requests sr where sr.id = 'f8888888-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'obs_safety'),
  'Invariante post-error escalate_safety sin observaciones: sin cambios'
);
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);

select is(
  public.process_advisor_decision('{"request_id":"fccccccc-1111-4111-8111-111111111064","action":"resume_after_info","observations":"  ","correlation_id":"pgtap_corr_29","idempotency_key":"pgtap_idem_29"}'::jsonb)#>>'{error,code}',
  'OBSERVATIONS_REQUIRED',
  'resume_after_info sin observaciones devuelve 422 OBSERVATIONS_REQUIRED'
);

-- 23. Replay con otro asesor (misma solicitud y clave usada por Asesor 1 en pgtap_idem_13) -> 409 IDEMPOTENCY_CONFLICT (con verificación antes/después)
reset role;
insert into pg_temp.snap_check (tag, val)
select 'cross_advisor_replay',
       sr.status || '|' ||
       (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
       (select count(*)::text from public.approval_events ae where ae.request_id = sr.id and (ae.idempotency_key is null or ae.idempotency_key <> 'pgtap_idem_13')) || '|' ||
       (select ae.actor_user_id::text || '|' || ae.action || '|' || coalesce(ae.observations, '') || '|' || ae.new_status || '|' || ae.request_payload_hash
        from public.approval_events ae where ae.request_id = sr.id and ae.idempotency_key = 'pgtap_idem_13') || '|' ||
       (select ap.id::text || '|' || ap.slot_id::text || '|' || ap.confirmation_code || '|' || ap.confirmed_at::text
        from public.appointments ap where ap.request_id = sr.id and ap.status = 'confirmed') || '|' ||
       (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee1-1111-4111-8111-111111111064')
from public.service_requests sr where sr.id = 'f1111111-1111-4111-8111-111111111064';
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-5555-4555-8555-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"approve","observations":"Cita autorizada","correlation_id":"pgtap_corr_30","idempotency_key":"pgtap_idem_13"}'::jsonb)#>>'{error,code}',
  'IDEMPOTENCY_CONFLICT',
  'Misma clave usada por otro asesor devuelve 409 IDEMPOTENCY_CONFLICT'
);
reset role;
select is(
  (select sr.status || '|' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id) || '|' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id and (ae.idempotency_key is null or ae.idempotency_key <> 'pgtap_idem_13')) || '|' ||
          (select ae.actor_user_id::text || '|' || ae.action || '|' || coalesce(ae.observations, '') || '|' || ae.new_status || '|' || ae.request_payload_hash
           from public.approval_events ae where ae.request_id = sr.id and ae.idempotency_key = 'pgtap_idem_13') || '|' ||
          (select ap.id::text || '|' || ap.slot_id::text || '|' || ap.confirmation_code || '|' || ap.confirmed_at::text
           from public.appointments ap where ap.request_id = sr.id and ap.status = 'confirmed') || '|' ||
          (select s.reserved_count::text from public.availability_slots s where s.id = 'eeeeeee1-1111-4111-8111-111111111064')
   from public.service_requests sr where sr.id = 'f1111111-1111-4111-8111-111111111064'),
  (select val from pg_temp.snap_check where tag = 'cross_advisor_replay'),
  'Invariante post-error replay entre asesores: solicitud, eventos, cita y slot exactamente iguales'
);

-- 24. Ciclo request_more_info -> awaiting_customer_info -> resume_after_info -> pending_approval (sin cita)
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  (select (public.process_advisor_decision('{"request_id":"fccccccc-1111-4111-8111-111111111064","action":"request_more_info","observations":"Confirmar si requiere servicio de frenos adicional","correlation_id":"pgtap_corr_31","idempotency_key":"pgtap_idem_31"}'::jsonb)#>>'{data,internal_status}') || '->' ||
          (public.process_advisor_decision('{"request_id":"fccccccc-1111-4111-8111-111111111064","action":"resume_after_info","observations":"Cliente confirmó solo mantenimiento preventivo 20k","correlation_id":"pgtap_corr_32","idempotency_key":"pgtap_idem_32"}'::jsonb)#>>'{data,internal_status}')),
  'awaiting_customer_info->pending_approval',
  'resume_after_info reanuda awaiting_customer_info hacia pending_approval sin crear cita'
);

-- 25. reject desde confirmed (fbbb... y f111...) bloqueado en V2 -> 409 TERMINAL_STATE
select is(
  public.process_advisor_decision('{"request_id":"fbbbbbbb-1111-4111-8111-111111111064","action":"reject","observations":"Intento de rechazo en terminal","correlation_id":"pgtap_corr_33","idempotency_key":"pgtap_idem_33"}'::jsonb)#>>'{error,code}',
  'TERMINAL_STATE',
  'reject desde confirmed devuelve 409 TERMINAL_STATE'
);
select is(
  public.process_advisor_decision('{"request_id":"f1111111-1111-4111-8111-111111111064","action":"reject","observations":"Intento de rechazo con cita activa","correlation_id":"pgtap_corr_34","idempotency_key":"pgtap_idem_34"}'::jsonb)#>>'{error,code}',
  'TERMINAL_STATE',
  'reject desde confirmed con cita activa devuelve 409 TERMINAL_STATE'
);

-- 26. Verificaciones de efectos en BD tras errores restantes
reset role;
select is(
  (select sr.status || ':' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id and ae.action = 'resume_after_info' and ae.idempotency_key = 'pgtap_idem_29')
   from public.service_requests sr where sr.id = 'fccccccc-1111-4111-8111-111111111064'),
  'pending_approval:0',
  'Post-error fccc: OBSERVATIONS_REQUIRED en resume_after_info no altera estado ni crea evento'
);

-- 27. resume_after_info en solicitud corrective + is_safety_critical=true -> pending_parts_verification sin cerrar alerta ni crear cita
set local role authenticated;
select set_config('request.jwt.claim.sub', 'aaaaaaaa-1111-4111-8111-111111111064', true);
select is(
  public.process_advisor_decision('{"request_id":"fddddddd-1111-4111-8111-111111111064","action":"resume_after_info","observations":"Cliente confirmó fuga activa en línea de freno","correlation_id":"pgtap_corr_35","idempotency_key":"pgtap_idem_35"}'::jsonb)#>>'{data,internal_status}',
  'pending_parts_verification',
  'resume_after_info en correctiva crítica transiciona a pending_parts_verification'
);
select is(
  (select sr.status || ':' || sr.is_safety_critical::text || ':' ||
          (select count(*)::text from public.appointments ap where ap.request_id = sr.id) || ':' ||
          (select count(*)::text from public.approval_events ae where ae.request_id = sr.id and ae.previous_status = 'awaiting_customer_info' and ae.new_status = 'pending_parts_verification')
   from public.service_requests sr where sr.id = 'fddddddd-1111-4111-8111-111111111064'),
  'pending_parts_verification:true:0:1',
  'resume_after_info conserva is_safety_critical=true, 0 citas y audita transición'
);

select * from finish();

rollback;
