-- Políticas iniciales de lectura para asesores autenticados.
-- Entorno académico: usar exclusivamente datos sintéticos.
-- Los cambios de estado, aprobaciones y reservas quedan bloqueados desde el cliente;
-- se implementarán posteriormente mediante operaciones backend/RPC validadas.

create or replace function public.current_advisor_dealer_id()
returns uuid
language sql
stable
security definer
set search_path = ''
as $$
  select ap.dealer_id
  from public.advisor_profiles as ap
  where ap.user_id = (select auth.uid())
    and ap.is_active = true
    and ap.role in ('advisor', 'admin')
  limit 1;
$$;

revoke all on function public.current_advisor_dealer_id() from public;
revoke all on function public.current_advisor_dealer_id() from anon;
grant execute on function public.current_advisor_dealer_id() to authenticated;

-- Cada asesor solo puede consultar su propio perfil.
create policy "advisor_profiles_select_self"
on public.advisor_profiles
for select
to authenticated
using (user_id = (select auth.uid()));

-- Catálogo global o específico de la concesionaria del asesor.
create policy "maintenance_catalog_select_own_dealer"
on public.maintenance_catalog
for select
to authenticated
using (
  is_active = true
  and (dealer_id is null or dealer_id = (select public.current_advisor_dealer_id()))
);

create policy "dealers_select_own_dealer"
on public.dealers
for select
to authenticated
using (id = (select public.current_advisor_dealer_id()));

create policy "dealer_business_hours_select_own_dealer"
on public.dealer_business_hours
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

create policy "availability_slots_select_own_dealer"
on public.availability_slots
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

create policy "service_requests_select_own_dealer"
on public.service_requests
for select
to authenticated
using (dealer_id = (select public.current_advisor_dealer_id()));

-- Datos personales y vehículos solo son visibles si están vinculados a
-- una solicitud de la concesionaria asignada al asesor.
create policy "customers_select_through_own_dealer_requests"
on public.customers
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.customer_id = customers.id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);

create policy "vehicles_select_through_own_dealer_requests"
on public.vehicles
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.vehicle_id = vehicles.id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);

create policy "appointments_select_through_own_dealer_requests"
on public.appointments
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.id = appointments.request_id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);

create policy "approval_events_select_through_own_dealer_requests"
on public.approval_events
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.id = approval_events.request_id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);

-- No se crean políticas para INSERT/UPDATE/DELETE ni para error_logs.
-- Por tanto, el cliente no puede escribir, cambiar estados, aprobar,
-- reservar horarios ni consultar bitácoras técnicas directamente.
