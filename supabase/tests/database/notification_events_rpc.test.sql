-- Suite pgTAP para migración 010: public.notification_events y RPCs de notificación (PGT-N01..PGT-N14).
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final.

begin;

create extension if not exists pgtap;

select plan(27);

do $$
declare
  v_d64 uuid;
  v_d65 uuid;
  v_u64 uuid := '10101010-1111-4111-8111-000000000064';
  v_u65 uuid := '10101010-2222-4222-8222-000000000065';
  v_c_ok uuid := '10101010-3333-4333-8333-000000000301';
  v_c_noconsent uuid := '10101010-3333-4333-8333-000000000302';
  v_c_noemail uuid := '10101010-3333-4333-8333-000000000303';
  v_v_ok uuid := '10101010-4444-4444-8444-000000000401';
  v_slot_1 uuid := '10101010-5555-4555-8555-000000000501';
  v_slot_2 uuid := '10101010-5555-4555-8555-000000000502';
  v_sr_ok uuid := '10101010-6666-4666-8666-000000000601';
  v_sr_pend uuid := '10101010-6666-4666-8666-000000000602';
  v_sr_noconsent uuid := '10101010-6666-4666-8666-000000000603';
  v_sr_noemail uuid := '10101010-6666-4666-8666-000000000604';
  v_sr_rec uuid := '10101010-6666-4666-8666-000000000605';
  v_appt_ok uuid := '10101010-7777-4777-8777-000000000701';
  v_appt_noconsent uuid := '10101010-7777-4777-8777-000000000703';
  v_appt_noemail uuid := '10101010-7777-4777-8777-000000000704';
  v_appt_rec uuid := '10101010-7777-4777-8777-000000000705';
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-064', 'Mazda Test 064', 'Querétaro', 'Querétaro', 'America/Mexico_City', true),
    ('SYN-065', 'Mazda Test 065', 'Jalisco', 'Guadalajara', 'America/Mexico_City', true)
  on conflict (code) do nothing;

  select id into v_d64 from public.dealers where code = 'SYN-064';
  select id into v_d65 from public.dealers where code = 'SYN-065';

  insert into auth.users (id, instance_id, aud, role, email, encrypted_password, email_confirmed_at, raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values
    (v_u64, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.n064@example.invalid', 'x', now(), '{}', '{}', now(), now()),
    (v_u65, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'pgtap.n065@example.invalid', 'x', now(), '{}', '{}', now(), now())
  on conflict (id) do nothing;

  insert into public.advisor_profiles (user_id, dealer_id, role, display_name, is_active)
  values
    (v_u64, v_d64, 'advisor', 'Asesor N064', true),
    (v_u65, v_d65, 'advisor', 'Asesor N065', true)
  on conflict (user_id) do nothing;

  insert into public.customers (id, first_name, last_name, email, phone, preferred_contact_channel, privacy_notice_accepted_at)
  values
    (v_c_ok,        'Ana',   'Ok',        'ana.n10@example.invalid', '+524421010001', 'email', now()),
    (v_c_noconsent, 'Beto',  'NoConsent', 'beto.n10@example.invalid', '+524421010002', 'email', null),
    (v_c_noemail,   'Carla', 'NoEmail',   null,                       '+524421010003', 'email', now())
  on conflict (id) do nothing;

  insert into public.vehicles (id, customer_id, make, model, model_year)
  values (v_v_ok, v_c_ok, 'Mazda', 'Mazda 3', 2024)
  on conflict (id) do nothing;

  insert into public.availability_slots (id, dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
  values
    (v_slot_1, v_d64, 'preventive', now() + interval '20 days', now() + interval '20 days 1 hour', 5, 1, true),
    (v_slot_2, v_d64, 'preventive', now() + interval '21 days', now() + interval '21 days 1 hour', 5, 1, true)
  on conflict (id) do nothing;

  insert into public.service_requests (id, request_number, customer_id, vehicle_id, dealer_id, service_type, status, channel)
  values
    (v_sr_ok,        'REQ-PGT-N01', v_c_ok,        v_v_ok, v_d64, 'preventive', 'pending_approval', 'web'),
    (v_sr_pend,      'REQ-PGT-N02', v_c_ok,        v_v_ok, v_d64, 'preventive', 'pending_approval', 'web'),
    (v_sr_noconsent, 'REQ-PGT-N04', v_c_noconsent, v_v_ok, v_d64, 'preventive', 'pending_approval', 'web'),
    (v_sr_noemail,   'REQ-PGT-N05', v_c_noemail,   v_v_ok, v_d64, 'preventive', 'pending_approval', 'web'),
    (v_sr_rec,       'REQ-PGT-REC', v_c_ok,        v_v_ok, v_d64, 'preventive', 'pending_approval', 'web')
  on conflict (id) do nothing;

  insert into public.appointments (id, request_id, slot_id, status, confirmation_code, confirmed_at)
  values
    (v_appt_ok,        v_sr_ok,        v_slot_1, 'confirmed', 'CONF-N01', now()),
    (v_appt_noconsent, v_sr_noconsent, v_slot_1, 'confirmed', 'CONF-N04', now()),
    (v_appt_noemail,   v_sr_noemail,   v_slot_1, 'confirmed', 'CONF-N05', now()),
    (v_appt_rec,       v_sr_rec,       v_slot_2, 'confirmed', 'CONF-REC', now())
  on conflict (id) do nothing;

  update public.service_requests
  set status = 'confirmed'
  where id in (v_sr_ok, v_sr_noconsent, v_sr_noemail, v_sr_rec);
end $$;

-- PGT-N01: Creación válida de evento
select is(
  (public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000601',
    'appointment_id', '10101010-7777-4777-8777-000000000701',
    'channel', 'email',
    'correlation_id', 'pgt_n01_corr_001'
  ))->>'http_status')::int,
  201,
  'PGT-N01: Creación válida de evento devuelve 201 pending'
);

select is(
  (select idempotency_key from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701'),
  'notif:appointment_confirmed:10101010-7777-4777-8777-000000000701:email:confirm_v1',
  'PGT-N01: Clave idempotente determinista sin PII'
);

-- PGT-N02: Rechazo de solicitud no confirmada
select is(
  public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000602',
    'appointment_id', '10101010-7777-4777-8777-000000000701',
    'channel', 'email'
  ))->'error'->>'code',
  'APPOINTMENT_REQUEST_MISMATCH',
  'PGT-N02: Rechazo cuando cita no pertenece a solicitud no confirmada'
);

