-- Migración aditiva: Modelo de datos para disponibilidad por sucursal (TAREA 8.7.44).
-- Entorno académico: usar únicamente datos sintéticos. Sin conexión a ERP ni sistemas productivos.
-- Mantiene compatibilidad total con las migraciones 001–004 y las pruebas pgTAP existentes.

-- ============================================================================
-- 1. Ampliar public.dealers con ubicación detallada y contacto sintético
-- ============================================================================
alter table public.dealers
  add column if not exists address text,
  add column if not exists postal_code text,
  add column if not exists phone text,
  add column if not exists email text;

comment on column public.dealers.address is 'Dirección sintética de la sucursal de prueba (no real).';
comment on column public.dealers.postal_code is 'Código postal sintético de la sucursal.';
comment on column public.dealers.phone is 'Teléfono ficticio de contacto de la sucursal.';
comment on column public.dealers.email is 'Correo ficticio de contacto (.invalid o example.com).';

-- ============================================================================
-- 2. Catálogo maestro de servicios de posventa (public.services)
-- ============================================================================
create table if not exists public.services (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  name text not null,
  service_category text not null check (service_category in ('preventive', 'corrective')),
  description text,
  default_duration_minutes integer not null default 60
    check (default_duration_minutes > 0 and default_duration_minutes <= 480),
  requires_parts_check boolean not null default false,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

comment on table public.services is 'Catálogo maestro de servicios de posventa para el prototipo académico (datos sintéticos).';

-- ============================================================================
-- 3. Servicios disponibles por sucursal (public.dealer_services)
-- ============================================================================
create table if not exists public.dealer_services (
  id uuid primary key default gen_random_uuid(),
  dealer_id uuid not null references public.dealers(id) on delete cascade,
  service_id uuid not null references public.services(id) on delete cascade,
  is_active boolean not null default true,
  max_concurrent_capacity integer not null default 1 check (max_concurrent_capacity > 0),
  duration_minutes_override integer
    check (duration_minutes_override is null or (duration_minutes_override > 0 and duration_minutes_override <= 480)),
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_dealer_services_dealer_service unique (dealer_id, service_id)
);

comment on table public.dealer_services is 'Habilitación y capacidad base de servicios por sucursal ficticia.';

create index if not exists idx_dealer_services_dealer_active
  on public.dealer_services(dealer_id, is_active);
create index if not exists idx_dealer_services_service
  on public.dealer_services(service_id);

-- ============================================================================
-- 4. Excepciones de calendario por sucursal (public.dealer_calendar_exceptions)
-- ============================================================================
create table if not exists public.dealer_calendar_exceptions (
  id uuid primary key default gen_random_uuid(),
  dealer_id uuid not null references public.dealers(id) on delete cascade,
  exception_date date not null,
  is_closed boolean not null default true,
  opens_at time,
  closes_at time,
  reason text not null check (length(trim(reason)) > 0),
  created_at timestamptz not null default now(),
  constraint dealer_exception_hours_range check (
    (is_closed and opens_at is null and closes_at is null)
    or
    (not is_closed and opens_at is not null and closes_at is not null and closes_at > opens_at)
  ),
  constraint uq_dealer_calendar_exception unique (dealer_id, exception_date)
);

comment on table public.dealer_calendar_exceptions is 'Excepciones de calendario (feriados, cierres o horarios especiales) por sucursal.';

create index if not exists idx_dealer_calendar_exceptions_dealer_date
  on public.dealer_calendar_exceptions(dealer_id, exception_date);

-- ============================================================================
-- 5. Extensión de public.availability_slots para soporte de holds y servicios
-- ============================================================================
alter table public.availability_slots
  add column if not exists service_id uuid references public.services(id),
  add column if not exists held_count integer not null default 0;

-- Garantizar que la suma de reservas confirmadas y apartados temporales no supere la capacidad.
do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'chk_availability_slots_capacity_total'
      and conrelid = 'public.availability_slots'::regclass
  ) then
    alter table public.availability_slots
      add constraint chk_availability_slots_capacity_total
      check (reserved_count >= 0 and held_count >= 0 and (reserved_count + held_count) <= capacity);
  end if;
end;
$$;

-- Índice único compuesto para validar consistencia de dealer_id en llaves foráneas compuestas.
create unique index if not exists uq_availability_slots_id_dealer
  on public.availability_slots(id, dealer_id);

create index if not exists idx_slots_dealer_type_start_active
  on public.availability_slots(dealer_id, service_type, starts_at)
  where is_active = true;

create index if not exists idx_slots_service
  on public.availability_slots(service_id)
  where service_id is not null;

