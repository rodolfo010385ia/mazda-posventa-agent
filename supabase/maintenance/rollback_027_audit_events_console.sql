-- Reversa de la migración 027 (Consola de auditoría). Solo DEV local y con autorización.
-- ATENCIÓN: borra todos los eventos de auditoría acumulados.
--   docker exec -i supabase_db_mazda-posventa-agent psql -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/maintenance/rollback_027_audit_events_console.sql

begin;

drop function if exists public.purge_expired_audit_events();
drop function if exists public.audit_trace(text, text);
drop function if exists public.audit_summary(timestamptz, timestamptz);
drop function if exists public.audit_get_event(uuid);
drop function if exists public.audit_list_events(timestamptz, timestamptz, text, text, text, integer);
drop function if exists public.audit_require_admin();
drop function if exists public.is_active_admin();
drop table if exists public.audit_events;

delete from supabase_migrations.schema_migrations where version = '20261201002700';

commit;
