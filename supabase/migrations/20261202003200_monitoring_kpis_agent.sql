-- Migración 032: KPI, series de telemetría y agente de monitoreo para la Consola de auditoría (Fase 4).
--
-- monitoring_kpis() y monitoring_timeseries() calculan indicadores medidos sobre las bitácoras existentes
-- (conversation_turn_logs, audit_events, service_requests, approval_events, appointments, delivery_logs).
-- En DEV los datos son sintéticos: los valores describen el prototipo, no una línea base de un taller real.
-- El agente de monitoreo (job Python con Gemini) lee solo agregados, registra cada ejecución en
-- monitoring_agent_runs y propone hallazgos con origen «agente» para revisión humana; no ejecuta acciones.
-- Lectura: solo admin (o servicio). Escritura del agente: solo servicio.

-- ---------------------------------------------------------------------------
-- Acceso común: servicio (worker vía REST), administrador o psql local sin token.
-- ---------------------------------------------------------------------------
create or replace function public.monitoring_require_access()
returns void
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not (
    coalesce((select auth.role()), '') = 'service_role'
    or public.is_active_admin()
    or (session_user = 'postgres' and nullif(current_setting('request.jwt.claims', true), '') is null)
  ) then
    raise exception 'El monitoreo requiere rol admin o servicio.' using errcode = '42501';
  end if;
end;
$$;

revoke all on function public.monitoring_require_access() from public, anon;
grant execute on function public.monitoring_require_access() to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- Origen de los hallazgos: reglas deterministas o agente de monitoreo.
-- ---------------------------------------------------------------------------
alter table public.audit_findings
  add column if not exists origin text not null default 'regla';

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'audit_findings_origin_check') then
    alter table public.audit_findings
      add constraint audit_findings_origin_check check (origin in ('regla', 'agente'));
  end if;
end;
$$;

