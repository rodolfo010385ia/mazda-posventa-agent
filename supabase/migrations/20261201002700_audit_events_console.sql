-- Migración 027: auditoría de entradas y salidas para la Consola de auditoría (solo administradores).
--
-- Motivo: el usuario pidió una consola independiente que muestre el contenido completo de lo que
-- entra y sale de la API, los proveedores (Slack/correo) y, en fases siguientes, n8n y Gemini,
-- para que un administrador (y después un agente de monitoreo) detecte fallas y mejoras.
--
-- Reglas:
--   * Contenido completo según AUDIT_PAYLOAD_MODE (full en DEV/TEST con datos sintéticos).
--     Las credenciales SIEMPRE se ocultan en el backend antes de insertar.
--   * Lectura solo para advisor_profiles.role = 'admin' activo, mediante funciones SECURITY DEFINER.
--     Ningún rol de cliente lee la tabla directamente.
--   * Retención: 30 días (expires_at) con purge_expired_audit_events().

-- ---------------------------------------------------------------------------
-- 1. Tabla
-- ---------------------------------------------------------------------------
create table if not exists public.audit_events (
  id uuid primary key default gen_random_uuid(),
  occurred_at timestamptz not null default now(),
  component text not null check (component in ('api', 'web', 'telegram', 'n8n', 'gemini', 'slack', 'email', 'db', 'worker')),
  direction text not null check (direction in ('inbound', 'outbound', 'error')),
  level text not null default 'info' check (level in ('info', 'warning', 'error')),
  operation text not null check (char_length(operation) between 1 and 200),
  http_status integer check (http_status is null or http_status between 100 and 599),
  duration_ms integer check (duration_ms is null or duration_ms between 0 and 3600000),
  correlation_id text,
  request_id uuid references public.service_requests(id) on delete set null,
  request_number text,
  dealer_id uuid references public.dealers(id) on delete set null,
  actor text,
  n8n_execution_id text,
  payload_in jsonb,
  payload_out jsonb,
  metadata jsonb not null default '{}'::jsonb,
  payload_mode text not null default 'full' check (payload_mode in ('full', 'masked')),
  truncated boolean not null default false,
  expires_at timestamptz not null default (now() + interval '30 days')
);

comment on table public.audit_events is
  'Entradas y salidas de API, proveedores y flujos para la Consola de auditoría. Credenciales ocultas; lectura solo admin vía RPC; retención 30 días.';

create index if not exists idx_audit_events_time on public.audit_events(occurred_at desc);
create index if not exists idx_audit_events_component_time on public.audit_events(component, occurred_at desc);
create index if not exists idx_audit_events_correlation on public.audit_events(correlation_id) where correlation_id is not null;
create index if not exists idx_audit_events_request on public.audit_events(request_id) where request_id is not null;
create index if not exists idx_audit_events_request_number on public.audit_events(request_number) where request_number is not null;
create index if not exists idx_audit_events_expires on public.audit_events(expires_at);

alter table public.audit_events enable row level security;
revoke all privileges on table public.audit_events from public, anon, authenticated;
grant select, insert, delete on table public.audit_events to service_role;

-- ---------------------------------------------------------------------------
-- 2. Control de acceso
-- ---------------------------------------------------------------------------
create or replace function public.is_active_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.advisor_profiles as ap
    where ap.user_id = (select auth.uid())
      and ap.is_active = true
      and ap.role = 'admin'
  );
$$;

revoke all on function public.is_active_admin() from public, anon;
grant execute on function public.is_active_admin() to authenticated;

create or replace function public.audit_require_admin()
returns void
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.is_active_admin() then
    raise exception 'La Consola de auditoría requiere rol admin activo.' using errcode = '42501';
  end if;
end;
$$;

