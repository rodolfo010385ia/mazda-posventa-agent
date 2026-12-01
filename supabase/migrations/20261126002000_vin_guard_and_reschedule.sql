-- Migración 020: Validación de citas activas por VIN y soporte transaccional de reagendamiento preventivo por correo

-- 1) Índice de búsqueda rápida por VIN normalizado en public.vehicles
create index if not exists idx_vehicles_vin_demo_upper
  on public.vehicles ((upper(trim(vin_demo))))
  where vin_demo is not null and length(trim(vin_demo)) > 0;

-- 2) Función RPC para verificar si un VIN ya cuenta con una cita confirmada o apartado activo vigente
create or replace function public.check_active_booking_by_vin(
  p_vin text,
  p_exclude_request_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_vin text;
  v_hit record;
begin
  v_vin := upper(trim(coalesce(p_vin, '')));
  if v_vin = '' then
    return jsonb_build_object('has_active_booking', false);
  end if;

  -- Prioridad 1: Cita confirmada vigente (futura o en curso)
  select
    sr.id as request_id,
    sr.request_number,
    'confirmed'::text as booking_status,
    d.code as dealer_code,
    d.name as dealer_name,
    d.timezone as dealer_timezone,
    a.confirmation_code,
    s.starts_at,
    s.ends_at
  into v_hit
  from public.vehicles as v
  join public.service_requests as sr on sr.vehicle_id = v.id
  join public.appointments as a on a.request_id = sr.id and a.status = 'confirmed'
  join public.availability_slots as s on s.id = a.slot_id
  join public.dealers as d on d.id = a.dealer_id
  where upper(trim(coalesce(v.vin_demo, ''))) = v_vin
    and (p_exclude_request_id is null or sr.id <> p_exclude_request_id)
    and s.ends_at > now()
  order by s.starts_at asc
  limit 1;

  if found then
    return jsonb_build_object(
      'has_active_booking', true,
      'booking_type', 'appointment',
      'request_id', v_hit.request_id,
      'request_number', v_hit.request_number,
      'status', v_hit.booking_status,
      'confirmation_code', v_hit.confirmation_code,
      'dealer_code', v_hit.dealer_code,
      'dealer_name', v_hit.dealer_name,
      'dealer_timezone', v_hit.dealer_timezone,
      'starts_at', v_hit.starts_at,
      'ends_at', v_hit.ends_at
    );
  end if;

  -- Prioridad 2: Apartado temporal activo vigente (hold sin vencer)
  select
    sr.id as request_id,
    sr.request_number,
    sr.status as booking_status,
    d.code as dealer_code,
    d.name as dealer_name,
    d.timezone as dealer_timezone,
    h.expires_at,
    s.starts_at,
    s.ends_at
  into v_hit
  from public.vehicles as v
  join public.service_requests as sr on sr.vehicle_id = v.id
  join public.slot_holds as h on h.request_id = sr.id and h.status = 'active' and h.expires_at > now()
  join public.availability_slots as s on s.id = h.slot_id
  join public.dealers as d on d.id = h.dealer_id
  where upper(trim(coalesce(v.vin_demo, ''))) = v_vin
    and (p_exclude_request_id is null or sr.id <> p_exclude_request_id)
    and sr.status not in ('cancelled', 'rejected', 'expired')
  order by h.expires_at desc
  limit 1;

  if found then
    return jsonb_build_object(
      'has_active_booking', true,
      'booking_type', 'hold',
      'request_id', v_hit.request_id,
      'request_number', v_hit.request_number,
      'status', v_hit.booking_status,
      'dealer_code', v_hit.dealer_code,
      'dealer_name', v_hit.dealer_name,
      'dealer_timezone', v_hit.dealer_timezone,
      'expires_at', v_hit.expires_at,
      'starts_at', v_hit.starts_at,
      'ends_at', v_hit.ends_at
    );
  end if;

  return jsonb_build_object('has_active_booking', false);
end;
$$;

revoke all on function public.check_active_booking_by_vin(text, uuid) from public, anon, authenticated;
grant execute on function public.check_active_booking_by_vin(text, uuid) to service_role;

-- 3) Columnas aditivas para soportar confirmación por correo de reagendamientos
alter table public.customer_email_confirmations
  add column if not exists replaces_appointment_id uuid references public.appointments(id) on delete set null,
  add column if not exists previous_slot_id uuid references public.availability_slots(id) on delete set null;

