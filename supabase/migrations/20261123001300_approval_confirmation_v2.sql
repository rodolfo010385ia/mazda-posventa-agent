-- Migración 013: Modelo transaccional V2 de aprobación humana, outbox de continuidad y confirmación única.
-- Entorno académico con datos 100% sintéticos.
-- Implementa el contrato V2.1:
--   1. service_requests.service_id (nullable para compatibilidad histórica) + RPC create_draft_service_request.
--   2. Extensión de approval_events (dealer_id, service_id, slot_id, hold_id, valid_until, consumed_at, consumed_appointment_id).
--   3. Tabla dedicada public.booking_continuation_outbox (independiente de notification_events 010).
--   4. Endurecimiento de create_slot_hold (vínculo con service_requests y detección de conflicto de payload en replay).
--   5. Actualización de process_advisor_decision (solo decisión + valid_until 30 min + outbox; libera hold en reject; soporte authenticated y service_role).
--   6. Única autoridad de confirmación: confirm_appointment_from_slot (gate de aprobación, código en servidor, replay idempotente, orden global holds -> slots).
--   7. RPCs de outbox: claim_booking_continuation (FOR UPDATE SKIP LOCKED + lease) y record_booking_continuation_result (backoff aprobado).

-- ============================================================================
-- 1. Extensión de public.service_requests
-- ============================================================================
alter table public.service_requests
  add column if not exists service_id uuid references public.services(id);

create index if not exists idx_service_requests_service_id
  on public.service_requests(service_id)
  where service_id is not null;

-- ============================================================================
-- 1B. N-05: Versión de aviso de privacidad en public.customers
-- ============================================================================
alter table public.customers
  add column if not exists privacy_notice_version text;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'chk_customers_privacy_notice_version_nonempty'
      and conrelid = 'public.customers'::regclass
  ) then
    alter table public.customers
      add constraint chk_customers_privacy_notice_version_nonempty
      check (privacy_notice_version is null or length(trim(privacy_notice_version)) > 0);
  end if;
end
$$;

-- ============================================================================
-- 2. Extensión de public.approval_events + preflight histórico + constraints
-- ============================================================================
alter table public.approval_events
  add column if not exists dealer_id uuid references public.dealers(id) on delete restrict,
  add column if not exists service_id uuid references public.services(id) on delete restrict,
  add column if not exists slot_id uuid references public.availability_slots(id) on delete restrict,
  add column if not exists hold_id uuid references public.slot_holds(id) on delete restrict,
  add column if not exists valid_until timestamptz,
  add column if not exists consumed_at timestamptz,
  add column if not exists consumed_appointment_id uuid references public.appointments(id) on delete restrict,
  add column if not exists approval_version integer not null default 1 check (approval_version >= 1),
  add column if not exists superseded_at timestamptz;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'chk_approval_events_consumed_pair'
      and conrelid = 'public.approval_events'::regclass
  ) then
    alter table public.approval_events
      add constraint chk_approval_events_consumed_pair check (
        (consumed_at is null and consumed_appointment_id is null)
        or (consumed_at is not null and consumed_appointment_id is not null)
      );
  end if;
end
$$;

-- Preflight conservador: falla de forma explícita si existen duplicados históricos activos
do $$
declare
  v_dup_count integer;
begin
  select count(*) into v_dup_count
  from (
    select request_id
    from public.approval_events
    where action = 'authorize'
      and superseded_at is null
    group by request_id
    having count(*) > 1
  ) dup;

  if v_dup_count > 0 then
    raise exception 'Preflight fallido: existen % solicitudes con múltiples autorizaciones activas sin superseded_at', v_dup_count;
  end if;
end
$$;

drop index if exists public.uq_approval_events_one_authorize_per_request;
create unique index if not exists uq_approval_events_consumed_appointment
  on public.approval_events(consumed_appointment_id)
  where consumed_appointment_id is not null;

create unique index if not exists uq_approval_events_one_active_authorize_per_request
  on public.approval_events(request_id)
  where action = 'authorize' and superseded_at is null;

create index if not exists idx_approval_events_valid_unconsumed
  on public.approval_events(request_id, action, valid_until)
  where consumed_at is null and superseded_at is null;

create index if not exists idx_approval_events_hold_id
  on public.approval_events(hold_id)
  where hold_id is not null;

-- ============================================================================
-- 2B. Idempotencia persistente en public.appointments
-- ============================================================================
alter table public.appointments
  add column if not exists booking_idempotency_key text,
  add column if not exists booking_payload_hash text;

create unique index if not exists uq_appointments_booking_idempotency_key
  on public.appointments(booking_idempotency_key)
  where booking_idempotency_key is not null;

-- ============================================================================
-- 3. Outbox dedicada: public.booking_continuation_outbox
-- ============================================================================
create table if not exists public.booking_continuation_outbox (
  id uuid primary key default gen_random_uuid(),
  event_type text not null default 'approved_for_booking'
    check (event_type in ('approved_for_booking')),
  request_id uuid not null references public.service_requests(id) on delete restrict,
  approval_event_id uuid not null references public.approval_events(id) on delete restrict,
  dealer_id uuid not null references public.dealers(id) on delete restrict,
  hold_id uuid not null references public.slot_holds(id) on delete restrict,
  idempotency_key text not null check (length(idempotency_key) between 16 and 200),
  correlation_id text not null check (length(trim(correlation_id)) between 8 and 64),
  status text not null default 'pending' check (
    status in ('pending', 'processing', 'retry_pending', 'processed', 'failed', 'cancelled')
  ),
  attempt_count integer not null default 0 check (attempt_count >= 0),
  max_attempts integer not null default 6 check (max_attempts between 1 and 20),
  claim_token uuid,
  next_retry_at timestamptz not null default now(),
  processing_started_at timestamptz,
  processing_expires_at timestamptz,
  processed_at timestamptz,
  retention_until timestamptz not null default (now() + interval '30 days'),
  appointment_id uuid references public.appointments(id) on delete restrict,
  last_error_code text,
  last_error_message_sanitized text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_booking_outbox_approval_event unique (approval_event_id),
  constraint uq_booking_outbox_idempotency_key unique (idempotency_key),
  constraint chk_booking_outbox_processed_has_appt check (
    status <> 'processed' or (processed_at is not null and appointment_id is not null)
  )
);

comment on table public.booking_continuation_outbox is 'Outbox dedicada para continuidad durable de reservas tras aprobación humana (retención 30 días, sin borrado automático de activos/fallidos).';

create index if not exists idx_booking_outbox_claimable
  on public.booking_continuation_outbox(status, next_retry_at, created_at)
  where status in ('pending', 'retry_pending');

create index if not exists idx_booking_outbox_lease_expired
  on public.booking_continuation_outbox(processing_expires_at)
  where status = 'processing';

create index if not exists idx_booking_outbox_dealer_req
  on public.booking_continuation_outbox(dealer_id, request_id, created_at desc);

alter table public.booking_continuation_outbox enable row level security;

revoke all privileges on table public.booking_continuation_outbox from public, anon, authenticated;
grant select on table public.booking_continuation_outbox to authenticated;

-- P0: Revocar DML directo de service_role sobre todas las tablas críticas (solo SELECT + RPCs SECURITY DEFINER)
revoke insert, update, delete, truncate on table
  public.appointments,
  public.service_requests,
  public.booking_continuation_outbox,
  public.approval_events,
  public.slot_holds,
  public.availability_slots,
  public.customers
from service_role;

grant select on table
  public.appointments,
  public.service_requests,
  public.booking_continuation_outbox,
  public.approval_events,
  public.slot_holds,
  public.availability_slots,
  public.customers
to service_role;

drop policy if exists "booking_outbox_select_own_dealer" on public.booking_continuation_outbox;
create policy "booking_outbox_select_own_dealer"
on public.booking_continuation_outbox
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

