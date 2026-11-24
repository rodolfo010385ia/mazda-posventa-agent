-- Migración 007: Unicidad de teléfono E.164 en customers, auditoría de cambios de teléfono,
-- hash de idempotencia en service_requests y RPC transaccional public.create_service_request.
-- Entorno académico: usar exclusivamente datos sintéticos.

-- 1. Función determinista de normalización E.164 (IMMUTABLE, search_path vacío).
create or replace function public.normalize_phone_e164(p_raw text)
returns text
language plpgsql
immutable
strict
set search_path = ''
as $$
declare
  v_clean text;
  v_digits text;
begin
  v_clean := regexp_replace(trim(p_raw), '[^0-9+]', '', 'g');
  if v_clean = '' then
    return null;
  end if;

  if v_clean like '00%' then
    v_clean := '+' || substr(v_clean, 3);
  end if;

  if v_clean ~ '^\+[1-9][0-9]{7,14}$' then
    return v_clean;
  end if;

  if v_clean like '+%' then
    return null;
  end if;

  v_digits := regexp_replace(v_clean, '[^0-9]', '', 'g');

  -- Número nacional México de 10 dígitos -> +52...
  if v_digits ~ '^[1-9][0-9]{9}$' then
    return '+52' || v_digits;
  end if;

  -- Número internacional sin '+' de 11 a 15 dígitos iniciando en [1-9]
  if v_digits ~ '^[1-9][0-9]{10,14}$' then
    return '+' || v_digits;
  end if;

  return null;
end;
$$;

revoke all on function public.normalize_phone_e164(text) from public, anon, authenticated;
grant execute on function public.normalize_phone_e164(text) to service_role;

-- 2. Verificación previa de datos históricos en public.customers.phone antes de NOT NULL / UNIQUE.
-- Si existen nulos, inválidos o duplicados, abortar sin fusionar ni corregir automáticamente.
do $$
declare
  v_null_ids text;
  v_dup_report text;
begin
  select string_agg(id::text, ', ')
  into v_null_ids
  from public.customers
  where phone is null or public.normalize_phone_e164(phone) is null;

  if v_null_ids is not null then
    raise exception 'MIGRATION_007_ABORTED: Existen registros en public.customers con phone nulo o inválido para E.164. IDs: %', v_null_ids;
  end if;

  select string_agg(norm_phone || ' (count=' || cnt || ', ids=' || ids || ')', '; ')
  into v_dup_report
  from (
    select
      public.normalize_phone_e164(phone) as norm_phone,
      count(*) as cnt,
      string_agg(id::text, ',') as ids
    from public.customers
    group by public.normalize_phone_e164(phone)
    having count(*) > 1
  ) as dups;

  if v_dup_report is not null then
    raise exception 'MIGRATION_007_ABORTED: Existen teléfonos normalizados duplicados en public.customers: %', v_dup_report;
  end if;
end $$;

-- Reutilizar la columna existente public.customers.phone normalizando formato E.164 y aplicando NOT NULL + UNIQUE.
update public.customers
set phone = public.normalize_phone_e164(phone)
where phone is distinct from public.normalize_phone_e164(phone);

alter table public.customers
  alter column phone set not null;

alter table public.customers
  drop constraint if exists customers_phone_e164_format;

alter table public.customers
  add constraint customers_phone_e164_format
  check (phone ~ '^\+[1-9][0-9]{7,14}$');

create unique index if not exists uq_customers_phone_e164
  on public.customers(phone);

-- 3. Auditoría de cambios de teléfono en clientes.
create table if not exists public.customer_phone_audit (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id),
  previous_phone_e164 text not null,
  new_phone_e164 text not null,
  actor_type text not null check (actor_type in ('advisor', 'system')),
  actor_user_id uuid references auth.users(id),
  reason text not null,
  created_at timestamptz not null default now()
);

alter table public.customer_phone_audit enable row level security;
revoke all privileges on table public.customer_phone_audit from public, anon, authenticated;

