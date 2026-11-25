-- Migración 017: Conceder explícitamente privilegios de tabla y secuencia a service_role.
-- Motivo: en proyectos nuevos de Supabase Cloud, service_role no hereda automáticamente
-- permisos sobre tablas creadas por migraciones si no se declaran explícitamente.
-- No modifica permisos de anon ni authenticated ni relaja políticas RLS.

grant usage on schema public to service_role;

grant select, insert, update, delete on all tables in schema public to service_role;

grant usage, select on all sequences in schema public to service_role;
