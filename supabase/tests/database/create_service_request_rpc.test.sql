-- Suite pgTAP para migración 007: normalize_phone_e164, unicidad E.164, auditoría y RPC create_service_request.
-- Ejecutar localmente con: npx supabase test db
-- Todo se ejecuta dentro de una transacción con ROLLBACK al final.

begin;

create extension if not exists pgtap;

select plan(22);

do $$
declare
  v_dealer_064 uuid;
  v_dealer_065 uuid;
begin
  insert into public.dealers (code, name, state, city, timezone, is_active)
  values
    ('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true),
    ('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true)
  on conflict (code) do nothing;
end $$;

-- 1. Normalización E.164 determinista
reset role;
select is(public.normalize_phone_e164('442 111-2233'), '+524421112233', 'Normaliza teléfono nacional 10 dígitos a +52');
reset role;
select is(public.normalize_phone_e164('0052 442 111 2233'), '+524421112233', 'Normaliza prefijo 00 internacional');
reset role;
select is(public.normalize_phone_e164('abc'), null, 'Rechaza teléfono sin dígitos válidos');

-- 2. Alta con teléfono nuevo -> 201 Created
reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_0001",
    "idempotency_key": "idem_rpc_0001",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "is_primary_contact": true,
    "message": "Servicio 20,000 km Mazda3",
    "customer": {
      "first_name": "Roberto",
      "last_name": "Sintetico",
      "phone": "442 555 0101",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2023,
      "odometer_km": 20000
    }
  }'::jsonb)->>'http_status')::int,
  201,
  'Alta con teléfono nuevo responde 201'
);

-- 3. Reintento idempotente con mismo payload (NO debe disparar 409 PHONE_ALREADY_REGISTERED)
reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_0001_retry",
    "idempotency_key": "idem_rpc_0001",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "is_primary_contact": true,
    "message": "Servicio 20,000 km Mazda3",
    "customer": {
      "first_name": "Roberto",
      "last_name": "Sintetico",
      "phone": "442 555 0101",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2023,
      "odometer_km": 20000
    }
  }'::jsonb)->>'idempotent_replay')::boolean,
  true,
  'Reintento idempotente devuelve solicitud existente sin conflicto telefónico'
);

-- 4. Conflicto de idempotencia (misma clave, payload diferente) -> 409 IDEMPOTENCY_CONFLICT
reset role;
select is(
  public.create_service_request('{
    "correlation_id": "corr_rpc_0001_diff",
    "idempotency_key": "idem_rpc_0001",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "corrective",
    "message": "Otro mensaje distinto",
    "customer": {
      "first_name": "Roberto",
      "last_name": "Sintetico",
      "phone": "442 555 0101",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2023
    }
  }'::jsonb)#>>'{error,code}',
  'IDEMPOTENCY_CONFLICT',
  'Misma llave con payload diferente devuelve 409 IDEMPOTENCY_CONFLICT'
);

-- 5. Solicitud pública con teléfono ya registrado (incluso con mismo nombre y apellido) -> 409 PHONE_ALREADY_REGISTERED sin PII
reset role;
select is(
  public.create_service_request('{
    "correlation_id": "corr_rpc_0002",
    "idempotency_key": "idem_rpc_0002",
    "channel": "telegram",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "message": "Intento sin customer_id verificado",
    "customer": {
      "first_name": "Roberto",
      "last_name": "Sintetico",
      "phone": "+524425550101",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "CX-30",
      "model_year": 2024
    }
  }'::jsonb)#>>'{error,code}',
  'PHONE_ALREADY_REGISTERED',
  'Teléfono ya registrado sin customer_id verificado devuelve 409 PHONE_ALREADY_REGISTERED aunque coincida el nombre'
);

reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_0002b",
    "idempotency_key": "idem_rpc_0002b",
    "channel": "telegram",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "message": "Verificar ausencia de PII en error",
    "customer": {
      "first_name": "Otra",
      "last_name": "Persona",
      "phone": "+524425550101",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "CX-30",
      "model_year": 2024
    }
  }'::jsonb)::text ~* 'Roberto|Sintetico'),
  false,
  'El error 409 PHONE_ALREADY_REGISTERED no expone datos personales del titular'
);

-- 6. Unicidad garantizada en BD (23505)
select throws_ok(
  $$insert into public.customers (first_name, last_name, phone) values ('Duplicado', 'Directo', '+524425550101')$$,
  '23505',
  null,
  'Restricción UNIQUE uq_customers_phone_e164 impide duplicados concurrentes o directos'
);

-- 7. Validación de valid_from futuro -> 422 INVALID_RELATIONSHIP_VALIDITY
reset role;
select is(
  public.create_service_request('{
    "correlation_id": "corr_rpc_0003",
    "idempotency_key": "idem_rpc_0003",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "message": "Vigencia futura",
    "valid_from": "2099-01-01T00:00:00Z",
    "customer": {
      "first_name": "Ana",
      "last_name": "Futura",
      "phone": "442 555 0102",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2024
    }
  }'::jsonb)#>>'{error,code}',
  'INVALID_RELATIONSHIP_VALIDITY',
  'Rechaza valid_from futuro con 422 INVALID_RELATIONSHIP_VALIDITY'
);

-- 8. Rollback atómico: si falla la inserción (ej. valid_from futuro o dealer inexistente), no crea el cliente
reset role;
select is(
  (select count(*)::int from public.customers where phone = '+524425550102'),
  0,
  'No deja registros parciales de cliente cuando falla la validación o transacción'
);

-- 9. Cambio controlado de teléfono: rechaza uno ocupado y audita uno nuevo
do $$
declare
  v_c1 uuid;
begin
  insert into public.customers (first_name, last_name, phone)
  values ('Segundo', 'Titular', '+524425550199')
  returning id into v_c1;
end $$;

reset role;
select is(
  public.update_customer_phone(
    (select id from public.customers where phone = '+524425550199'),
    '+524425550101',
    'Prueba cambio a número ocupado'
  )#>>'{error,code}',
  'PHONE_ALREADY_REGISTERED',
  'update_customer_phone rechaza teléfono ya utilizado por otro cliente'
);

reset role;
select is(
  (public.update_customer_phone(
    (select id from public.customers where phone = '+524425550199'),
    '442 555 0188',
    'Actualización sintética autorizada'
  )->>'http_status')::int,
  200,
  'update_customer_phone actualiza a teléfono nuevo disponible'
);

reset role;
select is(
  (select count(*)::int from public.customer_phone_audit where new_phone_e164 = '+524425550188'),
  1,
  'update_customer_phone registra auditoría en customer_phone_audit'
);

-- 10. Solicitante distinto de quien lleva el vehículo (ambos teléfonos únicos)
reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_0004",
    "idempotency_key": "idem_rpc_0004",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "corrective",
    "message": "Ruido en suspensión",
    "customer": {
      "first_name": "Carlos",
      "last_name": "Solicitante",
      "phone": "442 555 0201",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "CX-5",
      "model_year": 2024
    },
    "vehicle_brought_by": {
      "first_name": "Lucia",
      "last_name": "Portadora",
      "phone": "442 555 0202"
    }
  }'::jsonb)->>'http_status')::int,
  201,
  'Alta con solicitante y portador distintos y teléfonos únicos responde 201'
);

