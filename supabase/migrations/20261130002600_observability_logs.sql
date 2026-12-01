-- Migración 026: bitácoras persistentes de observabilidad (sin PII).
--
-- Motivo: hoy los errores, rechazos, entregas de correo/Slack, la telemetría de la IA y
-- los eventos de ciclo de vida (citas quemadas, expiraciones, reagendas) solo quedan en
-- stdout o en el historial de n8n. `error_logs` existía sin escritor. Ver plan de
-- observabilidad en docs/PROJECT_STATUS.md (TO DO 2026-11-27).
--
-- Diseño:
--   1. `error_logs` + columnas de contexto (severidad, etapa, HTTP, agencia, n8n, metadatos).
--   2. `service_request_events`: ciclo de vida por solicitud, escrito por disparadores
--      que nunca abortan la transacción de negocio, y por `detect_burned_requests()`.
--   3. `conversation_turn_logs`: un registro por turno de conversación (sin texto del cliente).
--   4. `delivery_logs`: resultado de cada correo y aviso de Slack (destinatario enmascarado).
-- Privilegios: escritura solo `service_role`/funciones SECURITY DEFINER; asesores leen
-- únicamente `service_request_events` de sus agencias.

-- ---------------------------------------------------------------------------
-- 1. error_logs: columnas de contexto
-- ---------------------------------------------------------------------------
alter table public.error_logs
  add column if not exists severity text not null default 'error',
  add column if not exists stage text,
  add column if not exists http_status integer,
  add column if not exists dealer_id uuid references public.dealers(id) on delete set null,
  add column if not exists n8n_execution_id text,
  add column if not exists fallback_used boolean not null default false,
  add column if not exists metadata_sanitized jsonb not null default '{}'::jsonb;

alter table public.error_logs drop constraint if exists error_logs_severity_check;
alter table public.error_logs add constraint error_logs_severity_check
  check (severity in ('info', 'warning', 'error', 'critical'));
alter table public.error_logs drop constraint if exists error_logs_http_status_check;
alter table public.error_logs add constraint error_logs_http_status_check
  check (http_status is null or http_status between 100 and 599);

create index if not exists idx_error_logs_correlation_id on public.error_logs(correlation_id) where correlation_id is not null;
create index if not exists idx_error_logs_component_created on public.error_logs(component, created_at desc);

-- ---------------------------------------------------------------------------
-- 2. service_request_events
-- ---------------------------------------------------------------------------
create table if not exists public.service_request_events (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references public.service_requests(id) on delete cascade,
  dealer_id uuid references public.dealers(id) on delete set null,
  event_type text not null check (event_type in (
    'status_changed', 'hold_expired', 'burned_detected', 'reschedule_requested', 'reschedule_confirmed'
  )),
  source text not null default 'system' check (source in ('system', 'customer', 'advisor', 'n8n')),
  dedup_key text,
  correlation_id text,
  metadata_sanitized jsonb not null default '{}'::jsonb,
  occurred_at timestamptz not null default now()
);

comment on table public.service_request_events is
  'Ciclo de vida auditable por solicitud (sin PII): cambios de estado, apartados expirados, citas quemadas y reagendas.';

create unique index if not exists uq_service_request_events_dedup
  on public.service_request_events(request_id, event_type, dedup_key)
  where dedup_key is not null;
create index if not exists idx_service_request_events_dealer_time
  on public.service_request_events(dealer_id, occurred_at desc);
create index if not exists idx_service_request_events_request
  on public.service_request_events(request_id, occurred_at desc);

alter table public.service_request_events enable row level security;
revoke all privileges on table public.service_request_events from public, anon, authenticated;
grant select on table public.service_request_events to authenticated;
grant select, insert on table public.service_request_events to service_role;

drop policy if exists "service_request_events_select_own_dealers" on public.service_request_events;
create policy "service_request_events_select_own_dealers"
on public.service_request_events
for select
to authenticated
using (dealer_id in (select public.current_advisor_dealer_ids()));

