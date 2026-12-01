-- Migración 028: colector de ejecuciones n8n para la Consola de auditoría (Fase 2).
--
-- El colector (api/jobs/collect_n8n_executions.py) lee ejecuciones terminadas por la API pública
-- de n8n (llave de solo lectura) y escribe en audit_events: recorrido de nodos, mensajes del canal,
-- llamadas a Gemini y herramientas. Esta migración agrega su estado, idempotencia y lecturas
-- agrupadas por conversación. Lectura solo admin, igual que la 027.

-- ---------------------------------------------------------------------------
-- 1. Estado del colector (solo service_role)
-- ---------------------------------------------------------------------------
create table if not exists public.audit_collector_state (
  source text primary key check (source in ('n8n')),
  last_execution_id bigint not null default 0,
  last_run_at timestamptz,
  last_error text,
  updated_at timestamptz not null default now()
);

alter table public.audit_collector_state enable row level security;
revoke all privileges on table public.audit_collector_state from public, anon, authenticated;
grant select on table public.audit_collector_state to service_role;

insert into public.audit_collector_state (source) values ('n8n') on conflict (source) do nothing;

create or replace function public.audit_collector_checkpoint(p_source text, p_last_execution_id bigint, p_error text default null)
returns void
language sql
security definer
set search_path = ''
as $$
  update public.audit_collector_state
  set last_execution_id = greatest(last_execution_id, coalesce(p_last_execution_id, 0)),
      last_run_at = now(),
      last_error = left(p_error, 300),
      updated_at = now()
  where source = p_source;
$$;

revoke all on function public.audit_collector_checkpoint(text, bigint, text) from public, anon, authenticated;
grant execute on function public.audit_collector_checkpoint(text, bigint, text) to service_role;

-- Idempotencia: la misma ejecución y el mismo paso no se registran dos veces.
alter table public.audit_events add column if not exists event_key text;
create unique index if not exists uq_audit_events_event_key
  on public.audit_events(event_key) where event_key is not null;

-- ---------------------------------------------------------------------------
-- 2. Lecturas agrupadas para la consola (solo admin)
-- ---------------------------------------------------------------------------
create or replace function public.audit_conversation_list(
  p_from timestamptz default now() - interval '24 hours',
  p_to timestamptz default now(),
  p_limit integer default 100
)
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
  with turns as (
    select e.correlation_id,
           min(e.occurred_at) as started_at,
           max(e.occurred_at) as ended_at,
           max(e.component) filter (where e.component in ('telegram', 'web') and e.direction = 'inbound') as channel,
           (array_agg(e.payload_in->>'text' order by e.occurred_at) filter (where e.component in ('telegram', 'web') and e.direction = 'inbound'))[1] as inbound_text,
           (array_agg(e.payload_out->>'text' order by e.occurred_at desc) filter (where e.component in ('telegram', 'web') and e.direction = 'outbound'))[1] as outbound_text,
           count(*) filter (where e.component = 'gemini' and e.operation like 'gemini.%') as gemini_calls,
           count(*) filter (where e.component = 'gemini' and e.operation like 'herramienta:%') as tool_calls,
           sum(coalesce((e.metadata->>'total_tokens')::int, 0)) filter (where e.component = 'gemini') as total_tokens,
           count(*) filter (where e.level = 'error') as errors,
           max(e.request_number) as request_number,
           max(e.n8n_execution_id) as n8n_execution_id
    from public.audit_events as e
    where e.occurred_at between p_from and p_to
      and e.correlation_id is not null
      and e.metadata->>'collector' = 'n8n'
    group by e.correlation_id
  )
  select coalesce(jsonb_agg(to_jsonb(t) order by t.started_at desc), '[]'::jsonb) into v_rows
  from (select * from turns where inbound_text is not null or gemini_calls > 0 order by started_at desc limit least(greatest(coalesce(p_limit, 100), 1), 300)) as t;
  return v_rows;
end;
$$;

-- Todos los eventos de una conversación (correlation_id) con su contenido, en orden.
create or replace function public.audit_conversation(p_correlation_id text)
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
  select coalesce(jsonb_agg(to_jsonb(e) - 'expires_at' - 'event_key' order by e.occurred_at, (e.metadata->>'orden')::int nulls last), '[]'::jsonb)
  into v_rows
  from public.audit_events as e
  where e.correlation_id = btrim(p_correlation_id);
  return v_rows;
end;
$$;

revoke all on function public.audit_conversation_list(timestamptz, timestamptz, integer) from public, anon;
revoke all on function public.audit_conversation(text) from public, anon;
grant execute on function public.audit_conversation_list(timestamptz, timestamptz, integer) to authenticated;
grant execute on function public.audit_conversation(text) to authenticated;

do $mig$
begin
  if exists (
    select 1 from information_schema.role_table_grants
    where table_schema = 'public' and table_name = 'audit_collector_state' and grantee in ('anon', 'authenticated')
  ) then
    raise exception 'Postcondición 028 fallida: anon/authenticated con privilegios sobre audit_collector_state';
  end if;
end;
$mig$;
