-- Políticas RLS y privilegios mínimos para el modelo de disponibilidad por sucursal.
-- Mantiene el principio de mínimo privilegio establecido en 20261120000400_minimum_table_privileges.sql.

-- 1. Activar RLS en las nuevas tablas
alter table public.services enable row level security;
alter table public.dealer_services enable row level security;
alter table public.dealer_calendar_exceptions enable row level security;
alter table public.slot_holds enable row level security;

-- 2. Revocar privilegios por defecto de PUBLIC, anon y authenticated
revoke all privileges on table
  public.services,
  public.dealer_services,
  public.dealer_calendar_exceptions,
  public.slot_holds
from public, anon, authenticated;

revoke all privileges on public.v_branch_availability from public, anon, authenticated;

-- 3. Conceder únicamente SELECT a authenticated (filtrado por RLS)
grant select on table
  public.services,
  public.dealer_services,
  public.dealer_calendar_exceptions,
  public.slot_holds
to authenticated;

grant select on public.v_branch_availability to authenticated;

-- 4. Políticas RLS de lectura para asesores autenticados
create policy "services_select_active"
on public.services
for select
to authenticated
using (is_active = true);

create policy "dealer_services_select_own_dealer"
on public.dealer_services
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

create policy "dealer_calendar_exceptions_select_own_dealer"
on public.dealer_calendar_exceptions
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

create policy "slot_holds_select_own_dealer"
on public.slot_holds
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

-- 5. Privilegios de ejecución mínimos para funciones transaccionales de disponibilidad
revoke all on function public.expire_stale_slot_holds() from public, anon, authenticated;
revoke all on function public.create_slot_hold(uuid, text, text, uuid, uuid, integer) from public, anon, authenticated;
revoke all on function public.release_slot_hold(text) from public, anon, authenticated;
revoke all on function public.confirm_appointment_from_slot(uuid, uuid, text, uuid, text) from public, anon, authenticated;

grant execute on function public.expire_stale_slot_holds() to service_role;
grant execute on function public.create_slot_hold(uuid, text, text, uuid, uuid, integer) to service_role;
grant execute on function public.release_slot_hold(text) to service_role;
grant execute on function public.confirm_appointment_from_slot(uuid, uuid, text, uuid, text) to service_role;
