-- Migración 029: hallazgos por reglas para la Consola de auditoría (Fase 3).
--
-- audit_detect_findings() revisa la ventana reciente de audit_events, error_logs, delivery_logs y
-- conversation_turn_logs, y crea o actualiza hallazgos (fallas y mejoras) con su evidencia y una
-- recomendación. Es la base que después usará el agente de monitoreo. Lectura y cambio de estado
-- solo admin; la detección la ejecuta el worker (service_role) o un admin desde la consola.

create table if not exists public.audit_findings (
  id uuid primary key default gen_random_uuid(),
  rule_code text not null,
  dedup_key text not null unique,
  severity text not null check (severity in ('alta', 'media', 'baja')),
  title text not null,
  detail text,
  recommendation text,
  evidence jsonb not null default '{}'::jsonb,
  occurrences integer not null default 0,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  status text not null default 'abierto' check (status in ('abierto', 'revisado', 'descartado', 'sin_actividad')),
  status_note text,
  status_changed_at timestamptz,
  updated_by uuid,
  created_at timestamptz not null default now()
);

comment on table public.audit_findings is
  'Hallazgos (fallas y mejoras) detectados por reglas sobre la auditoría. Base para el agente de monitoreo.';

create index if not exists idx_audit_findings_status on public.audit_findings(status, severity, last_seen desc);

alter table public.audit_findings enable row level security;
revoke all privileges on table public.audit_findings from public, anon, authenticated;
grant select, insert, update on table public.audit_findings to service_role;

-- ---------------------------------------------------------------------------
-- Detección (service_role o admin)
-- ---------------------------------------------------------------------------
create or replace function public.audit_detect_findings(p_window_hours integer default 24)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_since timestamptz := now() - make_interval(hours => greatest(coalesce(p_window_hours, 24), 1));
  v_count integer;