-- ============================================================================
-- 4. RPC: public.create_draft_service_request(p_payload jsonb)
-- ============================================================================
create or replace function public.create_draft_service_request(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_idem_key text;
  v_corr_id text;
  v_payload_hash text;
  v_dealer_code text;
  v_dealer_id uuid;
  v_service_id uuid;
  v_service_code text;
  v_service_type text;
  v_channel text;
  v_first_name text;
  v_last_name text;
  v_email text;
  v_phone text;
  v_model text;
  v_year smallint;
  v_odometer integer;
  v_cust_id uuid;
  v_veh_id uuid;
  v_req_id uuid;
  v_req_number text;
  v_existing record;
  v_privacy_accepted boolean;
  v_privacy_version text;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    raise exception 'Payload JSON inválido para crear borrador' using errcode = '22023';
  end if;

  v_idem_key := nullif(trim(coalesce(p_payload->>'idempotency_key', '')), '');
  v_corr_id := coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'corr_draft');
  v_dealer_code := upper(nullif(trim(coalesce(p_payload->>'dealer_code', '')), ''));
  v_channel := coalesce(nullif(trim(coalesce(p_payload->>'channel', '')), ''), 'web');
  v_first_name := nullif(trim(coalesce(p_payload#>>'{customer,first_name}', '')), '');
  v_last_name := nullif(trim(coalesce(p_payload#>>'{customer,last_name}', '')), '');
  v_email := nullif(trim(coalesce(p_payload#>>'{customer,email}', '')), '');
  v_phone := public.normalize_phone_e164(p_payload#>>'{customer,phone}');
  v_model := nullif(trim(coalesce(p_payload#>>'{vehicle,model}', '')), '');
  v_year := coalesce((p_payload#>>'{vehicle,model_year}')::smallint, 2024);
  v_odometer := (p_payload#>>'{vehicle,odometer_km}')::integer;

  if v_idem_key is null then
    raise exception 'idempotency_key es obligatorio' using errcode = '22023';
  end if;
  if v_first_name is null or v_phone is null then
    raise exception 'customer.first_name y customer.phone E.164 válido son obligatorios' using errcode = '22023';
  end if;
  if v_model is null then
    raise exception 'vehicle.model es obligatorio' using errcode = '22023';
  end if;

  v_payload_hash := encode(extensions.digest(convert_to(p_payload::text, 'UTF8'), 'sha256'), 'hex');

  select id, request_number, status, dealer_id, service_id, request_payload_hash
  into v_existing
  from public.service_requests
  where idempotency_key = v_idem_key
  limit 1;

  if found then
    if v_existing.request_payload_hash is not null and v_existing.request_payload_hash <> v_payload_hash then
      raise exception 'Conflicto de idempotencia: payload distinto para el mismo idempotency_key' using errcode = '23505';
    end if;
    return jsonb_build_object(
      'ok', true,
      'idempotent_replay', true,
      'request_id', v_existing.id,
      'request_number', v_existing.request_number,
      'status', v_existing.status,
      'dealer_id', v_existing.dealer_id,
      'service_id', v_existing.service_id
    );
  end if;

  -- Resolver sucursal activa
  if nullif(trim(coalesce(p_payload->>'dealer_id', '')), '') is not null then
    select id into v_dealer_id from public.dealers where id = (p_payload->>'dealer_id')::uuid and is_active = true;
  elsif v_dealer_code is not null then
    select id into v_dealer_id from public.dealers where code = v_dealer_code and is_active = true;
  end if;

  if v_dealer_id is null then
    raise exception 'Sucursal no encontrada o inactiva' using errcode = 'P0002';
  end if;

  -- Resolver servicio si se proporciona y validar habilitación en sucursal
  v_service_code := upper(nullif(trim(coalesce(p_payload->>'service_code', '')), ''));
  if nullif(trim(coalesce(p_payload->>'service_id', '')), '') is not null then
    select s.id, s.service_category
    into v_service_id, v_service_type
    from public.services as s
    join public.dealer_services as ds on ds.service_id = s.id and ds.dealer_id = v_dealer_id
    where s.id = (p_payload->>'service_id')::uuid
      and s.is_active = true
      and ds.is_active = true;
    if v_service_id is null then
      raise exception 'Servicio no habilitado en la sucursal' using errcode = 'P0001';
    end if;
  elsif v_service_code is not null then
    select s.id, s.service_category
    into v_service_id, v_service_type
    from public.services as s
    join public.dealer_services as ds on ds.service_id = s.id and ds.dealer_id = v_dealer_id
    where s.code = v_service_code
      and s.is_active = true
      and ds.is_active = true;
    if v_service_id is null then
      raise exception 'Servicio no habilitado en la sucursal' using errcode = 'P0001';
    end if;
  else
    v_service_type := coalesce(nullif(trim(coalesce(p_payload->>'service_type', '')), ''), 'preventive');
  end if;

  -- N-05: Consentimiento explícito obligatorio con versión vigente y timestamp generado por servidor
  v_privacy_accepted := coalesce(
    (p_payload->>'privacy_notice_accepted')::boolean,
    (p_payload#>>'{customer,privacy_notice_accepted}')::boolean,
    false
  );
  v_privacy_version := nullif(trim(coalesce(
    nullif(trim(coalesce(p_payload->>'privacy_notice_version', '')), ''),
    p_payload#>>'{customer,privacy_notice_version}',
    ''
  )), '');

  if not v_privacy_accepted or v_privacy_version is null then
    raise exception 'Consentimiento explícito (privacy_notice_accepted=true) y privacy_notice_version son obligatorios (PRIVACY_CONSENT_REQUIRED)'
      using errcode = '22023';
  end if;

  -- Reutilizar o crear cliente por teléfono E.164 único (timestamp generado exclusivamente en servidor)
  select id into v_cust_id from public.customers where phone = v_phone limit 1;
  if v_cust_id is null then
    insert into public.customers (
      first_name, last_name, email, phone, preferred_contact_channel,
      privacy_notice_accepted_at, privacy_notice_version
    )
    values (
      v_first_name,
      v_last_name,
      v_email,
      v_phone,
      v_channel,
      now(),
      v_privacy_version
    )
    returning id into v_cust_id;
  else
    update public.customers
    set privacy_notice_accepted_at = now(),
        privacy_notice_version = v_privacy_version
    where id = v_cust_id;
  end if;

  insert into public.vehicles (customer_id, make, model, model_year, odometer_km)
  values (v_cust_id, 'Mazda', v_model, v_year, v_odometer)
  returning id into v_veh_id;

  v_req_id := gen_random_uuid();
  v_req_number := 'REQ-DRF-' || upper(substr(replace(v_req_id::text, '-', ''), 1, 8));

  insert into public.service_requests (
    id, request_number, customer_id, vehicle_id, dealer_id, service_type, service_id,
    status, channel, customer_description, idempotency_key, request_payload_hash
  )
  values (
    v_req_id, v_req_number, v_cust_id, v_veh_id, v_dealer_id, v_service_type, v_service_id,
    'draft', v_channel, nullif(trim(coalesce(p_payload->>'message', '')), ''), v_idem_key, v_payload_hash
  );

  return jsonb_build_object(
    'ok', true,
    'idempotent_replay', false,
    'request_id', v_req_id,
    'request_number', v_req_number,
    'status', 'draft',
    'dealer_id', v_dealer_id,
    'service_id', v_service_id,
    'correlation_id', v_corr_id
  );
end;
$$;

revoke all on function public.create_draft_service_request(jsonb) from public, anon, authenticated;
grant execute on function public.create_draft_service_request(jsonb) to service_role;

-- ============================================================================
-- 5. Actualización de public.create_slot_hold (vínculo con draft + replay estricto)
-- ============================================================================
create or replace function public.create_slot_hold(
  p_slot_id uuid,
  p_channel text,
  p_hold_token text,
  p_service_id uuid default null,
  p_request_id uuid default null,
  p_ttl_minutes integer default 15
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_req record;
  v_slot record;
  v_dealer_active boolean;
  v_timezone text;
  v_local_date date;
  v_exception_closed boolean;
  v_service_enabled boolean;
  v_existing_hold record;
  v_hold_id uuid;
  v_effective_service_id uuid := p_service_id;
begin
  if p_ttl_minutes is null or p_ttl_minutes <= 0 or p_ttl_minutes > 120 then
    raise exception 'TTL de hold inválido (debe estar entre 1 y 120 minutos)'
      using errcode = '22023';
  end if;

  if length(trim(coalesce(p_hold_token, ''))) = 0 then
    raise exception 'hold_token es obligatorio'
      using errcode = '22023';
  end if;

  if p_request_id is null then
    raise exception 'request_id es obligatorio para apartar horario'
      using errcode = '22023';
  end if;

  -- Orden global de bloqueo: 1) service_requests FOR UPDATE
  select id, dealer_id, service_type, service_id, status
  into v_req
  from public.service_requests
  where id = p_request_id
  for update;

  if not found then
    raise exception 'La solicitud de servicio no existe'
      using errcode = 'P0002';
  end if;

  if v_req.status not in ('draft', 'pending_parts_verification', 'pending_approval', 'awaiting_customer_info') then
    raise exception 'La solicitud no está en estado elegible para apartar horario (%)' , v_req.status
      using errcode = 'P0001';
  end if;

  if v_req.service_id is not null and p_service_id is not null and v_req.service_id <> p_service_id then
    raise exception 'El servicio de la solicitud no coincide con el del apartado'
      using errcode = 'P0001';
  end if;

  v_effective_service_id := coalesce(p_service_id, v_req.service_id);
  if v_effective_service_id is null then
    raise exception 'service_id es obligatorio para crear un apartado en el flujo de aprobación'
      using errcode = '22023';
  end if;

  -- Idempotencia estricta por hold_token verificando que el payload no cambie
  select id, slot_id, service_id, request_id, status, expires_at
  into v_existing_hold
  from public.slot_holds
  where hold_token = p_hold_token
  limit 1;

  if found then
    if v_existing_hold.slot_id is distinct from p_slot_id
       or v_existing_hold.service_id is distinct from v_effective_service_id
       or v_existing_hold.request_id is distinct from p_request_id then
      raise exception 'Conflicto de idempotencia: hold_token reutilizado con distinto slot, servicio o solicitud'
        using errcode = '23505';
    end if;
    if v_existing_hold.status = 'active' and v_existing_hold.expires_at > now() then
      return v_existing_hold.id;
    end if;
    raise exception 'El hold_token ya fue liberado, convertido o expirado'
      using errcode = 'P0001';
  end if;

  -- Liberar holds vencidos del slot respetando orden slot_holds -> availability_slots
  with expired as (
    update public.slot_holds
    set status = 'expired',
        released_at = now()
    where slot_id = p_slot_id
      and status = 'active'
      and expires_at <= now()
    returning id
  )
  update public.availability_slots
  set held_count = greatest(0, held_count - (select count(*)::integer from expired))
  where id = p_slot_id
    and exists (select 1 from expired);

  select s.*
  into v_slot
  from public.availability_slots as s
  where s.id = p_slot_id
  for update;

  if not found then
    raise exception 'El horario solicitado no existe'
      using errcode = 'P0002';
  end if;

  if v_req.dealer_id <> v_slot.dealer_id then
    raise exception 'La sucursal de la solicitud no coincide con la del horario'
      using errcode = 'P0001';
  end if;
  if v_req.service_type <> v_slot.service_type then
    raise exception 'El tipo de servicio de la solicitud no coincide con el horario'
      using errcode = 'P0001';
  end if;
  if v_slot.service_id is not null and v_slot.service_id <> v_effective_service_id then
    raise exception 'El servicio del horario no coincide con el servicio solicitado'
      using errcode = 'P0001';
  end if;

  select d.is_active, d.timezone
  into v_dealer_active, v_timezone
  from public.dealers as d
  where d.id = v_slot.dealer_id;

  if not coalesce(v_dealer_active, false) or not v_slot.is_active then
    raise exception 'La sucursal o el horario no están activos'
      using errcode = 'P0001';
  end if;

  v_local_date := (v_slot.starts_at at time zone v_timezone)::date;

  select ex.is_closed
  into v_exception_closed
  from public.dealer_calendar_exceptions as ex
  where ex.dealer_id = v_slot.dealer_id
    and ex.exception_date = v_local_date;

  if coalesce(v_exception_closed, false) then
    raise exception 'La sucursal tiene cierre programado en esa fecha'
      using errcode = 'P0001';
  end if;

  select ds.is_active
  into v_service_enabled
  from public.dealer_services as ds
  join public.services as svc on svc.id = ds.service_id
  where ds.dealer_id = v_slot.dealer_id
    and ds.service_id = v_effective_service_id
    and svc.is_active = true
    and svc.service_category = v_slot.service_type;

  if not coalesce(v_service_enabled, false) then
    raise exception 'El servicio solicitado no está habilitado o no coincide con la categoría del horario en esta sucursal'
      using errcode = 'P0001';
  end if;

  if (v_slot.reserved_count + v_slot.held_count) >= v_slot.capacity then
    raise exception 'No hay capacidad disponible en este horario'
      using errcode = 'P0001';
  end if;

  update public.availability_slots
  set held_count = held_count + 1
  where id = p_slot_id;

  if p_request_id is not null then
    v_effective_service_id := coalesce(p_service_id, v_req.service_id);
  end if;

  insert into public.slot_holds (
    slot_id,
    dealer_id,
    service_id,
    request_id,
    channel,
    hold_token,
    status,
    expires_at
  )
  values (
    p_slot_id,
    v_slot.dealer_id,
    v_effective_service_id,
    p_request_id,
    p_channel,
    p_hold_token,
    'active',
    now() + make_interval(mins => p_ttl_minutes)
  )
  returning id into v_hold_id;

  -- Avanzar solicitud draft al flujo correspondiente en la misma transacción
  if p_request_id is not null then
    if v_req.status = 'draft' then
      update public.service_requests
      set status = case
            when v_req.service_type = 'corrective' then 'pending_parts_verification'
            else 'pending_approval'
          end,
          service_id = coalesce(service_id, v_effective_service_id),
          updated_at = now()
      where id = p_request_id;
    end if;
  end if;

  return v_hold_id;
end;
$$;

-- ============================================================================
-- 6. Alinear release_slot_hold con orden global slot_holds -> availability_slots
-- ============================================================================
create or replace function public.release_slot_hold(p_hold_token text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_hold record;
begin
  select id, slot_id, status
  into v_hold
  from public.slot_holds
  where hold_token = p_hold_token
  for update;

  if not found or v_hold.status <> 'active' then
    return false;
  end if;

  update public.slot_holds
  set status = 'released',
      released_at = now()
  where id = v_hold.id;

  update public.availability_slots
  set held_count = greatest(0, held_count - 1)
  where id = v_hold.slot_id;

  return true;
end;
$$;

-- ============================================================================
-- 7. Actualización de public.process_advisor_decision (solo decisión + valid_until 30 min + outbox)
--    Elimina la reserva directa en appointments y reserved_count.
--    Soporta authenticated (auth.uid()) y service_role (actor_user_id verificado por backend).
-- ============================================================================
create or replace function public.process_advisor_decision(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid;
  v_is_service_role boolean := (
    coalesce((select auth.role()), '') = 'service_role'
    or session_user = 'service_role'
  );
  v_request_id uuid;
  v_raw_action text;
  v_action text;
  v_idem_key text;
  v_corr_id text;
  v_expected_status text;
  v_observations text;
  v_reason text;
  v_combined_obs text;
  v_approval_ttl_min integer := 30;
  v_valid_until timestamptz;
  v_payload_hash text;

  v_advisor public.advisor_profiles%rowtype;
  v_sr public.service_requests%rowtype;
  v_dealer public.dealers%rowtype;
  v_hold public.slot_holds%rowtype;
  v_existing_ev public.approval_events%rowtype;
  v_prev_auth public.approval_events%rowtype;

  v_prev_status text;
  v_new_status text;
  v_outcome text;
  v_visible_status_es text;
  v_next_safety boolean;
  v_event_id uuid;
  v_outbox_id uuid;
  v_released_hold_id uuid;
  v_approval_version integer := 1;
  v_constraint text;
begin
  -- 1. Identidad del asesor: JWT authenticated o actor_user_id provisto exclusivamente por service_role
  if v_is_service_role and nullif(trim(coalesce(p_payload->>'actor_user_id', '')), '') is not null then
    begin
      v_uid := (p_payload->>'actor_user_id')::uuid;
    exception when invalid_text_representation then
      v_uid := null;
    end;
  else
    v_uid := (select auth.uid());
  end if;

  if v_uid is null then
    perform pg_catalog.set_config('response.status', '401', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 401,
      'outcome', 'auth_required',
      'correlation_id', coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'unknown'),
      'idempotency_key', coalesce(nullif(trim(coalesce(p_payload->>'idempotency_key', '')), ''), 'unknown'),
      'error', jsonb_build_object('code', 'AUTH_REQUIRED', 'message_es', 'Sesión o identidad de asesor requerida.')
    );
  end if;

  if p_payload is not null and jsonb_typeof(p_payload) = 'object' and (
    p_payload ? 'role'
    or (not v_is_service_role and p_payload ? 'actor_user_id')
  ) then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 400, 'outcome', 'validation_error',
      'correlation_id', coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'unknown'),
      'idempotency_key', coalesce(nullif(trim(coalesce(p_payload->>'idempotency_key', '')), ''), 'unknown'),
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Campos de autoridad no permitidos en el payload.')
    );
  end if;

  -- 2. Validar contrato de entrada
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object('ok', false, 'http_status', 400, 'outcome', 'validation_error',
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El payload debe ser un objeto JSON.'));
  end if;

  v_corr_id := coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'corr_decision');
  v_idem_key := nullif(trim(coalesce(p_payload->>'idempotency_key', '')), '');
  v_raw_action := lower(trim(coalesce(p_payload->>'action', '')));
  v_expected_status := nullif(trim(coalesce(p_payload->>'expected_status', '')), '');
  v_observations := nullif(trim(coalesce(p_payload->>'observations', '')), '');
  v_reason := nullif(trim(coalesce(p_payload->>'reason', '')), '');

  begin
    v_request_id := nullif(trim(coalesce(p_payload->>'request_id', '')), '')::uuid;
  exception when invalid_text_representation then
    v_request_id := null;
  end;

  if v_request_id is null or v_idem_key is null or v_raw_action = '' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 400, 'outcome', 'validation_error',
      'correlation_id', v_corr_id, 'idempotency_key', coalesce(v_idem_key, 'unknown'),
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'request_id, action e idempotency_key son obligatorios.')
    );
  end if;

  v_action := case v_raw_action
    when 'authorize' then 'authorize'
    when 'approve' then 'authorize'
    when 'reject' then 'reject'
    when 'parts_available' then 'mark_parts_available'
    when 'mark_parts_available' then 'mark_parts_available'
    when 'parts_unavailable' then 'mark_parts_unavailable'
    when 'mark_parts_unavailable' then 'mark_parts_unavailable'
    when 'request_more_info' then 'request_more_info'
    when 'resume_after_info' then 'resume_after_info'
    when 'escalate_safety' then 'escalate_safety'
    else v_raw_action
  end;

  if v_action not in ('authorize', 'reject', 'request_more_info', 'resume_after_info', 'mark_parts_unavailable', 'mark_parts_available', 'escalate_safety') then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 400, 'outcome', 'validation_error',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Acción no permitida.')
    );
  end if;

  v_combined_obs := nullif(trim(concat_ws(' | ', v_reason, v_observations)), '');
  if v_action in ('reject', 'request_more_info', 'resume_after_info', 'mark_parts_unavailable', 'escalate_safety') and v_combined_obs is null then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 422, 'outcome', 'validation_error',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'OBSERVATIONS_REQUIRED', 'message_es', 'Se requieren observaciones para esta acción.')
    );
  end if;

  -- 3. Validar perfil del asesor
  select * into v_advisor from public.advisor_profiles where user_id = v_uid limit 1;
  if not found or not v_advisor.is_active or v_advisor.role not in ('advisor', 'admin') then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 403, 'outcome', 'rejected',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'ADVISOR_UNAUTHORIZED', 'message_es', 'Asesor no autorizado o inactivo.')
    );
  end if;

  -- 4. Orden global: 1) service_requests FOR UPDATE
  select * into v_sr from public.service_requests where id = v_request_id for update;
  if not found then
    perform pg_catalog.set_config('response.status', '404', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 404, 'outcome', 'resource_not_found',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'RESOURCE_NOT_FOUND', 'message_es', 'Solicitud no encontrada.')
    );
  end if;

  if v_advisor.dealer_id is distinct from v_sr.dealer_id then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 403, 'outcome', 'rejected',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'DEALER_MISMATCH', 'message_es', 'No autorizado para solicitudes de otra sucursal.')
    );
  end if;

  -- 5. Idempotencia en approval_events (orden: 2) approval_events)
  v_payload_hash := encode(extensions.digest(convert_to(jsonb_build_object(
    'request_id', v_request_id, 'action', v_action, 'expected_status', v_expected_status,
    'observations', v_combined_obs
  )::text, 'UTF8'), 'sha256'), 'hex');

  select * into v_existing_ev
  from public.approval_events
  where request_id = v_request_id and idempotency_key = v_idem_key
  limit 1;

  if found then
    if v_existing_ev.actor_user_id is distinct from v_uid or v_existing_ev.request_payload_hash is distinct from v_payload_hash then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'IDEMPOTENCY_CONFLICT', 'message_es', 'Conflicto de idempotencia en decisión previa.')
      );
    end if;
    select id into v_outbox_id from public.booking_continuation_outbox where approval_event_id = v_existing_ev.id limit 1;
    perform pg_catalog.set_config('response.status', '200', true);
    return jsonb_build_object(
      'ok', true, 'http_status', 200, 'idempotent_replay', true,
      'outcome', case when v_existing_ev.action = 'authorize' then 'pending_confirmation' else 'updated' end,
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'data', jsonb_build_object(
        'request_id', v_sr.id,
        'decision_event_id', v_existing_ev.id,
        'outbox_event_id', v_outbox_id,
        'internal_status', v_sr.status,
        'valid_until', v_existing_ev.valid_until,
        'appointment_confirmed', false
      ),
      'error', null
    );
  end if;

  if v_expected_status is not null and v_sr.status <> v_expected_status then
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 409, 'outcome', 'conflict',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'El estado actual de la solicitud no coincide con expected_status.')
    );
  end if;

  if v_sr.is_safety_critical and v_action in ('authorize', 'reject') and v_advisor.role <> 'admin' then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 403, 'outcome', 'rejected',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'ADMIN_REQUIRED_FOR_SAFETY_ALERT', 'message_es', 'Las alertas críticas requieren rol admin.')
    );
  end if;

  select * into v_dealer from public.dealers where id = v_sr.dealer_id;
  v_prev_status := v_sr.status;
  v_next_safety := v_sr.is_safety_critical;

  -- 6. Protección estricta de estados terminales y matriz explícita de transiciones
  if v_prev_status in ('confirmed', 'rejected', 'cancelled', 'completed') then
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 409, 'outcome', 'conflict',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'TERMINAL_STATE', 'message_es', 'La solicitud está en un estado terminal y no puede modificarse.')
    );
  end if;

  if v_action = 'authorize' then
    if v_prev_status <> 'pending_approval' then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'Solo solicitudes en pending_approval pueden autorizarse.'));
    end if;

    -- Orden global: 2) approval_events FOR UPDATE (verificar autorización activa o expirada)
    select * into v_prev_auth
    from public.approval_events
    where request_id = v_sr.id
      and action = 'authorize'
      and superseded_at is null
    order by created_at desc
    limit 1
    for update;

    if found then
      if v_prev_auth.consumed_at is not null or v_prev_auth.consumed_appointment_id is not null then
        perform pg_catalog.set_config('response.status', '409', true);
        return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
          'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'ALREADY_CONSUMED', 'message_es', 'La autorización previa ya fue consumida.'));
      end if;
      if v_prev_auth.valid_until is not null and v_prev_auth.valid_until > now() then
        perform pg_catalog.set_config('response.status', '409', true);
        return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
          'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'AUTHORIZATION_ALREADY_ACTIVE', 'message_es', 'Ya existe una autorización vigente para esta solicitud.'));
      end if;

      -- Reautorización segura tras expiración de valid_until
      update public.approval_events
      set superseded_at = now()
      where id = v_prev_auth.id;

      update public.booking_continuation_outbox
      set status = 'cancelled',
          claim_token = null,
          processing_expires_at = null,
          updated_at = now()
      where approval_event_id = v_prev_auth.id
        and status in ('pending', 'retry_pending', 'processing', 'failed');

      v_approval_version := v_prev_auth.approval_version + 1;
    end if;

    -- Orden global: 3) slot_holds FOR UPDATE
    select * into v_hold
    from public.slot_holds
    where request_id = v_sr.id
      and status = 'active'
    order by created_at desc
    limit 1
    for update;

    if not found or v_hold.expires_at <= now() then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'HOLD_REQUIRED_OR_EXPIRED', 'message_es', 'No existe un apartado temporal vigente ligado a esta solicitud.'));
    end if;

    if v_sr.service_id is null or v_hold.service_id is distinct from v_sr.service_id or v_hold.dealer_id is distinct from v_sr.dealer_id then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'CONTEXT_MISMATCH', 'message_es', 'El apartado temporal no coincide con la sucursal o servicio de la solicitud.'));
    end if;

    v_new_status := 'pending_approval';
    v_outcome := 'pending_confirmation';
    v_visible_status_es := 'Pendiente de confirmación';
    v_valid_until := now() + make_interval(mins => v_approval_ttl_min);

  elsif v_action = 'reject' then
    if v_prev_status not in ('pending_parts_verification', 'parts_unavailable', 'pending_approval', 'awaiting_customer_info') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'No se puede rechazar en el estado actual.'));
    end if;
    v_new_status := 'rejected';
    v_outcome := 'rejected';
    v_visible_status_es := 'Rechazada';

  elsif v_action = 'mark_parts_unavailable' then
    if v_prev_status <> 'pending_parts_verification' then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'Estado inválido para marcar refacciones no disponibles.'));
    end if;
    v_new_status := 'parts_unavailable';
    v_outcome := 'parts_unavailable';
    v_visible_status_es := 'Refacciones no disponibles';

  elsif v_action = 'mark_parts_available' then
    if v_prev_status not in ('pending_parts_verification', 'parts_unavailable') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'Estado inválido para marcar refacciones disponibles.'));
    end if;
    v_new_status := 'pending_approval';
    v_outcome := 'pending_approval';
    v_visible_status_es := 'Pendiente de aprobación';

  elsif v_action = 'request_more_info' then
    if v_prev_status not in ('pending_parts_verification', 'pending_approval') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'Solo se puede solicitar más información desde revisión pendiente.'));
    end if;
    v_new_status := 'awaiting_customer_info';
    v_outcome := 'awaiting_customer_info';
    v_visible_status_es := 'En espera de información del cliente';

  elsif v_action = 'resume_after_info' then
    if v_prev_status <> 'awaiting_customer_info' then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'Solo puede reanudarse desde awaiting_customer_info.'));
    end if;
    v_new_status := case when v_sr.service_type = 'corrective' then 'pending_parts_verification' else 'pending_approval' end;
    if v_new_status = 'pending_approval' then
      select * into v_hold
      from public.slot_holds
      where request_id = v_sr.id
        and status = 'active'
        and expires_at > now()
      order by created_at desc
      limit 1
      for update;

      if not found then
        perform pg_catalog.set_config('response.status', '409', true);
        return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
          'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'HOLD_REQUIRED_OR_EXPIRED', 'message_es', 'Se requiere un apartado temporal vigente para reanudar a pending_approval.'));
      end if;
    end if;
    v_outcome := v_new_status;
    v_visible_status_es := 'Solicitud reanudada';

  elsif v_action = 'escalate_safety' then
    if v_prev_status not in ('pending_parts_verification', 'parts_unavailable', 'pending_approval', 'awaiting_customer_info') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object('ok', false, 'http_status', 409, 'outcome', 'conflict',
        'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'No se puede escalar seguridad en el estado actual.'));
    end if;
    v_next_safety := true;
    v_new_status := v_prev_status;
    v_outcome := 'safety_escalated';
    v_visible_status_es := 'Alerta crítica escalada';
  end if;

  -- Liberación atómica de hold activo y cancelación de outbox pendiente en reject o mark_parts_unavailable
  if v_action in ('reject', 'mark_parts_unavailable') then
    select * into v_hold
    from public.slot_holds
    where request_id = v_sr.id
      and status = 'active'
    order by created_at desc
    limit 1
    for update;

    if found then
      update public.slot_holds
      set status = 'released',
          released_at = now()
      where id = v_hold.id;

      update public.availability_slots
      set held_count = greatest(0, held_count - 1)
      where id = v_hold.slot_id;

      v_released_hold_id := v_hold.id;
    end if;

    update public.booking_continuation_outbox
    set status = 'cancelled',
        claim_token = null,
        processing_expires_at = null,
        updated_at = now()
    where request_id = v_sr.id
      and status in ('pending', 'retry_pending', 'processing');
  end if;

  update public.service_requests
  set status = v_new_status,
      is_safety_critical = v_next_safety,
      updated_at = now()
  where id = v_sr.id;

  v_event_id := gen_random_uuid();
  insert into public.approval_events (
    id, request_id, actor_user_id, actor_type, action, previous_status, new_status,
    observations, idempotency_key, request_payload_hash,
    dealer_id, service_id, slot_id, hold_id, valid_until, approval_version, metadata
  )
  values (
    v_event_id, v_sr.id, v_uid, 'advisor', v_action, v_prev_status, v_new_status,
    v_combined_obs, v_idem_key, v_payload_hash,
    v_sr.dealer_id, coalesce(v_sr.service_id, v_hold.service_id), v_hold.slot_id, v_hold.id, v_valid_until,
    v_approval_version,
    jsonb_build_object('correlation_id', v_corr_id, 'actor_role', v_advisor.role, 'released_hold_id', v_released_hold_id, 'approval_version', v_approval_version)
  );

  -- Encolar continuación durable en la misma transacción cuando action = authorize
  if v_action = 'authorize' then
    v_outbox_id := gen_random_uuid();
    insert into public.booking_continuation_outbox (
      id, event_type, request_id, approval_event_id, dealer_id, hold_id,
      idempotency_key, correlation_id, status, retention_until
    )
    values (
      v_outbox_id, 'approved_for_booking', v_sr.id, v_event_id, v_sr.dealer_id, v_hold.id,
      'booking-continuation:' || v_event_id::text, v_corr_id, 'pending', now() + interval '30 days'
    );
  end if;

  perform pg_catalog.set_config('response.status', '200', true);
  return jsonb_build_object(
    'ok', true,
    'http_status', 200,
    'idempotent_replay', false,
    'outcome', v_outcome,
    'correlation_id', v_corr_id,
    'idempotency_key', v_idem_key,
    'data', jsonb_build_object(
      'request_id', v_sr.id,
      'request_number', v_sr.request_number,
      'decision_event_id', v_event_id,
      'outbox_event_id', v_outbox_id,
      'action', v_action,
      'previous_status', v_prev_status,
      'internal_status', v_new_status,
      'visible_status_es', v_visible_status_es,
      'valid_until', v_valid_until,
      'released_hold_id', v_released_hold_id,
      'appointment_confirmed', false
    ),
    'error', null
  );
exception
  when unique_violation then
    get stacked diagnostics v_constraint = constraint_name;
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false, 'http_status', 409, 'outcome', 'conflict',
      'correlation_id', v_corr_id, 'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'CONCURRENCY_OR_IDEMPOTENCY_CONFLICT', 'message_es', 'Conflicto de concurrencia (' || coalesce(v_constraint, 'unique') || ').')
    );
