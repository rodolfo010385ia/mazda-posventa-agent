-- Suite pgTAP para migración 013: Aprobación humana, outbox y confirmación única V2 (AREA 8.7.57).
-- Ejecutar exclusivamente en entorno aislado /tmp/mazda-approval-v2-supabase.

begin;

create extension if not exists pgtap;

select plan(110);

-- ============================================================================
-- 1. Fixtures deterministas y reversibles
-- ============================================================================
do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
  v_user_064   uuid := '11111111-1111-4111-8111-111111111064';
  v_user_065   uuid := '22222222-2222-4222-8222-222222222065';
  v_srv_prev   uuid;
  v_slot_1     uuid := 'cccc1111-1111-4111-8111-111111111001';
  v_slot_2     uuid := 'cccc1111-1111-4111-8111-111111111002';
  v_slot_065   uuid := 'cccc1111-1111-4111-8111-111111111003';
  v_cust_hist  uuid := 'cccc2222-2222-4222-8222-222222222001';
  v_veh_hist   uuid := 'cccc3333-3333-4333-8333-333333333001';
  v_req_hist   uuid := 'cccc4444-4444-4444-8444-444444444001';
begin
  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_dealer_065 from public.dealers where code = 'SYN-065';
  select id into v_srv_prev from public.services where code = 'SRV-PREV-10K';

  insert into auth.users (id, email, aud, role, created_at, updated_at)
  values
    (v_user_064, 'pgtap.v2.064@example.invalid', 'authenticated', 'authenticated', now(), now()),
    (v_user_065, 'pgtap.v2.065@example.invalid', 'authenticated', 'authenticated', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_user_064, v_dealer_064, 'advisor', 'Asesor V2 064', true),
    (v_user_065, v_dealer_065, 'advisor', 'Asesor V2 065', true)
  on conflict (user_id) do update
    set dealer_id = excluded.dealer_id, role = excluded.role, is_active = excluded.is_active;

  insert into public.availability_slots (id, dealer_id, service_type, service_id, starts_at, ends_at, capacity, reserved_count, held_count, is_active)
  values
    (v_slot_1,   v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-05-10 10:00:00-06', timestamptz '2027-05-10 11:00:00-06', 1, 0, 0, true),
    (v_slot_2,   v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-05-10 11:00:00-06', timestamptz '2027-05-10 12:00:00-06', 1, 0, 0, true),
    (v_slot_065, v_dealer_065, 'preventive', v_srv_prev, timestamptz '2027-05-10 10:00:00-06', timestamptz '2027-05-10 11:00:00-06', 1, 0, 0, true);

  -- Registro histórico sin service_id ni campos V2 en approval_events (compatibilidad)
  insert into public.customers (id, first_name, last_name, email, phone)
  values (v_cust_hist, 'Hist', 'Legacy', 'hist.v2@example.invalid', '+524420007701');
  insert into public.vehicles (id, customer_id, make, model, model_year, plate_demo)
  values (v_veh_hist, v_cust_hist, 'Mazda', 'Mazda3', 2022, 'HIST22');
  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values (v_req_hist, 'REQ-HIST-V2', v_cust_hist, v_veh_hist, v_dealer_064, 'preventive', 'pending_approval', 'web');
  insert into public.appointments (id, request_id, slot_id, dealer_id, status, confirmation_code, confirmed_at)
  values (gen_random_uuid(), v_req_hist, v_slot_065, v_dealer_065, 'confirmed', 'CONF-HIST-V2', now());
  update public.service_requests set status = 'confirmed' where id = v_req_hist;
  insert into public.approval_events (request_id, actor_user_id, actor_type, action, previous_status, new_status, observations)
  values (v_req_hist, null, 'system', 'preventive_auto_confirm', 'draft', 'confirmed', 'Histórico compatible');
end;
$$;

-- ============================================================================
-- 2. Esquema, columnas, tablas e índices (5 aserciones)
-- ============================================================================
select has_column('public', 'service_requests', 'service_id', 'service_requests tiene columna service_id');
select has_column('public', 'approval_events', 'hold_id', 'approval_events tiene columna hold_id');
select has_column('public', 'approval_events', 'valid_until', 'approval_events tiene columna valid_until');
select has_column('public', 'approval_events', 'consumed_appointment_id', 'approval_events tiene columna consumed_appointment_id');
select has_table('public', 'booking_continuation_outbox', 'Tabla dedicada booking_continuation_outbox existe');

-- ============================================================================
-- 3. Flujo draft -> hold -> rechazo con liberación de hold (8 aserciones)
-- ============================================================================
select is(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-draft-rej-01',
    'correlation_id', 'corr-draft-rej-01',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Laura', 'phone', '+524420007702'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 10000)
  ))->>'status'),
  'draft',
  'create_draft_service_request crea solicitud en estado draft'
);

-- Hold en slot_2 de SYN-064 ligado al draft recién creado -> avanza a pending_approval
select ok(
  public.create_slot_hold(
    'cccc1111-1111-4111-8111-111111111002',
    'web',
    'HOLD-V2-REJ-01',
    (select id from public.services where code = 'SRV-PREV-10K'),
    (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
    15
  ) is not null,
  'create_slot_hold vincula el draft a slot_2'
);

select is(
  (select status from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
  'pending_approval',
  'create_slot_hold transiciona draft preventivo a pending_approval'
);

-- Replay de hold_token con distinto slot debe fallar (23505)
select throws_ok(
  $$select public.create_slot_hold(
      'cccc1111-1111-4111-8111-111111111001',
      'web',
      'HOLD-V2-REJ-01',
      (select id from public.services where code = 'SRV-PREV-10K'),
      (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
      15
    )$$,
  '23505',
  null,
  'create_slot_hold rechaza reutilizar hold_token con distinto slot_id'
);

-- Ejecutar decisiones con actor_user_id bajo rol service_role (como n8n/FastAPI)
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);

-- Rechazo sin observaciones -> 422 OBSERVATIONS_REQUIRED
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'reject',
    'idempotency_key', 'idem-dec-rej-empty'
  ))->>'http_status')::int,
  422,
  'process_advisor_decision rechaza action=reject sin observaciones (422)'
);

-- Rechazo válido con observaciones libera hold atómicamente y no crea outbox
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'reject',
    'observations', 'Capacidad de taller reasignada',
    'idempotency_key', 'idem-dec-rej-ok'
  ))->'data'->>'internal_status'),
  'rejected',
  'process_advisor_decision registra reject con observaciones'
);

select set_config('request.jwt.claim.role', '', true);
reset role;

select is(
  (select row(status, (select held_count from public.availability_slots where id = 'cccc1111-1111-4111-8111-111111111002'))::text
   from public.slot_holds where hold_token = 'HOLD-V2-REJ-01'),
  '(released,0)',
  'Rechazo libera slot_holds a released y decrementa held_count a 0'
);

select is(
  (select count(*)::int from public.booking_continuation_outbox
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01')),
  0,
  'Rechazo no genera eventos en booking_continuation_outbox'
);

-- ============================================================================
-- 4. Flujo completo draft -> hold -> authorize -> outbox -> confirm (13 aserciones)
-- ============================================================================
select ok(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-draft-ok-01',
    'correlation_id', 'corr-draft-ok-01',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Carlos', 'phone', '+524420007703'),
    'vehicle', jsonb_build_object('model', 'CX-5', 'model_year', 2025, 'odometer_km', 5000)
  ))->>'ok')::boolean,
  'Segundo borrador creado para flujo completo de aprobación y confirmación'
);