-- PGT-N03: Rechazo de cita inexistente
select is(
  public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000601',
    'appointment_id', '10101010-7777-4777-8777-000000000999',
    'channel', 'email'
  ))->'error'->>'code',
  'APPOINTMENT_NOT_FOUND',
  'PGT-N03: Rechazo de cita inexistente'
);

-- PGT-N04: Rechazo por falta de consentimiento
select is(
  public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000603',
    'appointment_id', '10101010-7777-4777-8777-000000000703',
    'channel', 'email'
  ))->'error'->>'code',
  'CONSENT_REQUIRED',
  'PGT-N04: Rechazo por falta de consentimiento'
);

-- PGT-N05: Rechazo de canal o destinatario no autorizado
select is(
  public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000604',
    'appointment_id', '10101010-7777-4777-8777-000000000704',
    'channel', 'email'
  ))->'error'->>'code',
  'INVALID_RECIPIENT',
  'PGT-N05: Rechazo cuando falta correo en canal email'
);

select is(
  public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000601',
    'appointment_id', '10101010-7777-4777-8777-000000000701',
    'channel', 'whatsapp'
  ))->'error'->>'code',
  'CHANNEL_NOT_AUTHORIZED',
  'PGT-N05: Rechazo de canal distinto al autorizado por el cliente'
);

-- PGT-N06: Idempotencia ante evento duplicado
select is(
  (public.enqueue_confirmation_notification(jsonb_build_object(
    'request_id', '10101010-6666-4666-8666-000000000601',
    'appointment_id', '10101010-7777-4777-8777-000000000701',
    'channel', 'email'
  ))->>'idempotent_replay')::boolean,
  true,
  'PGT-N06: Segundo enqueue devuelve idempotent_replay = true'
);

-- PGT-N07: Reclamo exclusivo (dos reclamos secuenciales sobre mismo ID: segundo falla por ya estar processing)
select is(
  (public.claim_notification_for_processing(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701')
  ))->>'claimed')::boolean,
  true,
  'PGT-N07: Primer reclamo adquiere processing'
);

select is(
  public.claim_notification_for_processing(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701')
  ))->>'reason',
  'ALREADY_HANDLED',
  'PGT-N07: Segundo reclamo simultáneo/inmediato bloqueado sin duplicar'
);

-- PGT-N08: Recuperación de lock vencido (processing_expires_at < now())
update public.notification_events
set processing_expires_at = now() - interval '5 minutes'
where appointment_id = '10101010-7777-4777-8777-000000000701';

select is(
  (public.claim_notification_for_processing(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701')
  ))->'notification'->>'attempt_number')::int,
  2,
  'PGT-N08: Lock vencido recuperado incrementando attempt_number a 2'
);

-- PGT-N09: Error del proveedor y programación de reintento
select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701'),
    'target_status', 'retry_pending',
    'attempt_number', 2,
    'error_code', 'UPSTREAM_503',
    'error_message_sanitized', 'Proveedor temporalmente no disponible',
    'retry_delay_seconds', 30
  ))->>'status',
  'retry_pending',
  'PGT-N09: Error transitorio programa retry_pending'
);