-- ============================================================================
-- 6. Apartados temporales de horario (public.slot_holds)
-- ============================================================================
create table if not exists public.slot_holds (
  id uuid primary key default gen_random_uuid(),
  slot_id uuid not null,
  dealer_id uuid not null references public.dealers(id),
  service_id uuid references public.services(id),
  request_id uuid references public.service_requests(id) on delete set null,
  channel text not null check (channel in ('web', 'telegram', 'api')),
  hold_token text not null unique,
  status text not null default 'active' check (status in ('active', 'converted', 'released', 'expired')),
  expires_at timestamptz not null,
  released_at timestamptz,
  converted_at timestamptz,
  created_at timestamptz not null default now(),
  constraint fk_slot_holds_slot_dealer
    foreign key (slot_id, dealer_id)
    references public.availability_slots(id, dealer_id)
    on delete cascade,
  constraint chk_slot_holds_expires_after_created check (expires_at > created_at)
);

comment on table public.slot_holds is 'Apartados temporales de horario (holds) para evitar colisiones mientras se confirma una cita.';

-- Una solicitud solo puede tener un hold activo a la vez.
create unique index if not exists uq_slot_holds_one_active_per_request
  on public.slot_holds(request_id)
  where status = 'active' and request_id is not null;

create index if not exists idx_slot_holds_active_expires
  on public.slot_holds(status, expires_at)
  where status = 'active';

create index if not exists idx_slot_holds_slot_status
  on public.slot_holds(slot_id, status);

create index if not exists idx_slot_holds_dealer_status
  on public.slot_holds(dealer_id, status);

-- ============================================================================
-- 7. Extensión de public.appointments para relación explícita con sucursal, servicio y hold
-- ============================================================================
alter table public.appointments
  add column if not exists dealer_id uuid references public.dealers(id),
  add column if not exists service_id uuid references public.services(id),
  add column if not exists hold_id uuid references public.slot_holds(id);

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'fk_appointments_slot_dealer'
      and conrelid = 'public.appointments'::regclass
  ) then
    alter table public.appointments
      add constraint fk_appointments_slot_dealer
      foreign key (slot_id, dealer_id)
      references public.availability_slots(id, dealer_id);
  end if;
end;
$$;

-- Un hold convertido solo puede generar una cita activa.
create unique index if not exists uq_appointments_one_per_hold
  on public.appointments(hold_id)
  where hold_id is not null and status = 'confirmed';

create index if not exists idx_appointments_dealer_status
  on public.appointments(dealer_id, status)
  where dealer_id is not null;

create index if not exists idx_appointments_slot_status
  on public.appointments(slot_id, status);

-- ============================================================================
-- 8. Vista unificada de disponibilidad por sucursal (fuente única para API REST)
-- ============================================================================
create or replace view public.v_branch_availability
with (security_invoker = true)
as
select
  s.id as slot_id,
  s.dealer_id,
  d.code as dealer_code,
  d.name as dealer_name,
  d.state as dealer_state,
  d.city as dealer_city,
  d.timezone as dealer_timezone,
  d.is_active as dealer_is_active,
  s.service_type,
  s.service_id,
  svc.code as service_code,
  svc.name as service_name,
  s.starts_at,
  s.ends_at,
  (s.starts_at at time zone d.timezone)::date as local_date,
  (s.starts_at at time zone d.timezone)::time as local_starts_at,
  (s.ends_at at time zone d.timezone)::time as local_ends_at,
  s.capacity,
  s.reserved_count,
  s.held_count,
  greatest(0, s.capacity - s.reserved_count - s.held_count) as available_capacity,
  s.is_active as slot_is_active,
  coalesce(ex.is_closed, false) as exception_is_closed,
  ex.reason as exception_reason,
  (
    d.is_active
    and s.is_active
    and coalesce(svc.is_active, true)
    and coalesce(ds.is_active, true)
    and not coalesce(ex.is_closed, false)
    and (s.capacity - s.reserved_count - s.held_count) > 0
  ) as is_bookable
from public.availability_slots as s
join public.dealers as d
  on d.id = s.dealer_id
left join public.services as svc
  on svc.id = s.service_id
left join public.dealer_services as ds
  on ds.dealer_id = s.dealer_id
  and ds.service_id = s.service_id
left join public.dealer_calendar_exceptions as ex
  on ex.dealer_id = s.dealer_id
  and ex.exception_date = (s.starts_at at time zone d.timezone)::date;

comment on view public.v_branch_availability is 'Fuente unificada de disponibilidad por sucursal, respetando RLS (security_invoker) y excepciones de calendario.';

