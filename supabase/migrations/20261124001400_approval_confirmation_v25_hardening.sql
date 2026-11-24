-- Migración 014: Endurecimiento V2.5 (Observaciones Codex AREA 8.7.66 / AREA 8.7.67).
-- Alcance:
--   1. Revocar DML directo de service_role sobre public.vehicles y public.vehicle_customer_relationships.
--   2. Catálogo controlado por servidor public.privacy_notice_versions + validación estricta en RPCs.
--   3. Wrapper seguro para create_service_request(jsonb) sin reemplazos textuales frágiles.
--   4. Revocar EXECUTE público/directo sobre enforce_appointment_before_request_confirm().
--   5. Postcondiciones verificables al finalizar la migración.

-- ============================================================================
-- 1. Observación 2: Revocar DML directo de service_role en vehicles y relaciones
-- ============================================================================
revoke insert, update, delete, truncate on table
  public.vehicles,
  public.vehicle_customer_relationships
from service_role;

grant select on table
  public.vehicles,
  public.vehicle_customer_relationships
to service_role;

-- ============================================================================
-- 2. Observación 6: Revocar EXECUTE directo sobre función trigger de confirmación
-- ============================================================================
revoke all on function public.enforce_appointment_before_request_confirm()
from public, anon, authenticated, service_role;