select ok(
  public.create_slot_hold(
    'cccc1111-1111-4111-8111-111111111001',
    'web',
    'HOLD-V2-OK-01',
    (select id from public.services where code = 'SRV-PREV-10K'),
    (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
    15
  ) is not null,
  'Hold HOLD-V2-OK-01 creado sobre slot_1'
);

-- Simular sesión authenticated del asesor SYN-064 para probar camino JWT
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111064', true);
select set_config('request.jwt.claims', '{"sub":"11111111-1111-4111-8111-111111111064","role":"authenticated"}', true);

-- Asesor 064 intentando aprobar en sucursal SYN-064 -> éxito sin crear cita directa
select is(
  (select row((r->'data'->>'internal_status'), (r->'data'->>'appointment_confirmed'))::text
   from (select public.process_advisor_decision(jsonb_build_object(
     'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
     'action', 'authorize',
     'expected_status', 'pending_approval',
     'observations', 'Aprobado para booking',
     'idempotency_key', 'idem-auth-ok-01'
   )) as r) s),
  '(pending_approval,false)',
  'authorize deja solicitud en pending_approval y appointment_confirmed=false'
);

-- Replay idempotente de la misma decisión -> idempotent_replay=true
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
    'action', 'authorize',
    'expected_status', 'pending_approval',
    'observations', 'Aprobado para booking',
    'idempotency_key', 'idem-auth-ok-01'
  ))->>'idempotent_replay')::boolean,
  true,
  'Replay idempotente de process_advisor_decision devuelve idempotent_replay=true'
);

reset role;

