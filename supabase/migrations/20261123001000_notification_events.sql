-- Migración 010: Persistencia, idempotencia, concurrencia y reconciliación de notificaciones (Etapa 1B).
-- Entorno académico con datos 100% sintéticos. No modifica migraciones 001-009 ni process_advisor_decision.

-- 1. Tabla public.notification_events (estado independiente del estado de la cita).
create table if not exists public.notification_events (
  id uuid primary key default gen_random_uuid(),
  event_type text not null check (event_type in ('appointment_confirmed')),
  request_id uuid not null references public.service_requests(id),
  appointment_id uuid not null references public.appointments(id),
  dealer_id uuid not null references public.dealers(id),
  customer_id uuid not null references public.customers(id),
  channel text not null check (channel in ('email', 'telegram', 'whatsapp', 'web_panel')),
  recipient_reference text not null check (recipient_reference ~ '^cust_ref:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
  idempotency_key text not null check (length(idempotency_key) between 16 and 200),
  contract_version text not null default '1.0' check (contract_version = '1.0'),
  template_version text not null default 'confirm_v1' check (length(trim(template_version)) > 0),
  status text not null default 'pending' check (
    status in (
      'pending',
      'processing',
      'retry_pending',
      'sent',
      'delivered',
      'read',
      'failed',
      'cancelled'
    )
  ),
  attempt_count integer not null default 0 check (attempt_count >= 0),
  max_attempts integer not null default 3 check (max_attempts between 1 and 10),
  next_retry_at timestamptz,
  processing_started_at timestamptz,
  processing_expires_at timestamptz,
  provider_message_id text,
  last_error_code text,
  last_error_message_sanitized text,
  correlation_id text not null check (length(trim(correlation_id)) >= 8 and length(trim(correlation_id)) <= 64),
  sent_at timestamptz,
  delivered_at timestamptz,
  read_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint notification_events_delivered_requires_sent check (delivered_at is null or sent_at is not null),
  constraint notification_events_read_requires_delivered check (read_at is null or delivered_at is not null)
);

-- 2. Índices justificados para idempotencia, cola de reclamo, recuperación de locks y lectura RLS.
create unique index if not exists uq_notification_events_idempotency_key
  on public.notification_events(idempotency_key);

create index if not exists idx_notification_events_pending_retry
  on public.notification_events(status, next_retry_at, created_at)
  where status in ('pending', 'retry_pending');

create index if not exists idx_notification_events_processing_ttl
  on public.notification_events(processing_expires_at)
  where status = 'processing';

create index if not exists idx_notification_events_dealer_req
  on public.notification_events(dealer_id, request_id, created_at desc);

-- 3. Seguridad RLS y privilegios mínimos (lectura opcional por agencia; escrituras bloqueadas a clientes).
alter table public.notification_events enable row level security;

revoke all privileges on table public.notification_events from public, anon, authenticated;
grant select on table public.notification_events to authenticated;

drop policy if exists "notification_events_select_own_dealer" on public.notification_events;
create policy "notification_events_select_own_dealer"
on public.notification_events
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

-- 4. RPC 1: Encolado idempotente y reconciliación de citas confirmadas sin evento.
create or replace function public.enqueue_confirmation_notification(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_mode text;
  v_limit integer;
  v_req_id uuid;
  v_appt_id uuid;
  v_req public.service_requests%rowtype;
  v_appt public.appointments%rowtype;
  v_cust public.customers%rowtype;
  v_channel text;
  v_template text;
  v_corr_id text;
  v_idem_key text;
  v_rec_ref text;
  v_existing public.notification_events%rowtype;
  v_inserted_id uuid;

  v_reconciled integer := 0;
  v_skipped integer := 0;
  v_cand record;
  v_sub_res jsonb;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El payload debe ser un objeto JSON válido.')
    );
  end if;

  v_mode := lower(trim(coalesce(p_payload->>'mode', 'single')));
  v_template := coalesce(nullif(trim(coalesce(p_payload->>'template_version', '')), ''), 'confirm_v1');

  -- Modo reconciliación: localiza citas confirmadas sin evento y las encola de forma idempotente.
  if v_mode = 'reconcile' then
    v_limit := least(greatest(coalesce((p_payload->>'limit')::integer, 50), 1), 200);
    for v_cand in
      select
        a.id as appointment_id,
        a.request_id as request_id,
        coalesce(c.preferred_contact_channel, sr.channel) as resolved_channel
      from public.appointments as a
      join public.service_requests as sr on sr.id = a.request_id
      join public.customers as c on c.id = sr.customer_id
      where a.status = 'confirmed'
        and sr.status = 'confirmed'
        and not exists (
          select 1
          from public.notification_events as ne
          where ne.appointment_id = a.id
            and ne.event_type = 'appointment_confirmed'
        )
      order by a.confirmed_at asc nulls last, a.created_at asc
      limit v_limit
    loop
      v_sub_res := public.enqueue_confirmation_notification(jsonb_build_object(
        'mode', 'single',
        'request_id', v_cand.request_id,
        'appointment_id', v_cand.appointment_id,
        'channel', v_cand.resolved_channel,
        'template_version', v_template,
        'correlation_id', 'reconcile_' || substr(replace(v_cand.appointment_id::text, '-', ''), 1, 20)
      ));
      if coalesce((v_sub_res->>'ok')::boolean, false) and not coalesce((v_sub_res->>'idempotent_replay')::boolean, false) then
        v_reconciled := v_reconciled + 1;
      else
        v_skipped := v_skipped + 1;
      end if;
    end loop;

    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'mode', 'reconcile',
      'reconciled_count', v_reconciled,
      'skipped_count', v_skipped,
      'error', null
    );
  end if;

  begin
    v_req_id := (p_payload->>'request_id')::uuid;
    v_appt_id := (p_payload->>'appointment_id')::uuid;
  exception when others then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'request_id y appointment_id UUID obligatorios.')
    );
  end;

  if v_req_id is null or v_appt_id is null then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'request_id y appointment_id obligatorios.')
    );
  end if;

  v_corr_id := coalesce(
    nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''),
    'notif_' || substr(replace(v_appt_id::text, '-', ''), 1, 20)
  );
  if length(v_corr_id) < 8 or length(v_corr_id) > 64 then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'correlation_id inválido (8 a 64 caracteres).')
    );
  end if;

  select * into v_appt from public.appointments where id = v_appt_id;
  if not found then
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'error', jsonb_build_object('code', 'APPOINTMENT_NOT_FOUND', 'message_es', 'Cita no encontrada.')
    );
  end if;

  select * into v_req from public.service_requests where id = v_req_id;
  if not found then
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'error', jsonb_build_object('code', 'REQUEST_NOT_FOUND', 'message_es', 'Solicitud no encontrada.')
    );
  end if;

  if v_appt.request_id <> v_req.id then
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'error', jsonb_build_object('code', 'APPOINTMENT_REQUEST_MISMATCH', 'message_es', 'La cita no pertenece a la solicitud indicada.')
    );
  end if;

  if v_req.status <> 'confirmed' or v_appt.status <> 'confirmed' then
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'error', jsonb_build_object('code', 'NOT_CONFIRMED', 'message_es', 'La solicitud y la cita deben estar confirmadas antes de notificar.')
    );
  end if;

  select * into v_cust from public.customers where id = v_req.customer_id;
  if not found then
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'error', jsonb_build_object('code', 'CUSTOMER_NOT_FOUND', 'message_es', 'Destinatario no encontrado.')
    );
  end if;

  if v_cust.privacy_notice_accepted_at is null then
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object('code', 'CONSENT_REQUIRED', 'message_es', 'El destinatario no cuenta con consentimiento de privacidad registrado.')
    );
  end if;

  v_channel := lower(trim(coalesce(
    nullif(p_payload->>'channel', ''),
    v_cust.preferred_contact_channel,
    v_req.channel
  )));

  if v_channel not in ('email', 'telegram', 'whatsapp', 'web_panel') then
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object('code', 'INVALID_CHANNEL', 'message_es', 'Canal de notificación no autorizado.')
    );
  end if;

  -- Si el cliente definió un canal preferido distinto (salvo web_panel), exigir coherencia.
  if v_cust.preferred_contact_channel is not null
     and v_channel <> v_cust.preferred_contact_channel
     and v_channel <> 'web_panel' then
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object('code', 'CHANNEL_NOT_AUTHORIZED', 'message_es', 'El canal solicitado no coincide con el canal autorizado del cliente.')
    );
  end if;

  if v_channel = 'email' and nullif(trim(coalesce(v_cust.email, '')), '') is null then
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object('code', 'INVALID_RECIPIENT', 'message_es', 'El destinatario no tiene correo electrónico registrado.')
    );
  end if;

  if v_channel = 'whatsapp' and nullif(trim(coalesce(v_cust.phone, '')), '') is null then
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object('code', 'INVALID_RECIPIENT', 'message_es', 'El destinatario no tiene teléfono válido registrado.')
    );
  end if;

  v_rec_ref := 'cust_ref:' || v_cust.id::text;
  v_idem_key := 'notif:appointment_confirmed:' || v_appt.id::text || ':' || v_channel || ':' || v_template;

  insert into public.notification_events (
    event_type,
    request_id,
    appointment_id,
    dealer_id,
    customer_id,
    channel,
    recipient_reference,
    idempotency_key,
    template_version,
    status,
    correlation_id
  ) values (
    'appointment_confirmed',
    v_req.id,
    v_appt.id,
    v_req.dealer_id,
    v_cust.id,
    v_channel,
    v_rec_ref,
    v_idem_key,
    v_template,
    'pending',
    v_corr_id
  )
  on conflict (idempotency_key) do nothing
  returning id into v_inserted_id;

  if v_inserted_id is not null then
    return jsonb_build_object(
      'ok', true,
      'http_status', 201,
      'idempotent_replay', false,
      'notification_id', v_inserted_id,
      'status', 'pending',
      'idempotency_key', v_idem_key,
      'error', null
    );
  end if;

  select * into v_existing
  from public.notification_events
  where idempotency_key = v_idem_key;

  if v_existing.request_id <> v_req.id or v_existing.appointment_id <> v_appt.id or v_existing.customer_id <> v_cust.id then
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'error', jsonb_build_object('code', 'IDEMPOTENCY_CONFLICT', 'message_es', 'Conflicto de clave de idempotencia de notificación.')
    );
  end if;

  return jsonb_build_object(
    'ok', true,
    'http_status', 200,
    'idempotent_replay', true,
    'notification_id', v_existing.id,
    'status', v_existing.status,
    'idempotency_key', v_existing.idempotency_key,
    'error', null
  );
