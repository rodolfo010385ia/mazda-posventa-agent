-- Dataset académico 100% sintético. No representa concesionarios Mazda reales ni disponibilidad real.
-- Ejecutar después de crear dealers, dealer_business_hours y availability_slots.
-- Genera 96 concesionarias (3 por cada una de las 32 entidades), horarios semanales y slots móviles de 14 días.

INSERT INTO public.dealers (code, name, state, city, timezone, is_active)
VALUES
('SYN-001', 'Concesionaria ficticia 001 — NO REAL', 'Aguascalientes', 'Aguascalientes', 'America/Mexico_City', true),
('SYN-002', 'Concesionaria ficticia 002 — NO REAL', 'Aguascalientes', 'Jesús María', 'America/Mexico_City', true),
('SYN-003', 'Concesionaria ficticia 003 — NO REAL', 'Aguascalientes', 'San Francisco de los Romo', 'America/Mexico_City', true),
('SYN-004', 'Concesionaria ficticia 004 — NO REAL', 'Baja California', 'Mexicali', 'America/Tijuana', true),
('SYN-005', 'Concesionaria ficticia 005 — NO REAL', 'Baja California', 'Tijuana', 'America/Tijuana', true),
('SYN-006', 'Concesionaria ficticia 006 — NO REAL', 'Baja California', 'Ensenada', 'America/Tijuana', true),
('SYN-007', 'Concesionaria ficticia 007 — NO REAL', 'Baja California Sur', 'La Paz', 'America/Mazatlan', true),
('SYN-008', 'Concesionaria ficticia 008 — NO REAL', 'Baja California Sur', 'Los Cabos', 'America/Mazatlan', true),
('SYN-009', 'Concesionaria ficticia 009 — NO REAL', 'Baja California Sur', 'Comondú', 'America/Mazatlan', true),
('SYN-010', 'Concesionaria ficticia 010 — NO REAL', 'Campeche', 'Campeche', 'America/Mexico_City', true),
('SYN-011', 'Concesionaria ficticia 011 — NO REAL', 'Campeche', 'Carmen', 'America/Mexico_City', true),
('SYN-012', 'Concesionaria ficticia 012 — NO REAL', 'Campeche', 'Champotón', 'America/Mexico_City', true),
('SYN-013', 'Concesionaria ficticia 013 — NO REAL', 'Chiapas', 'Tuxtla Gutiérrez', 'America/Mexico_City', true),
('SYN-014', 'Concesionaria ficticia 014 — NO REAL', 'Chiapas', 'Tapachula', 'America/Mexico_City', true),
('SYN-015', 'Concesionaria ficticia 015 — NO REAL', 'Chiapas', 'San Cristóbal de las Casas', 'America/Mexico_City', true),
('SYN-016', 'Concesionaria ficticia 016 — NO REAL', 'Chihuahua', 'Chihuahua', 'America/Mazatlan', true),
('SYN-017', 'Concesionaria ficticia 017 — NO REAL', 'Chihuahua', 'Ciudad Juárez', 'America/Mazatlan', true),
('SYN-018', 'Concesionaria ficticia 018 — NO REAL', 'Chihuahua', 'Delicias', 'America/Mazatlan', true),
('SYN-019', 'Concesionaria ficticia 019 — NO REAL', 'Ciudad de México', 'Ciudad de México', 'America/Mexico_City', true),
('SYN-020', 'Concesionaria ficticia 020 — NO REAL', 'Ciudad de México', 'Coyoacán', 'America/Mexico_City', true),
('SYN-021', 'Concesionaria ficticia 021 — NO REAL', 'Ciudad de México', 'Azcapotzalco', 'America/Mexico_City', true),
('SYN-022', 'Concesionaria ficticia 022 — NO REAL', 'Coahuila', 'Saltillo', 'America/Monterrey', true),
('SYN-023', 'Concesionaria ficticia 023 — NO REAL', 'Coahuila', 'Torreón', 'America/Monterrey', true),
('SYN-024', 'Concesionaria ficticia 024 — NO REAL', 'Coahuila', 'Monclova', 'America/Monterrey', true),
('SYN-025', 'Concesionaria ficticia 025 — NO REAL', 'Colima', 'Colima', 'America/Mexico_City', true),
('SYN-026', 'Concesionaria ficticia 026 — NO REAL', 'Colima', 'Manzanillo', 'America/Mexico_City', true),
('SYN-027', 'Concesionaria ficticia 027 — NO REAL', 'Colima', 'Tecomán', 'America/Mexico_City', true),
('SYN-028', 'Concesionaria ficticia 028 — NO REAL', 'Durango', 'Durango', 'America/Mexico_City', true),
('SYN-029', 'Concesionaria ficticia 029 — NO REAL', 'Durango', 'Gómez Palacio', 'America/Mexico_City', true),
('SYN-030', 'Concesionaria ficticia 030 — NO REAL', 'Durango', 'Lerdo', 'America/Mexico_City', true),
('SYN-031', 'Concesionaria ficticia 031 — NO REAL', 'Estado de México', 'Toluca', 'America/Mexico_City', true),
('SYN-032', 'Concesionaria ficticia 032 — NO REAL', 'Estado de México', 'Naucalpan', 'America/Mexico_City', true),
('SYN-033', 'Concesionaria ficticia 033 — NO REAL', 'Estado de México', 'Ecatepec', 'America/Mexico_City', true),
('SYN-034', 'Concesionaria ficticia 034 — NO REAL', 'Guanajuato', 'Guanajuato', 'America/Mexico_City', true),
('SYN-035', 'Concesionaria ficticia 035 — NO REAL', 'Guanajuato', 'León', 'America/Mexico_City', true),
('SYN-036', 'Concesionaria ficticia 036 — NO REAL', 'Guanajuato', 'Irapuato', 'America/Mexico_City', true),
('SYN-037', 'Concesionaria ficticia 037 — NO REAL', 'Guerrero', 'Chilpancingo', 'America/Mexico_City', true),
('SYN-038', 'Concesionaria ficticia 038 — NO REAL', 'Guerrero', 'Acapulco', 'America/Mexico_City', true),
('SYN-039', 'Concesionaria ficticia 039 — NO REAL', 'Guerrero', 'Iguala', 'America/Mexico_City', true),
('SYN-040', 'Concesionaria ficticia 040 — NO REAL', 'Hidalgo', 'Pachuca', 'America/Mexico_City', true),
('SYN-041', 'Concesionaria ficticia 041 — NO REAL', 'Hidalgo', 'Tulancingo', 'America/Mexico_City', true),
('SYN-042', 'Concesionaria ficticia 042 — NO REAL', 'Hidalgo', 'Tula de Allende', 'America/Mexico_City', true),
('SYN-043', 'Concesionaria ficticia 043 — NO REAL', 'Jalisco', 'Guadalajara', 'America/Mexico_City', true),
('SYN-044', 'Concesionaria ficticia 044 — NO REAL', 'Jalisco', 'Zapopan', 'America/Mexico_City', true),
('SYN-045', 'Concesionaria ficticia 045 — NO REAL', 'Jalisco', 'Puerto Vallarta', 'America/Mexico_City', true),
('SYN-046', 'Concesionaria ficticia 046 — NO REAL', 'Michoacán', 'Morelia', 'America/Mexico_City', true),
('SYN-047', 'Concesionaria ficticia 047 — NO REAL', 'Michoacán', 'Uruapan', 'America/Mexico_City', true),
('SYN-048', 'Concesionaria ficticia 048 — NO REAL', 'Michoacán', 'Zamora', 'America/Mexico_City', true),
('SYN-049', 'Concesionaria ficticia 049 — NO REAL', 'Morelos', 'Cuernavaca', 'America/Mexico_City', true),
('SYN-050', 'Concesionaria ficticia 050 — NO REAL', 'Morelos', 'Jiutepec', 'America/Mexico_City', true),
('SYN-051', 'Concesionaria ficticia 051 — NO REAL', 'Morelos', 'Cuautla', 'America/Mexico_City', true),
('SYN-052', 'Concesionaria ficticia 052 — NO REAL', 'Nayarit', 'Tepic', 'America/Mexico_City', true),
('SYN-053', 'Concesionaria ficticia 053 — NO REAL', 'Nayarit', 'Bahía de Banderas', 'America/Mexico_City', true),
('SYN-054', 'Concesionaria ficticia 054 — NO REAL', 'Nayarit', 'Compostela', 'America/Mexico_City', true),
('SYN-055', 'Concesionaria ficticia 055 — NO REAL', 'Nuevo León', 'Monterrey', 'America/Monterrey', true),
('SYN-056', 'Concesionaria ficticia 056 — NO REAL', 'Nuevo León', 'Guadalupe', 'America/Monterrey', true),
('SYN-057', 'Concesionaria ficticia 057 — NO REAL', 'Nuevo León', 'San Nicolás de los Garza', 'America/Monterrey', true),
('SYN-058', 'Concesionaria ficticia 058 — NO REAL', 'Oaxaca', 'Oaxaca de Juárez', 'America/Mexico_City', true),
('SYN-059', 'Concesionaria ficticia 059 — NO REAL', 'Oaxaca', 'Salina Cruz', 'America/Mexico_City', true),
('SYN-060', 'Concesionaria ficticia 060 — NO REAL', 'Oaxaca', 'Juchitán de Zaragoza', 'America/Mexico_City', true),
('SYN-061', 'Concesionaria ficticia 061 — NO REAL', 'Puebla', 'Puebla', 'America/Mexico_City', true),
('SYN-062', 'Concesionaria ficticia 062 — NO REAL', 'Puebla', 'Tehuacán', 'America/Mexico_City', true),
('SYN-063', 'Concesionaria ficticia 063 — NO REAL', 'Puebla', 'San Martín Texmelucan', 'America/Mexico_City', true),
('SYN-064', 'Concesionaria ficticia 064 — NO REAL', 'Querétaro', 'Santiago de Querétaro', 'America/Mexico_City', true),
('SYN-065', 'Concesionaria ficticia 065 — NO REAL', 'Querétaro', 'San Juan del Río', 'America/Mexico_City', true),
('SYN-066', 'Concesionaria ficticia 066 — NO REAL', 'Querétaro', 'El Marqués', 'America/Mexico_City', true),
('SYN-067', 'Concesionaria ficticia 067 — NO REAL', 'Quintana Roo', 'Chetumal', 'America/Cancun', true),
('SYN-068', 'Concesionaria ficticia 068 — NO REAL', 'Quintana Roo', 'Cancún', 'America/Cancun', true),
('SYN-069', 'Concesionaria ficticia 069 — NO REAL', 'Quintana Roo', 'Playa del Carmen', 'America/Cancun', true),
('SYN-070', 'Concesionaria ficticia 070 — NO REAL', 'San Luis Potosí', 'San Luis Potosí', 'America/Mexico_City', true),
('SYN-071', 'Concesionaria ficticia 071 — NO REAL', 'San Luis Potosí', 'Ciudad Valles', 'America/Mexico_City', true),
('SYN-072', 'Concesionaria ficticia 072 — NO REAL', 'San Luis Potosí', 'Matehuala', 'America/Mexico_City', true),
('SYN-073', 'Concesionaria ficticia 073 — NO REAL', 'Sinaloa', 'Culiacán', 'America/Mazatlan', true),
('SYN-074', 'Concesionaria ficticia 074 — NO REAL', 'Sinaloa', 'Mazatlán', 'America/Mazatlan', true),
('SYN-075', 'Concesionaria ficticia 075 — NO REAL', 'Sinaloa', 'Los Mochis', 'America/Mazatlan', true),
('SYN-076', 'Concesionaria ficticia 076 — NO REAL', 'Sonora', 'Hermosillo', 'America/Hermosillo', true),
('SYN-077', 'Concesionaria ficticia 077 — NO REAL', 'Sonora', 'Ciudad Obregón', 'America/Hermosillo', true),
('SYN-078', 'Concesionaria ficticia 078 — NO REAL', 'Sonora', 'Nogales', 'America/Hermosillo', true),
('SYN-079', 'Concesionaria ficticia 079 — NO REAL', 'Tabasco', 'Villahermosa', 'America/Mexico_City', true),
('SYN-080', 'Concesionaria ficticia 080 — NO REAL', 'Tabasco', 'Cárdenas', 'America/Mexico_City', true),
('SYN-081', 'Concesionaria ficticia 081 — NO REAL', 'Tabasco', 'Comalcalco', 'America/Mexico_City', true),
('SYN-082', 'Concesionaria ficticia 082 — NO REAL', 'Tamaulipas', 'Ciudad Victoria', 'America/Monterrey', true),
('SYN-083', 'Concesionaria ficticia 083 — NO REAL', 'Tamaulipas', 'Reynosa', 'America/Monterrey', true),
('SYN-084', 'Concesionaria ficticia 084 — NO REAL', 'Tamaulipas', 'Tampico', 'America/Monterrey', true),
('SYN-085', 'Concesionaria ficticia 085 — NO REAL', 'Tlaxcala', 'Tlaxcala', 'America/Mexico_City', true),
('SYN-086', 'Concesionaria ficticia 086 — NO REAL', 'Tlaxcala', 'Apizaco', 'America/Mexico_City', true),
('SYN-087', 'Concesionaria ficticia 087 — NO REAL', 'Tlaxcala', 'Huamantla', 'America/Mexico_City', true),
('SYN-088', 'Concesionaria ficticia 088 — NO REAL', 'Veracruz', 'Xalapa', 'America/Mexico_City', true),
('SYN-089', 'Concesionaria ficticia 089 — NO REAL', 'Veracruz', 'Veracruz', 'America/Mexico_City', true),
('SYN-090', 'Concesionaria ficticia 090 — NO REAL', 'Veracruz', 'Coatzacoalcos', 'America/Mexico_City', true),
('SYN-091', 'Concesionaria ficticia 091 — NO REAL', 'Yucatán', 'Mérida', 'America/Merida', true),
('SYN-092', 'Concesionaria ficticia 092 — NO REAL', 'Yucatán', 'Valladolid', 'America/Merida', true),
('SYN-093', 'Concesionaria ficticia 093 — NO REAL', 'Yucatán', 'Tizimín', 'America/Merida', true),
('SYN-094', 'Concesionaria ficticia 094 — NO REAL', 'Zacatecas', 'Zacatecas', 'America/Mexico_City', true),
('SYN-095', 'Concesionaria ficticia 095 — NO REAL', 'Zacatecas', 'Fresnillo', 'America/Mexico_City', true),
('SYN-096', 'Concesionaria ficticia 096 — NO REAL', 'Zacatecas', 'Guadalupe', 'America/Mexico_City', true)
ON CONFLICT (code) DO UPDATE SET name=EXCLUDED.name, state=EXCLUDED.state, city=EXCLUDED.city, timezone=EXCLUDED.timezone, is_active=true;