-- 4) Actualizar confirm_preventive_appointment_by_token para soportar creación inicial y reagendamiento atómico
create or replace function public.confirm_preventive_appointment_by_token(
  p_token_hash text,
  p_idempotency_key text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_conf record;
  v_req record;
  v_hold record;
  v_slot record;
  v_dealer record;
  v_existing_appt record;
  v_old_appt record;
  v_service_enabled boolean;
  v_exception_closed boolean;
  v_appt_id uuid;
  v_confirmed_at timestamptz;
  v_conf_code text;
  v_idem_key text;
  v_booking_hash text;
  v_attempt integer := 0;
  v_is_reschedule boolean := false;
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
        'rescheduled', v_conf.replaces_appointment_id is not null,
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

  v_is_reschedule := v_conf.replaces_appointment_id is not null;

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

  if v_is_reschedule then
    if v_req.status not in ('confirmed', 'draft', 'pending_approval', 'awaiting_customer_info') then
      raise exception 'La solicitud ya no es elegible para reagendar (%)' , v_req.status
        using errcode = 'P0001';
    end if;
  else
    if v_req.status not in ('draft', 'pending_approval', 'awaiting_customer_info') then
      raise exception 'La solicitud ya no es elegible para confirmación (%)' , v_req.status
        using errcode = 'P0001';
    end if;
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
  where ds.dealer_id = v_slot.dealer_id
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

  v_confirmed_at := now();

  if v_is_reschedule then
    select *
    into v_old_appt
    from public.appointments
    where id = v_conf.replaces_appointment_id
    for update;

    if not found or v_old_appt.status <> 'confirmed' then
      raise exception 'La cita original ya no se encuentra confirmada o no existe' using errcode = 'P0001';
    end if;

    -- Liberar cupo del slot anterior si es distinto al nuevo
    if v_old_appt.slot_id is not null and v_old_appt.slot_id <> v_slot.id then
      update public.availability_slots
      set reserved_count = greatest(0, reserved_count - 1)
      where id = v_old_appt.slot_id;
    end if;

    -- Convertir hold nuevo -> reserva confirmada
    update public.slot_holds
    set status = 'converted',
        converted_at = v_confirmed_at
    where id = v_hold.id;

    if v_old_appt.slot_id = v_slot.id then
      update public.availability_slots
      set held_count = greatest(0, held_count - 1)
      where id = v_slot.id;
    else
      update public.availability_slots
      set held_count = greatest(0, held_count - 1),
          reserved_count = reserved_count + 1
      where id = v_slot.id;
    end if;

    update public.appointments
    set slot_id = v_slot.id,
        dealer_id = v_slot.dealer_id,
        service_id = coalesce(v_hold.service_id, v_old_appt.service_id),
        hold_id = v_hold.id,
        confirmed_at = v_confirmed_at
    where id = v_old_appt.id;

    v_appt_id := v_old_appt.id;
    v_conf_code := v_old_appt.confirmation_code;
  else
    -- Convertir hold -> reserva confirmada y bloquear definitivamente el slot
    update public.slot_holds
    set status = 'converted',
        converted_at = v_confirmed_at
    where id = v_hold.id;

    update public.availability_slots
    set held_count = greatest(0, held_count - 1),
        reserved_count = reserved_count + 1
    where id = v_slot.id;

    v_appt_id := gen_random_uuid();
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
  end if;

  update public.service_requests
  set status = 'confirmed',
      dealer_id = v_slot.dealer_id,
      preferred_slot_start = v_slot.starts_at,
      preferred_slot_end = v_slot.ends_at,
      updated_at = v_confirmed_at
  where id = v_req.id;

  update public.customer_email_confirmations
  set confirmed_at = v_confirmed_at,
      appointment_id = v_appt_id,
      updated_at = v_confirmed_at
  where id = v_conf.id;

  return jsonb_build_object(
    'ok', true,
    'idempotent_replay', false,
    'rescheduled', v_is_reschedule,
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