end;
$$;

revoke all on function public.process_advisor_decision(jsonb) from public, anon;
grant execute on function public.process_advisor_decision(jsonb) to authenticated, service_role;

-- ============================================================================
-- 8. Única autoridad de confirmación: public.confirm_appointment_from_slot
-- ============================================================================
drop function if exists public.confirm_appointment_from_slot(uuid, uuid, text, uuid, text);

create or replace function public.confirm_appointment_from_slot(
  p_request_id uuid,
  p_approval_event_id uuid,
  p_hold_token text,
  p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_req record;
  v_approval record;
  v_hold record;
  v_slot record;
  v_dealer record;
  v_exception_closed boolean;
  v_existing_appt record;
  v_appt_id uuid;
  v_conf_code text;
  v_confirmed_at timestamptz;
  v_attempt integer := 0;
  v_booking_hash text;
  v_service_enabled boolean;
begin
  if p_request_id is null or p_approval_event_id is null or length(trim(coalesce(p_hold_token, ''))) = 0 or length(trim(coalesce(p_idempotency_key, ''))) = 0 then
    raise exception 'request_id, approval_event_id, hold_token e idempotency_key son obligatorios'
      using errcode = '22023';
  end if;

  v_booking_hash := encode(extensions.digest(convert_to(jsonb_build_object(
    'request_id', p_request_id,
    'approval_event_id', p_approval_event_id,
    'hold_token', p_hold_token
  )::text, 'UTF8'), 'sha256'), 'hex');

  -- Orden global de bloqueos: 1) service_requests -> 2) approval_events -> 3) slot_holds -> 4) availability_slots
  select id, dealer_id, service_type, service_id, status
  into v_req
  from public.service_requests
  where id = p_request_id
  for update;

  if not found then
    raise exception 'La solicitud de servicio no existe' using errcode = 'P0002';
  end if;

  select * into v_approval
  from public.approval_events
  where id = p_approval_event_id
  for update;

  if not found or v_approval.request_id <> p_request_id or v_approval.action not in ('authorize', 'approve') then
    raise exception 'Evento de aprobación inválido o no corresponde a la solicitud' using errcode = 'P0001';
  end if;

  select * into v_hold
  from public.slot_holds
  where hold_token = p_hold_token
  for update;

  if not found then
    raise exception 'El apartado temporal (hold) no existe' using errcode = 'P0002';
  end if;

  -- Idempotencia estricta por booking_idempotency_key persistida
  select id, request_id, slot_id, hold_id, status, confirmation_code, confirmed_at, booking_payload_hash
  into v_existing_appt
  from public.appointments
  where booking_idempotency_key = p_idempotency_key
  limit 1;

  if found then
    if v_existing_appt.booking_payload_hash is distinct from v_booking_hash then
      raise exception 'Conflicto de idempotencia: idempotency_key reutilizado con distinto contexto de reserva'
        using errcode = '23505';
    end if;
    return jsonb_build_object(
      'ok', true,
      'idempotent_replay', true,
      'appointment_id', v_existing_appt.id,
      'request_id', v_existing_appt.request_id,
      'slot_id', v_existing_appt.slot_id,
      'hold_id', v_existing_appt.hold_id,
      'status', v_existing_appt.status,
      'confirmation_code', v_existing_appt.confirmation_code,
      'confirmed_at', v_existing_appt.confirmed_at
    );
  end if;

  if v_approval.superseded_at is not null then
    raise exception 'La aprobación humana fue reemplazada por una reautorización posterior' using errcode = 'P0001';
  end if;

  -- N-04: Si la aprobación ya fue consumida, permitir recuperación idempotente solo si corresponde exactamente al mismo contexto
  if v_approval.consumed_at is not null or v_approval.consumed_appointment_id is not null then
    if v_approval.consumed_at is null or v_approval.consumed_appointment_id is null then
      raise exception 'Estado inconsistente de consumo en aprobación' using errcode = 'P0001';
    end if;

    select id, request_id, slot_id, hold_id, status, confirmation_code, confirmed_at, booking_payload_hash
    into v_existing_appt
    from public.appointments
    where id = v_approval.consumed_appointment_id;

    if found
       and v_existing_appt.status = 'confirmed'
       and v_existing_appt.request_id = p_request_id
       and v_existing_appt.hold_id = v_hold.id
       and v_existing_appt.booking_payload_hash = v_booking_hash then
      return jsonb_build_object(
        'ok', true,
        'idempotent_replay', true,
        'appointment_id', v_existing_appt.id,
        'request_id', v_existing_appt.request_id,
        'slot_id', v_existing_appt.slot_id,
        'hold_id', v_existing_appt.hold_id,
        'status', v_existing_appt.status,
        'confirmation_code', v_existing_appt.confirmation_code,
        'confirmed_at', v_existing_appt.confirmed_at
      );
    end if;

    raise exception 'La aprobación ya fue consumida con otro contexto' using errcode = 'P0001';
  end if;

  if v_req.status <> 'pending_approval' then
    raise exception 'La solicitud no está en estado pending_approval (%)' , v_req.status using errcode = 'P0001';
  end if;

  if v_approval.valid_until is null or v_approval.valid_until <= now() then
    raise exception 'La aprobación humana ha expirado (valid_until vencido)' using errcode = 'P0001';
  end if;

  -- Cotejo estricto sin COALESCE de todas las relaciones entre request, approval, hold y slot
  if v_req.service_id is null then
    raise exception 'La solicitud no tiene un service_id válido asignado' using errcode = 'P0001';
  end if;

  if v_approval.dealer_id is distinct from v_req.dealer_id
     or v_approval.service_id is distinct from v_req.service_id
     or v_approval.hold_id is distinct from v_hold.id
     or v_approval.slot_id is distinct from v_hold.slot_id then
    raise exception 'Inconsistencia entre el evento de aprobación y la solicitud/apartado' using errcode = 'P0001';
  end if;

  if v_hold.request_id is distinct from p_request_id
     or v_hold.dealer_id is distinct from v_req.dealer_id
     or v_hold.service_id is distinct from v_req.service_id then
    raise exception 'El hold no corresponde a la solicitud, sucursal o servicio' using errcode = 'P0001';
  end if;

  if v_hold.status <> 'active' or v_hold.expires_at <= now() then
    raise exception 'El apartado temporal (hold) no es válido, fue liberado o ha expirado' using errcode = 'P0001';
  end if;

  -- 4) Bloqueo de availability_slots (siempre después de slot_holds)
  select * into v_slot
  from public.availability_slots
  where id = v_hold.slot_id
  for update;

  if not found or not v_slot.is_active then
    raise exception 'El horario no existe o está inactivo' using errcode = 'P0001';
  end if;

  if v_slot.dealer_id is distinct from v_req.dealer_id
     or v_slot.service_type is distinct from v_req.service_type
     or (v_slot.service_id is not null and v_slot.service_id is distinct from v_req.service_id) then
    raise exception 'El horario no coincide con la sucursal o servicio aprobado' using errcode = 'P0001';
  end if;

  select ds.is_active into v_service_enabled
  from public.dealer_services as ds
  join public.services as svc on svc.id = ds.service_id
  where ds.dealer_id = v_req.dealer_id
    and ds.service_id = v_req.service_id
    and svc.is_active = true
    and svc.service_category = v_req.service_type;

  if not coalesce(v_service_enabled, false) then
    raise exception 'El servicio ya no se encuentra activo o habilitado en la sucursal' using errcode = 'P0001';
  end if;

  select id, code, timezone, is_active into v_dealer from public.dealers where id = v_slot.dealer_id;
  if not coalesce(v_dealer.is_active, false) then
    raise exception 'La sucursal está inactiva' using errcode = 'P0001';
  end if;

  select ex.is_closed into v_exception_closed
  from public.dealer_calendar_exceptions as ex
  where ex.dealer_id = v_slot.dealer_id
    and ex.exception_date = (v_slot.starts_at at time zone v_dealer.timezone)::date;

  if coalesce(v_exception_closed, false) then
    raise exception 'La sucursal tiene cierre programado en esa fecha' using errcode = 'P0001';
  end if;

  if v_slot.held_count < 1 or (v_slot.reserved_count + v_slot.held_count) > v_slot.capacity then
    raise exception 'Capacidad inconsistente o agotada en el horario' using errcode = 'P0001';
  end if;

  -- Convertir hold -> reserved
  update public.slot_holds
  set status = 'converted',
      converted_at = now()
  where id = v_hold.id;

  update public.availability_slots
  set held_count = greatest(0, held_count - 1),
      reserved_count = reserved_count + 1
  where id = v_slot.id;

  v_appt_id := gen_random_uuid();
  v_confirmed_at := now();

  -- Generación server-side de confirmation_code único con reintento acotado ante colisión
  loop
    v_attempt := v_attempt + 1;
    v_conf_code := 'CONF-' || replace(coalesce(v_dealer.code, 'SYN'), '-', '') || '-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 8));
    begin
      insert into public.appointments (
        id, request_id, slot_id, dealer_id, service_id, hold_id, status, confirmation_code, confirmed_at,
        booking_idempotency_key, booking_payload_hash
      )
      values (
        v_appt_id, p_request_id, v_slot.id, v_req.dealer_id, v_req.service_id,
        v_hold.id, 'confirmed', v_conf_code, v_confirmed_at,
        p_idempotency_key, v_booking_hash
      );
      exit;
    exception when unique_violation then
      if v_attempt >= 3 then
        raise;
      end if;
    end;
  end loop;

  update public.approval_events
  set consumed_at = v_confirmed_at,
      consumed_appointment_id = v_appt_id
  where id = v_approval.id;

  update public.service_requests
  set status = 'confirmed',
      updated_at = v_confirmed_at
  where id = p_request_id;

  return jsonb_build_object(
    'ok', true,
    'idempotent_replay', false,
    'appointment_id', v_appt_id,
    'request_id', p_request_id,
    'slot_id', v_slot.id,
    'hold_id', v_hold.id,
    'status', 'confirmed',
    'confirmation_code', v_conf_code,
    'confirmed_at', v_confirmed_at
  );