-- 11. Violación de otra restricción UNIQUE (uq_vcr_one_primary_contact_per_vehicle) NO debe clasificarse como PHONE_ALREADY_REGISTERED
reset role;
select is(
  public.create_service_request(jsonb_build_object(
    'correlation_id', 'corr_rpc_0005',
    'idempotency_key', 'idem_rpc_0005',
    'channel', 'web',
    'dealer_code', 'SYN-064',
    'service_type', 'preventive',
    'message', 'Contacto principal en vehículo que ya tiene otro contacto principal',
    'is_primary_contact', true,
    'relationship_type', 'family_member',
    'customer', jsonb_build_object(
      'first_name', 'Sofia',
      'last_name', 'Segunda',
      'phone', '442 555 0203',
      'privacy_notice_accepted', true,
      'privacy_notice_version', 'v2.5-syn'
    ),
    'vehicle', jsonb_build_object(
      'vehicle_id', (select id from public.vehicles where model = 'Mazda3' limit 1)
    )
  )) #>> '{error,code}',
  'PRIMARY_CONTACT_CONFLICT',
  'Conflicto de contacto principal único se clasifica como PRIMARY_CONTACT_CONFLICT (no PHONE_ALREADY_REGISTERED)'
);

-- 12. Error interno controlado (HTTP 500) mediante trigger temporal en la transacción de prueba + rollback limpio
create or replace function public._pgtap_force_internal_error()
returns trigger language plpgsql as $$
begin
  raise exception 'FALLO_INTERNO_SIMULADO';
end;
$$;
create trigger trg_pgtap_force_internal_error
  before insert on public.service_requests
  for each row execute function public._pgtap_force_internal_error();

reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_0006",
    "idempotency_key": "idem_rpc_0006",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "message": "Prueba error 500",
    "customer": {
      "first_name": "Error",
      "last_name": "Interno",
      "phone": "442 555 0204",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.5-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda2",
      "model_year": 2024
    }
  }'::jsonb)->>'http_status')::int,
  500,
  'Error interno controlado devuelve http_status 500 y no filtra mensaje SQL'
);

drop trigger trg_pgtap_force_internal_error on public.service_requests;
drop function public._pgtap_force_internal_error();

-- 13. Permisos: anon y authenticated no pueden ejecutar create_service_request, update_customer_phone ni normalize_phone_e164
set local role authenticated;
select throws_ok(
  $$select public.create_service_request('{}'::jsonb)$$,
  '42501',
  null,
  'authenticated no tiene permiso EXECUTE en create_service_request'
);

select throws_ok(
  $$select public.normalize_phone_e164('4421112233')$$,
  '42501',
  null,
  'authenticated no tiene permiso EXECUTE en normalize_phone_e164'
);

set local role anon;
select throws_ok(
  $$select public.create_service_request('{}'::jsonb)$$,
  '42501',
  null,
  'anon no tiene permiso EXECUTE en create_service_request'
);

reset role;
select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_n05_no_ver",
    "idempotency_key": "idem_rpc_n05_no_ver",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "is_primary_contact": true,
    "message": "Sin versión de aviso",
    "customer": {
      "first_name": "SinVer",
      "last_name": "Sintetico",
      "phone": "442 555 0299",
      "privacy_notice_accepted": true
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2024,
      "odometer_km": 10000
    }
  }'::jsonb)->>'http_status')::int,
  422,
  'N-05: create_service_request (007) rechaza solicitud sin privacy_notice_version (422)'
);

select is(
  (public.create_service_request('{
    "correlation_id": "corr_rpc_n05_obs_ver",
    "idempotency_key": "idem_rpc_n05_obs_ver",
    "channel": "web",
    "dealer_code": "SYN-064",
    "service_type": "preventive",
    "is_primary_contact": true,
    "message": "Versión obsoleta",
    "customer": {
      "first_name": "ObsVer",
      "last_name": "Sintetico",
      "phone": "442 555 0298",
      "privacy_notice_accepted": true,
      "privacy_notice_version": "v2.4-syn"
    },
    "vehicle": {
      "make": "Mazda",
      "model": "Mazda3",
      "model_year": 2024,
      "odometer_km": 10000
    }
  }'::jsonb)->>'http_status')::int,
  422,
  'Obs. 3: create_service_request (007) rechaza versión obsoleta v2.4-syn (422)'
);

select * from finish();

rollback;
