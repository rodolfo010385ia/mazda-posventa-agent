-- Reinicio controlado de datos transaccionales de prueba (solo bajo bandera explícita --reset-data).
-- Conserva intactos: dealers, services, dealer_services, maintenance_catalog, privacy_notice_versions y advisor_profiles.
-- Envuelto en un bloque DO único para ejecución atómica vía `supabase db query --file`.

DO $reset$
DECLARE
  v_today_mx date := (now() AT TIME ZONE 'America/Mexico_City')::date;
BEGIN
  -- 1. Vaciar únicamente tablas transaccionales de pruebas y agenda dinámica
  TRUNCATE TABLE
    public.customer_email_confirmations,
    public.notification_events,
    public.booking_continuation_outbox,
    public.approval_events,
    public.appointments,
    public.slot_holds,
    public.service_requests,
    public.vehicle_customer_relationships,
    public.vehicles,
    public.customer_phone_audit,
    public.customers,
    public.error_logs,
    public.availability_slots,
    public.dealer_calendar_exceptions,
    public.dealer_business_hours
  RESTART IDENTITY CASCADE;

  -- 2. Restaurar horarios semanales base (domingo cerrado; L-V 09:00-18:00; sábado 09:00-14:00)
  INSERT INTO public.dealer_business_hours (dealer_id, weekday, opens_at, closes_at, is_closed, valid_from)
  SELECT
    d.id,
    wd,
    CASE WHEN wd = 0 THEN NULL ELSE TIME '09:00' END,
    CASE WHEN wd = 0 THEN NULL WHEN wd = 6 THEN TIME '14:00' ELSE TIME '18:00' END,
    wd = 0,
    v_today_mx
  FROM public.dealers AS d
  CROSS JOIN generate_series(0, 6) AS wd
  WHERE d.code LIKE 'SYN-%'
  ON CONFLICT (dealer_id, weekday, valid_from) DO UPDATE
  SET
    opens_at = EXCLUDED.opens_at,
    closes_at = EXCLUDED.closes_at,
    is_closed = EXCLUDED.is_closed;

  -- 3. Restaurar excepciones sintéticas de calendario (+10, +11 y +12 días desde hoy en México)
  INSERT INTO public.dealer_calendar_exceptions (dealer_id, exception_date, is_closed, opens_at, closes_at, reason)
  SELECT
    d.id,
    CASE d.code
      WHEN 'SYN-064' THEN (v_today_mx + 10)
      WHEN 'SYN-065' THEN (v_today_mx + 11)
      WHEN 'SYN-019' THEN (v_today_mx + 12)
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

  -- 4. Regenerar ventana limpia de 14 días de availability_slots (cupos en 0) para todas las sucursales
  WITH days AS (
    SELECT generate_series(v_today_mx, v_today_mx + 13, INTERVAL '1 day')::date AS service_date
  ),
  local_slots AS (
    SELECT
      d.id AS dealer_id,
      d.timezone,
      generate_series(
        days.service_date + h.opens_at,
        days.service_date + h.closes_at - INTERVAL '1 hour',
        INTERVAL '1 hour'
      ) AS local_start
    FROM public.dealers AS d
    JOIN public.dealer_business_hours AS h ON h.dealer_id = d.id
    JOIN days ON EXTRACT(DOW FROM days.service_date)::int = h.weekday
    WHERE d.code LIKE 'SYN-%'
      AND h.is_closed = false
  ),
  expanded AS (
    SELECT
      dealer_id,
      (local_start AT TIME ZONE timezone) AS starts_at,
      ((local_start + INTERVAL '1 hour') AT TIME ZONE timezone) AS ends_at
    FROM local_slots
  )
  INSERT INTO public.availability_slots (dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, held_count, is_active)
  SELECT
    e.dealer_id,
    service.service_type,
    e.starts_at,
    e.ends_at,
    1,
    0,
    0,
    true
  FROM expanded AS e
  CROSS JOIN (VALUES ('preventive'), ('corrective')) AS service(service_type);

END
$reset$;
