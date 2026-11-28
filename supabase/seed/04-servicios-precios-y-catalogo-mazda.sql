-- Dataset académico sintético/referencial de servicios S1–S12, Express, Generales y maintenance_catalog.
-- Basado en estructura pública de mantenimiento programado cada 10,000 km o 12 meses (±1,000 km / ±1 mes).
-- Envuelto en bloque DO único para compatibilidad con `supabase db query` (prepared statements) y SQL Editor.

DO $seed$
BEGIN

-- 1. Ampliar y actualizar catálogo maestro de servicios (public.services)
INSERT INTO public.services (
  code,
  name,
  service_category,
  service_modality,
  description,
  default_duration_minutes,
  interval_km,
  interval_months,
  estimated_price_mxn,
  price_notes,
  requires_parts_check,
  is_active
)
VALUES
  (
    'SRV-PREV-10K',
    'S1 · Mantenimiento Preventivo 10,000 km / 12 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación de chapas y bisagras; revisión de frenos, niveles y presión de llantas; rotación de llantas.',
    60,
    10000,
    12,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). No incluye piezas de desgaste ni variación de IVA fronterizo.',
    false,
    true
  ),
  (
    'SRV-PREV-20K',
    'S2 · Mantenimiento Preventivo 20,000 km / 24 meses',
    'preventive',
    'standard',
    'Incluye actividades de S1 más cambio de filtro de aire y filtro de cabina; revisión de cubrepolvos, líneas de combustible/mangueras, escape, suspensión y bujías.',
    90,
    20000,
    24,
    4950.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $5,350 MXN). No incluye piezas de desgaste ni variación de IVA fronterizo.',
    false,
    true
  ),
  (
    'SRV-PREV-30K',
    'S3 · Mantenimiento Preventivo 30,000 km / 36 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación de chapas y bisagras; revisión de frenos, niveles, presión y rotación de llantas.',
    60,
    30000,
    36,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). No incluye piezas de desgaste ni variación de IVA fronterizo.',
    false,
    true
  ),
  (
    'SRV-PREV-40K',
    'S4 · Mantenimiento Preventivo Mayor 40,000 km / 48 meses',
    'preventive',
    'standard',
    'Incluye actividades de S2 más cambio de líquido de frenos; revisión de líneas de frenos, emisiones, sistema de enfriamiento, bandas y varillaje de dirección.',
    120,
    40000,
    48,
    5650.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $6,100 MXN). No incluye piezas de desgaste ni variación de IVA fronterizo.',
    false,
    true
  ),
  (
    'SRV-PREV-50K',
    'S5 · Mantenimiento Preventivo 50,000 km / 60 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación general; revisión de frenos, niveles, presión y rotación de llantas.',
    60,
    50000,
    60,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-60K',
    'S6 · Mantenimiento Preventivo 60,000 km / 72 meses',
    'preventive',
    'standard',
    'Incluye actividades de S1 más cambio de filtro de aire y filtro de cabina; revisión de suspensión, rótulas, baleros, escape, combustible y bujías.',
    90,
    60000,
    72,
    4950.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $5,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-70K',
    'S7 · Mantenimiento Preventivo 70,000 km / 84 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación de chapas y bisagras; revisión de frenos y rotación de llantas.',
    60,
    70000,
    84,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-80K',
    'S8 · Mantenimiento Preventivo Mayor 80,000 km / 96 meses',
    'preventive',
    'standard',
    'Incluye actividades de S2 más cambio de líquido de frenos; revisión integral de frenos, emisiones, enfriamiento, bandas y dirección.',
    120,
    80000,
    96,
    5650.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $6,100 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-90K',
    'S9 · Mantenimiento Preventivo 90,000 km / 108 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación general; revisión de frenos, niveles y rotación de llantas.',
    60,
    90000,
    108,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-100K',
    'S10 · Mantenimiento Preventivo 100,000 km / 120 meses',
    'preventive',
    'standard',
    'Incluye actividades de S1 más cambio de filtro de aire y cabina; revisión de suspensión, cubrepolvos, mangueras de combustible, escape y bujías.',
    90,
    100000,
    120,
    4950.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $5,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-110K',
    'S11 · Mantenimiento Preventivo 110,000 km / 132 meses',
    'preventive',
    'standard',
    'Cambio de aceite y filtro de aceite; limpieza de filtro de aire; lubricación de chapas y bisagras; revisión de frenos y rotación de llantas.',
    60,
    110000,
    132,
    3050.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $3,350 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-120K',
    'S12 · Mantenimiento Preventivo Mayor 120,000 km / 144 meses',
    'preventive',
    'standard',
    'Incluye actividades de S2 más cambio de líquido de frenos; revisión integral de frenos, emisiones, sistema de enfriamiento, bandas y varillaje.',
    120,
    120000,
    144,
    5650.00,
    'Referencia con aceite semi-sintético (aceite sintético aprox. $6,100 MXN). Sujeto a validación final en distribuidor.',
    false,
    true
  ),
  (
    'SRV-PREV-EXPRESS',
    'Servicio Express Mazda (45 min · hasta 120,000 km)',
    'preventive',
    'express',
    'Mantenimiento programado en 45 minutos con lavado de cortesía, previa cita y entrega directa del vehículo en distribuidor autorizado.',
    45,
    NULL,
    NULL,
    3050.00,
    'Monto base de referencia (varía según nivel S1–S12 y tipo de aceite). Entrega en distribuidor sujeto a disponibilidad de bahía Express.',
    false,
    true
  ),
  (
    'SRV-PREV-ACEITE',
    'Cambio de aceite y filtro a solicitud',
    'preventive',
    'standard',
    'Reemplazo de aceite de motor y filtro de aceite a solicitud del propietario o por indicador en tablero (aplica en modelos vigentes).',
    45,
    NULL,
    NULL,
    2150.00,
    'Precio estimado referencial según capacidad de motor y especificación de aceite.',
    false,
    true
  ),
  (
    'SRV-PREV-TOGO',
    'Mazda To Go · Mantenimiento con recolección y entrega',
    'preventive',
    'standard',
    'Mantenimiento programado con servicio de recolección y entrega a domicilio dentro de un radio de 10 km del distribuidor autorizado.',
    90,
    NULL,
    NULL,
    3350.00,
    'Referencia inicial sujeta al nivel de mantenimiento correspondiente y cobertura logística dentro de 10 km.',
    false,
    true
  ),
  (
    'SRV-CORR-ALIN',
    'Alineación y balanceo',
    'corrective',
    'general',
    'Ajuste de geometría de suspensión, alineación de ejes y balanceo de ruedas.',
    60,
    NULL,
    NULL,
    1450.00,
    'Precio de referencia informativo. No incluye reemplazo de componentes de suspensión si se detecta desgaste.',
    false,
    true
  ),
  (
    'SRV-CORR-FRENOS',
    'Revisión y servicio de frenos',
    'corrective',
    'general',
    'Inspección técnica de pastillas, discos, balatas y circuito hidráulico; reemplazo sujeto a disponibilidad de refacciones.',
    120,
    NULL,
    NULL,
    2890.00,
    'Precio base orientativo sujeto a inspección presencial y cotización de refacciones originales.',
    true,
    true
  ),
  (
    'SRV-CORR-DIAG',
    'Diagnóstico general de taller',
    'corrective',
    'general',
    'Valoración inicial con escáner e inspección guiada de testigos, ruidos o desempeño para presupuesto formal del asesor.',
    60,
    NULL,
    NULL,
    1250.00,
    'Cubre diagnóstico inicial; reparaciones o piezas adicionales requieren autorización previa.',
    true,
    true
  ),
  (
    'SRV-CORR-AC',
    'Limpieza e higiene de aire acondicionado',
    'corrective',
    'general',
    'Desinfección de ductos de ventilación, evaporador y revisión básica de flujo térmico.',
    45,
    NULL,
    NULL,
    1190.00,
    'Precio de referencia orientativo; recarga de refrigerante o filtro de cabina adicional se cotizan aparte.',
    false,
    true
  ),
  (
    'SRV-CORR-OTRO',
    'Otro (especificar falla o síntoma)',
    'corrective',
    'general',
    'Revisión personalizada de otro síntoma, ruido, testigo o requerimiento mecánico/eléctrico descrito por el cliente.',
    60,
    NULL,
    NULL,
    NULL,
    'Cotización sujeta a revisión presencial en taller con base en el problema descrito para el asesor.',
    true,
    true
  )
