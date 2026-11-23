-- Migración 009: RPC transaccional public.process_advisor_decision(p_payload jsonb).
-- Autentica al asesor mediante auth.uid() (JWT Supabase Auth), aplica bloqueo pesimista FOR UPDATE,
-- idempotencia por (request_id, idempotency_key), reserva atómica en appointments y auditoría en approval_events.
-- Entorno académico con datos 100% sintéticos.

create or replace function public.process_advisor_decision(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid;
  v_advisor public.advisor_profiles%rowtype;
  v_dealer public.dealers%rowtype;
  v_sr public.service_requests%rowtype;
  v_slot public.availability_slots%rowtype;
  v_existing_appt public.appointments%rowtype;
  v_existing_ev public.approval_events%rowtype;

  v_key text;
  v_allowed_keys constant text[] := array[
    'request_id',
    'action',
    'observations',
    'reason',
    'idempotency_key',
    'correlation_id',
    'slot_id',
    'expected_status'
  ];

  v_request_id_txt text;
  v_request_id uuid;
  v_raw_action text;
  v_action text;
  v_observations text;
  v_reason text;
  v_combined_obs text;
  v_idem_key text;
  v_corr_id text;
  v_slot_id_txt text;
  v_slot_id uuid;
  v_expected_status text;

  v_canonical jsonb;
  v_payload_hash text;

  v_prev_status text;
  v_new_status text;
  v_next_safety boolean;
  v_appt_id uuid := null;
  v_conf_code text := null;
  v_confirmed_at timestamptz := null;
  v_event_id uuid;
  v_outcome text;
  v_visible_status_es text;
  v_appointment_confirmed boolean := false;
  v_constraint text;
begin
  -- 1. Validar identidad real desde JWT (prohibido aceptar actor_user_id/role/dealer_id del cliente).
  v_uid := auth.uid();
  if v_uid is null then
    perform pg_catalog.set_config('response.status', '401', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 401,
      'outcome', 'auth_required',
      'error', jsonb_build_object('code', 'AUTH_REQUIRED', 'message_es', 'Se requiere sesión autenticada de asesor.')
    );
  end if;

  -- 2. Validar estructura estricta del payload.
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'outcome', 'validation_error',
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El payload debe ser un objeto JSON válido.')
    );
  end if;

  for v_key in select jsonb_object_keys(p_payload) loop
    if not (v_key = any(v_allowed_keys)) then
      perform pg_catalog.set_config('response.status', '400', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'outcome', 'validation_error',
        'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Campo no permitido en decisión: ' || v_key || '.')
      );
    end if;
  end loop;

  v_corr_id := nullif(trim(coalesce(p_payload->>'correlation_id', '')), '');
  v_idem_key := nullif(trim(coalesce(p_payload->>'idempotency_key', '')), '');
  v_request_id_txt := nullif(trim(coalesce(p_payload->>'request_id', '')), '');
  v_raw_action := lower(trim(coalesce(p_payload->>'action', '')));
  v_observations := nullif(trim(coalesce(p_payload->>'observations', '')), '');
  v_reason := nullif(trim(coalesce(p_payload->>'reason', '')), '');
  v_slot_id_txt := nullif(trim(coalesce(p_payload->>'slot_id', '')), '');
  v_expected_status := nullif(trim(coalesce(p_payload->>'expected_status', '')), '');

  if v_corr_id is null or length(v_corr_id) < 8 or length(v_corr_id) > 64 then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'outcome', 'validation_error',
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'correlation_id obligatorio (8 a 64 caracteres).')
    );
  end if;

  if v_idem_key is null or length(v_idem_key) < 8 or length(v_idem_key) > 128 then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'outcome', 'validation_error',
      'correlation_id', v_corr_id,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'idempotency_key obligatorio (8 a 128 caracteres).')
    );
  end if;

  begin
    v_request_id := v_request_id_txt::uuid;
  exception when others then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'outcome', 'validation_error',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'request_id inválido.')
    );
  end;

  if v_slot_id_txt is not null then
    begin
      v_slot_id := v_slot_id_txt::uuid;
    exception when others then
      perform pg_catalog.set_config('response.status', '400', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'outcome', 'validation_error',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'slot_id inválido.')
      );
    end;
  end if;

  -- Normalizar alias compatibles con 02 y contrato 8.4.2.
  v_action := case v_raw_action
    when 'authorize' then 'approve'
    when 'parts_unavailable' then 'mark_parts_unavailable'
    when 'parts_available' then 'mark_parts_available'
    when 'parts_later_available' then 'mark_parts_available'
    else v_raw_action
  end;

  if v_action not in (
    'approve',
    'reject',
    'request_more_info',
    'resume_after_info',
    'mark_parts_unavailable',
    'mark_parts_available',
    'escalate_safety'
  ) then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'outcome', 'validation_error',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Acción no permitida.')
    );
  end if;

  v_combined_obs := nullif(trim(concat_ws(' | ', v_reason, v_observations)), '');

  if v_action in ('reject', 'request_more_info', 'resume_after_info', 'mark_parts_unavailable', 'escalate_safety') and v_combined_obs is null then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'outcome', 'validation_error',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'OBSERVATIONS_REQUIRED', 'message_es', 'Se requieren observaciones o motivo para ejecutar esta acción.')
    );
  end if;

  -- 3. Validar perfil del asesor autenticado en advisor_profiles.
  select *
  into v_advisor
  from public.advisor_profiles
  where user_id = v_uid
  limit 1;

  if not found then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 403,
      'outcome', 'rejected',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'ADVISOR_PROFILE_NOT_FOUND', 'message_es', 'El usuario autenticado no tiene perfil de asesor autorizado.')
    );
  end if;

  if not v_advisor.is_active or v_advisor.role not in ('advisor', 'admin') then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 403,
      'outcome', 'rejected',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'ADVISOR_INACTIVE_OR_UNAUTHORIZED', 'message_es', 'Perfil de asesor inactivo o sin rol autorizado.')
    );
  end if;

  -- 4. Bloquear solicitud con FOR UPDATE para evitar decisiones concurrentes u obsoletas.
  select *
  into v_sr
  from public.service_requests
  where id = v_request_id
  for update;

  if not found then
    perform pg_catalog.set_config('response.status', '404', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'outcome', 'resource_not_found',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'RESOURCE_NOT_FOUND', 'message_es', 'Solicitud no encontrada.')
    );
  end if;

  -- Aislamiento estricto por agencia del asesor.
  if v_advisor.dealer_id is distinct from v_sr.dealer_id then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 403,
      'outcome', 'rejected',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'DEALER_MISMATCH', 'message_es', 'No tienes autorización para operar solicitudes de otra concesionaria.')
    );
  end if;

  select * into v_dealer from public.dealers where id = v_sr.dealer_id;

  -- 5. Verificar idempotencia antes de evaluar cambios de estado (excluye correlation_id del hash canónico).
  v_canonical := jsonb_build_object(
    'request_id', v_request_id::text,
    'action', v_action,
    'slot_id', coalesce(v_slot_id::text, ''),
    'observations', coalesce(v_observations, ''),
    'reason', coalesce(v_reason, ''),
    'expected_status', coalesce(v_expected_status, '')
  );
  v_payload_hash := encode(extensions.digest(convert_to(v_canonical::text, 'UTF8'), 'sha256'), 'hex');

  select *
  into v_existing_ev
  from public.approval_events
  where request_id = v_request_id
    and idempotency_key = v_idem_key
  limit 1;

  if found then
    if v_existing_ev.actor_user_id is distinct from v_uid
       or v_existing_ev.request_payload_hash is distinct from v_payload_hash then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'IDEMPOTENCY_CONFLICT', 'message_es', 'La clave de idempotencia ya fue utilizada por otro asesor o con una decisión diferente.')
      );
    end if;

    select *
    into v_existing_appt
    from public.appointments
    where request_id = v_request_id
      and status = 'confirmed'
    limit 1;

    v_appointment_confirmed := found and v_sr.status = 'confirmed';
    v_outcome := case
      when v_appointment_confirmed then 'confirmed'
      when v_sr.status = 'rejected' then 'rejected'
      when v_sr.status = 'awaiting_customer_info' then 'awaiting_customer_info'
      when v_sr.status in ('pending_parts_verification', 'parts_unavailable', 'pending_approval') then 'pending_human_review'
      else v_sr.status
    end;

    perform pg_catalog.set_config('response.status', '200', true);
    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'idempotent_replay', true,
      'outcome', v_outcome,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'data', jsonb_build_object(
        'request_id', v_sr.id,
        'request_number', v_sr.request_number,
        'event_id', v_existing_ev.id,
        'action', v_existing_ev.action,
        'previous_status', v_existing_ev.previous_status,
        'internal_status', v_sr.status,
        'appointment_confirmed', v_appointment_confirmed,
        'appointment_id', case when v_appointment_confirmed then v_existing_appt.id else null end,
        'slot_id', case when v_appointment_confirmed then v_existing_appt.slot_id else null end,
        'confirmation_code', case when v_appointment_confirmed then v_existing_appt.confirmation_code else null end,
        'appointment_status', case when v_appointment_confirmed then v_existing_appt.status else null end,
        'confirmed_at', case when v_appointment_confirmed then v_existing_appt.confirmed_at else null end
      ),
      'error', null
    );
  end if;

  -- 6. Verificar expected_status si fue enviado (protección optimista adicional).
  if v_expected_status is not null and v_sr.status <> v_expected_status then
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'outcome', 'conflict',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'STATE_CONFLICT', 'message_es', 'La solicitud cambió de estado antes de aplicar la decisión.')
    );
  end if;

  v_prev_status := v_sr.status;
  v_next_safety := v_sr.is_safety_critical;

  -- Bloquear cita activa existente si aplica.
  select *
  into v_existing_appt
  from public.appointments
  where request_id = v_request_id
    and status = 'confirmed'
  for update;

  -- 7. Reglas de autorización para alerta crítica persistida (is_safety_critical = true).
  if v_sr.is_safety_critical and v_action in ('approve', 'reject') and v_advisor.role <> 'admin' then
    perform pg_catalog.set_config('response.status', '403', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 403,
      'outcome', 'rejected',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'ADMIN_REQUIRED_FOR_SAFETY_ALERT', 'message_es', 'Solo el rol admin puede autorizar o cerrar una solicitud con alerta crítica de seguridad.')
    );
  end if;

  -- 8. Evaluar máquina de transiciones permitidas por acción.
  if v_action = 'approve' then
    if v_prev_status not in ('pending_approval', 'confirmed') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede aprobar y reservar desde el estado actual: ' || v_prev_status || '.')
      );
    end if;

    if v_existing_appt.id is not null then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'ALREADY_BOOKED', 'message_es', 'La solicitud ya cuenta con una cita confirmada.')
      );
    end if;

    if v_slot_id is null then
      perform pg_catalog.set_config('response.status', '400', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'outcome', 'validation_error',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'SLOT_ID_REQUIRED', 'message_es', 'Se requiere slot_id válido para confirmar la cita.')
      );
    end if;

    select *
    into v_slot
    from public.availability_slots
    where id = v_slot_id
      and dealer_id = v_sr.dealer_id
      and is_active = true
    for update;

    if not found then
      perform pg_catalog.set_config('response.status', '404', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 404,
        'outcome', 'resource_not_found',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'SLOT_NOT_FOUND', 'message_es', 'Horario no encontrado o inactivo para esta concesionaria.')
      );
    end if;

    if v_slot.reserved_count >= v_slot.capacity then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'SLOT_UNAVAILABLE', 'message_es', 'El horario seleccionado ya no tiene capacidad disponible.')
      );
    end if;

    -- Reserva atómica: incrementar cupo, insertar appointment y actualizar service_requests.
    update public.availability_slots
    set reserved_count = reserved_count + 1
    where id = v_slot.id;

    v_appt_id := gen_random_uuid();
    v_conf_code := 'CONF-' || replace(coalesce(v_dealer.code, 'SYN'), '-', '') || '-' || upper(substr(replace(v_appt_id::text, '-', ''), 1, 8));
    v_confirmed_at := now();

    insert into public.appointments (
      id, request_id, slot_id, status, confirmation_code, confirmed_at
    ) values (
      v_appt_id, v_sr.id, v_slot.id, 'confirmed', v_conf_code, v_confirmed_at
    );

    v_new_status := 'confirmed';
    v_outcome := 'confirmed';
    v_visible_status_es := 'Cita confirmada';
    v_appointment_confirmed := true;

  elsif v_action = 'reject' then
    if v_prev_status = 'confirmed' and v_existing_appt.id is not null then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'ALREADY_BOOKED', 'message_es', 'No se puede rechazar una solicitud que ya cuenta con una cita confirmada activa.')
      );
    end if;
    if v_prev_status not in ('draft', 'awaiting_customer_info', 'pending_parts_verification', 'parts_unavailable', 'pending_approval', 'confirmed') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede rechazar desde el estado actual: ' || v_prev_status || '.')
      );
    end if;
    v_new_status := 'rejected';
    v_outcome := 'rejected';
    v_visible_status_es := 'Solicitud no autorizada';

  elsif v_action = 'request_more_info' then
    if v_prev_status not in ('draft', 'pending_parts_verification', 'pending_approval')
       and not (v_prev_status = 'confirmed' and v_existing_appt.id is null) then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede solicitar información adicional desde el estado: ' || v_prev_status || '.')
      );
    end if;
    v_new_status := 'awaiting_customer_info';
    v_outcome := 'awaiting_customer_info';
    v_visible_status_es := 'Información adicional requerida';

  elsif v_action = 'resume_after_info' then
    if v_prev_status <> 'awaiting_customer_info' then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'Solo se puede reanudar tras información adicional desde awaiting_customer_info.')
      );
    end if;
    if v_sr.service_type = 'preventive' and not v_sr.is_safety_critical then
      v_new_status := 'pending_approval';
      v_visible_status_es := 'Pendiente de autorización del asesor';
    else
      v_new_status := 'pending_parts_verification';
      v_visible_status_es := 'Pendiente de verificar refacciones';
    end if;
    v_outcome := 'pending_human_review';

  elsif v_action = 'mark_parts_unavailable' then
    if v_prev_status not in ('pending_parts_verification', 'pending_approval') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede marcar refacciones no disponibles desde el estado: ' || v_prev_status || '.')
      );
    end if;
    v_new_status := 'parts_unavailable';
    v_outcome := 'pending_human_review';
    v_visible_status_es := 'Refacciones no disponibles';

  elsif v_action = 'mark_parts_available' then
    if v_prev_status not in ('pending_parts_verification', 'parts_unavailable') then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede marcar refacciones disponibles desde el estado: ' || v_prev_status || '.')
      );
    end if;
    v_new_status := 'pending_approval';
    v_outcome := 'pending_human_review';
    v_visible_status_es := 'Pendiente de autorización del asesor';

  elsif v_action = 'escalate_safety' then
    if v_prev_status in ('rejected', 'cancelled', 'completed', 'expired') or v_existing_appt.id is not null then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'outcome', 'conflict',
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_STATE_TRANSITION', 'message_es', 'No se puede escalar alerta crítica desde el estado actual.')
      );
    end if;
    v_next_safety := true;
    v_new_status := case
      when v_prev_status in ('draft', 'confirmed') then 'pending_parts_verification'
      else v_prev_status
    end;
    v_outcome := 'pending_human_review';
    v_visible_status_es := 'Escalamiento crítico prioritario';
  end if;

  -- 9. Actualizar solicitud y registrar evento auditable en approval_events.
  update public.service_requests
  set status = v_new_status,
      is_safety_critical = v_next_safety,
      preferred_slot_start = coalesce(v_slot.starts_at, preferred_slot_start),
      preferred_slot_end = coalesce(v_slot.ends_at, preferred_slot_end),
      updated_at = now()
  where id = v_sr.id;

  v_event_id := gen_random_uuid();
  insert into public.approval_events (
    id,
    request_id,
    actor_user_id,
    actor_type,
    action,
    previous_status,
    new_status,
    observations,
    idempotency_key,
    request_payload_hash,
    metadata
  ) values (
    v_event_id,
    v_sr.id,
    v_uid,
    'advisor',
    v_action,
    v_prev_status,
    v_new_status,
    v_combined_obs,
    v_idem_key,
    v_payload_hash,
    jsonb_build_object(
      'correlation_id', v_corr_id,
      'actor_role', v_advisor.role,
      'dealer_id', v_sr.dealer_id,
      'dealer_code', v_dealer.code,
      'reason', v_reason,
      'result', v_outcome,
      'slot_id', v_slot.id,
      'appointment_id', v_appt_id
    )
  );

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
      'event_id', v_event_id,
      'action', v_action,
      'previous_status', v_prev_status,
      'internal_status', v_new_status,
      'visible_status_es', v_visible_status_es,
      'is_safety_critical', v_next_safety,
      'appointment_confirmed', v_appointment_confirmed,
      'appointment_id', v_appt_id,
      'slot_id', v_slot.id,
      'confirmation_code', v_conf_code,
      'appointment_status', case when v_appointment_confirmed then 'confirmed' else null end,
      'confirmed_at', v_confirmed_at
    ),
    'error', null
  );
exception
  when unique_violation then
    get stacked diagnostics v_constraint = constraint_name;
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'outcome', 'conflict',
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'CONCURRENCY_OR_IDEMPOTENCY_CONFLICT', 'message_es', 'Conflicto de concurrencia o idempotencia (' || coalesce(v_constraint, 'unique') || ').')
    );
end;
$$;

revoke all on function public.process_advisor_decision(jsonb) from public, anon, service_role;
grant execute on function public.process_advisor_decision(jsonb) to authenticated;