-- 4. Hash del payload para detección de conflictos de idempotencia (409 IDEMPOTENCY_CONFLICT).
alter table public.service_requests
  add column if not exists request_payload_hash text;

-- 5. Proceso controlado para actualizar el teléfono de un cliente con auditoría.
create or replace function public.update_customer_phone(
  p_customer_id uuid,
  p_new_phone text,
  p_reason text,
  p_actor_user_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_norm_phone text;
  v_prev_phone text;
  v_existing_owner uuid;
  v_actor_type text;
  v_constraint text;
begin
  if p_customer_id is null or trim(coalesce(p_reason, '')) = '' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object(
        'code', 'VALIDATION_ERROR',
        'message_es', 'customer_id y reason son obligatorios.'
      )
    );
  end if;

  v_norm_phone := public.normalize_phone_e164(p_new_phone);
  if v_norm_phone is null then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'error', jsonb_build_object(
        'code', 'INVALID_PHONE',
        'message_es', 'El número telefónico no tiene un formato E.164 válido.'
      )
    );
  end if;

  select phone into v_prev_phone
  from public.customers
  where id = p_customer_id;

  if v_prev_phone is null then
    perform pg_catalog.set_config('response.status', '404', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'error', jsonb_build_object(
        'code', 'RESOURCE_NOT_FOUND',
        'message_es', 'Cliente no encontrado.'
      )
    );
  end if;

  select id into v_existing_owner
  from public.customers
  where phone = v_norm_phone
    and id <> p_customer_id;

  if v_existing_owner is not null then
    perform pg_catalog.set_config('response.status', '409', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 409,
      'error', jsonb_build_object(
        'code', 'PHONE_ALREADY_REGISTERED',
        'message_es', 'Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia.'
      )
    );
  end if;

  v_actor_type := case when p_actor_user_id is null then 'system' else 'advisor' end;

  begin
    update public.customers
    set phone = v_norm_phone
    where id = p_customer_id;

    if v_prev_phone is distinct from v_norm_phone then
      insert into public.customer_phone_audit (
        customer_id,
        previous_phone_e164,
        new_phone_e164,
        actor_type,
        actor_user_id,
        reason
      ) values (
        p_customer_id,
        v_prev_phone,
        v_norm_phone,
        v_actor_type,
        p_actor_user_id,
        trim(p_reason)
      );
    end if;
  exception
    when unique_violation then
      get stacked diagnostics v_constraint = CONSTRAINT_NAME;
      if v_constraint = 'uq_customers_phone_e164' then
        perform pg_catalog.set_config('response.status', '409', true);
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'error', jsonb_build_object(
            'code', 'PHONE_ALREADY_REGISTERED',
            'message_es', 'Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia.'
          )
        );
      end if;
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'error', jsonb_build_object(
          'code', 'UNIQUENESS_CONFLICT',
          'message_es', 'Conflicto de unicidad al actualizar el cliente.'
        )
      );
  end;

  perform pg_catalog.set_config('response.status', '200', true);
  return jsonb_build_object(
    'ok', true,
    'http_status', 200,
    'data', jsonb_build_object(
      'customer_id', p_customer_id,
      'phone', v_norm_phone
    ),
    'error', null
  );
end;
$$;

revoke all on function public.update_customer_phone(uuid, text, text, uuid) from public, anon, authenticated;
grant execute on function public.update_customer_phone(uuid, text, text, uuid) to service_role;

