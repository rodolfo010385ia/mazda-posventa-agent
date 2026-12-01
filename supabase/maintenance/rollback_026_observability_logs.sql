-- Reversa de la migración 026 (bitácoras de observabilidad). Solo DEV local y con autorización.
-- Elimina tablas/funciones/disparadores nuevos y las columnas agregadas a error_logs.
-- ATENCIÓN: borra los registros de bitácora acumulados en las tablas nuevas.
--   docker exec -i supabase_db_mazda-posventa-agent psql -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/maintenance/rollback_026_observability_logs.sql

begin;

drop trigger if exists trg_service_requests_status_event on public.service_requests;
drop trigger if exists trg_slot_holds_expired_event on public.slot_holds;
drop trigger if exists trg_email_confirmations_reschedule_event on public.customer_email_confirmations;

drop function if exists public.trg_service_requests_status_event();
drop function if exists public.trg_slot_holds_expired_event();
drop function if exists public.trg_email_confirmations_reschedule_event();
drop function if exists public.detect_burned_requests();
drop function if exists public.log_service_request_event(uuid, text, text, text, jsonb);

drop table if exists public.service_request_events;
drop table if exists public.conversation_turn_logs;
drop table if exists public.delivery_logs;

drop index if exists public.idx_error_logs_correlation_id;
drop index if exists public.idx_error_logs_component_created;
alter table public.error_logs
  drop constraint if exists error_logs_severity_check,
  drop constraint if exists error_logs_http_status_check,
  drop column if exists severity,
  drop column if exists stage,
  drop column if exists http_status,
  drop column if exists dealer_id,
  drop column if exists n8n_execution_id,
  drop column if exists fallback_used,
  drop column if exists metadata_sanitized;

delete from supabase_migrations.schema_migrations where version = '20261130002600';

commit;