end;
$$;

revoke all on function public.enqueue_confirmation_notification(jsonb) from public, anon, authenticated;
grant execute on function public.enqueue_confirmation_notification(jsonb) to service_role;

-- 5. RPC 2: Reclamar evento elegible con bloqueo FOR UPDATE SKIP LOCKED y recuperación de TTL.
create or replace function public.claim_notification_for_processing(p_payload jsonb default '{}'::jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_target_id uuid;
  v_ttl_sec integer;
  v_ev public.notification_events%rowtype;
  v_req public.service_requests%rowtype;
  v_appt public.appointments%rowtype;
  v_dealer public.dealers%rowtype;
  v_slot public.availability_slots%rowtype;
begin
  v_ttl_sec := least(greatest(coalesce((p_payload->>'ttl_seconds')::integer, 120), 10), 900);

  if nullif(trim(coalesce(p_payload->>'notification_id', '')), '') is not null then
    begin
      v_target_id := (p_payload->>'notification_id')::uuid;
    exception when others then
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'notification_id inválido.')
      );
    end;

    select *
    into v_ev
    from public.notification_events
    where id = v_target_id
    for update skip locked;
  else
    select *
    into v_ev
    from public.notification_events
    where (
      status = 'pending'
      or (status = 'retry_pending' and (next_retry_at is null or next_retry_at <= now()))
      or (status = 'processing' and processing_expires_at is not null and processing_expires_at < now())
    )
    order by created_at asc
    limit 1
    for update skip locked;
  end if;

  if not found then
    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'claimed', false,
      'reason', 'NO_ELIGIBLE_NOTIFICATION',
      'error', null
    );
  end if;

  -- Si estaba en estado terminal o procesamiento vigente, no reclamar.
  if v_ev.status not in ('pending', 'retry_pending')
     and not (v_ev.status = 'processing' and v_ev.processing_expires_at is not null and v_ev.processing_expires_at < now()) then
    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'claimed', false,
      'reason', 'ALREADY_HANDLED',
      'status', v_ev.status,
      'error', null
    );
  end if;

  if v_ev.attempt_count >= v_ev.max_attempts then
    update public.notification_events
    set status = 'failed',
        last_error_code = coalesce(last_error_code, 'MAX_ATTEMPTS_EXCEEDED'),
        last_error_message_sanitized = coalesce(last_error_message_sanitized, 'Se alcanzó el límite máximo de intentos.'),
        processing_started_at = null,
        processing_expires_at = null,
        updated_at = now()
    where id = v_ev.id;

    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'claimed', false,
      'reason', 'MAX_ATTEMPTS_EXCEEDED',
      'status', 'failed',
      'error', null
    );
  end if;

  select * into v_req from public.service_requests where id = v_ev.request_id;
  select * into v_appt from public.appointments where id = v_ev.appointment_id;

  if not found or v_req.status <> 'confirmed' or v_appt.status <> 'confirmed' then
    update public.notification_events
    set status = 'cancelled',
        last_error_code = 'APPOINTMENT_NOT_CONFIRMED',
        last_error_message_sanitized = 'La cita o solicitud ya no se encuentra confirmada.',
        processing_started_at = null,
        processing_expires_at = null,
        updated_at = now()
    where id = v_ev.id;

    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'claimed', false,
      'reason', 'APPOINTMENT_NOT_CONFIRMED',
      'status', 'cancelled',
      'error', null
    );
  end if;

  update public.notification_events
  set status = 'processing',
      attempt_count = attempt_count + 1,
      processing_started_at = now(),
      processing_expires_at = now() + make_interval(secs => v_ttl_sec),
      updated_at = now()
  where id = v_ev.id
  returning * into v_ev;

  select * into v_dealer from public.dealers where id = v_ev.dealer_id;
  select * into v_slot from public.availability_slots where id = v_appt.slot_id;

  return jsonb_build_object(
    'ok', true,
    'http_status', 200,
    'claimed', true,
    'notification', jsonb_build_object(
      'notification_id', v_ev.id,
      'event_type', v_ev.event_type,
      'request_id', v_ev.request_id,
      'appointment_id', v_ev.appointment_id,
      'channel', v_ev.channel,
      'recipient_reference', v_ev.recipient_reference,
      'idempotency_key', v_ev.idempotency_key,
      'template_version', v_ev.template_version,
      'correlation_id', v_ev.correlation_id,
      'attempt_number', v_ev.attempt_count,
      'max_attempts', v_ev.max_attempts,
      'payload_summary', jsonb_build_object(
        'request_number', v_req.request_number,
        'dealer_name', v_dealer.name,
        'confirmation_code', v_appt.confirmation_code,
        'slot_starts_at', v_slot.starts_at,
        'slot_ends_at', v_slot.ends_at
      )
    ),
    'error', null
  );
