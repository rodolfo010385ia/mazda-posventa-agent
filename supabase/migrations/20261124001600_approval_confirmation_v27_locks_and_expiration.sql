-- Migración 016: Corrección P1-01 (orden canónico de locks) y P1-02 (cancelación de outbox por expiración de hold) — Candidato V2.7 (AREA 8.7.71).
-- Alcance:
--   1. P1-01: Eliminar inversión de locks entre reautorización en process_advisor_decision
--      (que bloqueaba booking_continuation_outbox antes de slot_holds) y release_slot_hold
--      (que bloquea slot_holds -> availability_slots -> booking_continuation_outbox).
--      Orden canónico global aplicado en todas las RPCs:
--        service_requests -> approval_events -> slot_holds -> availability_slots -> booking_continuation_outbox -> appointments
--      y orden determinista ORDER BY id al bloquear múltiples filas de una misma tabla.
--   2. P1-02: Cancelar en la misma transacción los eventos de booking_continuation_outbox
--      en estados ('pending', 'retry_pending', 'processing') asociados a holds que expiran
--      tanto en expire_stale_slot_holds() (Camino A) como en create_slot_hold() (Camino B),
--      invalidando claim_token y processing_expires_at sin afectar confirmaciones completadas.
--   3. Preservar íntegramente privilegios mínimos, RLS y autoridad única de V2.6.
-- No modifica las migraciones históricas 013, 014 ni 015.

-- ============================================================================
-- 1. Helper interno compartido (no invocable directamente por roles de app)
--    Cancela continuaciones pendientes/en reintento/en lease para holds terminados.
--    Nunca modifica continuaciones ya confirmadas (appointment_id is not null / processed).
-- ============================================================================
create or replace function public._cancel_booking_outbox_for_holds(
  p_hold_ids uuid[],
  p_error_code text,
  p_error_message text
)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_cancelled_count integer := 0;
begin
  if p_hold_ids is null or coalesce(array_length(p_hold_ids, 1), 0) = 0 then
    return 0;
  end if;

  with targets as (
    select id
    from public.booking_continuation_outbox
    where hold_id = any(p_hold_ids)
      and status in ('pending', 'retry_pending', 'processing')
      and appointment_id is null
    order by id
    for update
  ),
  updated as (
    update public.booking_continuation_outbox as bo
    set status = 'cancelled',
        claim_token = null,
        processing_expires_at = null,
        last_error_code = coalesce(nullif(trim(p_error_code), ''), 'HOLD_EXPIRED'),
        last_error_message_sanitized = coalesce(
          nullif(trim(p_error_message), ''),
          'El apartado temporal venció antes de confirmar.'
        ),
        updated_at = now()
    from targets as t
    where bo.id = t.id
    returning bo.id
  )
  select count(*)::integer into v_cancelled_count from updated;

  return coalesce(v_cancelled_count, 0);
end;
$$;

revoke all on function public._cancel_booking_outbox_for_holds(uuid[], text, text)
from public, anon, authenticated, service_role;

-- ============================================================================
-- 2. P1-02 Camino A: expire_stale_slot_holds()
--    Orden canónico: slot_holds (ORDER BY id) -> availability_slots (ORDER BY id)
--    -> booking_continuation_outbox (ORDER BY id)
-- ============================================================================
create or replace function public.expire_stale_slot_holds()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_rec record;
  v_slot_rec record;
  v_candidate_hold_ids uuid[] := '{}'::uuid[];
  v_candidate_slot_ids uuid[] := '{}'::uuid[];
  v_transitioned_hold_ids uuid[] := '{}'::uuid[];
