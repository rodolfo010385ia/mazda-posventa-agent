-- Suite pgTAP de la migración 033: borrador con channel = 'api'.
-- Usa el catálogo sintético de DEV (SYN-065 con SRV-CORR-DIAG). Todo con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(6);

select lives_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:canal-api:1',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-CORR-DIAG',
    'channel', 'api',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000931', 'email', 'pgtap.canal.api@example.invalid'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022, 'odometer_km', 50000, 'vin_demo', 'JM1SYNTHETIC00931')
  ))$$,
  'un borrador con canal api ya no viola restricciones'
);

select is(
  (select channel from public.service_requests where idempotency_key = 'pgtap:canal-api:1'),
  'api',
  'la solicitud conserva el canal de entrada api'
);

select is(
  (select c.preferred_contact_channel from public.customers c
   join public.service_requests r on r.customer_id = c.id
   where r.idempotency_key = 'pgtap:canal-api:1'),
  null,
  'api no se guarda como canal de contacto del cliente'
);

-- Un cliente existente conserva su canal de contacto cuando vuelve a entrar por api.
select public.create_draft_service_request(jsonb_build_object(
  'idempotency_key', 'pgtap:canal-api:2',
  'dealer_code', 'SYN-065',
  'service_code', 'SRV-CORR-DIAG',
  'channel', 'telegram',
  'privacy_notice_accepted', true,
  'privacy_notice_version', 'v2.5-syn',
  'customer', jsonb_build_object('first_name', 'Luis', 'last_name', 'Prueba', 'phone', '+525500000932'),
  'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022, 'vin_demo', 'JM1SYNTHETIC00932')
));
select public.create_draft_service_request(jsonb_build_object(
  'idempotency_key', 'pgtap:canal-api:3',
  'dealer_code', 'SYN-065',
  'service_code', 'SRV-CORR-DIAG',
  'channel', 'api',
  'privacy_notice_accepted', true,
  'privacy_notice_version', 'v2.5-syn',
  'customer', jsonb_build_object('first_name', 'Luis', 'last_name', 'Prueba', 'phone', '+525500000932'),
  'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022, 'vin_demo', 'JM1SYNTHETIC00933')
));

select is(
  (select preferred_contact_channel from public.customers where phone = '+525500000932'),
  'telegram',
  'un cliente existente no pierde su canal de contacto al entrar por api'
);

select is(
  (select channel from public.service_requests where idempotency_key = 'pgtap:canal-api:3'),
  'api',
  'la segunda solicitud registra api como canal de entrada'
);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:canal-api:4',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-CORR-DIAG',
    'channel', 'fax',
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Eva', 'last_name', 'Prueba', 'phone', '+525500000934'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022)
  ))$$,
  '23514',
  null,
  'un canal desconocido sigue rechazándose'
);

select * from finish();
rollback;
