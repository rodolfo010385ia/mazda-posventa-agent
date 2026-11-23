-- Migración aditiva: modelo temporal persona–vehículo e historial permanente.
-- Entorno académico: usar exclusivamente datos sintéticos.
-- No modifica ni elimina columnas existentes (vehicles.customer_id, service_requests.customer_id).

-- 1. Tabla asociativa temporal persona–vehículo.
create table if not exists public.vehicle_customer_relationships (
  id uuid primary key default gen_random_uuid(),
  vehicle_id uuid not null references public.vehicles(id),
  customer_id uuid not null references public.customers(id),
  relationship_type text not null check (
    relationship_type in ('owner', 'regular_driver', 'family_member', 'contact', 'legacy_association')
  ),
  valid_from timestamptz not null default now(),
  valid_until timestamptz null,
  is_primary_contact boolean not null default false,
  created_at timestamptz not null default now(),
  constraint vehicle_customer_relationships_validity check (
    valid_until is null or valid_until > valid_from
  )
);

create index if not exists idx_vcr_vehicle_valid
  on public.vehicle_customer_relationships(vehicle_id, valid_until);
create index if not exists idx_vcr_customer_valid
  on public.vehicle_customer_relationships(customer_id, valid_until);
create index if not exists idx_vcr_active_lookup
  on public.vehicle_customer_relationships(vehicle_id, customer_id)
  where valid_until is null;

comment on table public.vehicle_customer_relationships is
  'Relaciones temporales y múltiples entre personas (customers) y vehículos (vehicles). is_primary_contact es operativo y no prueba propiedad legal.';
comment on column public.vehicles.customer_id is
  'Asociación legacy/contacto original conservada por compatibilidad; no representa propiedad legal ni exclusividad vigente.';

-- 2. Campo opcional en service_requests para quien lleva físicamente el vehículo.
alter table public.service_requests
  add column if not exists vehicle_brought_by_customer_id uuid references public.customers(id);

create index if not exists idx_service_requests_brought_by
  on public.service_requests(vehicle_brought_by_customer_id);

comment on column public.service_requests.customer_id is
  'Persona que realiza o representa la solicitud de servicio.';
comment on column public.service_requests.vehicle_brought_by_customer_id is
  'Persona que físicamente lleva el vehículo al distribuidor (opcional; puede coincidir con customer_id, ser distinta o permanecer nula).';

-- 3. Backfill conservador e idempotente desde vehicles.customer_id.
-- Nunca asumir owner; usar legacy_association.
insert into public.vehicle_customer_relationships (
  vehicle_id,
  customer_id,
  relationship_type,
  valid_from,
  is_primary_contact
)
select
  v.id,
  v.customer_id,
  'legacy_association',
  v.created_at,
  false
from public.vehicles as v
where not exists (
  select 1
  from public.vehicle_customer_relationships as vcr
  where vcr.vehicle_id = v.id
    and vcr.customer_id = v.customer_id
);

-- 4. Seguridad: RLS y privilegios mínimos (solo SELECT a authenticated mediante solicitudes de su concesionaria).
alter table public.vehicle_customer_relationships enable row level security;

revoke all privileges on table public.vehicle_customer_relationships
  from public, anon, authenticated;

grant select on table public.vehicle_customer_relationships
  to authenticated;

create policy "vehicle_customer_relationships_select_through_own_dealer_requests"
on public.vehicle_customer_relationships
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.vehicle_id = vehicle_customer_relationships.vehicle_id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);

-- Permitir que el asesor de la concesionaria consulte también los datos de la persona que lleva el vehículo
-- cuando esa persona está vinculada a una solicitud de su propia concesionaria.
create policy "customers_select_through_own_dealer_brought_by"
on public.customers
for select
to authenticated
using (
  exists (
    select 1
    from public.service_requests as sr
    where sr.vehicle_brought_by_customer_id = customers.id
      and sr.dealer_id = (select public.current_advisor_dealer_id())
  )
);
