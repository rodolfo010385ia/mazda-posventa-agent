-- Dataset académico 100% sintético para disponibilidad por sucursal (TAREA 8.7.44).
-- No representa sucursales reales, servicios oficiales ni disponibilidad productiva de Mazda.
-- Se ejecuta automáticamente después de 02-concesionarias-horarios-sinteticos.sql en `supabase db reset`.

-- 1. Enriquecer ubicación y contacto sintético en sucursales representativas
UPDATE public.dealers
SET
  address = CASE code
    WHEN 'SYN-019' THEN 'Av. Insurgentes Ficticia 100, Col. Demo'
    WHEN 'SYN-043' THEN 'Av. Vallarta Sintética 200, Col. Prueba'
    WHEN 'SYN-055' THEN 'Av. Constitución Ficticia 300, Col. Centro Demo'
    WHEN 'SYN-064' THEN 'Blvd. Bernardo Quintana Ficticio 400, Col. Álamos Demo'
    WHEN 'SYN-065' THEN 'Av. Paseo Central Ficticio 500, Col. San Juan Demo'
    WHEN 'SYN-066' THEN 'Carretera Estatal Sintética Km 10, Col. El Marqués Demo'
    ELSE address
  END,
  postal_code = CASE code
    WHEN 'SYN-019' THEN '06600'
    WHEN 'SYN-043' THEN '44100'
    WHEN 'SYN-055' THEN '64000'
    WHEN 'SYN-064' THEN '76020'
    WHEN 'SYN-065' THEN '76800'
    WHEN 'SYN-066' THEN '76240'
    ELSE postal_code
  END,
  phone = CASE code
    WHEN 'SYN-019' THEN '+52-55-5555-0019'
    WHEN 'SYN-043' THEN '+52-33-5555-0043'
    WHEN 'SYN-055' THEN '+52-81-5555-0055'
    WHEN 'SYN-064' THEN '+52-442-555-0064'
    WHEN 'SYN-065' THEN '+52-427-555-0065'
    WHEN 'SYN-066' THEN '+52-442-555-0066'
    ELSE phone
  END,
  email = CASE code
    WHEN 'SYN-019' THEN 'posventa.syn019@example.invalid'
    WHEN 'SYN-043' THEN 'posventa.syn043@example.invalid'
    WHEN 'SYN-055' THEN 'posventa.syn055@example.invalid'
    WHEN 'SYN-064' THEN 'posventa.syn064@example.invalid'
    WHEN 'SYN-065' THEN 'posventa.syn065@example.invalid'
    WHEN 'SYN-066' THEN 'posventa.syn066@example.invalid'
    ELSE email
  END
WHERE code IN ('SYN-019', 'SYN-043', 'SYN-055', 'SYN-064', 'SYN-065', 'SYN-066');

-- 2. Catálogo maestro de servicios sintéticos de posventa
INSERT INTO public.services (code, name, service_category, description, default_duration_minutes, requires_parts_check, is_active)
VALUES
  ('SRV-PREV-10K', 'Mantenimiento preventivo 10,000 km (sintético)', 'preventive', 'Cambio de aceite, filtro e inspección multipunto básica de prueba.', 60, false, true),
  ('SRV-PREV-20K', 'Mantenimiento preventivo 20,000 km (sintético)', 'preventive', 'Servicio intermedio con rotación de llantas e inspección de frenos.', 90, false, true),
  ('SRV-PREV-40K', 'Mantenimiento preventivo 40,000 km (sintético)', 'preventive', 'Servicio mayor sintético con revisión integral.', 120, false, true),
  ('SRV-CORR-DIAG', 'Diagnóstico orientativo de taller (sintético)', 'corrective', 'Revisión inicial de síntomas reportados para valoración del asesor.', 60, true, true),
  ('SRV-CORR-FRENOS', 'Revisión y servicio de frenos (sintético)', 'corrective', 'Inspección y reemplazo sujeto a disponibilidad de refacciones.', 120, true, true),
  ('SRV-CORR-ALIN', 'Alineación y balanceo (sintético)', 'corrective', 'Servicio de geometría de suspensión y balanceo.', 60, false, true)
ON CONFLICT (code) DO UPDATE
SET
  name = EXCLUDED.name,
  service_category = EXCLUDED.service_category,
  description = EXCLUDED.description,
  default_duration_minutes = EXCLUDED.default_duration_minutes,
  requires_parts_check = EXCLUDED.requires_parts_check,
  is_active = EXCLUDED.is_active;

-- 3. Habilitar servicios por sucursal en las concesionarias sintéticas
INSERT INTO public.dealer_services (dealer_id, service_id, is_active, max_concurrent_capacity, notes)
SELECT
  d.id,
  s.id,
  CASE
    -- Ejemplo realista: SYN-065 no tiene habilitada alineación y balanceo en el prototipo
    WHEN d.code = 'SYN-065' AND s.code = 'SRV-CORR-ALIN' THEN false
    ELSE true
  END,
  CASE
    WHEN d.code = 'SYN-064' AND s.code = 'SRV-PREV-10K' THEN 2
    ELSE 1
  END,
  'Configuración sintética de prueba'
FROM public.dealers AS d
CROSS JOIN public.services AS s
WHERE d.code LIKE 'SYN-%'
ON CONFLICT (dealer_id, service_id) DO UPDATE
SET
  is_active = EXCLUDED.is_active,
  max_concurrent_capacity = EXCLUDED.max_concurrent_capacity,
  notes = EXCLUDED.notes,
  updated_at = now();

-- 4. Excepciones de calendario sintéticas (feriados o mantenimientos internos)
INSERT INTO public.dealer_calendar_exceptions (dealer_id, exception_date, is_closed, opens_at, closes_at, reason)
SELECT
  d.id,
  CASE d.code
    WHEN 'SYN-064' THEN (CURRENT_DATE + 10)
    WHEN 'SYN-065' THEN (CURRENT_DATE + 11)
    WHEN 'SYN-019' THEN (CURRENT_DATE + 12)
  END,
  CASE d.code
    WHEN 'SYN-065' THEN false
    ELSE true
  END,
  CASE d.code
    WHEN 'SYN-065' THEN TIME '09:00'
    ELSE NULL
  END,
  CASE d.code
    WHEN 'SYN-065' THEN TIME '13:00'
    ELSE NULL
  END,
  CASE d.code
    WHEN 'SYN-064' THEN 'Cierre sintético por inventario anual de taller'
    WHEN 'SYN-065' THEN 'Horario especial sintético por capacitación interna'
    WHEN 'SYN-019' THEN 'Día inhábil sintético de prueba'
  END
FROM public.dealers AS d
WHERE d.code IN ('SYN-064', 'SYN-065', 'SYN-019')
ON CONFLICT (dealer_id, exception_date) DO UPDATE
SET
  is_closed = EXCLUDED.is_closed,
  opens_at = EXCLUDED.opens_at,
  closes_at = EXCLUDED.closes_at,
  reason = EXCLUDED.reason;