revoke all on function public.audit_require_admin() from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 3. Lectura para la consola (solo admin)
-- ---------------------------------------------------------------------------
create or replace function public.audit_list_events(
  p_from timestamptz default now() - interval '24 hours',
  p_to timestamptz default now(),
  p_component text default null,
  p_level text default null,
  p_search text default null,
  p_limit integer default 200
)
returns table (
  id uuid,
  occurred_at timestamptz,
  component text,
  direction text,
  level text,
  operation text,
  http_status integer,
  duration_ms integer,
  correlation_id text,
  request_number text,
  n8n_execution_id text,
  actor text
)
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_search text := nullif(btrim(coalesce(p_search, '')), '');
begin
  perform public.audit_require_admin();
  return query
  select e.id, e.occurred_at, e.component, e.direction, e.level, e.operation, e.http_status,
         e.duration_ms, e.correlation_id, e.request_number, e.n8n_execution_id, e.actor
  from public.audit_events as e
  where e.occurred_at >= p_from
    and e.occurred_at <= p_to
    and (p_component is null or e.component = p_component)
    and (p_level is null or e.level = p_level)
    and (
      v_search is null
      or e.operation ilike '%' || v_search || '%'
      or e.correlation_id ilike '%' || v_search || '%'
      or e.request_number ilike '%' || v_search || '%'
      or coalesce(e.payload_in::text, '') ilike '%' || v_search || '%'
      or coalesce(e.payload_out::text, '') ilike '%' || v_search || '%'
    )
  order by e.occurred_at desc
  limit least(greatest(coalesce(p_limit, 200), 1), 500);
end;
$$;