select is(
  (select count(*)::int from public.appointments
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
  0,
  'Tras authorize existen 0 citas en appointments (sin doble autoridad)'
);

select is(
  (select count(*)::int from public.booking_continuation_outbox
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')
     and status = 'pending'),
  1,
  'Tras authorize existe exactamente 1 evento pending en booking_continuation_outbox'
);

-- Claim en outbox -> status = processing, attempt_count = 1
select is(
  (select row(status, attempt_count)::text
   from public.claim_booking_continuation(5, 60)
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
  '(processing,1)',
  'claim_booking_continuation reclama evento a processing con attempt_count=1'
);

-- Simular fallo HTTP con claim_token válido y verificar backoff retry_pending + sanitización
select is(
  (select status from public.record_booking_continuation_result(
    (select id from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
    false,
    null,
    'UPSTREAM_503',
    'RAW_SECRET_TOKEN_12345_NO_DEBE_GUARDARSE',
    (select claim_token from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'))
  )),
  'retry_pending',
  'record_booking_continuation_result pasa a retry_pending tras fallo transitorio'
);

select is(
  (select position('RAW_SECRET_TOKEN' in last_error_message_sanitized) from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
  0,
  'last_error_message_sanitized no persiste texto crudo externo'
);

-- Simular lease vencido en processing y verificar recuperación por claim_booking_continuation
update public.booking_continuation_outbox
set status = 'processing',
    processing_expires_at = now() - interval '5 seconds'
where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01');

select is(
  (select attempt_count
   from public.claim_booking_continuation(5, 60)
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
  2,
  'claim_booking_continuation recupera evento con lease vencido (attempt_count=2)'
);

-- Confirmación única transaccional via confirm_appointment_from_slot (código server-side)
select is(
  (select row((r->>'status'), (r->>'idempotent_replay'), ((r->>'confirmation_code') like 'CONF-SYN064-%'))::text
   from (select public.confirm_appointment_from_slot(
     (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
     (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01') and action = 'authorize'),
     'HOLD-V2-OK-01',
     'booking-idem-01'
   ) as r) s),
  '(confirmed,false,t)',
  'confirm_appointment_from_slot confirma cita y genera confirmation_code en servidor'
);

select is(
  (select row(reserved_count, held_count)::text from public.availability_slots where id = 'cccc1111-1111-4111-8111-111111111001'),
  '(1,0)',
  'Slot queda con reserved_count=1 y held_count=0 tras confirmación'
);

-- Replay de confirm_appointment_from_slot devuelve la misma cita y mismo código
select is(
  (select row((r->>'idempotent_replay'), (r->>'confirmation_code'))::text
   from (select public.confirm_appointment_from_slot(
     (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
     (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01') and action = 'authorize'),
     'HOLD-V2-OK-01',
     'booking-idem-01'
   ) as r) s),
  '(true,' || (select confirmation_code from public.appointments where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')) || ')',
  'Replay de confirm_appointment_from_slot devuelve idempotent_replay=true y el mismo código'
);

-- Registrar éxito en outbox con claim_token válido
select is(
  (select status from public.record_booking_continuation_result(
    (select id from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
    true,
    (select id from public.appointments where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
    null,
    null,
    (select claim_token from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'))
  )),
  'processed',
  'record_booking_continuation_result marca processed con appointment_id'
);

-- ============================================================================
-- 5. Expiración de aprobación (valid_until vencido) y agotamiento outbox (3 aserciones)
-- ============================================================================
do $$
declare
  v_req_exp uuid;
  v_ev_exp uuid;
begin
  v_req_exp := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-draft-exp-01',
    'correlation_id', 'corr-draft-exp-01',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Elena', 'phone', '+524420007704'),
    'vehicle', jsonb_build_object('model', 'Mazda2', 'model_year', 2023, 'odometer_km', 15000)
  ))->>'request_id')::uuid;

  perform public.create_slot_hold(
    'cccc1111-1111-4111-8111-111111111002',
    'web',
    'HOLD-V2-EXP-01',
    (select id from public.services where code = 'SRV-PREV-10K'),
    v_req_exp,
    30
  );

  set local role service_role;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  v_ev_exp := (public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_exp,
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Aprobación que vencerá',
    'idempotency_key', 'idem-auth-exp-01'
  ))->'data'->>'decision_event_id')::uuid;
  perform set_config('request.jwt.claim.role', '', true);
  reset role;

  -- Simular vencimiento de valid_until mientras el hold sigue activo
  update public.approval_events set valid_until = now() - interval '1 minute' where id = v_ev_exp;
  -- Simular agotamiento hasta max_attempts (attempt_count = 5 antes del último claim -> 6)
  update public.booking_continuation_outbox set attempt_count = 5 where approval_event_id = v_ev_exp;
  perform public.claim_booking_continuation(5, 60);
end;
$$;

select throws_ok(
  $$select public.confirm_appointment_from_slot(
      (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
      (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01') and action = 'authorize'),
      'HOLD-V2-EXP-01',
      'booking-idem-exp'
    )$$,
  'P0001',
  null,
  'confirm_appointment_from_slot rechaza aprobación con valid_until vencido aunque el hold siga activo'
);

select is(
  (select status from public.record_booking_continuation_result(
    (select id from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')),
    false,
    null,
    'APPROVAL_EXPIRED',
    'Aprobación expirada',
    (select claim_token from public.booking_continuation_outbox where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'))
  )),
  'failed',
  'Outbox pasa a failed al alcanzar max_attempts sin eliminar el registro'
);

select is(
  (select count(*)::int from public.appointments
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')),
  0,
  'Aprobación vencida no crea ninguna cita'
);

-- ============================================================================
-- 5B. Contratos negativos adicionales (5 aserciones)
-- ============================================================================
-- Reutilizar approval_event ya consumido en otra solicitud falla
select throws_ok(
  $$select public.confirm_appointment_from_slot(
      (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
      (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01') and action = 'authorize'),
      'HOLD-V2-EXP-01',
      'booking-idem-reuse-approval'
    )$$,
  'P0001',
  null,
  'confirm_appointment_from_slot rechaza reutilizar approval_event ya consumido'
);

-- Hold en estado released es rechazado por confirm_appointment_from_slot
select throws_ok(
  $$select public.confirm_appointment_from_slot(
      (select id from public.service_requests where idempotency_key = 'idem-draft-rej-01'),
      (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01') and action = 'authorize'),
      'HOLD-V2-REJ-01',
      'booking-idem-released-hold'
    )$$,
  'P0001',
  null,
  'confirm_appointment_from_slot rechaza hold en estado released'
);

-- Hold expirado (expires_at < now()) es rechazado por confirm_appointment_from_slot
update public.slot_holds
set created_at = now() - interval '20 minutes',
    expires_at = now() - interval '1 minute'
where hold_token = 'HOLD-V2-EXP-01';

select throws_ok(
  $$select public.confirm_appointment_from_slot(
      (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
      (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01') and action = 'authorize'),
      'HOLD-V2-EXP-01',
      'booking-idem-expired-hold'
    )$$,
  'P0001',
  null,
  'confirm_appointment_from_slot rechaza hold expirado'
);

-- Asesor de otra sucursal (SYN-065) recibe 403 DEALER_MISMATCH
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    'actor_user_id', '22222222-2222-4222-8222-222222222065',
    'action', 'reject',
    'observations', 'Intento cruce de sucursal',
    'idempotency_key', 'idem-dec-mismatch-01'
  ))->'error'->>'code'),
  'DEALER_MISMATCH',
  'process_advisor_decision rechaza asesor de otra sucursal con DEALER_MISMATCH'
);

-- Solicitud con is_safety_critical exige rol admin para authorize
select set_config('request.jwt.claim.role', '', true);
reset role;
update public.service_requests
set is_safety_critical = true
where idempotency_key = 'idem-draft-exp-01';
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);

select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Intento sin rol admin en safety_alert',
    'idempotency_key', 'idem-dec-safety-01'
  ))->'error'->>'code'),
  'ADMIN_REQUIRED_FOR_SAFETY_ALERT',
  'process_advisor_decision exige admin cuando safety_alert=true'
);
select set_config('request.jwt.claim.role', '', true);
reset role;

-- ============================================================================
-- 5C. Estabilización integral V2: claim_token, último intento, reautorización,
--     idempotencia de booking, 007/trigger, consentimiento y purga (11 aserciones)
-- ============================================================================
-- create_slot_hold rechaza p_request_id = NULL
select throws_ok(
  $$select public.create_slot_hold(
      'cccc1111-1111-4111-8111-111111111002',
      'web',
      'HOLD-NULL-REQ',
      (select id from public.services where code = 'SRV-PREV-10K'),
      null,
      15
    )$$,
  '22023',
  null,
  'create_slot_hold exige request_id obligatorio (22023)'
);

-- Consentimiento válido persiste timestamp de servidor y versión
select ok(
  (select privacy_notice_accepted_at is not null and privacy_notice_version = 'v2.5-syn'
   from public.customers where phone = '+524420007703'),
  'create_draft_service_request persiste privacy_notice_accepted_at y privacy_notice_version'
);

-- RPC 007 create_service_request no marca preventivas como confirmed sin cita
select ok(
  (select (r->>'http_status')::int = 201 and (r#>>'{data,internal_status}') <> 'confirmed'
   from (select public.create_service_request(jsonb_build_object(
     'idempotency_key', 'idem-007-no-confirm',
     'correlation_id', 'corr-007-no-confirm',
     'dealer_code', 'SYN-064',
     'service_type', 'preventive',
     'is_primary_contact', true,
     'channel', 'web',
     'message', 'Prueba 007 sin auto-confirm',
     'customer', jsonb_build_object('first_name', 'Luis', 'last_name', 'Prueba', 'phone', '+524420007799', 'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn'),
     'vehicle', jsonb_build_object('make', 'Mazda', 'model', 'Mazda3', 'model_year', 2024, 'odometer_km', 10000)
   )) as r) s),
  'create_service_request (007) ya no marca preventivas como confirmed sin cita'
);

-- Trigger impide actualizar solicitud a confirmed sin cita en appointments
select throws_ok(
  $$update public.service_requests set status = 'confirmed' where idempotency_key = 'idem-draft-exp-01'$$,
  'P0001',
  null,
  'Trigger bloquea transición a confirmed sin cita válida en appointments'
);

-- Reautorización tras expiración de valid_until con nuevo hold vigente
update public.slot_holds
set status = 'released', released_at = now()
where hold_token = 'HOLD-V2-EXP-01';
update public.availability_slots set held_count = 0 where id = 'cccc1111-1111-4111-8111-111111111002';

select ok(
  public.create_slot_hold(
    'cccc1111-1111-4111-8111-111111111002',
    'web',
    'HOLD-V2-REAUTH-01',
    (select id from public.services where code = 'SRV-PREV-10K'),
    (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    15
  ) is not null,
  'Nuevo hold vigente creado para reautorización tras expiración'
);

update public.service_requests set is_safety_critical = false where idempotency_key = 'idem-draft-exp-01';

set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Reautorización v2 tras vencimiento',
    'idempotency_key', 'idem-reauth-v2-01'
  ))->'data'->>'outbox_event_id') is not null,
  true,
  'Reautorización tras expiración genera nueva versión y outbox'
);
select set_config('request.jwt.claim.role', '', true);
reset role;

-- Claim en último intento con lease vencido -> transición automática a failed en claim_booking_continuation
update public.booking_continuation_outbox
set status = 'processing',
    attempt_count = max_attempts,
    claim_token = gen_random_uuid(),
    processing_expires_at = now() - interval '10 seconds'
where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')
  and status = 'pending';

do $$ begin perform public.claim_booking_continuation(5, 60); end $$;

select is(
  (select last_error_code from public.booking_continuation_outbox
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')
     and last_error_code = 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS'
   limit 1),
  'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS',
  'Caída de worker en último intento transiciona automáticamente a failed'
);

-- Recuperación manual controlada (requeue_failed_booking_continuation) + rechazo de claim_token inválido
select is(
  (select status from public.requeue_failed_booking_continuation(
    (select id from public.booking_continuation_outbox
     where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')
       and last_error_code = 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS'
     limit 1)
  )),
  'pending',
  'requeue_failed_booking_continuation reencola evento cuando hold y aprobación siguen vigentes'
);

do $$ begin perform public.claim_booking_continuation(5, 60); end $$;

select throws_ok(
  $$select public.record_booking_continuation_result(
      (select id from public.booking_continuation_outbox
       where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')
         and status = 'processing' limit 1),
      true,
      (select id from public.appointments where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
      null,
      null,
      gen_random_uuid()
    )$$,
  'P0001',
  null,
  'record_booking_continuation_result rechaza claim_token inválido o de worker obsoleto'
);

-- Reutilizar booking_idempotency_key ('booking-idem-01') con otro contexto -> 23505
select throws_ok(
  $$select public.confirm_appointment_from_slot(
      (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
      (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01') and superseded_at is null and action = 'authorize'),
      'HOLD-V2-REAUTH-01',
      'booking-idem-01'
    )$$,
  '23505',
  null,
  'confirm_appointment_from_slot rechaza reutilizar idempotency_key con distinto contexto (23505)'
);

-- Purga de retención elimina solo terminales processed/cancelled vencidos
update public.booking_continuation_outbox
set retention_until = now() - interval '1 day'
where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')
  and status = 'processed';

select is(
  public.purge_expired_booking_outbox(),
  1,
  'purge_expired_booking_outbox elimina únicamente eventos terminales vencidos'
);

-- ============================================================================
-- 5D. Pruebas adicionales V2.3 (P0 REQ-HIST-*, N-04, N-05, H-06 hold vencido, M-06)
-- ============================================================================
-- P0: Intentar INSERT directo con REQ-HIST-FAKE y status='confirmed' sin cita -> P0001
select throws_ok(
  $$insert into public.service_requests (
      id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel
    ) values (
      gen_random_uuid(),
      'REQ-HIST-FAKE',
      'cccc2222-2222-4222-8222-222222222001',
      'cccc3333-3333-4333-8333-333333333001',
      (select id from public.dealers where code = 'SYN-064'),
      'preventive',
      'confirmed',
      'web'
    )$$,
  'P0001',
  null,
  'Trigger rechaza INSERT directo en confirmed aunque request_number use prefijo REQ-HIST-*'
);

-- P0: Intentar UPDATE cambiando request_number a REQ-HIST-FAKE y status='confirmed' sin cita -> P0001
select throws_ok(
  $$update public.service_requests
    set request_number = 'REQ-HIST-FAKE-UPD',
        status = 'confirmed'
    where idempotency_key = 'idem-draft-exp-01'$$,
  'P0001',
  null,
  'Trigger rechaza UPDATE a confirmed sin cita aunque se cambie request_number a REQ-HIST-*'
);

-- N-05: Cliente nuevo sin consentimiento es rechazado (22023)
select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-n05-no-consent',
    'correlation_id', 'corr-n05-no-consent',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'customer', jsonb_build_object('first_name', 'SinConsent', 'phone', '+524420007787'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 8000)
  ))$$,
  '22023',
  null,
  'N-05: create_draft_service_request rechaza cliente nuevo sin consentimiento'
);

-- N-05: Timestamp arbitrario sin privacy_notice_accepted=true + versión es rechazado (22023)
select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-n05-arb-ts',
    'correlation_id', 'corr-n05-arb-ts',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted_at', '2026-01-01T00:00:00Z',
    'customer', jsonb_build_object('first_name', 'NoConsent', 'phone', '+524420007788'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 8000)
  ))$$,
  '22023',
  null,
  'N-05: create_draft_service_request rechaza timestamp arbitrario sin aceptación y versión'
);

-- N-05: Versión vacía o nula es rechazada (22023)
select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-n05-empty-ver',
    'correlation_id', 'corr-n05-empty-ver',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', '   ',
    'customer', jsonb_build_object('first_name', 'EmptyVer', 'phone', '+524420007788'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 8000)
  ))$$,
  '22023',
  null,
  'N-05: create_draft_service_request rechaza privacy_notice_version vacío o nulo'
);

-- N-05: Cliente existente sin consentimiento es rechazado si no acepta, y actualizado si acepta explícitamente
insert into public.customers (id, first_name, last_name, phone, privacy_notice_accepted_at, privacy_notice_version)
values ('cccc2222-2222-4222-8222-222222222099', 'Existente', 'SinConsent', '+524420007790', null, null);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-n05-existing-no',
    'correlation_id', 'corr-n05-existing-no',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'customer', jsonb_build_object('first_name', 'Existente', 'phone', '+524420007790'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 8000)
  ))$$,
  '22023',
  null,
  'N-05: cliente existente sin consentimiento es rechazado si no acepta explícitamente'
);

