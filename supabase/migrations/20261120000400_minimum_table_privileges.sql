-- Establecer explícitamente los privilegios SQL mínimos en las 11 tablas de public.
-- Motivo: en Supabase los privilegios por defecto conceden ALL a anon y authenticated
-- al crear tablas; esta migración revoca privilegios heredados/amplios y deja únicamente
-- los permisos mínimos esperados, sin modificar las políticas RLS de 002.

-- 1. Revocar todo privilegio de tabla para PUBLIC, anon y authenticated en las 11 tablas.
revoke all privileges on table
  public.dealers,
  public.advisor_profiles,
  public.customers,
  public.vehicles,
  public.maintenance_catalog,
  public.service_requests,
  public.dealer_business_hours,
  public.availability_slots,
  public.appointments,
  public.approval_events,
  public.error_logs
from public, anon, authenticated;

-- 2. Conceder únicamente SELECT a authenticated en las 10 tablas con política RLS de lectura.
-- error_logs permanece sin SELECT ni escrituras para anon/authenticated.
grant select on table
  public.advisor_profiles,
  public.dealers,
  public.maintenance_catalog,
  public.dealer_business_hours,
  public.availability_slots,
  public.service_requests,
  public.customers,
  public.vehicles,
  public.appointments,
  public.approval_events
to authenticated;

-- 3. Excepción controlada para anon sobre public.dealers:
-- Se conserva GRANT SELECT para mantener SEC-RLS-001 como prueba real de filtrado RLS
-- (sin política SELECT para anon, la consulta debe devolver 0 filas).
grant select on table public.dealers to anon;
