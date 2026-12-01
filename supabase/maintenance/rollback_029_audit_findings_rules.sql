-- Reversa de la migración 029 (hallazgos por reglas). Solo DEV local y con autorización.
-- ATENCIÓN: borra los hallazgos y sus notas de revisión.

begin;

drop function if exists public.audit_finding_set_status(uuid, text, text);
drop function if exists public.audit_findings_list(text);
drop function if exists public.audit_detect_findings(integer);
drop table if exists public.audit_findings;

delete from supabase_migrations.schema_migrations where version = '20261201002900';

commit;