create or replace function public.audit_get_event(p_id uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_row jsonb;
begin
  perform public.audit_require_admin();
  select to_jsonb(e) - 'expires_at' into v_row from public.audit_events as e where e.id = p_id;
  return v_row;
end;
$$;

create or replace function public.audit_summary(
  p_from timestamptz default now() - interval '24 hours',
  p_to timestamptz default now()
)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_result jsonb;
begin
  perform public.audit_require_admin();
  with base as (
    select * from public.audit_events as e where e.occurred_at between p_from and p_to
  ), per_component as (
    select b.component,
           count(*) as total,
           count(*) filter (where b.level = 'error') as errors,
           count(*) filter (where b.level = 'warning') as warnings,
           percentile_cont(0.95) within group (order by b.duration_ms) filter (where b.duration_ms is not null) as p95_ms,
           max(b.occurred_at) as last_at
    from base as b
    group by b.component
  )
  select jsonb_build_object(
    'from', p_from,
    'to', p_to,
    'total', (select count(*) from base),
    'errors', (select count(*) from base where level = 'error'),
    'warnings', (select count(*) from base where level = 'warning'),
    'requests_traced', (select count(distinct request_id) from base where request_id is not null),
    'conversation_turns', (select count(*) from public.conversation_turn_logs as c where c.created_at between p_from and p_to),
    'components', coalesce((
      select jsonb_agg(jsonb_build_object(
        'component', pc.component, 'total', pc.total, 'errors', pc.errors, 'warnings', pc.warnings,
        'p95_ms', round(pc.p95_ms::numeric), 'last_at', pc.last_at
      ) order by pc.component)
      from per_component as pc
    ), '[]'::jsonb),
    'top_errors', coalesce((
      select jsonb_agg(t order by t.n desc)
      from (
        select b.component, b.operation, b.http_status, count(*) as n, max(b.occurred_at) as last_at
        from base as b
        where b.level = 'error'
        group by b.component, b.operation, b.http_status
        order by count(*) desc
        limit 8
      ) as t
    ), '[]'::jsonb)
  ) into v_result;
  return v_result;
end;
$$;

-- Línea de tiempo unificada por folio o correlation_id (auditoría + bitácoras de la 026 + decisiones).
create or replace function public.audit_trace(
  p_folio text default null,
  p_correlation_id text default null
)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_request_id uuid;
  v_request_number text;
  v_corr text[];
  v_items jsonb;
begin
  perform public.audit_require_admin();

  if nullif(btrim(coalesce(p_folio, '')), '') is not null then
    select sr.id, sr.request_number into v_request_id, v_request_number
    from public.service_requests as sr where sr.request_number = upper(btrim(p_folio));
  end if;

  if v_request_id is null and nullif(btrim(coalesce(p_correlation_id, '')), '') is not null then
    select e.request_id into v_request_id
    from public.audit_events as e
    where e.correlation_id = btrim(p_correlation_id) and e.request_id is not null
    limit 1;
    if v_request_id is not null then
      select sr.request_number into v_request_number from public.service_requests as sr where sr.id = v_request_id;
    end if;
  end if;

  select coalesce(array_agg(distinct x.cid), array[]::text[]) into v_corr
  from (
    select e.correlation_id as cid from public.audit_events as e
    where e.correlation_id is not null
      and ((v_request_id is not null and e.request_id = v_request_id)
           or (p_correlation_id is not null and e.correlation_id = btrim(p_correlation_id)))
  ) as x;

  if nullif(btrim(coalesce(p_correlation_id, '')), '') is not null
     and not (btrim(p_correlation_id) = any(v_corr)) then
    v_corr := v_corr || btrim(p_correlation_id);
  end if;

  if v_request_id is null and coalesce(array_length(v_corr, 1), 0) = 0 then
    return jsonb_build_object('found', false, 'items', '[]'::jsonb);
  end if;

  with items as (
    select e.occurred_at as at, 'audit_events' as source, e.component, e.direction, e.level,
           e.operation as title,
           coalesce(e.http_status::text, '') || case when e.duration_ms is not null then ' · ' || e.duration_ms || ' ms' else '' end as detail,
           e.id::text as ref_id
    from public.audit_events as e
    where (v_request_id is not null and e.request_id = v_request_id) or e.correlation_id = any(v_corr)
    union all
    select ev.occurred_at, 'service_request_events', 'db', 'outbound', 'info',
           ev.event_type, coalesce(ev.metadata_sanitized->>'from', '') || case when ev.metadata_sanitized ? 'to' then ' → ' || (ev.metadata_sanitized->>'to') else '' end,
           ev.id::text
    from public.service_request_events as ev
    where v_request_id is not null and ev.request_id = v_request_id
    union all
    select ae.created_at, 'approval_events', 'db', 'inbound', 'info',
           'decisión ' || ae.action, ae.actor_type || ' · ' || coalesce(ae.previous_status, '') || ' → ' || coalesce(ae.new_status, ''),
           ae.id::text
    from public.approval_events as ae
    where v_request_id is not null and ae.request_id = v_request_id
    union all
    select dl.created_at, 'delivery_logs', dl.channel, 'outbound', case when dl.status = 'failed' then 'error' else 'info' end,
           dl.kind, dl.status || coalesce(' · ' || dl.error_code, ''), dl.id::text
    from public.delivery_logs as dl
    where v_request_id is not null and dl.request_id = v_request_id
    union all
    select el.created_at, 'error_logs', el.component, 'error', case when el.severity in ('error', 'critical') then 'error' else 'warning' end,
           coalesce(el.error_code, 'ERROR'), coalesce(el.stage, ''), el.id::text
    from public.error_logs as el
    where (v_request_id is not null and el.request_id = v_request_id) or el.correlation_id = any(v_corr)
    union all
    select ct.created_at, 'conversation_turn_logs', 'gemini', 'inbound', case when ct.llm_error_code is not null then 'error' else 'info' end,
           coalesce(ct.intent, 'turno') || ' → ' || coalesce(ct.outcome, ''),
           coalesce(ct.llm_latency_ms::text || ' ms', '') || case when ct.fallback_used then ' · respaldo' else '' end,
           ct.id::text
    from public.conversation_turn_logs as ct
    where (v_request_id is not null and ct.request_id = v_request_id) or ct.correlation_id = any(v_corr)
  )
  select coalesce(jsonb_agg(to_jsonb(i) order by i.at), '[]'::jsonb) into v_items from items as i;

  return jsonb_build_object(
    'found', true,
    'request_id', v_request_id,
    'request_number', v_request_number,
    'correlation_ids', to_jsonb(v_corr),
    'items', v_items
  );
end;
$$;

revoke all on function public.audit_list_events(timestamptz, timestamptz, text, text, text, integer) from public, anon;
revoke all on function public.audit_get_event(uuid) from public, anon;
revoke all on function public.audit_summary(timestamptz, timestamptz) from public, anon;
revoke all on function public.audit_trace(text, text) from public, anon;
grant execute on function public.audit_list_events(timestamptz, timestamptz, text, text, text, integer) to authenticated;
grant execute on function public.audit_get_event(uuid) to authenticated;
grant execute on function public.audit_summary(timestamptz, timestamptz) to authenticated;
grant execute on function public.audit_trace(text, text) to authenticated;

-- ---------------------------------------------------------------------------
-- 4. Retención
-- ---------------------------------------------------------------------------
create or replace function public.purge_expired_audit_events()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_count integer;
begin
  delete from public.audit_events where expires_at <= now();
  get diagnostics v_count = row_count;
  return v_count;
end;
$$;

revoke all on function public.purge_expired_audit_events() from public, anon, authenticated;
grant execute on function public.purge_expired_audit_events() to service_role;

-- ---------------------------------------------------------------------------
-- Postcondiciones
-- ---------------------------------------------------------------------------
do $mig$
begin
  if exists (
    select 1 from information_schema.role_table_grants
    where table_schema = 'public' and table_name = 'audit_events' and grantee in ('anon', 'authenticated')
  ) then
    raise exception 'Postcondición 027 fallida: anon/authenticated con privilegios sobre audit_events';
  end if;
end;
$mig$;
