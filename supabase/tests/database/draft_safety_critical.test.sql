-- Suite pgTAP de la migración 030: borrador con alerta crítica (is_safety_critical).
-- Usa el catálogo sintético de DEV (SYN-065 con SRV-CORR-DIAG y SRV-PREV-10K). Todo con ROLLBACK.

begin;

create extension if not exists pgtap;

select plan(7);

select is(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:critico:1',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-CORR-DIAG',
    'channel', 'telegram',
    'message', '[Alerta crítica de seguridad] Se me fueron los frenos',
    'is_safety_critical', true,
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000901', 'email', 'pgtap.critico@example.invalid'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022, 'odometer_km', 50000, 'vin_demo', 'JM1SYNTHETIC00901')
  ))->>'is_safety_critical')::boolean,
  true,
  'la respuesta indica alerta crítica'
);

select is(
  (select is_safety_critical from public.service_requests where idempotency_key = 'pgtap:critico:1'),
  true,
  'la solicitud queda marcada como crítica'
);

select is(
  (select service_type from public.service_requests where idempotency_key = 'pgtap:critico:1'),
  'corrective',
  'la solicitud crítica es correctiva'
);

select is(
  (select status from public.service_requests where idempotency_key = 'pgtap:critico:1'),
  'draft',
  'la solicitud crítica nace como borrador'
);

select throws_ok(
  $$select public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:critico:2',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-PREV-10K',
    'channel', 'web',
    'is_safety_critical', true,
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000902'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022)
  ))$$,
  '22023',
  'Una solicitud con alerta crítica debe ser correctiva (SAFETY_REQUIRES_CORRECTIVE)',
  'una alerta crítica con servicio preventivo se rechaza'
);

select public.create_draft_service_request(jsonb_build_object(
  'idempotency_key', 'pgtap:critico:3',
  'dealer_code', 'SYN-065',
  'service_code', 'SRV-CORR-DIAG',
  'channel', 'web',
  'privacy_notice_accepted', true,
  'privacy_notice_version', 'v2.5-syn',
  'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000903'),
  'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022)
));

select is(
  (select is_safety_critical from public.service_requests where idempotency_key = 'pgtap:critico:3'),
  false,
  'sin la bandera la solicitud no es crítica'
);

select is(
  (public.create_draft_service_request(jsonb_build_object(
    'idempotency_key', 'pgtap:critico:1',
    'dealer_code', 'SYN-065',
    'service_code', 'SRV-CORR-DIAG',
    'channel', 'telegram',
    'message', '[Alerta crítica de seguridad] Se me fueron los frenos',
    'is_safety_critical', true,
    'privacy_notice_accepted', true,
    'privacy_notice_version', 'v2.5-syn',
    'customer', jsonb_build_object('first_name', 'Ana', 'last_name', 'Prueba', 'phone', '+525500000901', 'email', 'pgtap.critico@example.invalid'),
    'vehicle', jsonb_build_object('model', 'MAZDA 3', 'model_year', 2022, 'odometer_km', 50000, 'vin_demo', 'JM1SYNTHETIC00901')
  ))->>'idempotent_replay')::boolean,
  true,
  'el mismo payload crítico es idempotente'
);

select * from finish();
rollback;
