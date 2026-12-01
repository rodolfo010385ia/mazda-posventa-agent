-- Migración 018 (aditiva): Columnas de modalidad, intervalos y precio estimado de referencia en public.services.
-- No modifica las migraciones congeladas 013–016 ni políticas RLS existentes.
-- Datos exclusivamente sintéticos / referenciales para prototipo académico.

alter table public.services
  add column if not exists service_modality text not null default 'standard'
    check (service_modality in ('standard', 'express', 'general')),
  add column if not exists interval_km integer
    check (interval_km is null or interval_km > 0),
  add column if not exists interval_months integer
    check (interval_months is null or interval_months > 0),
  add column if not exists estimated_price_mxn numeric(12,2)
    check (estimated_price_mxn is null or estimated_price_mxn >= 0),
  add column if not exists price_notes text;

comment on column public.services.service_modality is 'Modalidad operativa del servicio: standard, express (45 min) o general.';
comment on column public.services.interval_km is 'Kilometraje objetivo para mantenimiento preventivo (ej. 10000..120000).';
comment on column public.services.interval_months is 'Intervalo en meses para mantenimiento preventivo (ej. 12..144).';
comment on column public.services.estimated_price_mxn is 'Precio estimado de referencia en MXN (informativo, no vinculante).';
comment on column public.services.price_notes is 'Alcance y aclaraciones del precio de referencia (sin piezas de desgaste ni variación de IVA).';
