-- Permisos SQL de lectura para el rol de asesores autenticados.
-- Las filas visibles siguen restringidas por las políticas RLS de la migración 002.
-- No conceder INSERT, UPDATE ni DELETE al cliente.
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

-- error_logs permanece sin SELECT para authenticated.
