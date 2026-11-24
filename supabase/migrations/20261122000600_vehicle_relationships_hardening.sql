-- Migración de endurecimiento (M-01, M-02, L-01) para relaciones persona–vehículo.
-- Entorno académico: usar exclusivamente datos sintéticos.
-- No modifica migraciones históricas (001–005).

-- 1. M-01: Impedir duplicados de la misma relación activa (valid_until IS NULL).
-- Definición explícita de relación activa: registro en public.vehicle_customer_relationships con valid_until IS NULL.
-- Tras cerrar una relación (valid_until IS NOT NULL), se permite registrar una nueva relación activa equivalente.
create unique index if not exists uq_vcr_active_vehicle_customer_type
  on public.vehicle_customer_relationships(vehicle_id, customer_id, relationship_type)
  where valid_until is null;

-- 2. M-02: Garantizar a lo sumo un contacto principal activo por vehículo (0 o 1; no obligatorio).
-- Al cerrar la relación anterior (valid_until IS NOT NULL), otra persona puede convertirse en contacto principal activo.
create unique index if not exists uq_vcr_one_primary_contact_per_vehicle
  on public.vehicle_customer_relationships(vehicle_id)
  where is_primary_contact = true and valid_until is null;

-- 3. L-01: Endurecer aislamiento RLS de vehicle_customer_relationships entre concesionarias.
-- La política anterior permitía que una concesionaria B viera relaciones cerradas (o de otros clientes)
-- solo por compartir vehicle_id. Con esta política, cada concesionaria únicamente ve relaciones cuyo
-- customer_id participó como solicitante o portador del vehículo en solicitudes de su propia concesionaria.
drop policy if exists "vehicle_customer_relationships_select_through_own_dealer_requests"
  on public.vehicle_customer_relationships;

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
      and (
        sr.customer_id = vehicle_customer_relationships.customer_id
        or sr.vehicle_brought_by_customer_id = vehicle_customer_relationships.customer_id
      )
  )
);