end;
$$;

revoke all on function public.confirm_appointment_from_slot(uuid, uuid, text, text) from public, anon, authenticated;
grant execute on function public.confirm_appointment_from_slot(uuid, uuid, text, text) to service_role;

-- ============================================================================
-- 9. RPCs de Outbox: claim, record_result (con claim_token), requeue y purge
-- ============================================================================
create or replace function public.claim_booking_continuation(
  p_limit integer default 10,
  p_lease_seconds integer default 60
)
returns setof public.booking_continuation_outbox
language plpgsql
security definer
set search_path = ''
as $$
begin
  -- H-05: Transicionar automáticamente a failed los eventos cuyo lease venció en el último intento
  update public.booking_continuation_outbox
  set status = 'failed',
      claim_token = null,
      processing_expires_at = null,
      last_error_code = 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS',
      last_error_message_sanitized = 'El worker excedió el tiempo máximo de procesamiento en el último intento.',
      updated_at = now()
  where status = 'processing'
    and processing_expires_at is not null
    and processing_expires_at <= now()
    and attempt_count >= max_attempts;

  return query
  with candidates as (
    select id
    from public.booking_continuation_outbox
    where (
      status in ('pending', 'retry_pending')
      and next_retry_at <= now()
      and attempt_count < max_attempts
    ) or (
      status = 'processing'
      and processing_expires_at is not null
      and processing_expires_at <= now()
      and attempt_count < max_attempts
    )
    order by next_retry_at asc, created_at asc
    limit greatest(1, least(coalesce(p_limit, 10), 100))
    for update skip locked
  )
  update public.booking_continuation_outbox as o
  set status = 'processing',
      attempt_count = o.attempt_count + 1,
      claim_token = gen_random_uuid(),
      processing_started_at = now(),
      processing_expires_at = now() + make_interval(secs => greatest(5, least(coalesce(p_lease_seconds, 60), 600))),
      updated_at = now()
  from candidates as c
  where o.id = c.id
  returning o.*;
