-- Migración inicial del esquema de Mazda Posventa Agent.
-- Entorno académico: usar únicamente datos sintéticos.
-- Ejecutar en un proyecto Supabase de desarrollo. No incluye claves ni usuarios reales.

create extension if not exists pgcrypto;

create table if not exists public.dealers (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  name text not null,
  state text not null,
  city text not null,
  timezone text not null default 'America/Mexico_City',
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.advisor_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  dealer_id uuid references public.dealers(id),
  role text not null check (role in ('advisor','admin')),
  display_name text not null,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.customers (
  id uuid primary key default gen_random_uuid(),
  first_name text not null,
  last_name text,
  email text,
  phone text,
  preferred_contact_channel text check (preferred_contact_channel in ('web','telegram','email','whatsapp')),
  marketing_opt_in boolean not null default false,
  privacy_notice_accepted_at timestamptz,
  terms_accepted_at timestamptz,
  created_at timestamptz not null default now(),
  constraint customers_email_or_phone check (email is not null or phone is not null)
);

create table if not exists public.vehicles (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references public.customers(id),
  make text not null default 'Mazda',
  model text not null,
  model_year smallint not null check (model_year between 1980 and 2100),
  plate_demo text,
  vin_demo text,
  odometer_km integer check (odometer_km is null or odometer_km >= 0),
  created_at timestamptz not null default now()
);

create table if not exists public.maintenance_catalog (
  id uuid primary key default gen_random_uuid(),
  dealer_id uuid references public.dealers(id),
  model text not null,
  model_year_from smallint,
  model_year_to smallint,
  service_code text not null,
  service_name text not null,
  interval_km integer check (interval_km is null or interval_km > 0),
  interval_months integer check (interval_months is null or interval_months > 0),
  included_activities jsonb not null default '[]'::jsonb,
  displayed_price numeric(12,2) check (displayed_price is null or displayed_price >= 0),
  currency char(3) not null default 'MXN',
  source_url text,
  source_checked_at timestamptz,
  valid_until date,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  constraint maintenance_model_year_range check (
    model_year_from is null or model_year_to is null or model_year_to >= model_year_from
  )
);

create table if not exists public.service_requests (
  id uuid primary key default gen_random_uuid(),
  request_number text not null unique,
  customer_id uuid not null references public.customers(id),
  vehicle_id uuid not null references public.vehicles(id),
  dealer_id uuid not null references public.dealers(id),
  service_type text not null check (service_type in ('preventive','corrective')),
  status text not null default 'draft' check (status in (
    'draft','pending_parts_verification','parts_unavailable','pending_approval',
    'confirmed','rejected','cancelled','completed'
  )),
  channel text not null check (channel in ('web','telegram')),
  customer_description text,
  symptom_data jsonb not null default '{}'::jsonb,
  ai_triage jsonb not null default '{}'::jsonb,
  is_safety_critical boolean not null default false,
  maintenance_catalog_id uuid references public.maintenance_catalog(id),
  preferred_slot_start timestamptz,
  preferred_slot_end timestamptz,
  idempotency_key text unique,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint service_request_preferred_slot_range check (
    preferred_slot_start is null or preferred_slot_end is null or preferred_slot_end > preferred_slot_start
  )
);

create table if not exists public.dealer_business_hours (
  id uuid primary key default gen_random_uuid(),
  dealer_id uuid not null references public.dealers(id) on delete cascade,
  weekday smallint not null check (weekday between 0 and 6),
  opens_at time,
  closes_at time,
  is_closed boolean not null default false,
  valid_from date not null,
  valid_until date,
  created_at timestamptz not null default now(),
  constraint dealer_hours_range check (
    (is_closed and opens_at is null and closes_at is null)
    or
    (not is_closed and opens_at is not null and closes_at is not null and closes_at > opens_at)
  ),
  constraint dealer_hours_validity check (valid_until is null or valid_until >= valid_from),
  constraint uq_dealer_business_hours_dealer_weekday_valid_from unique (dealer_id, weekday, valid_from)
);

create table if not exists public.availability_slots (
  id uuid primary key default gen_random_uuid(),
  dealer_id uuid not null references public.dealers(id),
  service_type text not null check (service_type in ('preventive','corrective')),
  starts_at timestamptz not null,
  ends_at timestamptz not null,
  capacity integer not null default 1 check (capacity > 0),
  reserved_count integer not null default 0 check (reserved_count >= 0 and reserved_count <= capacity),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  constraint availability_slot_range check (ends_at > starts_at),
  constraint uq_availability_slot unique (dealer_id, service_type, starts_at, ends_at)
);

create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references public.service_requests(id),
  slot_id uuid not null references public.availability_slots(id),
  status text not null check (status in ('confirmed','cancelled','completed')),
  confirmation_code text not null unique,
  confirmed_at timestamptz,
  cancelled_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.approval_events (
  id uuid primary key default gen_random_uuid(),
  request_id uuid not null references public.service_requests(id),
  actor_user_id uuid references auth.users(id),
  actor_type text not null check (actor_type in ('advisor','system')),
  action text not null check (action in (
    'parts_available','parts_unavailable','parts_later_available','authorize',
    'reject','cancel','complete','preventive_auto_confirm'
  )),
  previous_status text,
  new_status text not null check (new_status in (
    'draft','pending_parts_verification','parts_unavailable','pending_approval',
    'confirmed','rejected','cancelled','completed'
  )),
  observations text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  constraint approval_actor_consistency check (
    (actor_type = 'system' and actor_user_id is null)
    or (actor_type = 'advisor' and actor_user_id is not null)
  ),
  constraint approval_observation_required check (
    action not in ('parts_unavailable','reject') or length(trim(coalesce(observations,''))) > 0
  )
);

create table if not exists public.error_logs (
  id uuid primary key default gen_random_uuid(),
  request_id uuid references public.service_requests(id) on delete set null,
  correlation_id text,
  component text not null,
  error_code text,
  message_sanitized text not null,
  retryable boolean not null default false,
  created_at timestamptz not null default now()
);

-- Una solicitud no puede tener más de una cita activa.
create unique index if not exists uq_appointments_one_active_per_request
  on public.appointments(request_id)
  where status = 'confirmed';

create index if not exists idx_service_requests_status_created
  on public.service_requests(status, created_at desc);
create index if not exists idx_service_requests_dealer_status
  on public.service_requests(dealer_id, status);
create index if not exists idx_service_requests_customer
  on public.service_requests(customer_id);
create index if not exists idx_vehicles_customer
  on public.vehicles(customer_id);
create index if not exists idx_catalog_dealer_model_year
  on public.maintenance_catalog(dealer_id, model, model_year_from, model_year_to);
create index if not exists idx_slots_dealer_start
  on public.availability_slots(dealer_id, starts_at);
create index if not exists idx_hours_dealer_weekday
  on public.dealer_business_hours(dealer_id, weekday);
create index if not exists idx_approval_events_request_created
  on public.approval_events(request_id, created_at);
create index if not exists idx_error_logs_created
  on public.error_logs(created_at desc);

-- RLS activado en todas las tablas. Al no crear políticas aquí, el acceso de
-- anon/authenticated queda denegado por defecto hasta definir políticas específicas.
alter table public.dealers enable row level security;
alter table public.advisor_profiles enable row level security;
alter table public.customers enable row level security;
alter table public.vehicles enable row level security;
alter table public.maintenance_catalog enable row level security;
alter table public.service_requests enable row level security;
alter table public.dealer_business_hours enable row level security;
alter table public.availability_slots enable row level security;
alter table public.appointments enable row level security;
alter table public.approval_events enable row level security;
alter table public.error_logs enable row level security;

comment on schema public is 'Prototipo académico Mazda Posventa Agent. Usar únicamente datos sintéticos.';
comment on table public.dealers is 'Concesionarias ficticias. No representan sucursales reales.';
comment on table public.dealer_business_hours is 'Horarios semanales sintéticos; no son horarios oficiales.';
comment on table public.availability_slots is 'Disponibilidad simulada; no representa agenda real.';