-- Evita duplicar horarios recurrentes al ejecutar nuevamente el seed.
CREATE UNIQUE INDEX IF NOT EXISTS uq_dealer_business_hours_dealer_weekday_valid_from
ON public.dealer_business_hours (dealer_id, weekday, valid_from);

-- Domingo cerrado; lunes-viernes 09:00-18:00; sábado 09:00-14:00.
INSERT INTO public.dealer_business_hours (dealer_id, weekday, opens_at, closes_at, is_closed, valid_from)
SELECT d.id, wd,
       CASE WHEN wd = 6 THEN TIME '09:00' ELSE TIME '09:00' END,
       CASE WHEN wd = 6 THEN TIME '14:00' ELSE TIME '18:00' END,
       wd = 0, CURRENT_DATE
FROM public.dealers d
CROSS JOIN generate_series(0,6) AS wd
WHERE d.code LIKE 'SYN-%'
ON CONFLICT (dealer_id, weekday, valid_from) DO UPDATE SET opens_at=EXCLUDED.opens_at, closes_at=EXCLUDED.closes_at, is_closed=EXCLUDED.is_closed;

-- Slots de una hora, capacidad uno, para los próximos 14 días.
-- Se generan para preventivo y correctivo; la zona horaria del distribuidor convierte el horario local a timestamptz.
WITH days AS (
  SELECT generate_series(CURRENT_DATE, CURRENT_DATE + 13, INTERVAL '1 day')::date AS service_date
), local_slots AS (
  SELECT d.id AS dealer_id, d.timezone, h.weekday, h.opens_at, h.closes_at,
         days.service_date,
         generate_series(
           days.service_date + h.opens_at,
           days.service_date + h.closes_at - INTERVAL '1 hour',
           INTERVAL '1 hour'
         ) AS local_start
  FROM public.dealers d
  JOIN public.dealer_business_hours h ON h.dealer_id = d.id
  JOIN days ON EXTRACT(DOW FROM days.service_date)::int = h.weekday
  WHERE d.code LIKE 'SYN-%' AND h.is_closed = false
), expanded AS (
  SELECT dealer_id, timezone, local_start,
         (local_start AT TIME ZONE timezone) AS starts_at,
         ((local_start + INTERVAL '1 hour') AT TIME ZONE timezone) AS ends_at
  FROM local_slots
)
INSERT INTO public.availability_slots (dealer_id, service_type, starts_at, ends_at, capacity, reserved_count, is_active)
SELECT e.dealer_id, service.service_type, e.starts_at, e.ends_at, 1, 0, true
FROM expanded e
CROSS JOIN (VALUES ('preventive'), ('corrective')) AS service(service_type)
WHERE NOT EXISTS (
  SELECT 1 FROM public.availability_slots a
  WHERE a.dealer_id=e.dealer_id AND a.service_type=service.service_type
    AND a.starts_at=e.starts_at AND a.ends_at=e.ends_at
);

-- Verificación esperada: 96 concesionarias sintéticas.
SELECT COUNT(*) AS concesionarias_sinteticas FROM public.dealers WHERE code LIKE 'SYN-%';