-- ============================================================================
-- 3. Observación 3: Catálogo de versiones vigentes del aviso de privacidad
-- ============================================================================
create table if not exists public.privacy_notice_versions (
  version text primary key check (length(trim(version)) > 0),
  title text not null check (length(trim(title)) > 0),
  is_active boolean not null default false,
  effective_from timestamptz not null default now(),
  superseded_at timestamptz,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_privacy_notice_versions_single_active
  on public.privacy_notice_versions ((1))
  where is_active = true and superseded_at is null;

alter table public.privacy_notice_versions enable row level security;

revoke all privileges on table public.privacy_notice_versions from public, anon, authenticated, service_role;
grant select on table public.privacy_notice_versions to authenticated, service_role;

drop policy if exists "privacy_notice_versions_select_authenticated" on public.privacy_notice_versions;
create policy "privacy_notice_versions_select_authenticated"
on public.privacy_notice_versions
for select
to authenticated
using (true);

insert into public.privacy_notice_versions (version, title, is_active, effective_from, superseded_at)
values
  ('v2.4-syn', 'Aviso de Privacidad Sintético V2.4 (Obsoleto)', false, now() - interval '30 days', now() - interval '1 hour'),
  ('v2.5-syn', 'Aviso de Privacidad Sintético V2.5 (Vigente)', true, now() - interval '1 hour', null)
on conflict (version) do update
  set title = excluded.title,
      is_active = excluded.is_active,
      effective_from = excluded.effective_from,
      superseded_at = excluded.superseded_at;

create or replace function public.assert_active_privacy_notice_version(p_version text)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_clean text;
  v_found text;
begin
  v_clean := nullif(trim(coalesce(p_version, '')), '');
  if v_clean is null then
    raise exception 'La versión del aviso de privacidad es obligatoria (PRIVACY_NOTICE_VERSION_REQUIRED)'
      using errcode = '22023';
  end if;

  select pnv.version
  into v_found
  from public.privacy_notice_versions as pnv
  where pnv.version = v_clean
    and pnv.is_active = true
    and pnv.superseded_at is null
    and pnv.effective_from <= now()
  limit 1;

  if v_found is null then
    raise exception 'La versión del aviso de privacidad no existe, está inactiva o es obsoleta (PRIVACY_NOTICE_VERSION_INVALID)'
      using errcode = '22023';
  end if;

  return v_found;
end;
$$;

revoke all on function public.assert_active_privacy_notice_version(text)
from public, anon, authenticated, service_role;

-- ============================================================================
-- 4. Actualizar create_draft_service_request(jsonb) con catálogo vigente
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

  -- N-05 / Obs. 3: Consentimiento explícito + versión vigente verificada en servidor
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

  -- Timestamp generado exclusivamente por servidor (now()); ignora timestamps enviados por cliente
  select id into v_cust_id from public.customers where phone = v_phone limit 1;
  if v_cust_id is null then
    insert into public.customers (
      first_name, last_name, email, phone, preferred_contact_channel,
      privacy_notice_accepted_at, privacy_notice_version
    )
    values (
      v_first_name, v_last_name, v_email, v_phone, v_channel,
      now(), v_privacy_version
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
    'privacy_notice_version', v_privacy_version,
    'correlation_id', v_corr_id
  );
end;
$$;

revoke all on function public.create_draft_service_request(jsonb) from public, anon, authenticated;
grant execute on function public.create_draft_service_request(jsonb) to service_role;

-- ============================================================================
-- 5. Wrapper seguro para public.create_service_request(jsonb)
-- ============================================================================
do $$
begin
  if to_regprocedure('public._legacy_create_service_request_impl(jsonb)') is null then
    alter function public.create_service_request(jsonb) rename to _legacy_create_service_request_impl;
  end if;
end
$$;

revoke all on function public._legacy_create_service_request_impl(jsonb)
from public, anon, authenticated, service_role;

create or replace function public.create_service_request(p_payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_corr_id text;
  v_idem_key text;
  v_privacy_accepted boolean;
  v_raw_version text;
  v_active_version text;
  v_res jsonb;
begin
  v_corr_id := coalesce(nullif(trim(coalesce(p_payload->>'correlation_id', '')), ''), 'unknown');
  v_idem_key := coalesce(nullif(trim(coalesce(p_payload->>'idempotency_key', '')), ''), 'unknown');

  v_privacy_accepted := coalesce(
    (p_payload#>>'{customer,privacy_notice_accepted}')::boolean,
    (p_payload->>'privacy_notice_accepted')::boolean,
    false
  );
  v_raw_version := nullif(trim(coalesce(
    nullif(trim(coalesce(p_payload#>>'{customer,privacy_notice_version}', '')), ''),
    p_payload->>'privacy_notice_version',
    ''
  )), '');

  if not v_privacy_accepted then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'PRIVACY_CONSENT_REQUIRED', 'message_es', 'Es obligatorio aceptar el aviso de privacidad vigente.')
    );
  end if;

  begin
    v_active_version := public.assert_active_privacy_notice_version(v_raw_version);
  exception when others then
    perform pg_catalog.set_config('response.status', '422', true);
    return jsonb_build_object(
      'ok', false,
      'http_status', 422,
      'correlation_id', v_corr_id,
      'idempotency_key', v_idem_key,
      'error', jsonb_build_object('code', 'PRIVACY_NOTICE_VERSION_INVALID', 'message_es', 'La versión del aviso de privacidad no es válida o no está vigente.')
    );
  end;

  v_res := public._legacy_create_service_request_impl(p_payload);

  if coalesce((v_res->>'ok')::boolean, false) and (v_res#>>'{data,internal_status}') = 'confirmed' then
    raise exception 'Violación de autoridad única: create_service_request no puede producir estado confirmed'
      using errcode = 'P0001';
  end if;

  if coalesce((v_res->>'ok')::boolean, false) and nullif(v_res#>>'{data,customer_id}', '') is not null then
    update public.customers
    set privacy_notice_accepted_at = now(),
        privacy_notice_version = v_active_version
    where id = (v_res#>>'{data,customer_id}')::uuid;
  end if;

  return v_res;
end;
$$;

revoke all on function public.create_service_request(jsonb) from public, anon, authenticated;
grant execute on function public.create_service_request(jsonb) to service_role;

-- ============================================================================
-- 6. Postcondiciones verificables de V2.5
-- ============================================================================
do $$
declare
  v_active_count integer;
begin
  select count(*) into v_active_count
  from public.privacy_notice_versions
  where is_active = true and superseded_at is null;

  if v_active_count <> 1 then
    raise exception 'Postcondición V2.5 fallida: debe existir exactamente 1 versión vigente en privacy_notice_versions (encontradas: %)', v_active_count;
  end if;

  if has_function_privilege('anon', 'public.enforce_appointment_before_request_confirm()', 'EXECUTE')
     or has_function_privilege('authenticated', 'public.enforce_appointment_before_request_confirm()', 'EXECUTE')
     or has_function_privilege('service_role', 'public.enforce_appointment_before_request_confirm()', 'EXECUTE') then
    raise exception 'Postcondición V2.5 fallida: enforce_appointment_before_request_confirm aún conserva EXECUTE directo';
  end if;
end
$$;
