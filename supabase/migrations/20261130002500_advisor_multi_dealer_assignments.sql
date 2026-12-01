-- Migración 025: un asesor puede estar vinculado a más de una concesionaria.
--
-- Motivo: el Tablero HOTL y el Panel deben permitir que un asesor atienda varias
-- agencias. Hasta la migración 024, `advisor_profiles.dealer_id` era el único alcance
-- y `current_advisor_dealer_id()` limitaba RLS y el RPC de decisiones a esa agencia.
--
-- Diseño (aditivo y reversible):
--   1. `advisor_profiles.dealer_id` se conserva como agencia principal (compatibilidad
--      con API, Slack, Panel y `current_advisor_dealer_id()`).
--   2. Nueva tabla `advisor_dealer_assignments` con agencias adicionales.
--   3. Alcance efectivo = agencia principal ∪ asignaciones activas, solo si el perfil
--      está activo y su rol es advisor/admin.
--   4. Las 16 políticas de lectura pasan de `= current_advisor_dealer_id()` a
--      `in (select current_advisor_dealer_ids())`.
--   5. `process_advisor_decision` reemplaza su comparación de agencia única por
--      `advisor_user_can_access_dealer(...)`, sin cambiar el resto de la función.
-- Datos: solo se respalda la agencia principal como asignación; no se crean asesores.

-- ---------------------------------------------------------------------------
-- 1. Tabla de asignaciones asesor ↔ concesionaria
-- ---------------------------------------------------------------------------
create table if not exists public.advisor_dealer_assignments (
  user_id uuid not null references public.advisor_profiles(user_id) on delete cascade,
  dealer_id uuid not null references public.dealers(id) on delete cascade,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint advisor_dealer_assignments_pkey primary key (user_id, dealer_id)
);

comment on table public.advisor_dealer_assignments is
  'Concesionarias que un asesor puede consultar y decidir además de su agencia principal (advisor_profiles.dealer_id).';

create index if not exists idx_advisor_dealer_assignments_dealer
  on public.advisor_dealer_assignments(dealer_id)
  where is_active;

alter table public.advisor_dealer_assignments enable row level security;

revoke all privileges on table public.advisor_dealer_assignments from public, anon, authenticated;
grant select on table public.advisor_dealer_assignments to authenticated;

drop policy if exists "advisor_dealer_assignments_select_own" on public.advisor_dealer_assignments;
create policy "advisor_dealer_assignments_select_own"
on public.advisor_dealer_assignments
for select
to authenticated
using (user_id = (select auth.uid()));

-- Respaldo: la agencia principal también queda registrada como asignación activa.
insert into public.advisor_dealer_assignments (user_id, dealer_id, is_active)
select ap.user_id, ap.dealer_id, true
from public.advisor_profiles as ap
where ap.dealer_id is not null
on conflict (user_id, dealer_id) do nothing;

-- ---------------------------------------------------------------------------
-- 2. Funciones de alcance
-- ---------------------------------------------------------------------------
create or replace function public.advisor_user_can_access_dealer(p_user_id uuid, p_dealer_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select p_user_id is not null
    and p_dealer_id is not null
    and exists (
      select 1
      from public.advisor_profiles as ap
      where ap.user_id = p_user_id
        and ap.is_active = true
        and ap.role in ('advisor', 'admin')
        and (
          ap.dealer_id = p_dealer_id
          or exists (
            select 1
            from public.advisor_dealer_assignments as a
            where a.user_id = ap.user_id
              and a.dealer_id = p_dealer_id
              and a.is_active = true
          )
        )
    );
$$;

comment on function public.advisor_user_can_access_dealer(uuid, uuid) is
  'Uso interno (RPC SECURITY DEFINER): true si el asesor activo tiene la agencia como principal o asignación activa.';

revoke all on function public.advisor_user_can_access_dealer(uuid, uuid) from public, anon, authenticated;

create or replace function public.current_advisor_dealer_ids()
returns setof uuid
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
    and ap.dealer_id is not null
  union
  select a.dealer_id
  from public.advisor_dealer_assignments as a
  join public.advisor_profiles as ap on ap.user_id = a.user_id
  where a.user_id = (select auth.uid())
    and a.is_active = true
    and ap.is_active = true
    and ap.role in ('advisor', 'admin');
$$;

comment on function public.current_advisor_dealer_ids() is
  'Agencias visibles para el asesor autenticado: principal ∪ asignaciones activas. Base de las políticas RLS desde la migración 025.';

revoke all on function public.current_advisor_dealer_ids() from public, anon;
grant execute on function public.current_advisor_dealer_ids() to authenticated;

-- ---------------------------------------------------------------------------
-- 3. Políticas de lectura: de agencia única a conjunto de agencias
-- ---------------------------------------------------------------------------
alter policy "dealers_select_own_dealer" on public.dealers
  using (id in (select public.current_advisor_dealer_ids()));

alter policy "dealer_business_hours_select_own_dealer" on public.dealer_business_hours
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "dealer_calendar_exceptions_select_own_dealer" on public.dealer_calendar_exceptions
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "dealer_services_select_own_dealer" on public.dealer_services
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "availability_slots_select_own_dealer" on public.availability_slots
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "slot_holds_select_own_dealer" on public.slot_holds
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "service_requests_select_own_dealer" on public.service_requests
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "notification_events_select_own_dealer" on public.notification_events
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "booking_outbox_select_own_dealer" on public.booking_continuation_outbox
  using (dealer_id in (select public.current_advisor_dealer_ids()));

alter policy "maintenance_catalog_select_own_dealer" on public.maintenance_catalog
  using (
    is_active = true
    and (dealer_id is null or dealer_id in (select public.current_advisor_dealer_ids()))
  );

alter policy "appointments_select_through_own_dealer_requests" on public.appointments
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.id = appointments.request_id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
    )
  );