begin
  -- 1) Bloquear holds vencidos en orden determinista por id
  for v_rec in
    select id, slot_id
    from public.slot_holds
    where status = 'active'
      and expires_at <= now()
    order by id
    for update
  loop
    v_candidate_hold_ids := array_append(v_candidate_hold_ids, v_rec.id);
    if not (v_rec.slot_id = any(v_candidate_slot_ids)) then
      v_candidate_slot_ids := array_append(v_candidate_slot_ids, v_rec.slot_id);
    end if;
  end loop;

  if coalesce(array_length(v_candidate_hold_ids, 1), 0) = 0 then
    return 0;
  end if;

  -- 2) Bloquear availability_slots afectados en orden determinista por id
  for v_slot_rec in
    select id
    from public.availability_slots
    where id = any(v_candidate_slot_ids)
    order by id
    for update
  loop
    null;
  end loop;

  -- 3) Transicionar holds a expired y decrementar held_count en los slots
  with updated_holds as (
    update public.slot_holds
    set status = 'expired',
        released_at = now()
    where id = any(v_candidate_hold_ids)
      and status = 'active'
    returning id, slot_id
  ),
  slot_counts as (
    select slot_id, count(*)::integer as cnt
    from updated_holds
    group by slot_id
  ),
  updated_slots as (
    update public.availability_slots as s
    set held_count = greatest(0, s.held_count - c.cnt)
    from slot_counts as c
    where s.id = c.slot_id
    returning s.id
  )
  select coalesce(array_agg(uh.id order by uh.id), '{}'::uuid[])
  into v_transitioned_hold_ids
  from updated_holds as uh;

  -- 4) Cancelar en la misma transacción eventos activos/reclamados de outbox
  perform public._cancel_booking_outbox_for_holds(
    v_transitioned_hold_ids,
    'HOLD_EXPIRED',
    'El apartado temporal venció antes de confirmar.'
  );

  return coalesce(array_length(v_transitioned_hold_ids, 1), 0);
end;
$$;

revoke all on function public.expire_stale_slot_holds() from public, anon, authenticated;
grant execute on function public.expire_stale_slot_holds() to service_role;

-- ============================================================================
-- 3. P1-02 Camino B: create_slot_hold(...)
--    Orden canónico: service_requests -> slot_holds (ORDER BY id)
--    -> availability_slots -> booking_continuation_outbox (ORDER BY id)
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

-- ============================================================================
-- 4. release_slot_hold(p_hold_token) usando el helper compartido
--    Orden canónico: slot_holds -> availability_slots -> booking_continuation_outbox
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
  perform public._cancel_booking_outbox_for_holds(
    array[v_hold.id],
    'HOLD_RELEASED',
    'Continuación cancelada por liberación del apartado temporal.'
  );

  return true;
end;
$$;

revoke all on function public.release_slot_hold(text) from public, anon, authenticated;
grant execute on function public.release_slot_hold(text) to service_role;