-- Protección contra resultado tardío de trabajador obsoleto (attempt_number = 1)
update public.notification_events
set status = 'processing',
    attempt_count = 3,
    next_retry_at = null,
    processing_expires_at = now() + interval '2 minutes'
where appointment_id = '10101010-7777-4777-8777-000000000701';

select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701'),
    'target_status', 'sent',
    'attempt_number', 1,
    'provider_message_id', 'msg-stale'
  ))->'error'->>'code',
  'STALE_WORKER_ATTEMPT',
  'PGT-N09: Trabajador obsoleto rechazado con STALE_WORKER_ATTEMPT'
);

-- PGT-N10: Respuesta ambigua fuerza failed sin reintento ciego
select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000701'),
    'target_status', 'retry_pending',
    'attempt_number', 3,
    'error_code', 'AMBIGUOUS_PROVIDER_RESPONSE',
    'error_message_sanitized', 'Timeout tras enviar petición al proveedor'
  ))->>'status',
  'failed',
  'PGT-N10: Respuesta ambigua fuerza status = failed sin reintento automático'
);

-- PGT-N14: Integridad: fallo de notificación no altera cita ni solicitud confirmadas
select is(
  (select status from public.appointments where id = '10101010-7777-4777-8777-000000000701'),
  'confirmed',
  'PGT-N14: Cita permanece confirmed tras fallo de notificación'
);
select is(
  (select status from public.service_requests where id = '10101010-6666-4666-8666-000000000601'),
  'confirmed',
  'PGT-N14: Solicitud permanece confirmed tras fallo de notificación'
);

-- Reconciliación idempotente sobre citas confirmadas sin evento (v_appt_rec)
select is(
  (public.enqueue_confirmation_notification(jsonb_build_object(
    'mode', 'reconcile',
    'limit', 50
  ))->>'reconciled_count')::int,
  1,
  'Reconciliación: detecta y encola 1 cita confirmada sin evento (v_appt_rec)'
);

-- PGT-N11 & PGT-N12: Transiciones inválidas y confirmaciones sent -> delivered -> read sobre v_appt_rec
select is(
  (public.claim_notification_for_processing(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000705')
  ))->>'claimed')::boolean,
  true,
  'PGT-N12: Reclamo válido del evento reconciliado'
);

select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000705'),
    'target_status', 'read'
  ))->'error'->>'code',
  'INVALID_STATE_TRANSITION',
  'PGT-N11: Salto directo processing -> read rechazado'
);

select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000705'),
    'target_status', 'sent',
    'provider_message_id', 'inbucket-msg-705'
  ))->>'status',
  'sent',
  'PGT-N12: Transición processing -> sent'
);

select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000705'),
    'target_status', 'delivered'
  ))->>'status',
  'delivered',
  'PGT-N12: Transición sent -> delivered'
);

select is(
  public.record_notification_result(jsonb_build_object(
    'notification_id', (select id from public.notification_events where appointment_id = '10101010-7777-4777-8777-000000000705'),
    'target_status', 'read'
  ))->>'status',
  'read',
  'PGT-N12: Transición delivered -> read'
);

-- PGT-N13: Permisos y aislamiento RLS (anon y authenticated bloqueados en RPCs y escrituras; lectura aislada por agencia)
select is(
  has_function_privilege('anon', 'public.enqueue_confirmation_notification(jsonb)', 'EXECUTE'),
  false,
  'PGT-N13: anon sin EXECUTE en enqueue_confirmation_notification'
);
select is(
  has_function_privilege('authenticated', 'public.enqueue_confirmation_notification(jsonb)', 'EXECUTE'),
  false,
  'PGT-N13: authenticated sin EXECUTE en enqueue_confirmation_notification'
);
select is(
  has_function_privilege('authenticated', 'public.claim_notification_for_processing(jsonb)', 'EXECUTE'),
  false,
  'PGT-N13: authenticated sin EXECUTE en claim_notification_for_processing'
);
select is(
  has_function_privilege('authenticated', 'public.record_notification_result(jsonb)', 'EXECUTE'),
  false,
  'PGT-N13: authenticated sin EXECUTE en record_notification_result'
);

-- Asesor de SYN-065 no ve eventos de SYN-064 bajo RLS
set local role authenticated;
select set_config('request.jwt.claim.sub', '10101010-2222-4222-8222-000000000065', true);
select is(
  (select count(*)::int from public.notification_events where dealer_id = (select id from public.dealers where code = 'SYN-064')),
  0,
  'PGT-N13: Asesor de SYN-065 ve 0 eventos de SYN-064 bajo RLS'
);

select * from finish();

rollback;