alter policy "approval_events_select_through_own_dealer_requests" on public.approval_events
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.id = approval_events.request_id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
    )
  );

alter policy "customers_select_through_own_dealer_requests" on public.customers
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.customer_id = customers.id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
    )
  );

alter policy "customers_select_through_own_dealer_brought_by" on public.customers
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.vehicle_brought_by_customer_id = customers.id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
    )
  );

alter policy "vehicles_select_through_own_dealer_requests" on public.vehicles
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.vehicle_id = vehicles.id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
    )
  );

alter policy "vehicle_customer_relationships_select_through_own_dealer_reques" on public.vehicle_customer_relationships
  using (
    exists (
      select 1
      from public.service_requests as sr
      where sr.vehicle_id = vehicle_customer_relationships.vehicle_id
        and sr.dealer_id in (select public.current_advisor_dealer_ids())
        and (
          sr.customer_id = vehicle_customer_relationships.customer_id
          or sr.vehicle_brought_by_customer_id = vehicle_customer_relationships.customer_id
        )
    )
  );

-- ---------------------------------------------------------------------------
-- 4. RPC de decisiones: validación de agencia por conjunto
--    Se parchea solo la comparación, con pre y postcondiciones (patrón N-06).
-- ---------------------------------------------------------------------------
do $mig$
declare
  v_def text;
  v_old constant text := 'if v_advisor.dealer_id is distinct from v_sr.dealer_id then';
  v_new constant text := 'if not public.advisor_user_can_access_dealer(v_advisor.user_id, v_sr.dealer_id) then';
  v_count integer;
begin
  select pg_catalog.pg_get_functiondef('public.process_advisor_decision(jsonb)'::regprocedure) into v_def;

  v_count := (length(v_def) - length(replace(v_def, v_old, ''))) / length(v_old);
  if v_count <> 1 then
    raise exception 'Migración 025: se esperaba 1 comparación de agencia en process_advisor_decision(jsonb) y se encontraron %', v_count;
  end if;

  execute replace(v_def, v_old, v_new);

  select pg_catalog.pg_get_functiondef('public.process_advisor_decision(jsonb)'::regprocedure) into v_def;
  if position(v_old in v_def) > 0 or position(v_new in v_def) = 0 then
    raise exception 'Postcondición 025 fallida: process_advisor_decision(jsonb) no quedó con validación multi-agencia';
  end if;
end;
$mig$;

-- Postcondición: ninguna política conserva la comparación de agencia única.
do $mig$
declare
  v_left integer;
begin
  select count(*) into v_left
  from pg_catalog.pg_policies
  where schemaname = 'public'
    and coalesce(qual, '') || coalesce(with_check, '') like '%current_advisor_dealer_id()%';
  if v_left <> 0 then
    raise exception 'Postcondición 025 fallida: % políticas siguen usando current_advisor_dealer_id()', v_left;
  end if;
end;
$mig$;