ON CONFLICT (code) DO UPDATE
SET
  name = EXCLUDED.name,
  service_category = EXCLUDED.service_category,
  service_modality = EXCLUDED.service_modality,
  description = EXCLUDED.description,
  default_duration_minutes = EXCLUDED.default_duration_minutes,
  interval_km = EXCLUDED.interval_km,
  interval_months = EXCLUDED.interval_months,
  estimated_price_mxn = EXCLUDED.estimated_price_mxn,
  price_notes = EXCLUDED.price_notes,
  requires_parts_check = EXCLUDED.requires_parts_check,
  is_active = EXCLUDED.is_active;

-- 2. Habilitar los nuevos servicios en todas las sucursales sintéticas SYN-%
INSERT INTO public.dealer_services (dealer_id, service_id, is_active, max_concurrent_capacity, notes)
SELECT
  d.id,
  s.id,
  CASE
    WHEN d.code = 'SYN-065' AND s.code = 'SRV-CORR-ALIN' THEN false
    ELSE true
  END,
  CASE
    WHEN d.code = 'SYN-064' AND s.code IN ('SRV-PREV-10K', 'SRV-PREV-EXPRESS') THEN 2
    ELSE 1
  END,
  'Configuración referencial de servicios Mazda Posventa'
FROM public.dealers AS d
CROSS JOIN public.services AS s
WHERE d.code LIKE 'SYN-%'
ON CONFLICT (dealer_id, service_id) DO UPDATE
SET
  is_active = EXCLUDED.is_active,
  max_concurrent_capacity = EXCLUDED.max_concurrent_capacity,
  notes = EXCLUDED.notes,
  updated_at = now();

