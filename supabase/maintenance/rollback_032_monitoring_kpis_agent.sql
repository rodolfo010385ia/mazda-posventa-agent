-- Reversa de la migración 032 (KPI, series y agente de monitoreo). Solo DEV local y con autorización.
-- Elimina funciones y la tabla de ejecuciones del agente. Los hallazgos del agente se conservan
-- (rule_code AGENT_INSIGHT) pero pierden la columna origin.

begin;

drop function if exists public.monitoring_agent_runs_list(integer);
drop function if exists public.audit_agent_upsert_finding(text, text, text, text, jsonb);
drop function if exists public.monitoring_timeseries(timestamptz, timestamptz, text);
drop function if exists public.monitoring_kpis(timestamptz, timestamptz);
drop function if exists public.monitoring_require_access();
drop table if exists public.monitoring_agent_runs;
alter table public.audit_findings drop constraint if exists audit_findings_origin_check;
alter table public.audit_findings drop column if exists origin;

delete from supabase_migrations.schema_migrations where version = '20261202003200';

commit;