select ok(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-n05-existing-yes',
    'correlation_id', 'corr-n05-existing-yes',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'privacy_notice_accepted_at', '2020-01-01T00:00:00Z',
    'customer', jsonb_build_object('first_name', 'Existente', 'phone', '+524420007790'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 8000)
  ))->>'ok')::boolean,
  'N-05: cliente existente con aceptación explícita crea solicitud'
);

select ok(
  (select privacy_notice_accepted_at > timestamptz '2026-01-01T00:00:00Z' and privacy_notice_version = 'v2.5-syn'
   from public.customers where id = 'cccc2222-2222-4222-8222-222222222099'),
  'N-05: cliente existente actualiza consentimiento con timestamp de servidor y versión'
);

-- N-04: Recuperación idempotente de confirmación ya consumida usando otra clave pero mismo contexto aprobado
select is(
  (public.confirm_appointment_from_slot(
    (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01'),
    (select id from public.approval_events where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01') and action = 'authorize'),
    'HOLD-V2-OK-01',
    'booking-idem-recovery-other-key'
  )->>'idempotent_replay')::boolean,
  true,
  'N-04: confirm_appointment_from_slot recupera cita existente ante replay de recuperación con mismo contexto'
);

-- H-06: Reautorización rechazada si el hold también expiró (nunca revive hold vencido)
update public.approval_events
set valid_until = now() - interval '2 minutes'
where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01')
  and superseded_at is null;

update public.slot_holds
set created_at = now() - interval '20 minutes',
    expires_at = now() - interval '1 minute'
where hold_token = 'HOLD-V2-REAUTH-01';

set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Intento reautorizar con hold expirado',
    'idempotency_key', 'idem-reauth-expired-hold'
  ))->'error'->>'code'),
  'HOLD_REQUIRED_OR_EXPIRED',
  'H-06: Reautorización rechaza hold vencido con HOLD_REQUIRED_OR_EXPIRED sin revivirlo'
);

-- M-06: Rechazar solicitud con outbox pendiente/processing cancela la outbox
select is(
  (public.process_advisor_decision(jsonb_build_object(
    'request_id', (select id from public.service_requests where idempotency_key = 'idem-draft-exp-01'),
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'reject',
    'observations', 'Rechazo cancela outbox pendiente',
    'idempotency_key', 'idem-rej-cancel-outbox'
  ))->'data'->>'internal_status'),
  'rejected',
  'M-06: reject sobre solicitud con outbox activa transiciona a rejected y cancela outbox'
);
select set_config('request.jwt.claim.role', '', true);
reset role;

-- ============================================================================
-- 6. Seguridad, RLS y mínimo privilegio (5 aserciones)
-- ============================================================================
set local role anon;
select throws_ok('select * from public.booking_continuation_outbox', '42501', null, 'anon no tiene SELECT en booking_continuation_outbox');
select throws_ok($$select public.create_draft_service_request('{}'::jsonb)$$, '42501', null, 'anon no tiene EXECUTE en create_draft_service_request');

reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222065', true);
select set_config('request.jwt.claims', '{"sub":"22222222-2222-4222-8222-222222222065","role":"authenticated"}', true);

select is(
  (select count(*)::int from public.booking_continuation_outbox
   where request_id = (select id from public.service_requests where idempotency_key = 'idem-draft-ok-01')),
  0,
  'Asesor SYN-065 no ve eventos de outbox de SYN-064 (RLS)'
);

select throws_ok(
  $$select public.confirm_appointment_from_slot(gen_random_uuid(), gen_random_uuid(), 'T', 'K')$$,
  '42501',
  null,
  'authenticated no tiene EXECUTE en confirm_appointment_from_slot (solo service_role)'
);

select throws_ok(
  $$select public.claim_booking_continuation(5, 60)$$,
  '42501',
  null,
  'authenticated no tiene EXECUTE en claim_booking_continuation (solo service_role)'
);

reset role;

-- ============================================================================
-- 6B. P0: Privilegios efectivos de service_role (sin DML directo en tablas críticas, 7 aserciones)
-- ============================================================================
set local role service_role;

