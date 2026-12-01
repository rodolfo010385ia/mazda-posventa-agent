-- Migración 019 (aditiva): Confirmación de citas de mantenimiento preventivo por correo del cliente (ventana de 1 hora).
-- No modifica las migraciones congeladas 013–016 ni altera el flujo HITL para correctivos / señales críticas.

create table if not exists public.customer_email_confirmations (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references public.service_requests(id) on delete cascade,
  hold_id uuid not null references public.slot_holds(id) on delete cascade,
  dealer_id uuid not null references public.dealers(id),
  email_to text not null,
  token_hash text not null unique,
  expires_at timestamptz not null,
  confirmed_at timestamptz,
  appointment_id uuid references public.appointments(id),
  delivery_status text not null default 'pending'
    check (delivery_status in ('pending', 'sent', 'failed', 'skipped')),
  delivery_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_customer_email_conf_hold unique (hold_id)
);

comment on table public.customer_email_confirmations is 'Tokens hasheados de confirmación por correo para citas de mantenimiento preventivo (vigencia 1 hora).';

create index if not exists idx_customer_email_conf_request
  on public.customer_email_confirmations(request_id);
create index if not exists idx_customer_email_conf_expires
  on public.customer_email_confirmations(expires_at)
  where confirmed_at is null;

alter table public.customer_email_confirmations enable row level security;

revoke all on table public.customer_email_confirmations from public, anon, authenticated;
grant select, insert, update, delete on table public.customer_email_confirmations to service_role;

