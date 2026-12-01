-- Migración 022: RPC transaccional create_reschedule_slot_hold para reagendar tanto citas confirmadas como apartados preventivos pendientes

create or replace function public.create_reschedule_slot_hold(
  p_slot_id uuid,
  p_channel text,
  p_hold_token text,
  p_service_id uuid default null,
  p_request_id uuid default null,
  p_ttl_minutes integer default 60
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_req record;
  v_prev_hold record;
  v_slot record;
  v_dealer record;
  v_service_enabled boolean;
  v_exception_closed boolean;
  v_effective_service_id uuid;
  v_hold_id uuid;
  v_expires_at timestamptz;
begin
  if p_ttl_minutes is null or p_ttl_minutes <= 0 or p_ttl_minutes > 120 then
    raise exception 'TTL inválido para apartado de reagendamiento' using errcode = '22023';
  end if;
  if p_request_id is null or p_slot_id is null or length(trim(coalesce(p_hold_token, ''))) = 0 then
    raise exception 'request_id, slot_id y hold_token son obligatorios' using errcode = '22023';
  end if;

  -- 1) Bloquear solicitud
  select id, dealer_id, service_type, service_id, status, is_safety_critical
  into v_req
  from public.service_requests
  where id = p_request_id
  for update;

  if not found then
    raise exception 'La solicitud indicada no existe' using errcode = 'P0002';
  end if;

  if v_req.service_type <> 'preventive' or coalesce(v_req.is_safety_critical, false) then
    raise exception 'Solo las citas de mantenimiento preventivo pueden reagendarse automáticamente' using errcode = 'P0001';
  end if;

  if v_req.status not in ('confirmed', 'draft', 'pending_approval', 'awaiting_customer_info') then
    raise exception 'La solicitud ya no es elegible para reagendar (%)' , v_req.status using errcode = 'P0001';
  end if;

  -- 2) Si existía un hold activo previo para esta misma solicitud, liberarlo limpiamente
  for v_prev_hold in
    select id, slot_id
    from public.slot_holds
    where request_id = v_req.id
      and status = 'active'
    for update
  loop
    update public.slot_holds
    set status = 'released',
        released_at = now()
    where id = v_prev_hold.id;

    update public.availability_slots
    set held_count = greatest(0, held_count - 1)
    where id = v_prev_hold.slot_id;
  end loop;

  -- Expirar confirmaciones de correo previas aún abiertas de esta solicitud
  update public.customer_email_confirmations
  set expires_at = least(expires_at, now()),
      updated_at = now()
  where request_id = v_req.id
    and confirmed_at is null
    and expires_at > now();

  -- 3) Bloquear el nuevo slot y validar disponibilidad
  select *
  into v_slot
  from public.availability_slots
  where id = p_slot_id
  for update;

  if not found or not v_slot.is_active then
    raise exception 'El nuevo horario seleccionado no existe o está inactivo' using errcode = 'P0001';
  end if;

  select id, code, timezone, is_active into v_dealer from public.dealers where id = v_slot.dealer_id;
  if not coalesce(v_dealer.is_active, false) then
    raise exception 'La sucursal seleccionada está inactiva' using errcode = 'P0001';
  end if;

  v_effective_service_id := coalesce(p_service_id, v_req.service_id);
  select ds.is_active into v_service_enabled
  from public.dealer_services as ds
  join public.services as svc on svc.id = ds.service_id
  where ds.dealer_id = v_slot.dealer_id
    and ds.service_id = v_effective_service_id
    and svc.is_active = true
    and svc.service_category = 'preventive';

  if not coalesce(v_service_enabled, false) then
    raise exception 'El servicio preventivo no está habilitado en esa sucursal' using errcode = 'P0001';
  end if;

  select ex.is_closed into v_exception_closed
  from public.dealer_calendar_exceptions as ex
  where ex.dealer_id = v_slot.dealer_id
    and ex.exception_date = (v_slot.starts_at at time zone v_dealer.timezone)::date;

  if coalesce(v_exception_closed, false) then
    raise exception 'La sucursal permanece cerrada en la fecha elegida' using errcode = 'P0001';
  end if;

  if (v_slot.reserved_count + v_slot.held_count) >= v_slot.capacity then
    raise exception 'El nuevo horario seleccionado ya no cuenta con cupo disponible' using errcode = 'P0001';
  end if;

  v_hold_id := gen_random_uuid();
  v_expires_at := now() + make_interval(mins => p_ttl_minutes);

  insert into public.slot_holds (
    id, slot_id, dealer_id, service_id, request_id, channel, hold_token, status, expires_at
  )
  values (
    v_hold_id, v_slot.id, v_slot.dealer_id, v_effective_service_id, v_req.id,
    coalesce(nullif(trim(p_channel), ''), 'web'), trim(p_hold_token), 'active', v_expires_at
  );

  update public.availability_slots
  set held_count = held_count + 1
  where id = v_slot.id;

  -- Si la solicitud aún no estaba confirmada, asegurar estado pending_approval mientras confirma correo
  if v_req.status = 'draft' then
    update public.service_requests
    set status = 'pending_approval',
        updated_at = now()
    where id = v_req.id;
  end if;

  return jsonb_build_object(
    'hold_id', v_hold_id,
    'slot_id', v_slot.id,
    'dealer_id', v_slot.dealer_id,
    'expires_at', v_expires_at
  );
end;
$$;

revoke all on function public.create_reschedule_slot_hold(uuid, text, text, uuid, uuid, integer) from public, anon, authenticated;
grant execute on function public.create_reschedule_slot_hold(uuid, text, text, uuid, uuid, integer) to service_role;
