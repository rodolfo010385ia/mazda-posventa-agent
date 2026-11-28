-- Migración 023 (aditiva): Incorporar servicio correctivo abierto SRV-CORR-OTRO ("Otro (especificar falla o síntoma)")
-- Permite que el cliente seleccione "Otro" en General / Correctivo y envíe la descripción libre de su problema al asesor.

DO $mig023$
BEGIN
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
  VALUES (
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
    estimated_price_mxn = EXCLUDED.estimated_price_mxn,
    price_notes = EXCLUDED.price_notes,
    requires_parts_check = EXCLUDED.requires_parts_check,
    is_active = EXCLUDED.is_active;

  INSERT INTO public.dealer_services (dealer_id, service_id, is_active, max_concurrent_capacity, notes)
  SELECT
    d.id,
    s.id,
    true,
    1,
    'Habilitado para captura abierta de síntomas/problemas correctivos con validación de asesor'
  FROM public.dealers AS d
  CROSS JOIN public.services AS s
  WHERE d.is_active = true
    AND s.code = 'SRV-CORR-OTRO'
  ON CONFLICT (dealer_id, service_id) DO UPDATE
  SET
    is_active = true,
    updated_at = now();
END $mig023$;