-- 6. RPC transaccional principal: public.create_service_request(p_payload jsonb).
create or replace function public.create_service_request(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_corr_id text;
  v_idem_key text;
  v_payload_hash text;
  v_channel text;
  v_dealer_code text;
  v_service_type text;
  v_message text;
  v_dealer_id uuid;
  v_dealer_active boolean;

  v_existing_req record;

  v_cust_obj jsonb;
  v_cust_id uuid;
  v_cust_first text;
  v_cust_last text;
  v_cust_email text;
  v_cust_phone_e164 text;
  v_cust_pref_channel text;
  v_privacy_ok boolean;
  v_terms_ok boolean;
  v_marketing_opt_in boolean;
  v_existing_phone_owner uuid;

  v_brought_obj jsonb;
  v_brought_id uuid;
  v_brought_same boolean;
  v_brought_first text;
  v_brought_last text;
  v_brought_email text;
  v_brought_phone_e164 text;

  v_veh_obj jsonb;
  v_veh_id uuid;
  v_veh_make text;
  v_veh_model text;
  v_veh_year integer;
  v_veh_odometer integer;
  v_veh_plate text;
  v_veh_vin text;

  v_rel_type text;
  v_is_primary boolean;
  v_valid_from timestamptz;

  v_req_id uuid;
  v_req_number text;
  v_internal_status text;
  v_visible_status_es text;
  v_is_safety boolean;
  v_symptom_data jsonb;
  v_ai_triage jsonb;
  v_constraint text;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El payload debe ser un objeto JSON.')
    );
  end if;

  v_corr_id := trim(coalesce(p_payload->>'correlation_id', ''));
  v_idem_key := trim(coalesce(p_payload->>'idempotency_key', ''));
  v_channel := trim(coalesce(p_payload->>'channel', ''));
  v_dealer_code := trim(coalesce(p_payload->>'dealer_code', ''));
  v_service_type := trim(coalesce(p_payload->>'service_type', 'preventive'));
  v_message := trim(coalesce(p_payload->>'message', ''));

  if v_corr_id !~ '^[a-zA-Z0-9_-]{8,64}$'
     or v_idem_key !~ '^[a-zA-Z0-9_:-]{8,128}$'
     or v_channel not in ('web', 'telegram')
     or v_dealer_code !~ '^SYN-[0-9]{3}$'
     or v_service_type not in ('preventive', 'corrective')
     or length(v_message) < 1 or length(v_message) > 1000 then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', nullif(v_corr_id, ''),
      'idempotency_key', nullif(v_idem_key, ''),
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'Campos obligatorios de solicitud inválidos o ausentes.')
    );
  end if;

  v_payload_hash := encode(
    extensions.digest(convert_to((p_payload - 'correlation_id')::text, 'UTF8'), 'sha256'),
    'hex'
  );

  -- 1. Idempotencia ANTES de evaluar conflicto telefónico.
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext(v_idem_key));

  select id, request_number, dealer_id, customer_id, vehicle_brought_by_customer_id, vehicle_id, status, request_payload_hash
  into v_existing_req
  from public.service_requests
  where idempotency_key = v_idem_key;

  if v_existing_req.id is not null then
    if v_existing_req.request_payload_hash is not null
       and v_existing_req.request_payload_hash <> v_payload_hash then
      perform pg_catalog.set_config('response.status', '409', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object(
          'code', 'IDEMPOTENCY_CONFLICT',
          'message_es', 'La llave de idempotencia ya fue utilizada con un payload diferente.'
        )
      );
    end if;

    v_visible_status_es := case v_existing_req.status
      when 'draft' then 'En captura'
      when 'pending_parts_verification' then 'Pendiente de verificar refacciones'
      when 'parts_unavailable' then 'Refacciones no disponibles'
      when 'pending_approval' then 'Pendiente de autorización del asesor'
      when 'confirmed' then 'Cita confirmada'
      when 'rejected' then 'Solicitud no autorizada'
      when 'cancelled' then 'Solicitud cancelada'
      when 'completed' then 'Servicio concluido'
      else 'En captura'
    end;

    perform pg_catalog.set_config('response.status', '200', true);
    return jsonb_build_object(
      'ok', true,
      'http_status', 200,
      'idempotent_replay', true,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'data', jsonb_build_object(
        'request_id', v_existing_req.id,
        'request_number', v_existing_req.request_number,
        'dealer_id', v_existing_req.dealer_id,
        'customer_id', v_existing_req.customer_id,
        'vehicle_brought_by_customer_id', v_existing_req.vehicle_brought_by_customer_id,
        'vehicle_id', v_existing_req.vehicle_id,
        'internal_status', v_existing_req.status,
        'visible_status_es', v_visible_status_es
      ),
      'error', null
    );
  end if;

  -- 2. Validar cliente y aviso de privacidad.
  v_cust_obj := p_payload->'customer';
  if v_cust_obj is null or jsonb_typeof(v_cust_obj) <> 'object' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El objeto customer es obligatorio.')
    );
  end if;

  v_privacy_ok := coalesce((v_cust_obj->>'privacy_notice_accepted')::boolean, false);
  if not v_privacy_ok then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'PRIVACY_NOTICE_REQUIRED', 'message_es', 'Debe aceptarse el aviso de privacidad.')
    );
  end if;

  v_cust_first := trim(coalesce(v_cust_obj->>'first_name', ''));
  v_cust_last := nullif(trim(coalesce(v_cust_obj->>'last_name', '')), '');
  v_cust_email := nullif(trim(coalesce(v_cust_obj->>'email', '')), '');
  v_cust_phone_e164 := public.normalize_phone_e164(v_cust_obj->>'phone');
  v_cust_pref_channel := coalesce(nullif(trim(coalesce(v_cust_obj->>'preferred_contact_channel', '')), ''), v_channel);
  v_terms_ok := coalesce((v_cust_obj->>'terms_accepted')::boolean, false);
  v_marketing_opt_in := coalesce((v_cust_obj->>'marketing_opt_in')::boolean, false);

  if v_cust_email is not null and v_cust_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'customer.email inválido.')
    );
  end if;

  if v_cust_pref_channel not in ('web', 'telegram', 'email', 'whatsapp') then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'preferred_contact_channel inválido.')
    );
  end if;

  if nullif(trim(coalesce(v_cust_obj->>'customer_id', '')), '') is not null then
    begin
      v_cust_id := (v_cust_obj->>'customer_id')::uuid;
    exception when invalid_text_representation then
      perform pg_catalog.set_config('response.status', '400', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'customer.customer_id inválido.')
      );
    end;
  end if;

  if v_cust_id is null and (v_cust_first = '' or v_cust_phone_e164 is null) then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'CUSTOMER_PHONE_REQUIRED', 'message_es', 'Nombre y teléfono E.164 válido son obligatorios para registrar al cliente.')
    );
  end if;

  -- 3. Validar concesionaria.
  select id, is_active into v_dealer_id, v_dealer_active
  from public.dealers
  where code = v_dealer_code;

  if v_dealer_id is null then
    perform pg_catalog.set_config('response.status', '404', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 404,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'RESOURCE_NOT_FOUND', 'message_es', 'Concesionaria no encontrada.')
    );
  end if;

  if not v_dealer_active then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'DEALER_INACTIVE', 'message_es', 'La concesionaria no está activa.')
    );
  end if;

  -- 4. Validar vehículo y vigencia de relación (valid_from <= now()).
  v_veh_obj := p_payload->'vehicle';
  if v_veh_obj is null or jsonb_typeof(v_veh_obj) <> 'object' then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'El objeto vehicle es obligatorio.')
    );
  end if;

  if nullif(trim(coalesce(v_veh_obj->>'vehicle_id', '')), '') is not null then
    begin
      v_veh_id := (v_veh_obj->>'vehicle_id')::uuid;
    exception when invalid_text_representation then
      perform pg_catalog.set_config('response.status', '400', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 400,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'vehicle.vehicle_id inválido.')
      );
    end;
  else
    v_veh_make := coalesce(nullif(trim(coalesce(v_veh_obj->>'make', '')), ''), 'Mazda');
    v_veh_model := trim(coalesce(v_veh_obj->>'model', ''));
    v_veh_year := (v_veh_obj->>'model_year')::integer;
    v_veh_odometer := (v_veh_obj->>'odometer_km')::integer;
    v_veh_plate := nullif(trim(coalesce(v_veh_obj->>'plate_demo', '')), '');
    v_veh_vin := nullif(trim(coalesce(v_veh_obj->>'vin_demo', '')), '');

    if v_veh_make <> 'Mazda'
       or v_veh_model = ''
       or v_veh_year is null
       or v_veh_year < 1980 or v_veh_year > 2100
       or (v_veh_odometer is not null and v_veh_odometer < 0) then
      perform pg_catalog.set_config('response.status', '422', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 422,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INVALID_VEHICLE_DATA', 'message_es', 'Datos de vehículo Mazda inválidos o incompletos.')
      );
    end if;
  end if;

  v_rel_type := coalesce(nullif(trim(coalesce(p_payload->>'relationship_type', '')), ''), 'contact');
  if v_rel_type not in ('owner', 'regular_driver', 'family_member', 'contact', 'legacy_association') then
    perform pg_catalog.set_config('response.status', '400', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 400,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'VALIDATION_ERROR', 'message_es', 'relationship_type inválido.')
    );
  end if;

  v_is_primary := coalesce((p_payload->>'is_primary_contact')::boolean, false);
  v_valid_from := coalesce((p_payload->>'valid_from')::timestamptz, now());
  if v_valid_from > now() then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'INVALID_RELATIONSHIP_VALIDITY', 'message_es', 'valid_from no puede ser posterior al momento actual.')
    );
  end if;

  -- 5. Transacción atómica de persistencia (subtransacción para rollback limpio en errores controlados).
  begin
    -- 5a. Resolver o crear cliente solicitante (NUNCA coincidencia por nombre+apellido).
    if v_cust_id is not null then
      select id into v_cust_id
      from public.customers
      where id = v_cust_id;

      if v_cust_id is null then
        perform pg_catalog.set_config('response.status', '404', true);
        return jsonb_build_object(
          'ok', false,
          'http_status', 404,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'RESOURCE_NOT_FOUND', 'message_es', 'Cliente verificado no encontrado.')
        );
      end if;

      if v_cust_phone_e164 is not null then
        select id into v_existing_phone_owner
        from public.customers
        where phone = v_cust_phone_e164
          and id <> v_cust_id;

        if v_existing_phone_owner is not null then
          perform pg_catalog.set_config('response.status', '409', true);
          return jsonb_build_object(
            'ok', false,
            'http_status', 409,
            'correlation_id', v_corr_id,
            'idempotency_key', v_idem_key,
            'error', jsonb_build_object(
              'code', 'PHONE_ALREADY_REGISTERED',
              'message_es', 'Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia.'
            )
          );
        end if;
      end if;
    else
      select id into v_existing_phone_owner
      from public.customers
      where phone = v_cust_phone_e164;

      if v_existing_phone_owner is not null then
        perform pg_catalog.set_config('response.status', '409', true);
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'PHONE_ALREADY_REGISTERED',
            'message_es', 'Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia.'
          )
        );
      end if;

      insert into public.customers (
        first_name, last_name, email, phone, preferred_contact_channel,
        marketing_opt_in, privacy_notice_accepted_at, terms_accepted_at
      ) values (
        v_cust_first,
        v_cust_last,
        v_cust_email,
        v_cust_phone_e164,
        v_cust_pref_channel,
        v_marketing_opt_in,
        now(),
        case when v_terms_ok then now() else null end
      )
      returning id into v_cust_id;
    end if;

    -- 5b. Resolver o crear quien lleva físicamente el vehículo (opcional).
    v_brought_obj := p_payload->'vehicle_brought_by';
    if v_brought_obj is not null and jsonb_typeof(v_brought_obj) = 'object' then
      v_brought_same := coalesce((v_brought_obj->>'same_as_customer')::boolean, false);
      if v_brought_same then
        v_brought_id := v_cust_id;
      elsif nullif(trim(coalesce(v_brought_obj->>'customer_id', '')), '') is not null then
        v_brought_id := (v_brought_obj->>'customer_id')::uuid;
        if not exists (select 1 from public.customers where id = v_brought_id) then
          raise exception 'BROUGHT_BY_NOT_FOUND';
        end if;
      else
        v_brought_first := trim(coalesce(v_brought_obj->>'first_name', ''));
        v_brought_last := nullif(trim(coalesce(v_brought_obj->>'last_name', '')), '');
        v_brought_email := nullif(trim(coalesce(v_brought_obj->>'email', '')), '');
        v_brought_phone_e164 := public.normalize_phone_e164(v_brought_obj->>'phone');

        if v_brought_first = '' or v_brought_phone_e164 is null then
          raise exception 'BROUGHT_BY_PHONE_REQUIRED';
        end if;

        if exists (select 1 from public.customers where phone = v_brought_phone_e164) then
          raise exception 'PHONE_ALREADY_REGISTERED_CONFLICT' using constraint = 'uq_customers_phone_e164', errcode = '23505';
        end if;

        insert into public.customers (
          first_name, last_name, email, phone, preferred_contact_channel, privacy_notice_accepted_at
        ) values (
          v_brought_first, v_brought_last, v_brought_email, v_brought_phone_e164, v_channel, now()
        )
        returning id into v_brought_id;
      end if;
    end if;

    -- 5c. Resolver o crear vehículo permanente.
    if v_veh_id is not null then
      if not exists (select 1 from public.vehicles where id = v_veh_id) then
        raise exception 'VEHICLE_NOT_FOUND';
      end if;
    else
      insert into public.vehicles (
        customer_id, make, model, model_year, plate_demo, vin_demo, odometer_km
      ) values (
        v_cust_id, v_veh_make, v_veh_model, v_veh_year, v_veh_plate, v_veh_vin, v_veh_odometer
      )
      returning id into v_veh_id;
    end if;

    -- 5d. Registrar relación activa persona–vehículo (respetando M-01 y M-02).
    if not exists (
      select 1 from public.vehicle_customer_relationships
      where vehicle_id = v_veh_id
        and customer_id = v_cust_id
        and relationship_type = v_rel_type
        and valid_until is null
    ) then
      insert into public.vehicle_customer_relationships (
        vehicle_id, customer_id, relationship_type, valid_from, is_primary_contact
      ) values (
        v_veh_id, v_cust_id, v_rel_type, v_valid_from, v_is_primary
      );
    end if;

    -- 5e. Crear solicitud de servicio.
    v_is_safety := coalesce((p_payload->>'is_safety_critical')::boolean, false);
    v_symptom_data := coalesce(p_payload->'symptom_data', '{}'::jsonb);
    v_ai_triage := coalesce(p_payload->'ai_triage', '{}'::jsonb);
    v_internal_status := case
      when v_service_type = 'preventive' and not v_is_safety then 'confirmed'
      else 'pending_parts_verification'
    end;
    v_visible_status_es := case v_internal_status
      when 'confirmed' then 'Cita confirmada'
      else 'Pendiente de verificar refacciones'
    end;

    v_req_id := gen_random_uuid();
    v_req_number := 'REQ-SYN-' || upper(substr(replace(v_req_id::text, '-', ''), 1, 10));

    insert into public.service_requests (
      id, request_number, customer_id, vehicle_brought_by_customer_id, vehicle_id, dealer_id,
      service_type, status, channel, customer_description, symptom_data, ai_triage,
      is_safety_critical, idempotency_key, request_payload_hash
    ) values (
      v_req_id, v_req_number, v_cust_id, v_brought_id, v_veh_id, v_dealer_id,
      v_service_type, v_internal_status, v_channel, v_message, v_symptom_data, v_ai_triage,
      v_is_safety, v_idem_key, v_payload_hash
    );

    if v_internal_status = 'confirmed' then
      insert into public.approval_events (
        request_id, actor_user_id, actor_type, action, previous_status, new_status, observations
      ) values (
        v_req_id, null, 'system', 'preventive_auto_confirm', 'draft', 'confirmed', 'Confirmación preventiva inicial vía RPC.'
      );
    end if;
  exception
    when unique_violation then
      get stacked diagnostics v_constraint = CONSTRAINT_NAME;
      perform pg_catalog.set_config('response.status', '409', true);

      if v_constraint = 'uq_customers_phone_e164' then
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'PHONE_ALREADY_REGISTERED',
            'message_es', 'Este número telefónico ya está registrado con otro nombre. Verifica los datos o solicita asistencia.'
          )
        );
      elsif v_constraint = 'uq_vcr_one_primary_contact_per_vehicle' then
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'PRIMARY_CONTACT_CONFLICT',
            'message_es', 'El vehículo ya cuenta con un contacto principal activo.'
          )
        );
      elsif v_constraint = 'uq_vcr_active_vehicle_customer_type' then
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'ACTIVE_RELATIONSHIP_CONFLICT',
            'message_es', 'Ya existe una relación activa equivalente para este vehículo y persona.'
          )
        );
      elsif v_constraint = 'service_requests_idempotency_key_key' then
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'IDEMPOTENCY_CONFLICT',
            'message_es', 'La llave de idempotencia ya fue utilizada.'
          )
        );
      elsif v_constraint = 'service_requests_request_number_key' then
        return jsonb_build_object(
          'ok', false,
          'http_status', 409,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object(
            'code', 'REQUEST_NUMBER_CONFLICT',
            'message_es', 'Conflicto al generar el folio de la solicitud; reintenta.'
          )
        );
      end if;

      return jsonb_build_object(
        'ok', false,
        'http_status', 409,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object(
          'code', 'UNIQUENESS_CONFLICT',
          'message_es', 'Conflicto de unicidad al persistir la solicitud.'
        )
      );
    when others then
      if sqlerrm = 'VEHICLE_NOT_FOUND' or sqlerrm = 'BROUGHT_BY_NOT_FOUND' then
        perform pg_catalog.set_config('response.status', '404', true);
        return jsonb_build_object(
          'ok', false,
          'http_status', 404,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'RESOURCE_NOT_FOUND', 'message_es', 'Vehículo o persona referenciada no existe.')
        );
      elsif sqlerrm = 'BROUGHT_BY_PHONE_REQUIRED' then
        perform pg_catalog.set_config('response.status', '422', true);
        return jsonb_build_object(
          'ok', false,
          'http_status', 422,
          'correlation_id', v_corr_id,
          'idempotency_key', v_idem_key,
          'error', jsonb_build_object('code', 'CUSTOMER_PHONE_REQUIRED', 'message_es', 'Quien lleva el vehículo requiere nombre y teléfono E.164 válido.')
        );
      end if;
      perform pg_catalog.set_config('response.status', '500', true);
      return jsonb_build_object(
        'ok', false,
        'http_status', 500,
        'correlation_id', v_corr_id,
        'idempotency_key', v_idem_key,
        'error', jsonb_build_object('code', 'INTERNAL_PERSISTENCE_ERROR', 'message_es', 'Error interno al persistir la solicitud.')
      );
  end;

  perform pg_catalog.set_config('response.status', '201', true);
  return jsonb_build_object(
    'ok', true,
    'http_status', 201,
    'idempotent_replay', false,
    'correlation_id', v_corr_id,
    'idempotency_key', v_idem_key,
    'data', jsonb_build_object(
      'request_id', v_req_id,
      'request_number', v_req_number,
      'dealer_id', v_dealer_id,
      'customer_id', v_cust_id,
      'vehicle_brought_by_customer_id', v_brought_id,
      'vehicle_id', v_veh_id,
      'internal_status', v_internal_status,
      'visible_status_es', v_visible_status_es
    ),
    'error', null
  );
end;
$$;

revoke all on function public.create_service_request(jsonb) from public, anon, authenticated;
grant execute on function public.create_service_request(jsonb) to service_role;