select throws_ok(
  $$insert into public.appointments (id, request_id, slot_id, status, confirmation_code)
    values (gen_random_uuid(), 'cccc4444-4444-4444-8444-444444444001', 'cccc1111-1111-4111-8111-111111111001', 'confirmed', 'CONF-BYPASS-01')$$,
  '42501', null, 'P0: service_role no puede insertar directamente en appointments'
);
select throws_ok(
  $$update public.appointments set status = 'confirmed' where confirmation_code = 'CONF-HIST-V2'$$,
  '42501', null, 'P0: service_role no puede actualizar directamente appointments'
);
select throws_ok(
  $$update public.service_requests set status = 'confirmed' where idempotency_key = 'idem-draft-ok-01'$$,
  '42501', null, 'P0: service_role no puede actualizar directamente service_requests'
);
select throws_ok(
  $$update public.approval_events set consumed_at = now() where request_id = 'cccc4444-4444-4444-8444-444444444001'$$,
  '42501', null, 'P0: service_role no puede modificar directamente approval_events'
);
select throws_ok(
  $$update public.booking_continuation_outbox set status = 'processed'$$,
  '42501', null, 'P0: service_role no puede manipular directamente booking_continuation_outbox'
);
select throws_ok(
  $$update public.slot_holds set status = 'converted'$$,
  '42501', null, 'P0: service_role no puede modificar directamente slot_holds'
);
select throws_ok(
  $$update public.availability_slots set reserved_count = 1$$,
  '42501', null, 'P0: service_role no puede modificar directamente availability_slots'
);

-- ============================================================================
-- 6C. V2.5: DML directo en vehicles, catálogo privacy_notice_versions y trigger EXECUTE (10 aserciones)
-- ============================================================================
select throws_ok(
  $$insert into public.vehicles (customer_id, make, model, model_year)
    values ('cccc2222-2222-4222-8222-222222222001', 'Mazda', 'Mazda3', 2024)$$,
  '42501', null, 'Obs. 2: service_role no puede insertar directamente en vehicles'
);
select throws_ok(
  $$update public.vehicles set model = 'CX-90' where id = 'cccc3333-3333-4333-8333-333333333001'$$,
  '42501', null, 'Obs. 2: service_role no puede actualizar directamente vehicles'
);
select throws_ok(
  $$delete from public.vehicles where id = 'cccc3333-3333-4333-8333-333333333001'$$,
  '42501', null, 'Obs. 2: service_role no puede eliminar directamente vehicles'
);
select throws_ok(
  $$truncate public.vehicles$$,
  '42501', null, 'Obs. 2: service_role no puede ejecutar TRUNCATE en vehicles'
);

-- Obs. 6: Trigger no invocable directamente por service_role ni sin privilegio público
select throws_ok(
  $$select public.enforce_appointment_before_request_confirm()$$,
  '42501', null, 'Obs. 6: enforce_appointment_before_request_confirm no es invocable directamente por service_role'
);

reset role;

select ok(
  not has_function_privilege('public', 'public.enforce_appointment_before_request_confirm()', 'EXECUTE'),
  'Obs. 6: PUBLIC no tiene EXECUTE sobre enforce_appointment_before_request_confirm'
);

-- Obs. 3: Catálogo de versiones vigentes (rechaza inexistente, obsoleta, inactiva y exige actualización)
select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-obs3-nonexistent',
    'correlation_id', 'corr-obs3-nonexistent',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v99.0-inexistente',
    'customer', jsonb_build_object('first_name', 'Obs3', 'phone', '+524420007791'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))$$,
  '22023', null, 'Obs. 3: rechaza privacy_notice_version inexistente'
);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-obs3-obsolete',
    'correlation_id', 'corr-obs3-obsolete',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.4-syn',
    'customer', jsonb_build_object('first_name', 'Obs3', 'phone', '+524420007791'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))$$,
  '22023', null, 'Obs. 3: rechaza privacy_notice_version obsoleta (v2.4-syn)'
);

insert into public.privacy_notice_versions (version, title, is_active, effective_from, superseded_at)
values ('v2.5-inactiva', 'Versión Inactiva', false, now() - interval '1 hour', null);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-obs3-inactive',
    'correlation_id', 'corr-obs3-inactive',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-inactiva',
    'customer', jsonb_build_object('first_name', 'Obs3', 'phone', '+524420007791'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))$$,
  '22023', null, 'Obs. 3: rechaza privacy_notice_version inactiva'
);

-- Cliente existente con versión previa v2.4-syn no puede reutilizarla; debe aceptar v2.5-syn
insert into public.customers (id, first_name, last_name, phone, privacy_notice_accepted_at, privacy_notice_version)
values ('cccc2222-2222-4222-8222-222222222098', 'Existente', 'OldVer', '+524420007792', now() - interval '10 days', 'v2.4-syn');

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-obs3-old-cust',
    'correlation_id', 'corr-obs3-old-cust',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.4-syn',
    'customer', jsonb_build_object('first_name', 'Existente', 'phone', '+524420007792'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))$$,
  '22023', null, 'Obs. 3: cliente existente con versión previa v2.4-syn es rechazado hasta aceptar v2.5-syn'
);

-- ============================================================================
-- 6D. V2.6: P1 (TRIGGER/REFERENCES/PUBLIC) y P2 (release_slot_hold -> outbox) (9 aserciones)
-- ============================================================================
-- P1: Cero TRIGGER, REFERENCES o DML directo para service_role/authenticated/anon en 10 tablas
select is(
  (select count(*)::int
   from information_schema.role_table_grants
   where table_schema = 'public'
     and grantee in ('service_role', 'authenticated', 'anon')
     and table_name in (
       'appointments', 'service_requests', 'booking_continuation_outbox', 'approval_events',
       'slot_holds', 'availability_slots', 'customers', 'vehicles',
       'vehicle_customer_relationships', 'privacy_notice_versions'
     )
     and privilege_type in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'TRIGGER', 'REFERENCES')),
  0,
  'P1: service_role/authenticated/anon tienen 0 privilegios DML, TRIGGER o REFERENCES en las 10 tablas'
);

-- P1: Cero grants accidentales a PUBLIC sobre las 10 tablas
select is(
  (select count(*)::int
   from information_schema.role_table_grants
   where table_schema = 'public'
     and grantee = 'PUBLIC'
     and table_name in (
       'appointments', 'service_requests', 'booking_continuation_outbox', 'approval_events',
       'slot_holds', 'availability_slots', 'customers', 'vehicles',
       'vehicle_customer_relationships', 'privacy_notice_versions'
     )),
  0,
  'P1: PUBLIC tiene 0 grants sobre las 10 tablas críticas'
);

-- P1: service_role conserva SELECT en las 10 tablas y puede ejecutar RPC legítima
select is(
  (select count(*)::int
   from information_schema.role_table_grants
   where table_schema = 'public'
     and grantee = 'service_role'
     and privilege_type = 'SELECT'
     and table_name in (
       'appointments', 'service_requests', 'booking_continuation_outbox', 'approval_events',
       'slot_holds', 'availability_slots', 'customers', 'vehicles',
       'vehicle_customer_relationships', 'privacy_notice_versions'
     )),
  10,
  'P1: service_role conserva SELECT en las 10 tablas auditadas'
);

set local role service_role;
select throws_ok(
  $$create trigger trg_bad_sr after insert on public.appointments
    for each row execute function supabase_functions.http_request('http://127.0.0.1:1/bad', 'POST', '{}', '{}', '1000')$$,
  '42501', null, 'P1: service_role no puede adjuntar triggers en tablas protegidas'
);

-- Continuidad legítima de RPC como service_role
select ok(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v26-sr-rpc-ok',
    'correlation_id', 'corr-v26-sr-rpc-ok',
    'dealer_code', 'SYN-064',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V26Ok', 'phone', '+524420007795'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'ok')::boolean,
  'P1: create_draft_service_request sigue operativo como service_role'
);
reset role;

-- P2: release_slot_hold con worker en lease activo cancela outbox, invalida claim_token y bloquea resultado tardío
do $$
declare
  v_req_p2 uuid;
  v_ev_p2 uuid;
  v_claim record;
