-- Suite pgTAP de la migración 031: la base no inventa el año del vehículo.
-- Usa el catálogo sintético de DEV (SYN-065 con SRV-CORR-DIAG). Todo con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(3);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:anio:1',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-CORR-DIAG',
    'channel', 'web',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000911', 'email', 'pgtap.anio@example.invalid'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'odometer_km', 30000, 'vin_demo', 'JM1SYNTHETIC00911')
  ))$$,
  '22023',
  'vehicle.model_year es obligatorio',
  'sin año del vehículo la base rechaza el borrador'
);

select public.create_draft_service_request(jsonb_build_object(
  'idempotency_key', 'pgtap:anio:2',
  'dealer_code', 'SYN-065',
  'service_code', 'SRV-CORR-DIAG',
  'channel', 'web',
  'privacy_notice_accepted', true,
  'privacy_notice_version', 'v2.5-syn',
  'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000912', 'email', 'pgtap.anio2@example.invalid'),
  'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2019, 'odometer_km', 30000, 'vin_demo', 'JM1SYNTHETIC00912')
));

select is(
  (select v.model_year from public.service_requests sr join public.vehicles v on v.id = sr.vehicle_id where sr.idempotency_key = 'pgtap:anio:2'),
  2019::smallint,
  'el año enviado se guarda tal cual'
);

select is(
  (select count(*)::int from public.service_requests where idempotency_key = 'pgtap:anio:1'),
  0,
  'el borrador rechazado no deja solicitud'
);

select * from finish();
rollback;
