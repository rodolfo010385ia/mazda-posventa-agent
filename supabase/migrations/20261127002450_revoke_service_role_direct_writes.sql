-- Migración 024.5: restituir el invariante P0 «sin DML directo de service_role en tablas críticas».
-- Motivo: la migración 017 (20261124001700) concedió select/insert/update/delete sobre todas las
-- tablas de public a service_role para Supabase Cloud. Eso permite crear citas o cambiar estados
-- sin pasar por las RPC de aprobación humana, holds y outbox, y rompe las aserciones P0 de
-- supabase/tests/database/approval_confirmation_v2.test.sql (63–73 y P1 80).
-- Alcance: retira escritura directa de service_role solo en las 10 tablas que protegen las pruebas
-- (confirmación, agenda, identidad y aviso de privacidad). Conserva select y los privilegios de secuencias; las RPC SECURITY DEFINER siguen operando con su propietario.
-- Verificado antes de aplicarla: FastAPI y los workflows n8n no escriben por REST en estas tablas
-- (n8n solo lee customers; la API escribe directo únicamente en customer_email_confirmations).
-- Orden: timestamp anterior a 20261130002500 para que TEST/PROD apliquen la secuencia en orden.

do $pre$
begin
  if not exists (select 1 from pg_roles where rolname = 'service_role') then
    raise exception 'Precondición: no existe el rol service_role';
  end if;
end;
$pre$;

revoke insert, update, delete, truncate, trigger, references on table
  public.appointments,
  public.service_requests,
  public.approval_events,
  public.booking_continuation_outbox,
  public.slot_holds,
  public.availability_slots,
  public.customers,
  public.vehicles,
  public.vehicle_customer_relationships,
  public.privacy_notice_versions
from service_role;

do $post$
declare
  v_leftover text;
begin
  select string_agg(table_name || ':' || privilege_type, ', ')
    into v_leftover
  from information_schema.role_table_grants
  where table_schema = 'public'
    and grantee = 'service_role'
    and privilege_type in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'TRIGGER', 'REFERENCES')
    and table_name in ('appointments', 'service_requests', 'approval_events',
                       'booking_continuation_outbox', 'slot_holds', 'availability_slots',
                       'customers', 'vehicles', 'vehicle_customer_relationships',
                       'privacy_notice_versions');
  if v_leftover is not null then
    raise exception 'Postcondición: service_role conserva DML directo en %', v_leftover;
  end if;
  if not has_table_privilege('service_role', 'public.service_requests', 'SELECT')
     or not has_table_privilege('service_role', 'public.customers', 'SELECT') then
    raise exception 'Postcondición: service_role perdió SELECT de lectura operativa';
  end if;
  if not has_table_privilege('service_role', 'public.customer_email_confirmations', 'INSERT') then
    raise exception 'Postcondición: se afectó la escritura legítima de customer_email_confirmations';
  end if;
end;
$post$;
