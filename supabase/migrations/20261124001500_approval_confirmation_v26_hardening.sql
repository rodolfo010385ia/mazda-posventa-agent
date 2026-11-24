-- Migración 015: Corrección final de privilegios (P1) y consistencia de outbox (P2) — Candidato V2.6 (AREA 8.7.69).
-- Alcance:
--   1. P1: Revocar explícitamente TRIGGER y REFERENCES (y cualquier DML restante) de service_role,
--      authenticated, anon y PUBLIC en las 10 tablas auditadas, manteniendo SELECT requerido.
--   2. P2: Alinear release_slot_hold y confirm_appointment_from_slot para cancelar continuaciones
--      pendientes/en lease al liberar el hold e impedir confirmar desde continuaciones canceladas.
--   3. Postcondiciones verificables sobre ACLs efectivos y privilegios de funciones/tablas.
-- No modifica las migraciones 013 ni 014.

-- ============================================================================
-- 1. P1: Revocación explícita de TRIGGER, REFERENCES y DML directo en 10 tablas
--    Justificación: service_role solo requiere SELECT directo; toda escritura y
--    disparo de lógica ocurre vía RPCs SECURITY DEFINER propiedad de postgres.
--    No se modifica el esquema administrado supabase_functions; impedir TRIGGER
--    sobre las tablas bloquea adjuntar supabase_functions.http_request().
-- ============================================================================
revoke insert, update, delete, truncate, trigger, references on table
  public.appointments,
  public.service_requests,
  public.booking_continuation_outbox,
  public.approval_events,
  public.slot_holds,
  public.availability_slots,
  public.customers,
  public.vehicles,
  public.vehicle_customer_relationships,
  public.privacy_notice_versions
from public, anon, authenticated, service_role;

grant select on table
  public.appointments,
  public.service_requests,
  public.booking_continuation_outbox,
  public.approval_events,
  public.slot_holds,
  public.availability_slots,
  public.customers,
  public.vehicles,
  public.vehicle_customer_relationships,
  public.privacy_notice_versions
to service_role;

-- ============================================================================
-- 2. P2: Consistencia transaccional del outbox al liberar hold
--    Orden global: slot_holds -> availability_slots -> booking_continuation_outbox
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
  if length(trim(coalesce(p_hold_token, ''))) = 0 then
    return false;
  end if;

  -- 1) Bloqueo de slot_holds
  select id, slot_id, status
  into v_hold
  from public.slot_holds
  where hold_token = p_hold_token
  for update;

  -- Si el hold no existe o ya fue convertido/liberado/expirado, no cancelar outbox procesada
  if not found or v_hold.status <> 'active' then
    return false;
  end if;

  -- 2) Bloqueo de availability_slots
  perform 1
  from public.availability_slots
  where id = v_hold.slot_id
  for update;

  update public.slot_holds
  set status = 'released',
      released_at = now()
  where id = v_hold.id;

  update public.availability_slots
  set held_count = greatest(0, held_count - 1)
  where id = v_hold.slot_id;

  -- 3) Cancelar continuación pendiente, en reintento o en lease activo para este hold
  --    (nunca toca continuaciones ya procesadas con appointment_id)
  update public.booking_continuation_outbox
  set status = 'cancelled',
      claim_token = null,
      processing_expires_at = null,
      last_error_code = 'HOLD_RELEASED',
      last_error_message_sanitized = 'Continuación cancelada por liberación del apartado temporal.',
      updated_at = now()
  where hold_id = v_hold.id
    and status in ('pending', 'retry_pending', 'processing')
    and appointment_id is null;

  return true;
end;
$$;

revoke all on function public.release_slot_hold(text) from public, anon, authenticated;
grant execute on function public.release_slot_hold(text) to service_role;

-- ============================================================================
-- 3. P2: Bloquear confirmación si la continuación en outbox fue cancelada
--    Conserva orden global: service_requests -> approval_events -> slot_holds
--    -> availability_slots -> booking_continuation_outbox -> appointments
-- ============================================================================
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
  v_outbox_status text;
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

  -- 1) service_requests FOR UPDATE
  select id, dealer_id, service_type, service_id, status
  into v_req
  from public.service_requests
  where id = p_request_id
  for update;

  if not found then
    raise exception 'La solicitud de servicio no existe' using errcode = 'P0002';
  end if;

  -- 2) approval_events FOR UPDATE
  select * into v_approval
  from public.approval_events
  where id = p_approval_event_id
  for update;

  if not found or v_approval.request_id <> p_request_id or v_approval.action not in ('authorize', 'approve') then
    raise exception 'Evento de aprobación inválido o no corresponde a la solicitud' using errcode = 'P0001';
  end if;

  -- 3) slot_holds FOR UPDATE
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

  -- 4) availability_slots FOR UPDATE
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

  -- 5) booking_continuation_outbox FOR UPDATE (respetando orden posterior a slots)
  select status into v_outbox_status
  from public.booking_continuation_outbox
  where approval_event_id = p_approval_event_id
  for update;

  if found and v_outbox_status = 'cancelled' then
    raise exception 'La continuación de reserva fue cancelada y no puede confirmar cita' using errcode = 'P0001';
  end if;

  if v_slot.held_count < 1 or (v_slot.reserved_count + v_slot.held_count) > v_slot.capacity then
    raise exception 'Capacidad inconsistente o agotada en el horario' using errcode = 'P0001';
  end if;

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
-- 4. Postcondiciones verificables sobre ACLs efectivos y privilegios V2.6
-- ============================================================================
do $$
declare
  v_bad_grants integer;
  v_public_grants integer;
begin
  select count(*) into v_bad_grants
  from information_schema.role_table_grants
  where table_schema = 'public'
    and grantee in ('service_role', 'authenticated', 'anon')
    and table_name in (
      'appointments', 'service_requests', 'booking_continuation_outbox', 'approval_events',
      'slot_holds', 'availability_slots', 'customers', 'vehicles',
      'vehicle_customer_relationships', 'privacy_notice_versions'
    )
    and privilege_type in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'TRIGGER', 'REFERENCES');

  if v_bad_grants > 0 then
    raise exception 'Postcondición P1 fallida: existen % privilegios prohibidos sobre tablas críticas', v_bad_grants;
  end if;

  select count(*) into v_public_grants
  from information_schema.role_table_grants
  where table_schema = 'public'
    and grantee = 'PUBLIC'
    and table_name in (
      'appointments', 'service_requests', 'booking_continuation_outbox', 'approval_events',
      'slot_holds', 'availability_slots', 'customers', 'vehicles',
      'vehicle_customer_relationships', 'privacy_notice_versions'
    );

  if v_public_grants > 0 then
    raise exception 'Postcondición P1 fallida: PUBLIC conserva % grants sobre tablas críticas', v_public_grants;
  end if;
end
$$;