begin
  select id into v_req_p2
  from public.service_requests where idempotency_key = 'idem-v26-sr-rpc-ok';

  perform public.create_slot_hold(
    'cccc1111-1111-4111-8111-111111111002',
    'web',
    'HOLD-V26-P2-01',
    (select id from public.services where code = 'SRV-PREV-10K'),
    v_req_p2,
    15
  );

  set local role service_role;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  v_ev_p2 := (public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_p2,
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Autorización P2 release vs lease',
    'idempotency_key', 'idem-v26-p2-auth'
  ))->'data'->>'decision_event_id')::uuid;
  perform set_config('request.jwt.claim.role', '', true);
  reset role;

  select * into v_claim from public.claim_booking_continuation(10, 60) where request_id = v_req_p2 limit 1;
  perform set_config('pgtap.v26_outbox_id', v_claim.id::text, true);
  perform set_config('pgtap.v26_claim_token', v_claim.claim_token::text, true);
  perform set_config('pgtap.v26_ev_id', v_ev_p2::text, true);
  perform set_config('pgtap.v26_req_id', v_req_p2::text, true);
end $$;

select is(
  public.release_slot_hold('HOLD-V26-P2-01'),
  true,
  'P2: release_slot_hold libera hold con continuación reclamada'
);

select is(
  (select status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(last_error_code, '')
   from public.booking_continuation_outbox
   where id = current_setting('pgtap.v26_outbox_id')::uuid),
  'cancelled|NULL|HOLD_RELEASED',
  'P2: release_slot_hold transiciona outbox a cancelled e invalida claim_token'
);

select throws_ok(
  $$select public.record_booking_continuation_result(
      current_setting('pgtap.v26_outbox_id')::uuid,
      false,
      null,
      'UPSTREAM_503',
      'Fallo tardío',
      current_setting('pgtap.v26_claim_token')::uuid
    )$$,
  'P0001', null, 'P2: resultado tardío de worker con lease previo es rechazado sin reactivar outbox cancelada'
);

select throws_ok(
  $$select public.confirm_appointment_from_slot(
      current_setting('pgtap.v26_req_id')::uuid,
      current_setting('pgtap.v26_ev_id')::uuid,
      'HOLD-V26-P2-01',
      'idem-v26-p2-late-confirm'
    )$$,
  'P0001', null, 'P2: confirm_appointment_from_slot rechaza confirmación tras liberación/cancelación de outbox'
);

-- ============================================================================
-- 6E. V2.7: P1-01 (no reactivación), P1-02 (expiración -> outbox cancelled en
--     Camino A y Camino B) y privilegios de funciones internas (21 aserciones)
-- ============================================================================
select ok(
  not has_function_privilege('public', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
  and not has_function_privilege('anon', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
  and not has_function_privilege('authenticated', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
  and not has_function_privilege('service_role', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE'),
  'V2.7: _cancel_booking_outbox_for_holds no es invocable directamente por ningún rol de aplicación'
);

select is(
  (select count(*)::int
   from pg_proc p
   join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public'
     and p.proname in (
       '_cancel_booking_outbox_for_holds',
       'expire_stale_slot_holds',
       'create_slot_hold',
       'release_slot_hold',
       'process_advisor_decision',
       'confirm_appointment_from_slot',
       'claim_booking_continuation',
       'record_booking_continuation_result',
       'requeue_failed_booking_continuation'
     )
     and (not p.prosecdef or coalesce(array_to_string(p.proconfig, ','), '') not like '%search_path=%')),
  0,
  'V2.7: todas las RPCs críticas son SECURITY DEFINER con search_path fijo'
);

-- Preparar fixtures para Camino A: 3 holds vencidos (pending, retry_pending, processing)
-- + 2 holds legítimamente confirmados (uno ya processed y otro aún processing en outbox)
do $$
declare
  v_dealer_064 uuid;
  v_srv_prev   uuid;
  v_slot_a1    uuid := 'dddd1111-1111-4111-8111-111111111001';
  v_slot_a2    uuid := 'dddd1111-1111-4111-8111-111111111002';
  v_slot_a3    uuid := 'dddd1111-1111-4111-8111-111111111003';
  v_slot_ok1   uuid := 'dddd1111-1111-4111-8111-111111111004';
  v_slot_ok2   uuid := 'dddd1111-1111-4111-8111-111111111005';
  v_slot_camb  uuid := 'dddd1111-1111-4111-8111-111111111006';
  v_req_pend   uuid;
  v_req_retry  uuid;
  v_req_proc   uuid;
  v_req_ok1    uuid;
  v_req_ok2    uuid;
  v_ev_ok1     uuid;
  v_ev_ok2     uuid;
  v_ev_proc    uuid;
  v_out_pend   uuid;
  v_out_retry  uuid;
  v_out_proc   uuid;
  v_out_ok1    uuid;
  v_out_ok2    uuid;
  v_claim      record;
  v_appt_ok1   uuid;
  v_appt_ok2   uuid;
begin
  select id into v_dealer_064 from public.dealers where code = 'SYN-064';
  select id into v_srv_prev from public.services where code = 'SRV-PREV-10K';

  insert into public.availability_slots (id, dealer_id, service_type, service_id, starts_at, ends_at, capacity, reserved_count, held_count, is_active)
  values
    (v_slot_a1,   v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 09:00:00-06', timestamptz '2027-06-10 10:00:00-06', 1, 0, 0, true),
    (v_slot_a2,   v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 10:00:00-06', timestamptz '2027-06-10 11:00:00-06', 1, 0, 0, true),
    (v_slot_a3,   v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 11:00:00-06', timestamptz '2027-06-10 12:00:00-06', 1, 0, 0, true),
    (v_slot_ok1,  v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 12:00:00-06', timestamptz '2027-06-10 13:00:00-06', 1, 0, 0, true),
    (v_slot_ok2,  v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 13:00:00-06', timestamptz '2027-06-10 14:00:00-06', 1, 0, 0, true),
    (v_slot_camb, v_dealer_064, 'preventive', v_srv_prev, timestamptz '2027-06-10 14:00:00-06', timestamptz '2027-06-10 15:00:00-06', 1, 0, 0, true);

  v_req_pend := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-pend', 'correlation_id', 'corr-v27-pend',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V27Pend', 'phone', '+524420007801'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;
  v_req_retry := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-retry', 'correlation_id', 'corr-v27-retry',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V27Retry', 'phone', '+524420007802'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;
  v_req_proc := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-proc', 'correlation_id', 'corr-v27-proc',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V27Proc', 'phone', '+524420007803'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;
  v_req_ok1 := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-ok1', 'correlation_id', 'corr-v27-ok1',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V27Ok1', 'phone', '+524420007804'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;
  v_req_ok2 := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-ok2', 'correlation_id', 'corr-v27-ok2',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'V27Ok2', 'phone', '+524420007805'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;

  perform public.create_slot_hold(v_slot_a1,  'web', 'HOLD-V27-PEND',  v_srv_prev, v_req_pend,  15);
  perform public.create_slot_hold(v_slot_a2,  'web', 'HOLD-V27-RETRY', v_srv_prev, v_req_retry, 15);
  perform public.create_slot_hold(v_slot_a3,  'web', 'HOLD-V27-PROC',  v_srv_prev, v_req_proc,  15);
  perform public.create_slot_hold(v_slot_ok1, 'web', 'HOLD-V27-OK1',   v_srv_prev, v_req_ok1,   15);
  perform public.create_slot_hold(v_slot_ok2, 'web', 'HOLD-V27-OK2',   v_srv_prev, v_req_ok2,   15);

  set local role service_role;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  v_out_pend := (public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_pend, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth pend', 'idempotency_key', 'idem-v27-a-pend'
  ))->'data'->>'outbox_event_id')::uuid;
  v_out_retry := (public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_retry, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth retry', 'idempotency_key', 'idem-v27-a-retry'
  ))->'data'->>'outbox_event_id')::uuid;
  select (r->'data'->>'decision_event_id')::uuid, (r->'data'->>'outbox_event_id')::uuid
  into v_ev_proc, v_out_proc
  from (select public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_proc, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth proc', 'idempotency_key', 'idem-v27-a-proc'
  )) as r) s;
  select (r->'data'->>'decision_event_id')::uuid, (r->'data'->>'outbox_event_id')::uuid
  into v_ev_ok1, v_out_ok1
  from (select public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_ok1, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth ok1', 'idempotency_key', 'idem-v27-a-ok1'
  )) as r) s;
  select (r->'data'->>'decision_event_id')::uuid, (r->'data'->>'outbox_event_id')::uuid
  into v_ev_ok2, v_out_ok2
  from (select public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_ok2, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth ok2', 'idempotency_key', 'idem-v27-a-ok2'
  )) as r) s;
  perform set_config('request.jwt.claim.role', '', true);
  reset role;

  -- Reclamar los 4 eventos activos de una sola vez y obtener sus claim_token reales
  perform public.claim_booking_continuation(20, 60);

  -- Confirmar ok1 completamente (processed) y ok2 confirmado con worker aún en processing
  v_appt_ok1 := (public.confirm_appointment_from_slot(v_req_ok1, v_ev_ok1, 'HOLD-V27-OK1', 'idem-v27-c-ok1')->>'appointment_id')::uuid;
  perform public.record_booking_continuation_result(
    v_out_ok1, true, v_appt_ok1, null, null,
    (select claim_token from public.booking_continuation_outbox where id = v_out_ok1)
  );

  v_appt_ok2 := (public.confirm_appointment_from_slot(v_req_ok2, v_ev_ok2, 'HOLD-V27-OK2', 'idem-v27-c-ok2')->>'appointment_id')::uuid;
  perform set_config('pgtap.v27_ok2_claim', (select claim_token::text from public.booking_continuation_outbox where id = v_out_ok2), true);
  perform set_config('pgtap.v27_ok2_appt', v_appt_ok2::text, true);

  -- Poner v_out_retry en retry_pending mediante record_result(false)
  perform public.record_booking_continuation_result(
    v_out_retry, false, null, 'UPSTREAM_503', 'Transitorio',
    (select claim_token from public.booking_continuation_outbox where id = v_out_retry)
  );
  update public.booking_continuation_outbox set next_retry_at = now() - interval '1 second' where id = v_out_retry;

  -- Devolver v_out_pend a pending y dejar v_out_proc en processing con su lease activo
  update public.booking_continuation_outbox
  set status = 'pending', claim_token = null, processing_started_at = null, processing_expires_at = null, attempt_count = 0
  where id = v_out_pend;
  perform set_config('pgtap.v27_proc_claim', (select claim_token::text from public.booking_continuation_outbox where id = v_out_proc), true);

  -- Hacer expirar los 3 holds (a1, a2, a3) y también atrasar expires_at en ok1/ok2 (ya converted)
  update public.slot_holds
  set created_at = now() - interval '30 minutes',
      expires_at = now() - interval '2 minutes'
  where hold_token in ('HOLD-V27-PEND', 'HOLD-V27-RETRY', 'HOLD-V27-PROC', 'HOLD-V27-OK1', 'HOLD-V27-OK2');

  perform set_config('pgtap.v27_out_pend',  v_out_pend::text, true);
  perform set_config('pgtap.v27_out_retry', v_out_retry::text, true);
  perform set_config('pgtap.v27_out_proc',  v_out_proc::text, true);
  perform set_config('pgtap.v27_out_ok1',   v_out_ok1::text, true);
  perform set_config('pgtap.v27_out_ok2',   v_out_ok2::text, true);
  perform set_config('pgtap.v27_req_proc',  v_req_proc::text, true);
  perform set_config('pgtap.v27_ev_proc',   v_ev_proc::text, true);