end;
$$;

drop function if exists public.record_booking_continuation_result(uuid, boolean, uuid, text, text);

create or replace function public.record_booking_continuation_result(
  p_outbox_id uuid,
  p_success boolean,
  p_appointment_id uuid default null,
  p_error_code text default null,
  p_error_message text default null,
  p_claim_token uuid default null
)
returns public.booking_continuation_outbox
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_row public.booking_continuation_outbox%rowtype;
  v_appt_ok boolean;
  v_backoff interval;
  v_safe_code text;
  v_safe_msg text;
begin
  select * into v_row
  from public.booking_continuation_outbox
  where id = p_outbox_id
  for update;

  if not found then
    raise exception 'Evento de outbox no encontrado' using errcode = 'P0002';
  end if;

  if v_row.status <> 'processing' then
    raise exception 'El evento de outbox no está en estado processing (%)' , v_row.status using errcode = 'P0001';
  end if;

  if v_row.processing_expires_at is null or v_row.processing_expires_at < now() then
    raise exception 'El lease del worker ha expirado; resultado rechazado' using errcode = 'P0001';
  end if;

  if p_claim_token is null or v_row.claim_token is distinct from p_claim_token then
    raise exception 'Claim token inválido o perteneciente a un worker obsoleto' using errcode = 'P0001';
  end if;

  if p_success then
    if p_appointment_id is null then
      raise exception 'appointment_id es obligatorio cuando p_success = true' using errcode = '22023';
    end if;

    select exists (
      select 1
      from public.appointments as a
      join public.approval_events as ae on ae.consumed_appointment_id = a.id
      where a.id = p_appointment_id
        and a.status = 'confirmed'
        and a.request_id = v_row.request_id
        and a.dealer_id = v_row.dealer_id
        and a.hold_id = v_row.hold_id
        and ae.id = v_row.approval_event_id
    ) into v_appt_ok;

    if not coalesce(v_appt_ok, false) then
      raise exception 'La cita proporcionada no existe confirmada o no corresponde al evento/solicitud' using errcode = 'P0001';
    end if;

    update public.booking_continuation_outbox
    set status = 'processed',
        processed_at = now(),
        appointment_id = p_appointment_id,
        claim_token = null,
        processing_expires_at = null,
        last_error_code = null,
        last_error_message_sanitized = null,
        updated_at = now()
    where id = p_outbox_id
    returning * into v_row;

    return v_row;
  end if;

  -- M-04: Catálogo allowlist y mensaje sanitizado generado exclusivamente en servidor
  v_safe_code := case upper(coalesce(nullif(trim(p_error_code), ''), 'INTERNAL_ERROR'))
    when 'UPSTREAM_TIMEOUT' then 'UPSTREAM_TIMEOUT'
    when 'UPSTREAM_503' then 'UPSTREAM_503'
    when 'UPSTREAM_5XX' then 'UPSTREAM_5XX'
    when 'HOLD_EXPIRED' then 'HOLD_EXPIRED'
    when 'APPROVAL_EXPIRED' then 'APPROVAL_EXPIRED'
    when 'SLOT_UNAVAILABLE' then 'SLOT_UNAVAILABLE'
    when 'VALIDATION_ERROR' then 'VALIDATION_ERROR'
    when 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS' then 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS'
    else 'INTERNAL_ERROR'
  end;

  v_safe_msg := case v_safe_code
    when 'UPSTREAM_TIMEOUT' then 'Tiempo de espera agotado al invocar el servicio de confirmación.'
    when 'UPSTREAM_503' then 'Servicio temporalmente no disponible; reintento programado.'
    when 'UPSTREAM_5XX' then 'Error transitorio en servicio interno; reintento programado.'
    when 'HOLD_EXPIRED' then 'El apartado temporal venció antes de confirmar.'
    when 'APPROVAL_EXPIRED' then 'La autorización humana superó la vigencia de 30 minutos.'
    when 'SLOT_UNAVAILABLE' then 'El horario ya no cuenta con disponibilidad.'
    when 'VALIDATION_ERROR' then 'Error de validación de datos al confirmar.'
    when 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS' then 'El worker excedió el tiempo de procesamiento en el último intento.'
    else 'Error interno controlado durante la continuación de reserva.'
  end;

  -- Backoff aprobado: 30s, 1m, 2m, 5m, 15m (con max_attempts = 6)
  v_backoff := case v_row.attempt_count
    when 1 then interval '30 seconds'
    when 2 then interval '1 minute'
    when 3 then interval '2 minutes'
    when 4 then interval '5 minutes'
    else interval '15 minutes'
  end;

  update public.booking_continuation_outbox
  set status = case when v_row.attempt_count >= v_row.max_attempts then 'failed' else 'retry_pending' end,
      next_retry_at = now() + v_backoff,
      claim_token = null,
      processing_expires_at = null,
      last_error_code = v_safe_code,
      last_error_message_sanitized = v_safe_msg,
      updated_at = now()
  where id = p_outbox_id
  returning * into v_row;

  return v_row;