-- ============================================================================
-- 5. P1-01: process_advisor_decision(p_payload) con orden canónico de locks
--    Orden canónico: service_requests -> approval_events -> slot_holds
--    -> availability_slots -> booking_continuation_outbox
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
  v_has_prev_auth boolean := false;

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

  -- 4. Orden canónico: 1) service_requests FOR UPDATE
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

  -- 5. Idempotencia en approval_events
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

    -- Orden canónico: 2) approval_events FOR UPDATE (solo validar/leer antes de bloquear slot_holds)
    select * into v_prev_auth
    from public.approval_events
    where request_id = v_sr.id
      and action = 'authorize'
      and superseded_at is null
    order by created_at desc, id desc
    limit 1
    for update;

    if found then
      v_has_prev_auth := true;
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
    end if;

    -- Orden canónico: 3) slot_holds FOR UPDATE (ANTES de cualquier lock/mutación en booking_continuation_outbox)
    select * into v_hold
    from public.slot_holds
    where request_id = v_sr.id
      and status = 'active'
    order by created_at desc, id desc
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

    -- Orden canónico: 5) booking_continuation_outbox FOR UPDATE (solo tras validar hold activo y vigente)
    -- Nunca reactiva filas ya 'cancelled' (p. ej. HOLD_RELEASED / HOLD_EXPIRED) ni 'processed'.
    if v_has_prev_auth then
      update public.approval_events
      set superseded_at = now()
      where id = v_prev_auth.id;

      with targets as (
        select id
        from public.booking_continuation_outbox
        where approval_event_id = v_prev_auth.id
          and status in ('pending', 'retry_pending', 'processing', 'failed')
          and appointment_id is null
        order by id
        for update
      )
      update public.booking_continuation_outbox as bo
      set status = 'cancelled',
          claim_token = null,
          processing_expires_at = null,
          last_error_code = coalesce(bo.last_error_code, 'AUTHORIZATION_SUPERSEDED'),
          last_error_message_sanitized = coalesce(
            bo.last_error_message_sanitized,
            'Continuación cancelada por reautorización posterior.'
          ),
          updated_at = now()
      from targets as t
      where bo.id = t.id;

      v_approval_version := v_prev_auth.approval_version + 1;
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
      order by created_at desc, id desc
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
  -- Orden canónico: (service_requests ya bloqueado) -> slot_holds -> availability_slots -> booking_continuation_outbox
  if v_action in ('reject', 'mark_parts_unavailable') then
    select * into v_hold
    from public.slot_holds
    where request_id = v_sr.id
      and status = 'active'
    order by created_at desc, id desc
    limit 1
    for update;

    if found then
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

      v_released_hold_id := v_hold.id;
    end if;

    with targets as (
      select id
      from public.booking_continuation_outbox
      where request_id = v_sr.id
        and status in ('pending', 'retry_pending', 'processing')
        and appointment_id is null
      order by id
      for update
    )
    update public.booking_continuation_outbox as bo
    set status = 'cancelled',
        claim_token = null,
        processing_expires_at = null,
        last_error_code = coalesce(
          bo.last_error_code,
          case when v_action = 'reject' then 'REQUEST_REJECTED' else 'PARTS_UNAVAILABLE' end
        ),
        updated_at = now()
    from targets as t
    where bo.id = t.id;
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
-- 6. Endurecimiento menor en claim_booking_continuation (H-05 con SKIP LOCKED)
--    Evita contención con cancelaciones concurrentes de outbox en curso.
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
  with expired_max as (
    select id
    from public.booking_continuation_outbox
    where status = 'processing'
      and processing_expires_at is not null
      and processing_expires_at <= now()
      and attempt_count >= max_attempts
    order by id
    for update skip locked
  )
  update public.booking_continuation_outbox as bo
  set status = 'failed',
      claim_token = null,
      processing_expires_at = null,
      last_error_code = 'WORKER_LEASE_EXPIRED_MAX_ATTEMPTS',
      last_error_message_sanitized = 'El worker excedió el tiempo máximo de procesamiento en el último intento.',
      updated_at = now()
  from expired_max as em
  where bo.id = em.id;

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
    order by next_retry_at asc, created_at asc, id asc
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

revoke all on function public.claim_booking_continuation(integer, integer) from public, anon, authenticated;
grant execute on function public.claim_booking_continuation(integer, integer) to service_role;

-- ============================================================================
-- 7. Postcondiciones verificables de seguridad y privilegios V2.7
-- ============================================================================
do $$
declare
  v_bad_grants integer;
  v_public_grants integer;
  v_bad_definer integer;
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
    raise exception 'Postcondición V2.7 fallida: existen % privilegios prohibidos sobre tablas críticas', v_bad_grants;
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
    raise exception 'Postcondición V2.7 fallida: PUBLIC conserva % grants sobre tablas críticas', v_public_grants;
  end if;

  if has_function_privilege('public', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
     or has_function_privilege('anon', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
     or has_function_privilege('authenticated', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE')
     or has_function_privilege('service_role', 'public._cancel_booking_outbox_for_holds(uuid[], text, text)', 'EXECUTE') then
    raise exception 'Postcondición V2.7 fallida: _cancel_booking_outbox_for_holds expone EXECUTE indebido';
  end if;

  select count(*) into v_bad_definer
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
    and (
      not p.prosecdef
      or coalesce(array_to_string(p.proconfig, ','), '') not like '%search_path=%'
    );

  if v_bad_definer > 0 then
    raise exception 'Postcondición V2.7 fallida: % funciones SECURITY DEFINER sin search_path seguro', v_bad_definer;
  end if;
end
$$;