end $$;

select is(
  public.expire_stale_slot_holds(),
  3,
  'V2.7 Camino A: expire_stale_slot_holds expira únicamente los 3 holds activos vencidos'
);

select is(
  (select status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(processing_expires_at::text, 'NULL') || '|' || coalesce(last_error_code, '')
   from public.booking_continuation_outbox where id = current_setting('pgtap.v27_out_pend')::uuid),
  'cancelled|NULL|NULL|HOLD_EXPIRED',
  'V2.7 Camino A: outbox pending pasa a cancelled con claim_token nulo y HOLD_EXPIRED'
);

select is(
  (select status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(processing_expires_at::text, 'NULL') || '|' || coalesce(last_error_code, '')
   from public.booking_continuation_outbox where id = current_setting('pgtap.v27_out_retry')::uuid),
  'cancelled|NULL|NULL|HOLD_EXPIRED',
  'V2.7 Camino A: outbox retry_pending pasa a cancelled con claim_token nulo y HOLD_EXPIRED'
);

select is(
  (select status || '|' || coalesce(claim_token::text, 'NULL') || '|' || coalesce(processing_expires_at::text, 'NULL') || '|' || coalesce(last_error_code, '')
   from public.booking_continuation_outbox where id = current_setting('pgtap.v27_out_proc')::uuid),
  'cancelled|NULL|NULL|HOLD_EXPIRED',
  'V2.7 Camino A: outbox processing con lease activo pasa a cancelled e invalida claim_token'
);

select is(
  (select status from public.booking_continuation_outbox where id = current_setting('pgtap.v27_out_ok1')::uuid),
  'processed',
  'V2.7: confirmación previa ya processed no es cancelada por expire_stale_slot_holds'
);

select is(
  (select status from public.record_booking_continuation_result(
    current_setting('pgtap.v27_out_ok2')::uuid,
    true,
    current_setting('pgtap.v27_ok2_appt')::uuid,
    null,
    null,
    current_setting('pgtap.v27_ok2_claim')::uuid
  )),
  'processed',
  'V2.7: confirmación completada antes de expiración posterior completa record_result a processed'
);

select is(
  public.expire_stale_slot_holds(),
  0,
  'V2.7: expire_stale_slot_holds es idempotente en reejecución inmediata'
);

select throws_ok(
  $$select public.confirm_appointment_from_slot(
      current_setting('pgtap.v27_req_proc')::uuid,
      current_setting('pgtap.v27_ev_proc')::uuid,
      'HOLD-V27-PROC',
      'idem-v27-late-conf'
    )$$,
  'P0001', null, 'V2.7: confirm_appointment_from_slot rechaza confirmación tras expiración de hold'
);

select throws_ok(
  $$select public.record_booking_continuation_result(
      current_setting('pgtap.v27_out_proc')::uuid,
      false,
      null,
      'UPSTREAM_503',
      'Fallo tardío',
      current_setting('pgtap.v27_proc_claim')::uuid
    )$$,
  'P0001', null, 'V2.7: record_booking_continuation_result(false) tardío tras expiración es rechazado'
);

select throws_ok(
  $$select public.record_booking_continuation_result(
      current_setting('pgtap.v27_out_proc')::uuid,
      true,
      current_setting('pgtap.v27_ok2_appt')::uuid,
      null,
      null,
      current_setting('pgtap.v27_proc_claim')::uuid
    )$$,
  'P0001', null, 'V2.7: record_booking_continuation_result(true) tardío tras expiración es rechazado'
);

