-- Reversa de la migración 028 (colector n8n). Solo DEV local y con autorización.
-- Conserva audit_events; elimina el estado del colector, la llave de idempotencia y las lecturas agrupadas.

begin;

drop function if exists public.audit_conversation(text);
drop function if exists public.audit_conversation_list(timestamptz, timestamptz, integer);
drop function if exists public.audit_collector_checkpoint(text, bigint, text);
drop index if exists public.uq_audit_events_event_key;
alter table public.audit_events drop column if exists event_key;
drop table if exists public.audit_collector_state;

delete from supabase_migrations.schema_migrations where version = '20261201002800';

commit;
