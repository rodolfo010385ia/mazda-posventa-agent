-- Reversa de la migración 025 (asesor multiagencia). Solo para DEV local y con autorización.
-- Restaura el alcance de agencia única: políticas con current_advisor_dealer_id(),
-- comparación original en process_advisor_decision y elimina la tabla de asignaciones.
-- Ejecutar en una sola transacción:
--   docker exec -i supabase_db_mazda-posventa-agent psql -U postgres -d postgres -v ON_ERROR_STOP=1 < supabase/maintenance/rollback_025_advisor_multi_dealer.sql

begin;

do $rb$
declare
  v_def text;
  v_new constant text := 'if v_advisor.dealer_id is distinct from v_sr.dealer_id then';
  v_old constant text := 'if not public.advisor_user_can_access_dealer(v_advisor.user_id, v_sr.dealer_id) then';
begin
  select pg_catalog.pg_get_functiondef('public.process_advisor_decision(jsonb)'::regprocedure) into v_def;
  if position(v_old in v_def) = 0 then
    raise exception 'Reversa 025: process_advisor_decision no contiene la validación multiagencia esperada';
  end if;
  execute replace(v_def, v_old, v_new);
end;
$rb$;

alter policy "dealers_select_own_dealer" on public.dealers
  using (id = (select public.current_advisor_dealer_id()));
alter policy "dealer_business_hours_select_own_dealer" on public.dealer_business_hours
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "dealer_calendar_exceptions_select_own_dealer" on public.dealer_calendar_exceptions
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "dealer_services_select_own_dealer" on public.dealer_services
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "availability_slots_select_own_dealer" on public.availability_slots
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "slot_holds_select_own_dealer" on public.slot_holds
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "service_requests_select_own_dealer" on public.service_requests
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "notification_events_select_own_dealer" on public.notification_events
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "booking_outbox_select_own_dealer" on public.booking_continuation_outbox
  using (dealer_id = (select public.current_advisor_dealer_id()));
alter policy "maintenance_catalog_select_own_dealer" on public.maintenance_catalog
  using (is_active = true and (dealer_id is null or dealer_id = (select public.current_advisor_dealer_id())));
alter policy "appointments_select_through_own_dealer_requests" on public.appointments
  using (exists (select 1 from public.service_requests as sr
                 where sr.id = appointments.request_id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())));
alter policy "approval_events_select_through_own_dealer_requests" on public.approval_events
  using (exists (select 1 from public.service_requests as sr
                 where sr.id = approval_events.request_id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())));
alter policy "customers_select_through_own_dealer_requests" on public.customers
  using (exists (select 1 from public.service_requests as sr
                 where sr.customer_id = customers.id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())));
alter policy "customers_select_through_own_dealer_brought_by" on public.customers
  using (exists (select 1 from public.service_requests as sr
                 where sr.vehicle_brought_by_customer_id = customers.id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())));
alter policy "vehicles_select_through_own_dealer_requests" on public.vehicles
  using (exists (select 1 from public.service_requests as sr
                 where sr.vehicle_id = vehicles.id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())));
alter policy "vehicle_customer_relationships_select_through_own_dealer_reques" on public.vehicle_customer_relationships
  using (exists (select 1 from public.service_requests as sr
                 where sr.vehicle_id = vehicle_customer_relationships.vehicle_id
                   and sr.dealer_id = (select public.current_advisor_dealer_id())
                   and (sr.customer_id = vehicle_customer_relationships.customer_id
                        or sr.vehicle_brought_by_customer_id = vehicle_customer_relationships.customer_id)));

drop function if exists public.current_advisor_dealer_ids();
drop function if exists public.advisor_user_can_access_dealer(uuid, uuid);
drop table if exists public.advisor_dealer_assignments;

delete from supabase_migrations.schema_migrations where version = '20261130002500';

do $rb$
begin
  if exists (select 1 from pg_catalog.pg_policies
             where schemaname = 'public' and qual like '%current_advisor_dealer_ids()%') then
    raise exception 'Reversa 025 incompleta: quedan políticas multiagencia';
  end if;
end;
$rb$;

commit;