-- ============================================================================
-- 9. Funciones transaccionales para holds y reservas sin sobre-cupo
-- ============================================================================

-- 9.1 Expirar holds vencidos y liberar su held_count
create or replace function public.expire_stale_slot_holds()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_expired_count integer := 0;
begin
  with expired as (
    update public.slot_holds
    set status = 'expired',
        released_at = now()
    where status = 'active'
      and expires_at <= now()
    returning slot_id
  ),
  counts as (
    select slot_id, count(*)::integer as cnt
    from expired
    group by slot_id
  )
  update public.availability_slots as s
  set held_count = greatest(0, s.held_count - c.cnt)
  from counts as c
  where s.id = c.slot_id;

  select count(*)::integer into v_expired_count
  from public.slot_holds
  where status = 'expired'
    and released_at >= now() - interval '5 seconds';

  return v_expired_count;
end;
$$;

-- 9.2 Crear un apartado temporal (hold) bloqueando el slot FOR UPDATE
create or replace function public.create_slot_hold(
  p_slot_id uuid,
  p_channel text,
  p_hold_token text,
  p_service_id uuid default null,
  p_request_id uuid default null,
  p_ttl_minutes integer default 15
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_slot record;
  v_dealer_active boolean;
  v_timezone text;
  v_local_date date;
  v_exception_closed boolean;
  v_service_enabled boolean;
  v_hold_id uuid;
begin
  if p_ttl_minutes is null or p_ttl_minutes <= 0 or p_ttl_minutes > 120 then
    raise exception 'TTL de hold inválido (debe estar entre 1 y 120 minutos)'
      using errcode = '22023';
  end if;

  if length(trim(coalesce(p_hold_token, ''))) = 0 then
    raise exception 'hold_token es obligatorio'
      using errcode = '22023';
  end if;

  -- Idempotencia por hold_token si ya existe activo
  select id into v_hold_id
  from public.slot_holds
  where hold_token = p_hold_token
    and status = 'active'
    and expires_at > now();

  if v_hold_id is not null then
    return v_hold_id;
  end if;

  -- Liberar holds vencidos del slot antes de evaluar capacidad
  with expired as (
    update public.slot_holds
    set status = 'expired',
        released_at = now()
    where slot_id = p_slot_id
      and status = 'active'
      and expires_at <= now()
    returning id
  )
  update public.availability_slots
  set held_count = greatest(0, held_count - (select count(*)::integer from expired))
  where id = p_slot_id
    and exists (select 1 from expired);

  -- Bloqueo pesimista del slot para prevenir condiciones de carrera
  select s.*
  into v_slot
  from public.availability_slots as s
  where s.id = p_slot_id
  for update;

  if not found then
    raise exception 'El horario solicitado no existe'
      using errcode = 'P0002';
  end if;

  select d.is_active, d.timezone
  into v_dealer_active, v_timezone
  from public.dealers as d
  where d.id = v_slot.dealer_id;

  if not coalesce(v_dealer_active, false) or not v_slot.is_active then
    raise exception 'La sucursal o el horario no están activos'
      using errcode = 'P0001';
  end if;

  v_local_date := (v_slot.starts_at at time zone v_timezone)::date;

  select ex.is_closed
  into v_exception_closed
  from public.dealer_calendar_exceptions as ex
  where ex.dealer_id = v_slot.dealer_id
    and ex.exception_date = v_local_date;

  if coalesce(v_exception_closed, false) then
    raise exception 'La sucursal tiene cierre programado en esa fecha'
      using errcode = 'P0001';
  end if;

  if p_service_id is not null then
    select ds.is_active
    into v_service_enabled
    from public.dealer_services as ds
    join public.services as svc on svc.id = ds.service_id
    where ds.dealer_id = v_slot.dealer_id
      and ds.service_id = p_service_id
      and svc.is_active = true
      and svc.service_category = v_slot.service_type;

    if not coalesce(v_service_enabled, false) then
      raise exception 'El servicio solicitado no está habilitado o no coincide con la categoría del horario en esta sucursal'
        using errcode = 'P0001';
    end if;
  end if;

  if (v_slot.reserved_count + v_slot.held_count) >= v_slot.capacity then
    raise exception 'No hay capacidad disponible en este horario'
      using errcode = 'P0001';
  end if;

  update public.availability_slots
  set held_count = held_count + 1
  where id = p_slot_id;

  insert into public.slot_holds (
    slot_id,
    dealer_id,
    service_id,
    request_id,
    channel,
    hold_token,
    status,
    expires_at
  )
  values (
    p_slot_id,
    v_slot.dealer_id,
    p_service_id,
    p_request_id,
    p_channel,
    p_hold_token,
    'active',
    now() + make_interval(mins => p_ttl_minutes)
  )
  returning id into v_hold_id;

  return v_hold_id;
end;
$$;

-- 9.3 Liberar manualmente un hold activo
create or replace function public.release_slot_hold(p_hold_token text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_hold record;
begin
  select id, slot_id, status
  into v_hold
  from public.slot_holds
  where hold_token = p_hold_token
  for update;

  if not found then
    return false;
  end if;

  if v_hold.status <> 'active' then
    return false;
  end if;

  update public.slot_holds
  set status = 'released',
      released_at = now()
  where id = v_hold.id;

  update public.availability_slots
  set held_count = greatest(0, held_count - 1)
  where id = v_hold.slot_id;

  return true;
end;
$$;

-- 9.4 Confirmar una cita desde un slot (con o sin hold previo) de forma atómica
create or replace function public.confirm_appointment_from_slot(
  p_request_id uuid,
  p_slot_id uuid,
  p_confirmation_code text,
  p_service_id uuid default null,
  p_hold_token text default null
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_req record;
  v_slot record;
  v_hold record;
  v_dealer_active boolean;
  v_timezone text;
  v_local_date date;
  v_exception_closed boolean;
  v_appointment_id uuid;
begin
  select id, dealer_id, service_type, status
  into v_req
  from public.service_requests
  where id = p_request_id
  for update;

  if not found then
    raise exception 'La solicitud de servicio no existe'
      using errcode = 'P0002';
  end if;

  select s.*
  into v_slot
  from public.availability_slots as s
  where s.id = p_slot_id
  for update;

  if not found then
    raise exception 'El horario no existe'
      using errcode = 'P0002';
  end if;

  if v_req.dealer_id <> v_slot.dealer_id then
    raise exception 'La sucursal del horario no coincide con la sucursal de la solicitud'
      using errcode = 'P0001';
  end if;

  if v_req.service_type <> v_slot.service_type then
    raise exception 'El tipo de servicio del horario no coincide con la solicitud'
      using errcode = 'P0001';
  end if;

  select d.is_active, d.timezone
  into v_dealer_active, v_timezone
  from public.dealers as d
  where d.id = v_slot.dealer_id;

  if not coalesce(v_dealer_active, false) or not v_slot.is_active then
    raise exception 'La sucursal o el horario no están activos'
      using errcode = 'P0001';
  end if;

  v_local_date := (v_slot.starts_at at time zone v_timezone)::date;

  select ex.is_closed
  into v_exception_closed
  from public.dealer_calendar_exceptions as ex
  where ex.dealer_id = v_slot.dealer_id
    and ex.exception_date = v_local_date;

  if coalesce(v_exception_closed, false) then
    raise exception 'La sucursal tiene cierre programado en esa fecha'
      using errcode = 'P0001';
  end if;

  if p_hold_token is not null then
    select id, slot_id, status, expires_at
    into v_hold
    from public.slot_holds
    where hold_token = p_hold_token
    for update;

    if not found or v_hold.slot_id <> p_slot_id or v_hold.status <> 'active' or v_hold.expires_at <= now() then
      raise exception 'El apartado temporal (hold) no es válido o ha expirado'
        using errcode = 'P0001';
    end if;

    update public.slot_holds
    set status = 'converted',
        converted_at = now(),
        request_id = coalesce(request_id, p_request_id)
    where id = v_hold.id;

    update public.availability_slots
    set held_count = greatest(0, held_count - 1),
        reserved_count = reserved_count + 1
    where id = p_slot_id;
  else
    if (v_slot.reserved_count + v_slot.held_count) >= v_slot.capacity then
      raise exception 'No hay capacidad disponible en este horario'
        using errcode = 'P0001';
    end if;

    update public.availability_slots
    set reserved_count = reserved_count + 1
    where id = p_slot_id;
  end if;

  insert into public.appointments (
    request_id,
    slot_id,
    dealer_id,
    service_id,
    hold_id,
    status,
    confirmation_code,
    confirmed_at
  )
  values (
    p_request_id,
    p_slot_id,
    v_slot.dealer_id,
    coalesce(p_service_id, v_slot.service_id),
    case when p_hold_token is not null then v_hold.id else null end,
    'confirmed',
    p_confirmation_code,
    now()
  )
  returning id into v_appointment_id;

  update public.service_requests
  set status = 'confirmed',
      updated_at = now()
  where id = p_request_id;

  return v_appointment_id;
end;
$$;
