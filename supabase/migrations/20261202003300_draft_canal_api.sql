-- Migración 033: el canal `api` ya no provoca un error al crear un borrador.
-- La API acepta channel = 'api' (api/schemas.py), pero service_requests.channel solo admitía web/telegram
-- y el draft copiaba el canal en customers.preferred_contact_channel, que no admite 'api'. Resultado:
-- violación de restricción (HTTP 422) sin filas creadas (hallazgo de la matriz de contrato).
-- Ahora service_requests acepta 'api' (igual que slot_holds y conversation_turn_logs) y el canal de
-- contacto del cliente solo se toma de canales de contacto reales. Parte de la versión de la migración 031.
-- Reversa: supabase/maintenance/rollback_033_draft_canal_api.sql

alter table public.service_requests drop constraint service_requests_channel_check;
alter table public.service_requests
  add constraint service_requests_channel_check check (channel in ('web', 'telegram', 'api'));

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
  v_contact_channel text;
  v_first_name text;
  v_last_name text;
  v_email text;
  v_phone text;
  v_model text;
  v_year smallint;
  v_odometer integer;
  v_vin text;
  v_plate text;
  v_cust_id uuid;
  v_veh_id uuid;
  v_req_id uuid;
  v_req_number text;
  v_existing record;
  v_privacy_accepted boolean;
  v_privacy_version text;
  v_is_safety boolean;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    raise exception 'Payload JSON inválido para crear borrador' using errcode = '22023';
  end if;

  v_idem_key := nullif(trim(coalesce(p_payload->>'idempotency_key', '')), '');
  v_corr_id := coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'corr_draft');
  v_dealer_code := upper(nullif(trim(coalesce(p_payload->>'dealer_code', '')), ''));
  v_channel := coalesce(nullif(trim(coalesce(p_payload->>'channel', '')), ''), 'web');
  -- 'api' es el canal de entrada de una integración, no un medio para contactar al cliente.
  v_contact_channel := case when v_channel in ('web', 'telegram', 'email', 'whatsapp') then v_channel end;
  v_first_name := nullif(trim(coalesce(p_payload#>>'{customer,first_name}', '')), '');
  v_last_name := nullif(trim(coalesce(p_payload#>>'{customer,last_name}', '')), '');
  v_email := nullif(trim(coalesce(p_payload#>>'{customer,email}', '')), '');
  v_phone := public.normalize_phone_e164(p_payload#>>'{customer,phone}');
  v_model := nullif(trim(coalesce(p_payload#>>'{vehicle,model}', '')), '');
  v_year := (p_payload#>>'{vehicle,model_year}')::smallint;
  v_odometer := (p_payload#>>'{vehicle,odometer_km}')::integer;
  v_vin := upper(nullif(trim(coalesce(p_payload#>>'{vehicle,vin_demo}', p_payload#>>'{vehicle,vin}', '')), ''));
  v_plate := upper(nullif(trim(coalesce(p_payload#>>'{vehicle,plate_demo}', p_payload#>>'{vehicle,plate}', '')), ''));

  if v_idem_key is null then
    raise exception 'idempotency_key es obligatorio' using errcode = '22023';
  end if;
  if v_first_name is null or v_phone is null then
    raise exception 'customer.first_name y customer.phone E.164 válido son obligatorios' using errcode = '22023';
  end if;
  if v_model is null then
    raise exception 'vehicle.model es obligatorio' using errcode = '22023';
  end if;
  -- Sin año por defecto: antes se registraba 2024 cuando faltaba, lo que inventaba un dato.
  if v_year is null then
    raise exception 'vehicle.model_year es obligatorio' using errcode = '22023';
  end if;

  v_privacy_accepted := coalesce(
    (p_payload->>'privacy_notice_accepted')::boolean,
    (p_payload#>>'{customer,privacy_notice_accepted}')::boolean,
    false
  );
  if not v_privacy_accepted then
    raise exception 'Consentimiento explícito (privacy_notice_accepted=true) es obligatorio (PRIVACY_CONSENT_REQUIRED)'
      using errcode = '22023';
  end if;

  v_privacy_version := public.assert_active_privacy_notice_version(
    coalesce(
      nullif(trim(coalesce(p_payload->>'privacy_notice_version', '')), ''),
      p_payload#>>'{customer,privacy_notice_version}'
    )
  );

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

  if nullif(trim(coalesce(p_payload->>'dealer_id', '')), '') is not null then
    select id into v_dealer_id from public.dealers where id = (p_payload->>'dealer_id')::uuid and is_active = true;
  elsif v_dealer_code is not null then
    select id into v_dealer_id from public.dealers where code = v_dealer_code and is_active = true;
  end if;

  if v_dealer_id is null then
    raise exception 'Sucursal no encontrada o inactiva' using errcode = 'P0002';
  end if;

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

  -- Un caso con síntoma crítico se registra como correctivo para valoración prioritaria de un asesor.
  v_is_safety := coalesce((p_payload->>'is_safety_critical')::boolean, false);
  if v_is_safety and v_service_type is distinct from 'corrective' then
    raise exception 'Una solicitud con alerta crítica debe ser correctiva (SAFETY_REQUIRES_CORRECTIVE)' using errcode = '22023';
  end if;

  select id into v_cust_id from public.customers where phone = v_phone limit 1;
  if v_cust_id is null then
    insert into public.customers (
      first_name, last_name, email, phone, preferred_contact_channel,
      privacy_notice_accepted_at, privacy_notice_version
    )
    values (
      v_first_name, v_last_name, v_email, v_phone, v_contact_channel,
      now(), v_privacy_version
    )
    returning id into v_cust_id;
  else
    update public.customers
    set first_name = coalesce(v_first_name, first_name),
        last_name = coalesce(v_last_name, last_name),
        email = coalesce(v_email, email),
        preferred_contact_channel = coalesce(v_contact_channel, preferred_contact_channel),
        privacy_notice_accepted_at = now(),
        privacy_notice_version = v_privacy_version
    where id = v_cust_id;
  end if;

  insert into public.vehicles (customer_id, make, model, model_year, odometer_km, vin_demo, plate_demo)
  values (v_cust_id, 'Mazda', v_model, v_year, v_odometer, v_vin, v_plate)
  returning id into v_veh_id;

  v_req_id := gen_random_uuid();
  v_req_number := 'REQ-DRF-' || upper(substr(replace(v_req_id::text, '-', ''), 1, 8));

  insert into public.service_requests (
    id, request_number, customer_id, vehicle_id, dealer_id, service_type, service_id,
    status, channel, customer_description, is_safety_critical, idempotency_key, request_payload_hash
  )
  values (
    v_req_id, v_req_number, v_cust_id, v_veh_id, v_dealer_id, v_service_type, v_service_id,
    'draft', v_channel, nullif(trim(coalesce(p_payload->>'message', '')), ''), v_is_safety, v_idem_key, v_payload_hash
  );

  return jsonb_build_object(
    'ok', true,
    'idempotent_replay', false,
    'request_id', v_req_id,
    'request_number', v_req_number,
    'status', 'draft',
    'is_safety_critical', v_is_safety,
    'dealer_id', v_dealer_id,
    'service_id', v_service_id,
    'privacy_notice_version', v_privacy_version,
    'correlation_id', v_corr_id
  );
end;
$$;

revoke all on function public.create_draft_service_request(jsonb) from public, anon, authenticated;
grant execute on function public.create_draft_service_request(jsonb) to service_role;