-- ---------------------------------------------------------------------------
-- Ejecuciones del agente de monitoreo (solo agregados, nunca datos personales).
-- ---------------------------------------------------------------------------
create table if not exists public.monitoring_agent_runs (
  id uuid primary key default gen_random_uuid(),
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  status text not null check (status in ('ok', 'error', 'sin_hallazgos')),
  model text,
  window_hours integer not null default 24,
  prompt_tokens integer,
  completion_tokens integer,
  findings_proposed integer not null default 0,
  findings_saved integer not null default 0,
  error_code text,
  error_message_sanitized text,
  snapshot jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

comment on table public.monitoring_agent_runs is
  'Ejecuciones del agente de monitoreo (Gemini): resumen agregado analizado, resultado y consumo. Sin datos personales.';

create index if not exists idx_monitoring_agent_runs_started on public.monitoring_agent_runs(started_at desc);

alter table public.monitoring_agent_runs enable row level security;
revoke all privileges on table public.monitoring_agent_runs from public, anon, authenticated;
grant select, insert, update on table public.monitoring_agent_runs to service_role;

-- ---------------------------------------------------------------------------
-- KPI del periodo
-- ---------------------------------------------------------------------------
create or replace function public.monitoring_kpis(
  p_from timestamptz default now() - interval '7 days',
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
  perform public.monitoring_require_access();

  with
  turns as (
    select t.*, coalesce(t.session_hash, t.correlation_id) as conversation_key
    from public.conversation_turn_logs t
    where t.created_at >= p_from and t.created_at < p_to
  ),
  reqs as (
    select sr.id, sr.channel, sr.service_type, sr.status, sr.is_safety_critical, sr.created_at
    from public.service_requests sr
    where sr.created_at >= p_from and sr.created_at < p_to
  ),
  confirmed as (
    select a.request_id, a.confirmed_at
    from public.appointments a
    where a.status = 'confirmed'
  ),
  flows as (
    select e.duration_ms
    from public.audit_events e
    where e.occurred_at >= p_from and e.occurred_at < p_to
      and e.component = 'n8n' and e.operation like 'flujo: %Multichannel Adapter%' and e.duration_ms is not null
  ),
  agent_calls as (
    select e.duration_ms
    from public.audit_events e
    where e.occurred_at >= p_from and e.occurred_at < p_to
      and e.component = 'gemini' and e.operation like 'agente:%' and e.duration_ms is not null
  ),
  gemini as (
    select e.correlation_id, e.level, (e.metadata->>'total_tokens')::bigint as tokens
    from public.audit_events e
    where e.occurred_at >= p_from and e.occurred_at < p_to
      and e.component = 'gemini' and e.operation like 'gemini.generate%'
  ),
  replies as (
    select e.payload_out::text as body
    from public.audit_events e
    where e.occurred_at >= p_from and e.occurred_at < p_to
      and e.component in ('web', 'telegram') and e.operation = 'respuesta enviada'
  ),
  advisor_reqs as (
    select r.*
    from reqs r
    where r.service_type = 'corrective'
  ),
  decisions as (
    select distinct on (ae.request_id) ae.request_id, ae.action, ae.created_at
    from public.approval_events ae
    join advisor_reqs r on r.id = ae.request_id
    where ae.actor_type = 'advisor' and ae.action in ('authorize', 'approve', 'reject')
    order by ae.request_id, ae.created_at
  ),
  first_touch as (
    select distinct on (ae.request_id) ae.request_id, ae.created_at
    from public.approval_events ae
    join advisor_reqs r on r.id = ae.request_id
    where ae.actor_type = 'advisor'
    order by ae.request_id, ae.created_at
  ),
  deliveries as (
    select dl.channel, dl.status
    from public.delivery_logs dl
    where dl.created_at >= p_from and dl.created_at < p_to
  )
  select jsonb_build_object(
    'periodo', jsonb_build_object('desde', p_from, 'hasta', p_to),
    'embudo', jsonb_build_object(
      'conversaciones', (select count(distinct conversation_key) from turns),
      'turnos', (select count(*) from turns),
      'solicitudes', (select count(*) from reqs),
      'citas_confirmadas', (select count(*) from reqs r join confirmed c on c.request_id = r.id),
      'por_canal', coalesce((
        select jsonb_agg(jsonb_build_object(
          'canal', x.canal,
          'conversaciones', x.conversaciones,
          'solicitudes', x.solicitudes,
          'citas_confirmadas', x.citas
        ) order by x.canal)
        from (
          select c.canal,
                 (select count(distinct t.conversation_key) from turns t where t.channel = c.canal) as conversaciones,
                 (select count(*) from reqs r where r.channel = c.canal) as solicitudes,
                 (select count(*) from reqs r join confirmed cf on cf.request_id = r.id where r.channel = c.canal) as citas
          from (values ('web'), ('telegram')) as c(canal)
        ) x
      ), '[]'::jsonb),
      'por_tipo', coalesce((
        select jsonb_agg(jsonb_build_object('tipo', x.tipo, 'solicitudes', x.solicitudes,
                                            'citas_confirmadas', x.citas) order by x.tipo)
        from (
          select r.service_type as tipo, count(*) as solicitudes, count(c.request_id) as citas
          from reqs r left join confirmed c on c.request_id = r.id
          group by r.service_type
        ) x
      ), '[]'::jsonb)
    ),
    'respuesta', jsonb_build_object(
      'flujo_canal_ms', jsonb_build_object(
        'n', (select count(*) from flows),
        'p50', (select percentile_cont(0.5) within group (order by duration_ms) from flows),
        'p95', (select percentile_cont(0.95) within group (order by duration_ms) from flows)
      ),
      'agente_ia_ms', jsonb_build_object(
        'n', (select count(*) from agent_calls),
        'p50', (select percentile_cont(0.5) within group (order by duration_ms) from agent_calls),
        'p95', (select percentile_cont(0.95) within group (order by duration_ms) from agent_calls)
      ),
      'llm_por_canal', coalesce((
        select jsonb_agg(jsonb_build_object('canal', x.canal, 'n', x.n, 'p50', x.p50, 'p95', x.p95) order by x.canal)
        from (
          select t.channel as canal, count(*) as n,
                 percentile_cont(0.5) within group (order by t.llm_latency_ms) as p50,
                 percentile_cont(0.95) within group (order by t.llm_latency_ms) as p95
          from turns t where t.llm_latency_ms is not null
          group by t.channel
        ) x
      ), '[]'::jsonb)
    ),
    'asesor', jsonb_build_object(
      'solicitudes_correctivas', (select count(*) from advisor_reqs),
      'criticas', (select count(*) from advisor_reqs where is_safety_critical),
      'decididas', (select count(*) from decisions),
      'autorizadas', (select count(*) from decisions where action in ('authorize', 'approve')),
      'rechazadas', (select count(*) from decisions where action = 'reject'),
      'pendientes', (select count(*) from advisor_reqs where status in ('draft', 'pending_parts_verification', 'pending_approval')),
      'minutos_a_decision', jsonb_build_object(
        'n', (select count(*) from decisions),
        'p50', (select percentile_cont(0.5) within group (order by extract(epoch from d.created_at - r.created_at) / 60)
                from decisions d join advisor_reqs r on r.id = d.request_id),
        'p95', (select percentile_cont(0.95) within group (order by extract(epoch from d.created_at - r.created_at) / 60)
                from decisions d join advisor_reqs r on r.id = d.request_id)
      ),
      'minutos_a_primera_accion', jsonb_build_object(
        'n', (select count(*) from first_touch),
        'p50', (select percentile_cont(0.5) within group (order by extract(epoch from f.created_at - r.created_at) / 60)
                from first_touch f join advisor_reqs r on r.id = f.request_id)
      )
    ),
    'ia', jsonb_build_object(
      'turnos', (select count(*) from turns),
      'errores', (select count(*) from turns where outcome = 'error_handled' or llm_error_code is not null),
      'respaldo', (select count(*) from turns where fallback_used),
      'alertas_criticas', (select count(*) from turns where safety_alert),
      'bloqueos_seguridad', (select count(*) from turns where outcome = 'security_blocked'),
      'fuera_de_alcance', (select count(*) from turns where outcome = 'out_of_scope_blocked'),
      'aclaraciones', (select count(*) from turns where outcome = 'clarification_required'),
      'respuestas_deterministas', (select count(*) from turns where source = 'deterministic_guard'),
      'servicio_no_habilitado', (select count(*) from replies where body like '%no está habilitado en%'),
      'llamadas_gemini', (select count(*) from gemini),
      'errores_gemini', (select count(*) from gemini where level = 'error'),
      'tokens', (select coalesce(sum(tokens), 0) from gemini),
      'conversaciones_con_gemini', (select count(distinct correlation_id) from gemini where correlation_id is not null),
      'entregas', coalesce((
        select jsonb_agg(jsonb_build_object('canal', channel, 'enviadas', enviadas, 'fallidas', fallidas) order by channel)
        from (
          select channel,
                 count(*) filter (where status = 'sent') as enviadas,
                 count(*) filter (where status = 'failed') as fallidas
          from deliveries group by channel
        ) d
      ), '[]'::jsonb)
    )
  ) into v_result;

  return v_result;
end;
$$;

-- ---------------------------------------------------------------------------
-- Series por hora o día para el tablero
-- ---------------------------------------------------------------------------
create or replace function public.monitoring_timeseries(
  p_from timestamptz default now() - interval '24 hours',
  p_to timestamptz default now(),
  p_bucket text default 'hour'
)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_step interval;
  v_result jsonb;
begin
  perform public.monitoring_require_access();
  if p_bucket not in ('hour', 'day') then
    raise exception 'Intervalo no permitido: %', p_bucket using errcode = '22023';
  end if;
  v_step := case p_bucket when 'hour' then interval '1 hour' else interval '1 day' end;
  if extract(epoch from (p_to - p_from)) / extract(epoch from v_step) > 800 then
    raise exception 'El periodo excede 800 intervalos; usa el intervalo diario.' using errcode = '22023';
  end if;

  with buckets as (
    select b as desde, b + v_step as hasta
    from generate_series(date_trunc(p_bucket, p_from), p_to, v_step) as b
  )
  select coalesce(jsonb_agg(jsonb_build_object(
    'desde', bk.desde,
    'mensajes_web', (select count(*) from public.audit_events e where e.component = 'web' and e.operation = 'mensaje recibido'
                      and e.occurred_at >= bk.desde and e.occurred_at < bk.hasta),
    'mensajes_telegram', (select count(*) from public.audit_events e where e.component = 'telegram' and e.operation = 'mensaje recibido'
                           and e.occurred_at >= bk.desde and e.occurred_at < bk.hasta),
    'errores', (select count(*) from public.audit_events e where e.level = 'error'
                 and e.occurred_at >= bk.desde and e.occurred_at < bk.hasta),
    'flujo_p95_ms', (select percentile_cont(0.95) within group (order by e.duration_ms) from public.audit_events e
                      where e.component = 'n8n' and e.operation like 'flujo: %Multichannel Adapter%' and e.duration_ms is not null
                        and e.occurred_at >= bk.desde and e.occurred_at < bk.hasta),
    'tokens', (select coalesce(sum((e.metadata->>'total_tokens')::bigint), 0) from public.audit_events e
                where e.component = 'gemini' and e.operation like 'gemini.generate%'
                  and e.occurred_at >= bk.desde and e.occurred_at < bk.hasta),
    'solicitudes', (select count(*) from public.service_requests sr where sr.created_at >= bk.desde and sr.created_at < bk.hasta)
  ) order by bk.desde), '[]'::jsonb)
  into v_result
  from buckets bk;

  return v_result;
end;
$$;

-- ---------------------------------------------------------------------------
-- Hallazgos propuestos por el agente (solo servicio)
-- ---------------------------------------------------------------------------
create or replace function public.audit_agent_upsert_finding(
  p_title text,
  p_detail text,
  p_recommendation text,
  p_severity text,
  p_evidence jsonb default '{}'::jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_title text := left(nullif(btrim(coalesce(p_title, '')), ''), 160);
  v_row jsonb;
begin
  if not (
    coalesce((select auth.role()), '') = 'service_role'
    or (session_user = 'postgres' and nullif(current_setting('request.jwt.claims', true), '') is null)
  ) then
    raise exception 'Solo el servicio de monitoreo puede proponer hallazgos.' using errcode = '42501';
  end if;
  if v_title is null then
    raise exception 'El hallazgo requiere título.' using errcode = '22023';
  end if;
  if p_severity not in ('alta', 'media', 'baja') then
    raise exception 'Severidad no permitida: %', p_severity using errcode = '22023';
  end if;

  insert into public.audit_findings as f (
    rule_code, dedup_key, severity, title, detail, recommendation, evidence, occurrences,
    first_seen, last_seen, origin
  )
  values (
    'AGENT_INSIGHT', 'agente:' || md5(lower(v_title)), p_severity, v_title,
    left(coalesce(p_detail, ''), 1200), left(coalesce(p_recommendation, ''), 800),
    coalesce(p_evidence, '{}'::jsonb), 1, now(), now(), 'agente'
  )
  on conflict (dedup_key) do update set
    severity = excluded.severity,
    detail = excluded.detail,
    recommendation = excluded.recommendation,
    evidence = excluded.evidence,
    occurrences = f.occurrences + 1,
    last_seen = now(),
    -- Un hallazgo descartado por un humano no se reabre; uno revisado o inactivo sí, si vuelve a aparecer.
    status = case when f.status in ('revisado', 'sin_actividad') then 'abierto' else f.status end
  returning to_jsonb(f.*) into v_row;

  return v_row;
end;
$$;

revoke all on function public.audit_agent_upsert_finding(text, text, text, text, jsonb) from public, anon, authenticated;
grant execute on function public.audit_agent_upsert_finding(text, text, text, text, jsonb) to service_role;

-- ---------------------------------------------------------------------------
-- Lectura de ejecuciones del agente (admin)
-- ---------------------------------------------------------------------------
create or replace function public.monitoring_agent_runs_list(p_limit integer default 20)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  perform public.monitoring_require_access();
  return coalesce((
    select jsonb_agg(to_jsonb(r) order by r.started_at desc)
    from (
      select id, started_at, finished_at, status, model, window_hours, prompt_tokens, completion_tokens,
             findings_proposed, findings_saved, error_code, error_message_sanitized
      from public.monitoring_agent_runs
      order by started_at desc
      limit least(greatest(coalesce(p_limit, 20), 1), 100)
    ) r
  ), '[]'::jsonb);
end;
$$;

revoke all on function public.monitoring_kpis(timestamptz, timestamptz) from public, anon;
revoke all on function public.monitoring_timeseries(timestamptz, timestamptz, text) from public, anon;
revoke all on function public.monitoring_agent_runs_list(integer) from public, anon;
grant execute on function public.monitoring_kpis(timestamptz, timestamptz) to authenticated, service_role;
grant execute on function public.monitoring_timeseries(timestamptz, timestamptz, text) to authenticated, service_role;
grant execute on function public.monitoring_agent_runs_list(integer) to authenticated, service_role;

-- Postcondición: ninguna tabla nueva queda abierta a anon/authenticated.
do $$
begin
  if exists (
    select 1 from information_schema.role_table_grants
    where table_schema = 'public' and table_name = 'monitoring_agent_runs' and grantee in ('anon', 'authenticated')
  ) then
    raise exception 'Postcondición 032 fallida: anon/authenticated con privilegios sobre monitoring_agent_runs';
  end if;
end;
$$;
