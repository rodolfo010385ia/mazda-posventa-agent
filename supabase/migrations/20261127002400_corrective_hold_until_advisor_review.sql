-- Migración 024: Apartados correctivos vigentes hasta revisión del asesor (sin expirar a los 15 min)
-- Mantiene intacta la vigencia estricta de p_ttl_minutes (60 min) para solicitudes preventivas
-- y el orden canónico de bloqueos de V2.7 (service_requests -> slot_holds -> availability_slots -> booking_continuation_outbox).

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
  v_expires_at timestamptz;
  v_exp_rec record;
  v_expired_hold_ids uuid[] := '{}'::uuid[];
  v_transitioned_hold_ids uuid[] := '{}'::uuid[];
  v_exp_count integer := 0;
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

  -- 1) Orden canónico: service_requests FOR UPDATE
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

  -- 2) Orden canónico: bloquear holds vencidos de p_slot_id en orden determinista por id
  for v_exp_rec in
    select id
    from public.slot_holds
    where slot_id = p_slot_id
      and status = 'active'
      and expires_at <= now()
    order by id
    for update
  loop
    v_expired_hold_ids := array_append(v_expired_hold_ids, v_exp_rec.id);
  end loop;

  -- 3) Orden canónico: bloquear availability_slots FOR UPDATE antes de mutar outbox
  select s.*
  into v_slot
  from public.availability_slots as s
  where s.id = p_slot_id
  for update;

  if not found then
    raise exception 'El horario solicitado no existe'
      using errcode = 'P0002';
  end if;

  -- 4) Transicionar holds vencidos, liberar held_count y cancelar outbox en la misma transacción
  if coalesce(array_length(v_expired_hold_ids, 1), 0) > 0 then
    with expired as (
      update public.slot_holds
      set status = 'expired',
          released_at = now()
      where id = any(v_expired_hold_ids)
        and status = 'active'
      returning id
    )
    select coalesce(array_agg(id order by id), '{}'::uuid[])
    into v_transitioned_hold_ids
    from expired;

    v_exp_count := coalesce(array_length(v_transitioned_hold_ids, 1), 0);

    if v_exp_count > 0 then
      update public.availability_slots as s
      set held_count = greatest(0, s.held_count - v_exp_count)
      where s.id = p_slot_id
      returning s.* into v_slot;

      perform public._cancel_booking_outbox_for_holds(
        v_transitioned_hold_ids,
        'HOLD_EXPIRED',
        'El apartado temporal venció antes de confirmar.'
      );
    end if;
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

  -- En mantenimiento correctivo, el horario permanece apartado en espera de revisión y decisión del asesor
  -- (no vence a los 15 minutos; solo se libera si el asesor rechaza o marca falta de refacciones).
  if v_req.service_type = 'corrective' then
    v_expires_at := greatest(v_slot.starts_at + interval '24 hours', now() + interval '30 days');
  else
    v_expires_at := now() + make_interval(mins => p_ttl_minutes);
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
    v_expires_at
  )
  returning id into v_hold_id;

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

  return v_hold_id;
end;
$$;

revoke all on function public.create_slot_hold(uuid, text, text, uuid, uuid, integer) from public, anon, authenticated;
grant execute on function public.create_slot_hold(uuid, text, text, uuid, uuid, integer) to service_role;

-- Extender vigencia de cualquier apartado correctivo actualmente activo para que espere al asesor
update public.slot_holds as sh
set expires_at = greatest(s.starts_at + interval '24 hours', now() + interval '30 days')
from public.service_requests as sr,
     public.availability_slots as s
where sh.request_id = sr.id
  and sh.slot_id = s.id
  and sh.status = 'active'
  and sr.service_type = 'corrective';