begin
  -- Servicio (worker vía REST), administrador, o sesión manual de postgres sin token (psql local).
  if not (
    coalesce((select auth.role()), '') = 'service_role'
    or public.is_active_admin()
    or (session_user = 'postgres' and nullif(current_setting('request.jwt.claims', true), '') is null)
  ) then
    raise exception 'La detección de hallazgos requiere rol admin o servicio.' using errcode = '42501';
  end if;

  with flow_nodes as (
    select e.n8n_execution_id, e.correlation_id, e.occurred_at,
           coalesce(e.metadata->>'workflow', e.operation) as workflow,
           n->>'nodo' as node, left(coalesce(n->>'error', ''), 160) as err
    from public.audit_events as e
    cross join lateral jsonb_array_elements(coalesce(e.metadata->'nodos', '[]'::jsonb)) as n
    where e.occurred_at >= v_since and e.operation like 'flujo:%' and coalesce(n->>'error', '') <> ''
  ),
  candidates as (
    -- 1. Nodos de n8n con error (incluye errores atrapados por ramas de contingencia).
    select 'FLOW_NODE_ERROR'::text as rule_code,
           'flow:' || md5(workflow || '|' || node || '|' || err) as dedup_key,
           case when count(*) >= 3 or node ilike '%telegram%' or node ilike '%responder%' then 'alta' else 'media' end as severity,
           'Falla en el nodo «' || node || '»' as title,
           workflow || ': ' || err as detail,
           case
             when node ilike '%telegram%' then 'Revisa el envío a Telegram (token, chat_id, longitud del texto y conectividad) y agrega reintento; el cliente no recibió la respuesta.'
             when node ilike '%output parser%' then 'Gemini devolvió un formato que no cumple el esquema: refuerza el prompt de salida estructurada o usa el modelo corrector y guarda el texto recibido.'
             when node ilike '%consultar%' or node ilike '%fastapi%' then 'La herramienta o llamada no pudo contactar a la API: verifica que FastAPI esté disponible, los timeouts y la URL del ambiente.'
             else 'Revisa el nodo en las ejecuciones indicadas y su configuración.'
           end as recommendation,
           jsonb_build_object('ejecuciones', (array_agg(distinct n8n_execution_id))[1:10], 'correlation_ids', (array_agg(distinct correlation_id) filter (where correlation_id is not null))[1:10]) as evidence,
           count(*)::int as occurrences, min(occurred_at) as first_seen, max(occurred_at) as last_seen
    from flow_nodes
    group by workflow, node, err

    union all
    -- 2. Servicio ofrecido u solicitado que no está habilitado en la agencia.
    select 'SERVICE_NOT_ENABLED',
           'service:' || coalesce(e.payload_in->>'dealer_code', '?') || ':' || coalesce(e.payload_in->>'service_code', '?'),
           'alta',
           'Se pidió un servicio no habilitado en la agencia',
           coalesce(e.payload_in->>'dealer_code', '?') || ' · ' || coalesce(e.payload_in->>'service_code', '?') || ': ' || max(left(coalesce(e.payload_out->>'message', ''), 120)),
           'Valida servicio ↔ agencia (dealer_services) en la herramienta de horarios y antes del borrador; responde al cliente con la causa y alternativas.',
           jsonb_build_object('eventos', (array_agg(e.id::text))[1:10], 'correlation_ids', (array_agg(distinct e.correlation_id) filter (where e.correlation_id is not null))[1:10]),
           count(*)::int, min(e.occurred_at), max(e.occurred_at)
    from public.audit_events as e
    where e.occurred_at >= v_since and e.component = 'api' and coalesce(e.payload_out::text, '') ilike '%no habilitado%'
    group by e.payload_in->>'dealer_code', e.payload_in->>'service_code'

    union all
    -- 3 y 4. Entregas fallidas (credenciales del proveedor = alta).
    select case when dl.error_code in ('invalid_auth', 'not_authed', 'token_revoked', 'account_inactive') then 'PROVIDER_AUTH' else 'DELIVERY_FAILED' end,
           'delivery:' || dl.channel || ':' || dl.kind || ':' || coalesce(dl.error_code, '?'),
           case when dl.error_code in ('invalid_auth', 'not_authed', 'token_revoked', 'account_inactive') then 'alta' else 'media' end,
           case when dl.channel = 'slack' then 'Slack rechazó el envío' else 'Fallo de envío de correo' end || ' (' || coalesce(dl.error_code, 'sin código') || ')',
           dl.kind || ' · ' || count(*) || ' intento(s) fallido(s)',
           case when dl.error_code in ('invalid_auth', 'not_authed', 'token_revoked') then 'La credencial del proveedor no es válida en este ambiente: sincroniza el archivo de configuración y reenvía los avisos afectados.'
                else 'Revisa la conectividad o configuración del proveedor y reenvía lo pendiente.' end,
           jsonb_build_object('solicitudes', (array_agg(distinct dl.request_id::text) filter (where dl.request_id is not null))[1:10]),
           count(*)::int, min(dl.created_at), max(dl.created_at)
    from public.delivery_logs as dl
    where dl.created_at >= v_since and dl.status = 'failed'
    group by dl.channel, dl.kind, dl.error_code

    union all
    -- 5. Errores 5xx de la API.
    select 'HTTP_5XX', 'http5xx:' || coalesce(e.operation, '?'), 'alta',
           'Errores 5xx en la API', e.operation || ' · ' || count(*) || ' respuesta(s) 5xx',
           'Revisa la entrada y salida registradas del evento y el log del contenedor; un 5xx indica un error no controlado o un proveedor caído.',
           jsonb_build_object('eventos', (array_agg(e.id::text))[1:10]),
           count(*)::int, min(e.occurred_at), max(e.occurred_at)
    from public.audit_events as e
    where e.occurred_at >= v_since and e.component = 'api' and e.http_status >= 500
    group by e.operation

    union all
    -- 6. Errores de Gemini (llamada o herramienta con error, 429, timeout).
    select 'GEMINI_ERROR', 'gemini:' || md5(g.operation || '|' || g.err), 'alta',
           'Error en Gemini o en una herramienta del agente', g.operation || ': ' || coalesce(nullif(g.err, ''), 'sin detalle'),
           'Revisa cuotas (429), timeouts y disponibilidad de las herramientas; considera reintento con espera.',
           jsonb_build_object('eventos', (array_agg(g.id::text))[1:10], 'correlation_ids', (array_agg(distinct g.correlation_id) filter (where g.correlation_id is not null))[1:10]),
           count(*)::int, min(g.occurred_at), max(g.occurred_at)
    from (
      select e.id, e.operation, e.correlation_id, e.occurred_at, left(coalesce(e.payload_out->>'error', ''), 140) as err
      from public.audit_events as e
      where e.occurred_at >= v_since and e.component = 'gemini' and e.level = 'error'
    ) as g
    group by g.operation, g.err

    union all
    -- 7. Gemini lento (p95 sobre 6 s con al menos 5 llamadas).
    select 'GEMINI_SLOW', 'gemini_slow', 'baja',
           'Gemini responde lento', 'p95 ' || round(percentile_cont(0.95) within group (order by e.duration_ms)) || ' ms en ' || count(*) || ' llamadas',
           'Mide el tiempo por herramienta y evalúa caché de sucursales/servicios o un modelo más rápido para triage.',
           jsonb_build_object('p95_ms', round(percentile_cont(0.95) within group (order by e.duration_ms)), 'llamadas', count(*)),
           count(*)::int, min(e.occurred_at), max(e.occurred_at)
    from public.audit_events as e
    where e.occurred_at >= v_since and e.operation like 'gemini.generate%' and e.duration_ms is not null
    having count(*) >= 5 and percentile_cont(0.95) within group (order by e.duration_ms) > 6000

    union all
    -- 8. Respuesta «escalado» al cliente sin solicitud creada ni alerta de seguridad.
    select 'ESCALATION_WITHOUT_REQUEST', 'escalation_without_request', 'media',
           'El bot dijo «escalado» sin crear solicitud',
           count(*) || ' respuesta(s) con outcome escalated_to_human, sin folio y sin alerta de seguridad',
           'Cuando falla el borrador, responde con la causa real y una alternativa; reserva «escalado» para alertas de seguridad o casos realmente asignados.',
           jsonb_build_object('correlation_ids', (array_agg(distinct e.correlation_id) filter (where e.correlation_id is not null))[1:10]),
           count(*)::int, min(e.occurred_at), max(e.occurred_at)
    from public.audit_events as e
    where e.occurred_at >= v_since and e.operation = 'respuesta enviada'
      and e.payload_out->>'outcome' = 'escalated_to_human'
      and coalesce(e.payload_out->>'request_id', '') = ''
      and coalesce(e.payload_out->>'safety_alert', 'false') <> 'true'
    having count(*) > 0

    union all
    -- 9. Errores de JavaScript en el navegador.
    select 'CLIENT_JS_ERROR', 'js:' || md5(j.page || '|' || j.msg), 'media',
           'Error de JavaScript en ' || coalesce(nullif(j.page, ''), 'el navegador'),
           j.msg,
           'Reproduce con la página y el mensaje indicados; valida las respuestas antes de usarlas y muestra al usuario un código de referencia.',
           jsonb_build_object('eventos', (array_agg(j.id::text))[1:10], 'referencias', (array_agg(distinct j.correlation_id) filter (where j.correlation_id is not null))[1:10]),
           count(*)::int, min(j.occurred_at), max(j.occurred_at)
    from (
      select e.id, e.correlation_id, e.occurred_at,
             coalesce(e.payload_in->>'page', '') as page, left(coalesce(e.payload_in->>'message', ''), 160) as msg
      from public.audit_events as e
      where e.occurred_at >= v_since and e.component = 'web' and e.direction = 'error'
    ) as j
    group by j.page, j.msg

    union all
    -- 10. Uso del orquestador de respaldo.
    select 'FALLBACK_USED', 'fallback_used', 'media',
           'Se usó el orquestador de respaldo', count(*) || ' turno(s) respondidos por el respaldo',
           'El agente principal falló: revisa la ejecución del orquestador IA y la causa (herramienta, formato o cuota).',
           jsonb_build_object('correlation_ids', (array_agg(distinct c.correlation_id) filter (where c.correlation_id is not null))[1:10]),
           count(*)::int, min(c.created_at), max(c.created_at)
    from public.conversation_turn_logs as c
    where c.created_at >= v_since and c.fallback_used
    having count(*) > 0
  ),
  upserted as (
    insert into public.audit_findings as f (rule_code, dedup_key, severity, title, detail, recommendation, evidence, occurrences, first_seen, last_seen)
    select rule_code, dedup_key, severity, title, detail, recommendation, evidence, occurrences, first_seen, last_seen
    from candidates
    on conflict (dedup_key) do update set
      severity = excluded.severity,
      title = excluded.title,
      detail = excluded.detail,
      recommendation = excluded.recommendation,
      evidence = excluded.evidence,
      occurrences = excluded.occurrences,
      first_seen = least(f.first_seen, excluded.first_seen),
      last_seen = greatest(f.last_seen, excluded.last_seen),
      status = case
        when f.status = 'sin_actividad' then 'abierto'
        when f.status = 'revisado' and excluded.last_seen > coalesce(f.status_changed_at, f.created_at) then 'abierto'
        else f.status
      end
    returning 1
  )
  select count(*) into v_count from upserted;

  update public.audit_findings
  set status = 'sin_actividad'
  where status = 'abierto' and last_seen < v_since;

  return v_count;