-- Inserción tolerante: un fallo de bitácora nunca revierte la operación de negocio.
create or replace function public.log_service_request_event(
  p_request_id uuid,
  p_event_type text,
  p_source text,
  p_dedup_key text,
  p_metadata jsonb
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_dealer uuid;
begin
  if p_request_id is null then
    return;
  end if;
  select sr.dealer_id into v_dealer from public.service_requests as sr where sr.id = p_request_id;
  insert into public.service_request_events (request_id, dealer_id, event_type, source, dedup_key, metadata_sanitized)
  values (p_request_id, v_dealer, p_event_type, coalesce(p_source, 'system'), p_dedup_key, coalesce(p_metadata, '{}'::jsonb))
  on conflict (request_id, event_type, dedup_key) where dedup_key is not null do nothing;
exception when others then
  raise warning 'service_request_events: no se registró % para %: %', p_event_type, p_request_id, sqlstate;
end;
$$;

revoke all on function public.log_service_request_event(uuid, text, text, text, jsonb) from public, anon, authenticated;

-- 2a. Cambios de estado de la solicitud
create or replace function public.trg_service_requests_status_event()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.status is distinct from old.status then
    perform public.log_service_request_event(
      new.id, 'status_changed', 'system', null,
      jsonb_build_object('from', old.status, 'to', new.status)
    );
  end if;
  return new;
end;
$$;

drop trigger if exists trg_service_requests_status_event on public.service_requests;
create trigger trg_service_requests_status_event
after update of status on public.service_requests
for each row execute function public.trg_service_requests_status_event();

-- 2b. Apartados expirados
create or replace function public.trg_slot_holds_expired_event()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.status = 'expired' and old.status is distinct from 'expired' then
    perform public.log_service_request_event(
      new.request_id, 'hold_expired', 'system', new.id::text,
      jsonb_build_object('hold_id', new.id, 'slot_id', new.slot_id, 'channel', new.channel)
    );
  end if;
  return new;
end;
$$;

drop trigger if exists trg_slot_holds_expired_event on public.slot_holds;
create trigger trg_slot_holds_expired_event
after update of status on public.slot_holds
for each row execute function public.trg_slot_holds_expired_event();

-- 2c. Reagendas solicitadas y confirmadas por el cliente
create or replace function public.trg_email_confirmations_reschedule_event()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.replaces_appointment_id is null then
    return new;
  end if;
  if tg_op = 'INSERT' then
    perform public.log_service_request_event(
      new.request_id, 'reschedule_requested', 'customer', new.id::text,
      jsonb_build_object('replaces_appointment_id', new.replaces_appointment_id,
                         'previous_slot_id', new.previous_slot_id, 'hold_id', new.hold_id)
    );
  elsif new.confirmed_at is not null and old.confirmed_at is null then
    perform public.log_service_request_event(
      new.request_id, 'reschedule_confirmed', 'customer', new.id::text,
      jsonb_build_object('replaces_appointment_id', new.replaces_appointment_id,
                         'appointment_id', new.appointment_id)
    );
  end if;
  return new;
end;
$$;

drop trigger if exists trg_email_confirmations_reschedule_event on public.customer_email_confirmations;
create trigger trg_email_confirmations_reschedule_event
after insert or update of confirmed_at on public.customer_email_confirmations
for each row execute function public.trg_email_confirmations_reschedule_event();

-- 2d. Citas quemadas: horario apartado (o preferido) vencido sin decisión del asesor.
--     Idempotente por (solicitud, horario). Devuelve cuántas se registraron en esta corrida.
create or replace function public.detect_burned_requests()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_count integer := 0;
begin
  with candidates as (
    select sr.id as request_id,
           sr.dealer_id,
           sr.status,
           coalesce(s.starts_at, sr.preferred_slot_start) as slot_start,
           h.id as hold_id
    from public.service_requests as sr
    left join lateral (
      select sh.id, sh.slot_id
      from public.slot_holds as sh
      where sh.request_id = sr.id and sh.status = 'active'
      order by sh.created_at desc
      limit 1
    ) as h on true
    left join public.availability_slots as s on s.id = h.slot_id
    where sr.status in ('pending_parts_verification', 'pending_approval')
  ), inserted as (
    insert into public.service_request_events (request_id, dealer_id, event_type, source, dedup_key, metadata_sanitized)
    select c.request_id, c.dealer_id, 'burned_detected', 'system', to_char(c.slot_start at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"'),
           jsonb_build_object('status', c.status, 'slot_start', c.slot_start, 'hold_id', c.hold_id)
    from candidates as c
    where c.slot_start is not null and c.slot_start <= now()
    on conflict (request_id, event_type, dedup_key) where dedup_key is not null do nothing
    returning 1
  )
  select count(*) into v_count from inserted;
  return v_count;
end;
$$;

comment on function public.detect_burned_requests() is
  'Registra burned_detected para solicitudes que esperan al asesor y cuyo horario ya pasó. La invoca el worker; idempotente.';

revoke all on function public.detect_burned_requests() from public, anon, authenticated;
grant execute on function public.detect_burned_requests() to service_role;

-- ---------------------------------------------------------------------------
-- 3. conversation_turn_logs (telemetría de IA, sin texto del cliente)
-- ---------------------------------------------------------------------------
create table if not exists public.conversation_turn_logs (
  id uuid primary key default gen_random_uuid(),
  correlation_id text,
  channel text not null check (channel in ('web', 'telegram', 'api')),
  session_hash text check (session_hash is null or session_hash ~ '^[0-9a-f]{64}$'),
  n8n_execution_id text,
  request_id uuid references public.service_requests(id) on delete set null,
  dealer_id uuid references public.dealers(id) on delete set null,
  intent text,
  outcome text,
  source text check (source is null or source in ('ia_agent_tools', 'deterministic_guard', 'backup_orchestrator')),
  fallback_used boolean not null default false,
  safety_alert boolean not null default false,
  llm_model text,
  llm_latency_ms integer check (llm_latency_ms is null or llm_latency_ms between 0 and 600000),
  llm_error_code text,
  guard_fields_discarded integer not null default 0 check (guard_fields_discarded >= 0),
  guard_false_confirmation_rewritten boolean not null default false,
  missing_fields_count integer not null default 0 check (missing_fields_count >= 0),
  should_persist boolean,
  created_at timestamptz not null default now()
);

comment on table public.conversation_turn_logs is
  'Telemetría por turno de conversación (n8n → FastAPI). No guarda mensajes ni datos de contacto.';

create index if not exists idx_conversation_turn_logs_created on public.conversation_turn_logs(created_at desc);
create index if not exists idx_conversation_turn_logs_correlation on public.conversation_turn_logs(correlation_id) where correlation_id is not null;

alter table public.conversation_turn_logs enable row level security;
revoke all privileges on table public.conversation_turn_logs from public, anon, authenticated;
grant select, insert on table public.conversation_turn_logs to service_role;

-- ---------------------------------------------------------------------------
-- 4. delivery_logs (correo y Slack)
-- ---------------------------------------------------------------------------
create table if not exists public.delivery_logs (
  id uuid primary key default gen_random_uuid(),
  channel text not null check (channel in ('email', 'slack')),
  kind text not null check (kind in (
    'preventive_confirmation', 'corrective_received', 'advisor_confirmed', 'decision_notice',
    'reschedule', 'slack_pending_approval', 'slack_update'
  )),
  status text not null check (status in ('sent', 'failed', 'skipped')),
  request_id uuid references public.service_requests(id) on delete set null,
  dealer_id uuid references public.dealers(id) on delete set null,
  provider_ref text,
  recipient_masked text,
  error_code text,
  error_message_sanitized text,
  correlation_id text,
  created_at timestamptz not null default now()
);

comment on table public.delivery_logs is
  'Resultado de cada envío de correo y aviso de Slack. Destinatario siempre enmascarado.';

create index if not exists idx_delivery_logs_request on public.delivery_logs(request_id, created_at desc);
create index if not exists idx_delivery_logs_channel_status on public.delivery_logs(channel, status, created_at desc);

alter table public.delivery_logs enable row level security;
revoke all privileges on table public.delivery_logs from public, anon, authenticated;
grant select, insert on table public.delivery_logs to service_role;

-- ---------------------------------------------------------------------------
-- Postcondiciones
-- ---------------------------------------------------------------------------
do $mig$
begin
  if exists (
    select 1 from information_schema.role_table_grants
    where table_schema = 'public'
      and table_name in ('conversation_turn_logs', 'delivery_logs', 'error_logs')
      and grantee in ('anon', 'authenticated')
  ) then
    raise exception 'Postcondición 026 fallida: anon/authenticated tienen privilegios sobre bitácoras internas';
  end if;
end;
$mig$;