-- 3. Poblar public.maintenance_catalog con modelos vigentes y esquema S1–S12
-- Limpieza segura solo de registros referenciales de la fuente pública de este seed para idempotencia.
DELETE FROM public.maintenance_catalog
WHERE source_url = 'https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento'
  AND dealer_id IS NULL;

WITH modelos(model_name, year_from, year_to) AS (
  VALUES
    ('Mazda 2 Sedán', 2019, 2027),
    ('Mazda 2 Hatchback', 2019, 2027),
    ('Mazda 3 Sedán', 2019, 2027),
    ('Mazda 3 Hatchback', 2019, 2027),
    ('Mazda CX-3', 2019, 2027),
    ('Mazda CX-30', 2020, 2027),
    ('Mazda CX-5', 2019, 2027),
    ('Mazda CX-50', 2023, 2027),
    ('Mazda CX-70', 2025, 2027),
    ('Mazda CX-90', 2024, 2027),
    ('Mazda MX-5', 2019, 2027)
),
niveles(service_code, service_name, interval_km, interval_months, displayed_price, activities) AS (
  VALUES
    ('SRV-PREV-10K', 'S1 · Servicio 10,000 km o 12 meses', 10000, 12, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación de chapas y bisagras","Revisión de frenos, niveles y presión de llantas","Rotación de llantas"]'::jsonb),
    ('SRV-PREV-20K', 'S2 · Servicio 20,000 km o 24 meses', 20000, 24, 4950.00, '["Actividades S1","Cambio de filtro de aire y filtro de cabina","Revisión de cubrepolvos, combustible, escape, suspensión y bujías"]'::jsonb),
    ('SRV-PREV-30K', 'S3 · Servicio 30,000 km o 36 meses', 30000, 36, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación de chapas y bisagras","Revisión de frenos, niveles, presión y rotación de llantas"]'::jsonb),
    ('SRV-PREV-40K', 'S4 · Servicio 40,000 km o 48 meses', 40000, 48, 5650.00, '["Actividades S2","Cambio de líquido de frenos","Revisión de líneas de frenos, emisiones, enfriamiento, bandas y dirección"]'::jsonb),
    ('SRV-PREV-50K', 'S5 · Servicio 50,000 km o 60 meses', 50000, 60, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación y revisión de frenos, niveles y rotación de llantas"]'::jsonb),
    ('SRV-PREV-60K', 'S6 · Servicio 60,000 km o 72 meses', 60000, 72, 4950.00, '["Actividades S1","Cambio de filtro de aire y filtro de cabina","Revisión de suspensión, rótulas, baleros, combustible y bujías"]'::jsonb),
    ('SRV-PREV-70K', 'S7 · Servicio 70,000 km o 84 meses', 70000, 84, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación y revisión de frenos y rotación de llantas"]'::jsonb),
    ('SRV-PREV-80K', 'S8 · Servicio 80,000 km o 96 meses', 80000, 96, 5650.00, '["Actividades S2","Cambio de líquido de frenos","Revisión integral de frenos, emisiones, enfriamiento, bandas y dirección"]'::jsonb),
    ('SRV-PREV-90K', 'S9 · Servicio 90,000 km o 108 meses', 90000, 108, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación y revisión de frenos, niveles y rotación de llantas"]'::jsonb),
    ('SRV-PREV-100K', 'S10 · Servicio 100,000 km o 120 meses', 100000, 120, 4950.00, '["Actividades S1","Cambio de filtro de aire y cabina","Revisión de suspensión, combustible, escape y bujías"]'::jsonb),
    ('SRV-PREV-110K', 'S11 · Servicio 110,000 km o 132 meses', 110000, 132, 3050.00, '["Cambio de aceite y filtro de aceite","Limpieza de filtro de aire","Lubricación y revisión de frenos y rotación de llantas"]'::jsonb),
    ('SRV-PREV-120K', 'S12 · Servicio 120,000 km o 144 meses', 120000, 144, 5650.00, '["Actividades S2","Cambio de líquido de frenos","Revisión integral de frenos, emisiones, enfriamiento, bandas y varillaje"]'::jsonb)
)
INSERT INTO public.maintenance_catalog (
  dealer_id,
  model,
  model_year_from,
  model_year_to,
  service_code,
  service_name,
  interval_km,
  interval_months,
  included_activities,
  displayed_price,
  currency,
  source_url,
  source_checked_at,
  valid_until,
  is_active
)
SELECT
  NULL,
  m.model_name,
  m.year_from,
  m.year_to,
  n.service_code,
  n.service_name,
  n.interval_km,
  n.interval_months,
  n.activities,
  n.displayed_price,
  'MXN',
  'https://www.mazda.mx/distribuidores/mazda-zapata-queretaro/servicios/servicios-y-mantenimiento',
  now(),
  DATE '2026-12-31',
  true
FROM modelos AS m
CROSS JOIN niveles AS n;

END $seed$;