end;
$$;

revoke all on function public.audit_detect_findings(integer) from public, anon;
grant execute on function public.audit_detect_findings(integer) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- Lectura y gestión (solo admin)
-- ---------------------------------------------------------------------------
create or replace function public.audit_findings_list(p_status text default null)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_rows jsonb;
begin
  perform public.audit_require_admin();
  select coalesce(jsonb_agg(to_jsonb(f) order by
           case f.status when 'abierto' then 0 when 'revisado' then 1 when 'sin_actividad' then 2 else 3 end,
           case f.severity when 'alta' then 0 when 'media' then 1 else 2 end,
           f.last_seen desc), '[]'::jsonb)
  into v_rows
  from public.audit_findings as f
  where p_status is null or f.status = p_status;
  return v_rows;
end;
$$;

create or replace function public.audit_finding_set_status(p_id uuid, p_status text, p_note text default null)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_row jsonb;
begin
  perform public.audit_require_admin();
  if p_status not in ('abierto', 'revisado', 'descartado') then
    raise exception 'Estado no permitido: %', p_status using errcode = '22023';
  end if;
  update public.audit_findings
  set status = p_status, status_note = left(nullif(btrim(coalesce(p_note, '')), ''), 500),
      status_changed_at = now(), updated_by = (select auth.uid())
  where id = p_id
  returning to_jsonb(audit_findings.*) into v_row;
  return v_row;
end;
$$;

revoke all on function public.audit_findings_list(text) from public, anon;
revoke all on function public.audit_finding_set_status(uuid, text, text) from public, anon;
grant execute on function public.audit_findings_list(text) to authenticated;
grant execute on function public.audit_finding_set_status(uuid, text, text) to authenticated;

do $mig$
begin
  if exists (
    select 1 from information_schema.role_table_grants
    where table_schema = 'public' and table_name = 'audit_findings' and grantee in ('anon', 'authenticated')
  ) then
    raise exception 'Postcondición 029 fallida: anon/authenticated con privilegios sobre audit_findings';
  end if;
end;
$mig$;