end;
$$;

create or replace function public.requeue_failed_booking_continuation(p_outbox_id uuid)
returns public.booking_continuation_outbox
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_meta record;
  v_row public.booking_continuation_outbox%rowtype;
  v_req_status text;
  v_ev record;
  v_hold record;
begin
  -- P0: Leer referencias sin bloquear primero para respetar estrictamente el orden global de bloqueos
  select request_id, approval_event_id, hold_id
  into v_meta
  from public.booking_continuation_outbox
  where id = p_outbox_id;

  if not found then
    raise exception 'Evento de outbox no encontrado' using errcode = 'P0002';
  end if;

  -- Orden global: 1) service_requests -> 2) approval_events -> 3) slot_holds -> 4) booking_continuation_outbox
  select status into v_req_status
  from public.service_requests
  where id = v_meta.request_id
  for update;

  if not found or v_req_status <> 'pending_approval' then
    raise exception 'La solicitud no está en pending_approval (%)' , coalesce(v_req_status, 'missing') using errcode = 'P0001';
  end if;

  select valid_until, consumed_at, superseded_at
  into v_ev
  from public.approval_events
  where id = v_meta.approval_event_id
  for update;

  if not found or v_ev.consumed_at is not null or v_ev.superseded_at is not null or v_ev.valid_until is null or v_ev.valid_until <= now() then
    raise exception 'La autorización asociada ya fue consumida, reemplazada o expiró' using errcode = 'P0001';
  end if;

  select status, expires_at
  into v_hold
  from public.slot_holds
  where id = v_meta.hold_id
  for update;

  if not found or v_hold.status <> 'active' or v_hold.expires_at <= now() then
    raise exception 'El hold asociado ya no está activo o expiró' using errcode = 'P0001';
  end if;

  select * into v_row
  from public.booking_continuation_outbox
  where id = p_outbox_id
  for update;

  if not found or v_row.status <> 'failed' then
    raise exception 'Solo eventos en estado failed pueden reencolarse manualmente (%)' , coalesce(v_row.status, 'missing') using errcode = 'P0001';
  end if;

  if v_row.request_id <> v_meta.request_id or v_row.approval_event_id <> v_meta.approval_event_id or v_row.hold_id <> v_meta.hold_id then
    raise exception 'Inconsistencia concurrente en referencias de outbox' using errcode = 'P0001';
  end if;

  update public.booking_continuation_outbox
  set status = 'pending',
      attempt_count = 0,
      claim_token = null,
      next_retry_at = now(),
      processing_started_at = null,
      processing_expires_at = null,
      updated_at = now()
  where id = p_outbox_id
  returning * into v_row;

  return v_row;