end;
$$;

revoke all on function public.claim_notification_for_processing(jsonb) from public, anon, authenticated;
grant execute on function public.claim_notification_for_processing(jsonb) to service_role;

-- 6. RPC 3: Registrar resultado del envío, reintento, fallo o confirmaciones delivered/read.
create or replace function public.record_notification_result(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_notif_id uuid;
  v_target_status text;
  v_attempt_num integer;
  v_provider_msg_id text;
  v_err_code text;
  v_err_msg text;
  v_retry_sec integer;
  v_ev public.notification_events%rowtype;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Payload inválido.')
    );
  end if;

  begin
    v_notif_id := (p_payload->>'notification_id')::uuid;
  exception when others then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'notification_id inválido.')
    );
  end;

  v_target_status := lower(trim(coalesce(p_payload->>'target_status', '')));
  if v_target_status not in ('sent', 'retry_pending', 'failed', 'cancelled', 'delivered', 'read') then
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'target_status no permitido.')
    );
  end if;

  select * into v_ev from public.notification_events where id = v_notif_id for update;
  if not found then
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'error', jsonb_build_object('code', 'NOTIFICATION_NOT_FOUND', 'message_es', 'Evento de notificación no encontrado.')
    );
  end if;

  v_attempt_num := nullif(trim(coalesce(p_payload->>'attempt_number', '')), '')::integer;
  v_provider_msg_id := nullif(trim(coalesce(p_payload->>'provider_message_id', '')), '');
  v_err_code := nullif(upper(trim(coalesce(p_payload->>'error_code', ''))), '');
  v_err_msg := left(nullif(trim(coalesce(p_payload->>'error_message_sanitized', '')), ''), 240);
  v_retry_sec := least(greatest(coalesce((p_payload->>'retry_delay_seconds')::integer, 60), 5), 3600);

  if v_target_status in ('sent', 'retry_pending', 'failed', 'cancelled') then
    -- Rebote asíncrono permitido únicamente para 'failed' desde 'sent'.
    if not (v_ev.status = 'processing' or (v_target_status = 'failed' and v_ev.status = 'sent')) then
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'Transición no permitida desde estado ' || v_ev.status || '.')
      );
    end if;

    -- Protección contra resultados tardíos de un trabajador obsoleto.
    if v_ev.status = 'processing' and v_attempt_num is not null and v_attempt_num <> v_ev.attempt_count then
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'error', jsonb_build_object('code', 'STALE_WORKER_ATTEMPT', 'message_es', 'El intento reportado ya fue superado por otro reclamo.')
      );
    end if;

    -- Respuestas ambiguas nunca se reintentan ciegamente.
    if v_target_status = 'retry_pending' and v_err_code = 'AMBIGUOUS_PROVIDER_RESPONSE' then
      v_target_status := 'failed';
    end if;

    if v_target_status = 'retry_pending' and v_ev.attempt_count >= v_ev.max_attempts then
      v_target_status := 'failed';
      v_err_code := coalesce(v_err_code, 'MAX_ATTEMPTS_EXCEEDED');
    end if;

    update public.notification_events
    set status = v_target_status,
        provider_message_id = coalesce(v_provider_msg_id, provider_message_id),
        last_error_code = case when v_target_status = 'sent' then null else coalesce(v_err_code, last_error_code) end,
        last_error_message_sanitized = case when v_target_status = 'sent' then null else coalesce(v_err_msg, last_error_message_sanitized) end,
        next_retry_at = case when v_target_status = 'retry_pending' then now() + make_interval(secs => v_retry_sec) else null end,
        sent_at = case when v_target_status = 'sent' then coalesce(sent_at, now()) else sent_at end,
        processing_started_at = null,
        processing_expires_at = null,
        updated_at = now()
    where id = v_ev.id
    returning * into v_ev;

  elsif v_target_status = 'delivered' then
    if v_ev.status <> 'sent' then
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'Solo se puede marcar delivered desde sent.')
      );
    end if;
    update public.notification_events
    set status = 'delivered',
        delivered_at = coalesce(delivered_at, now()),
        updated_at = now()
    where id = v_ev.id
    returning * into v_ev;

  elsif v_target_status = 'read' then
    if v_ev.status <> 'delivered' then
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'Solo se puede marcar read desde delivered.')
      );
    end if;
    update public.notification_events
    set status = 'read',
        read_at = coalesce(read_at, now()),
        updated_at = now()
    where id = v_ev.id
    returning * into v_ev;
  end if;

  return jsonb_build_object(
    'ok', true,
    'http_status', 200,
    'notification_id', v_ev.id,
    'status', v_ev.status,
    'attempt_count', v_ev.attempt_count,
    'next_retry_at', v_ev.next_retry_at,
    'sent_at', v_ev.sent_at,
    'delivered_at', v_ev.delivered_at,
    'read_at', v_ev.read_at,
    'error', null
  );
end;
$$;

revoke all on function public.record_notification_result(jsonb) from public, anon, authenticated;
grant execute on function public.record_notification_result(jsonb) to service_role;