select throws_ok(
  $$select public.requeue_failed_booking_continuation(current_setting('pgtap.v27_out_proc')::uuid)$$,
  'P0001', null, 'V2.7: requeue_failed_booking_continuation rechaza evento cancelado por expiración'
);

select is(
  (select count(*)::int
   from public.claim_booking_continuation(50, 60)
   where id in (
     current_setting('pgtap.v27_out_pend')::uuid,
     current_setting('pgtap.v27_out_retry')::uuid,
     current_setting('pgtap.v27_out_proc')::uuid
   )),
  0,
  'V2.7: claim_booking_continuation no reclama eventos cancelados por expiración'
);

-- Camino B (create_slot_hold) + P1-01 (reautorización no reactiva hold expirado)
do $$
declare
  v_srv_prev uuid;
  v_slot_camb uuid := 'dddd1111-1111-4111-8111-111111111006';
  v_req_old  uuid;
  v_req_new  uuid;
  v_ev_old   uuid;
  v_out_old  uuid;
  v_claim    record;
begin
  select id into v_srv_prev from public.services where code = 'SRV-PREV-10K';

  v_req_old := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-camb-old', 'correlation_id', 'corr-v27-camb-old',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'CamBOld', 'phone', '+524420007806'),
    'vehicle', jsonb_build_object('model', 'Mazda3', 'model_year', 2024, 'odometer_km', 5000)
  ))->>'request_id')::uuid;

  v_req_new := (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'idem-v27-camb-new', 'correlation_id', 'corr-v27-camb-new',
    'dealer_code', 'SYN-064', 'service_code', 'SRV-PREV-10K', 'channel', 'web',
    'privacy_notice_accepted', true, 'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'CamBNew', 'phone', '+524420007807'),
    'vehicle', jsonb_build_object('model', 'CX-30', 'model_year', 2025, 'odometer_km', 1000)
  ))->>'request_id')::uuid;

  perform public.create_slot_hold(v_slot_camb, 'web', 'HOLD-V27-CAMB-EXP', v_srv_prev, v_req_old, 15);

  set local role service_role;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  select (r->'data'->>'decision_event_id')::uuid, (r->'data'->>'outbox_event_id')::uuid
  into v_ev_old, v_out_old
  from (select public.process_advisor_decision(jsonb_build_object(
    'request_id', v_req_old, 'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize', 'observations', 'Auth CamB old', 'idempotency_key', 'idem-v27-camb-auth'
  )) as r) s;
  perform set_config('request.jwt.claim.role', '', true);
  reset role;

  select * into v_claim from public.claim_booking_continuation(20, 60) where id = v_out_old;
  update public.approval_events set valid_until = now() - interval '2 minutes' where id = v_ev_old;
  update public.slot_holds
  set created_at = now() - interval '30 minutes',
      expires_at = now() - interval '1 minute'
  where hold_token = 'HOLD-V27-CAMB-EXP';

  perform set_config('pgtap.v27_camb_req_old', v_req_old::text, true);
  perform set_config('pgtap.v27_camb_req_new', v_req_new::text, true);
  perform set_config('pgtap.v27_camb_out_old', v_out_old::text, true);
  perform set_config('pgtap.v27_camb_claim_old', v_claim.claim_token::text, true);
end $$;

select ok(
  public.create_slot_hold(
    'dddd1111-1111-4111-8111-111111111006',
    'web',
    'HOLD-V27-CAMB-NEW',
    (select id from public.services where code = 'SRV-PREV-10K'),
    current_setting('pgtap.v27_camb_req_new')::uuid,
    15
  ) is not null,
  'V2.7 Camino B: create_slot_hold expira hold vencido en slot lleno y crea nuevo hold'
);

select is(
  (select h.status || '|' || bo.status || '|' || coalesce(bo.claim_token::text, 'NULL') || '|' || coalesce(bo.last_error_code, '')
   from public.slot_holds h
   join public.booking_continuation_outbox bo on bo.hold_id = h.id
   where h.hold_token = 'HOLD-V27-CAMB-EXP'),
  'expired|cancelled|NULL|HOLD_EXPIRED',
  'V2.7 Camino B: hold vencido pasa a expired y outbox processing asociada pasa a cancelled'
);

select throws_ok(
  $$select public.record_booking_continuation_result(
      current_setting('pgtap.v27_camb_out_old')::uuid,
      false,
      null,
      'UPSTREAM_503',
      'Tardío Camino B',
      current_setting('pgtap.v27_camb_claim_old')::uuid
    )$$,
  'P0001', null, 'V2.7 Camino B: worker tardío con lease anterior es rechazado tras expiración en create_slot_hold'
);

select throws_ok(
  $$select public.requeue_failed_booking_continuation(current_setting('pgtap.v27_camb_out_old')::uuid)$$,
  'P0001', null, 'V2.7 Camino B: requeue rechaza evento cancelado por create_slot_hold'
);

-- P1-01: reautorización sin nuevo hold tras expiración devuelve 409 sin reactivar outbox ni superseder evento previo
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select is(
  (select (r->'error'->>'code') || '|' || (select status from public.booking_continuation_outbox where id = current_setting('pgtap.v27_camb_out_old')::uuid)
   from (select public.process_advisor_decision(jsonb_build_object(
     'request_id', current_setting('pgtap.v27_camb_req_old')::uuid,
     'actor_user_id', '11111111-1111-4111-8111-111111111064',
     'action', 'authorize',
     'observations', 'Reauth sin nuevo hold',
     'idempotency_key', 'idem-v27-reauth-nohold'
   )) as r) s),
  'HOLD_REQUIRED_OR_EXPIRED|cancelled',
  'V2.7 P1-01: reautorización sin nuevo hold vigente falla con 409 y mantiene outbox cancelada'
);
select set_config('request.jwt.claim.role', '', true);
reset role;

-- P1-01: reautorización tras crear un nuevo hold vigente genera nueva outbox sin reactivar la del hold expirado
select ok(
  public.create_slot_hold(
    'dddd1111-1111-4111-8111-111111111001',
    'web',
    'HOLD-V27-CAMB-RETRY',
    (select id from public.services where code = 'SRV-PREV-10K'),
    current_setting('pgtap.v27_camb_req_old')::uuid,
    15
  ) is not null,
  'V2.7 P1-01: nuevo hold vigente creado tras expiración del anterior'
);

set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
select ok(
  ((public.process_advisor_decision(jsonb_build_object(
    'request_id', current_setting('pgtap.v27_camb_req_old')::uuid,
    'actor_user_id', '11111111-1111-4111-8111-111111111064',
    'action', 'authorize',
    'observations', 'Reauth con nuevo hold',
    'idempotency_key', 'idem-v27-reauth-newhold'
  )))->>'http_status')::int = 200
  and (select status from public.booking_continuation_outbox where id = current_setting('pgtap.v27_camb_out_old')::uuid) = 'cancelled',
  'V2.7 P1-01: reautorización con nuevo hold vigente no reactiva outbox del hold expirado'
);
select set_config('request.jwt.claim.role', '', true);
reset role;

-- Nota: para probar process_advisor_decision en la línea anterior como service_role, asegurar que release_slot_hold posterior a confirmación devuelve false
select is(
  (select (public.release_slot_hold('HOLD-V27-OK1'))::text || '|' || (select status from public.booking_continuation_outbox where id = current_setting('pgtap.v27_out_ok1')::uuid)),
  'false|processed',
  'V2.7: release_slot_hold posterior a confirmación completada devuelve false y conserva outbox processed'
);

select * from finish();

rollback;