end;
$$;

create or replace function public.purge_expired_booking_outbox()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_deleted integer := 0;
begin
  delete from public.booking_continuation_outbox
  where status in ('processed', 'cancelled')
    and retention_until < now();
  get diagnostics v_deleted = row_count;
  return v_deleted;
end;
$$;

revoke all on function public.claim_booking_continuation(integer, integer) from public, anon, authenticated;
revoke all on function public.record_booking_continuation_result(uuid, boolean, uuid, text, text, uuid) from public, anon, authenticated;
revoke all on function public.requeue_failed_booking_continuation(uuid) from public, anon, authenticated;
revoke all on function public.purge_expired_booking_outbox() from public, anon, authenticated;

grant execute on function public.claim_booking_continuation(integer, integer) to service_role;
grant execute on function public.record_booking_continuation_result(uuid, boolean, uuid, text, text, uuid) to service_role;
grant execute on function public.requeue_failed_booking_continuation(uuid) to service_role;
grant execute on function public.purge_expired_booking_outbox() to service_role;

-- ============================================================================
-- 10. H-07 / P0 / N-06: Blindaje estricto contra confirmación sin cita válida
-- ============================================================================
create or replace function public.enforce_appointment_before_request_confirm()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  -- P0: Sin bypass por prefijo REQ-HIST-* ni por rol; todo INSERT o UPDATE a confirmed exige cita válida
  if new.status = 'confirmed' and (tg_op = 'INSERT' or old.status is distinct from 'confirmed') then
    if not exists (
      select 1
      from public.appointments as a
      where a.request_id = new.id
        and a.status = 'confirmed'
    ) then
      raise exception 'No se puede marcar una solicitud como confirmed sin una cita válida en appointments'
        using errcode = 'P0001';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_service_requests_require_appointment_on_confirm on public.service_requests;