-- RPC transaccional para confirmar una cita preventiva mediante el token del correo dentro de la ventana de 1 hora.
create or replace function public.confirm_preventive_appointment_by_token(
  p_token_hash text,
  p_idempotency_key text default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_conf record;
  v_req record;
  v_hold record;
  v_slot record;
  v_dealer record;
  v_existing_appt record;
  v_service_enabled boolean;
  v_exception_closed boolean;
  v_appt_id uuid;
  v_confirmed_at timestamptz;
  v_conf_code text;
  v_idem_key text;
  v_booking_hash text;
  v_attempt integer := 0;
begin
  if length(trim(coalesce(p_token_hash, ''))) < 32 then
    raise exception 'Token de confirmación inválido' using errcode = '22023';
  end if;

  -- 1) Bloquear registro de confirmación por correo
  select *
  into v_conf
  from public.customer_email_confirmations
  where token_hash = trim(p_token_hash)
  for update;

  if not found then
    raise exception 'El enlace de confirmación no es válido o no existe' using errcode = 'P0002';
  end if;

  -- Si ya fue confirmada previamente, devolver replay idempotente
  if v_conf.confirmed_at is not null and v_conf.appointment_id is not null then
    select id, request_id, slot_id, dealer_id, service_id, hold_id, status, confirmation_code, confirmed_at
    into v_existing_appt
    from public.appointments
    where id = v_conf.appointment_id;

    if found then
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
  end if;

  -- 2) Orden canónico de bloqueos: service_requests -> slot_holds -> availability_slots
  select id, dealer_id, service_type, service_id, status, is_safety_critical
  into v_req
  from public.service_requests
  where id = v_conf.request_id
  for update;

  if not found then
    raise exception 'La solicitud asociada ya no existe' using errcode = 'P0002';
  end if;

  if v_req.service_type <> 'preventive' or coalesce(v_req.is_safety_critical, false) then
    raise exception 'Esta solicitud requiere validación de un asesor humano y no puede autoconfirmarse por correo'
      using errcode = 'P0001';
  end if;

  if v_req.status not in ('draft', 'pending_approval', 'awaiting_customer_info') then
    raise exception 'La solicitud ya no es elegible para confirmación (%)' , v_req.status
      using errcode = 'P0001';
  end if;

  select *
  into v_hold
  from public.slot_holds
  where id = v_conf.hold_id
  for update;

  if not found then
    raise exception 'El apartado temporal ya no existe' using errcode = 'P0002';
  end if;

  -- Si venció la hora o el hold ya fue liberado/expirado, liberar si seguía activo y rechazar
  if v_conf.expires_at <= now() or v_hold.expires_at <= now() or v_hold.status <> 'active' then
    if v_hold.status = 'active' then
      select * into v_slot from public.availability_slots where id = v_hold.slot_id for update;
      update public.slot_holds
      set status = 'expired', released_at = now()
      where id = v_hold.id;
      if found then
        update public.availability_slots
        set held_count = greatest(0, held_count - 1)
        where id = v_hold.slot_id;
      end if;
    end if;
    raise exception 'El plazo de 1 hora para confirmar expiró y el horario fue liberado. Por favor vuelve a generar tu cita.'
      using errcode = 'P0001';
  end if;

  select *
  into v_slot
  from public.availability_slots
  where id = v_hold.slot_id
  for update;

  if not found or not v_slot.is_active then
    raise exception 'El horario seleccionado ya no está disponible' using errcode = 'P0001';
  end if;

  select ds.is_active into v_service_enabled
  from public.dealer_services as ds
  join public.services as svc on svc.id = ds.service_id
  where ds.dealer_id = v_req.dealer_id
    and ds.service_id = coalesce(v_hold.service_id, v_req.service_id)
    and svc.is_active = true
    and svc.service_category = 'preventive';

  if not coalesce(v_service_enabled, false) then
    raise exception 'El servicio preventivo ya no está habilitado en esta sucursal' using errcode = 'P0001';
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
    raise exception 'Capacidad agotada o inconsistente en el horario' using errcode = 'P0001';
  end if;

  -- Convertir hold -> reserva confirmada y bloquear definitivamente el slot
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
  v_idem_key := coalesce(nullif(trim(p_idempotency_key), ''), 'email_conf_' || v_conf.id::text);
  v_booking_hash := encode(extensions.digest(convert_to(jsonb_build_object(
    'request_id', v_req.id,
    'hold_id', v_hold.id,
    'token_hash', v_conf.token_hash
  )::text, 'UTF8'), 'sha256'), 'hex');

  loop
    v_attempt := v_attempt + 1;
    v_conf_code := 'CONF-' || replace(coalesce(v_dealer.code, 'SYN'), '-', '') || '-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 8));
    begin
      insert into public.appointments (
        id, request_id, slot_id, dealer_id, service_id, hold_id, status, confirmation_code, confirmed_at,
        booking_idempotency_key, booking_payload_hash
      )
      values (
        v_appt_id, v_req.id, v_slot.id, v_req.dealer_id, coalesce(v_hold.service_id, v_req.service_id),
        v_hold.id, 'confirmed', v_conf_code, v_confirmed_at,
        v_idem_key, v_booking_hash
      );
      exit;
    exception
      when unique_violation then
        if v_attempt >= 5 then
          raise;
        end if;
    end;
  end loop;

  update public.service_requests
  set status = 'confirmed',
      preferred_slot_start = v_slot.starts_at,
      preferred_slot_end = v_slot.ends_at,
      updated_at = now()
  where id = v_req.id;

  update public.customer_email_confirmations
  set confirmed_at = v_confirmed_at,
      appointment_id = v_appt_id,
      updated_at = now()
  where id = v_conf.id;

  return jsonb_build_object(
    'ok', true,
    'idempotent_replay', false,
    'appointment_id', v_appt_id,
    'request_id', v_req.id,
    'slot_id', v_slot.id,
    'hold_id', v_hold.id,
    'status', 'confirmed',
    'confirmation_code', v_conf_code,
    'confirmed_at', v_confirmed_at
  );
end;
$$;

revoke all on function public.confirm_preventive_appointment_by_token(text, text) from public, anon, authenticated;
grant execute on function public.confirm_preventive_appointment_by_token(text, text) to service_role;