create trigger trg_service_requests_require_appointment_on_confirm
  before insert or update of status on public.service_requests
  for each row
  execute function public.enforce_appointment_before_request_confirm();

-- N-06: Neutralizar auto-confirmación preventiva sin cita en create_service_request (007)
-- con verificación explícita de patrones esperados y postcondición sobre la definición final.
do $$
declare
  v_def text;
  v_final_def text;
begin
  select pg_get_functiondef('public.create_service_request(jsonb)'::regprocedure) into v_def;
  if v_def is null then
    raise exception 'Postcondición N-06 fallida: no existe public.create_service_request(jsonb)';
  end if;

  if position('when v_service_type = ''preventive'' and not v_is_safety then ''confirmed''' in v_def) = 0 then
    raise exception 'N-06 fallido: no se encontró la rama de auto-confirmación esperada en create_service_request(jsonb)';
  end if;
  if position('when ''confirmed'' then ''Cita confirmada''' in v_def) = 0 then
    raise exception 'N-06 fallido: no se encontró el label Cita confirmada en create_service_request(jsonb)';
  end if;
  if position('if v_internal_status = ''confirmed'' then' in v_def) = 0 then
    raise exception 'N-06 fallido: no se encontró la inserción preventive_auto_confirm en create_service_request(jsonb)';
  end if;

  v_def := replace(v_def, 'when v_service_type = ''preventive'' and not v_is_safety then ''confirmed''', 'when v_service_type = ''preventive'' and not v_is_safety then ''pending_approval''');
  v_def := replace(v_def, 'v_visible_status_es := case v_internal_status
      when ''confirmed'' then ''Cita confirmada''', 'v_visible_status_es := case v_internal_status
      when ''pending_approval'' then ''Pendiente de confirmación''');
  v_def := replace(v_def, 'if v_internal_status = ''confirmed'' then
      insert into public.approval_events (
        request_id, actor_user_id, actor_type, action, previous_status, new_status, observations
      ) values (
        v_req_id, null, ''system'', ''preventive_auto_confirm'', ''draft'', ''confirmed'', ''Confirmación preventiva inicial vía RPC.''
      );
    end if;', '-- N-06: auto-confirmación preventiva deshabilitada; la confirmación ocurre únicamente vía confirm_appointment_from_slot.');

  -- N-05 en RPC 007: exigir privacy_notice_version no vacío y persistir versión + timestamp servidor
  if position('v_privacy_ok := coalesce((v_cust_obj->>''privacy_notice_accepted'')::boolean, false);' in v_def) = 0 then
    raise exception 'N-05 fallido: no se encontró validación de privacy_notice_accepted en create_service_request(jsonb)';
  end if;

  v_def := replace(
    v_def,
    'v_privacy_ok := coalesce((v_cust_obj->>''privacy_notice_accepted'')::boolean, false);
  if not v_privacy_ok then',
    'v_privacy_ok := coalesce((v_cust_obj->>''privacy_notice_accepted'')::boolean, false);
  if not v_privacy_ok or nullif(trim(coalesce(nullif(trim(coalesce(v_cust_obj->>''privacy_notice_version'', '''')), ''''), p_payload->>''privacy_notice_version'', '''')), '''') is null then'
  );

  v_def := replace(
    v_def,
    'marketing_opt_in, privacy_notice_accepted_at, terms_accepted_at',
    'marketing_opt_in, privacy_notice_accepted_at, privacy_notice_version, terms_accepted_at'
  );

  v_def := replace(
    v_def,
    'v_marketing_opt_in,
        now(),
        case when v_terms_ok then now() else null end',
    'v_marketing_opt_in,
        now(),
        nullif(trim(coalesce(nullif(trim(coalesce(v_cust_obj->>''privacy_notice_version'', '''')), ''''), p_payload->>''privacy_notice_version'', '''')), ''''),
        case when v_terms_ok then now() else null end'
  );

  v_def := replace(
    v_def,
    'insert into public.service_requests (',
    'update public.customers
    set privacy_notice_accepted_at = now(),
        privacy_notice_version = nullif(trim(coalesce(nullif(trim(coalesce(v_cust_obj->>''privacy_notice_version'', '''')), ''''), p_payload->>''privacy_notice_version'', '''')), '''')
    where id = v_cust_id;

    insert into public.service_requests ('
  );

  execute v_def;

  select pg_get_functiondef('public.create_service_request(jsonb)'::regprocedure) into v_final_def;
  if position('then ''confirmed''' in v_final_def) > 0 then
    raise exception 'Postcondición N-06 fallida: create_service_request(jsonb) aún contiene asignación a confirmed';
  end if;
  if position('preventive_auto_confirm' in v_final_def) > 0 then
    raise exception 'Postcondición N-06 fallida: create_service_request(jsonb) aún contiene preventive_auto_confirm';
  end if;
  if position('if v_internal_status = ''confirmed''' in v_final_def) > 0 then
    raise exception 'Postcondición N-06 fallida: create_service_request(jsonb) aún contiene rama if confirmed';
  end if;
end
$$;
