-- Prueba DEV reversible. Ejecutar con psql -v ON_ERROR_STOP=1; no envía correos.
-- Todas las fixtures y efectos del job quedan deshechos por ROLLBACK.
begin;
set local lock_timeout = '2s';
set local statement_timeout = '15s';

do $$
declare
  v_dealer uuid;
  v_service uuid;
  v_slot uuid := gen_random_uuid();
  v_request uuid;
  v_hold uuid;
  v_key text := 'qa-expiry-' || gen_random_uuid()::text;
  v_hash text := md5(gen_random_uuid()::text);
  v_reply jsonb;
  v_rejected boolean := false;
begin
  select d.id, s.id into strict v_dealer, v_service
  from public.dealers d
  join public.dealer_services ds on ds.dealer_id = d.id and ds.is_active
  join public.services s on s.id = ds.service_id and s.is_active and s.service_category = 'preventive'
  where d.code = 'SYN-064' and d.is_active
  order by s.code limit 1;

  insert into public.availability_slots (id,dealer_id,service_id,service_type,starts_at,ends_at,capacity)
  values (v_slot,v_dealer,v_service,'preventive',date_trunc('day',now())+interval '7 days 18 hours 17 minutes',
          date_trunc('day',now())+interval '7 days 19 hours 17 minutes',1);
  v_reply := public.create_draft_service_request(jsonb_build_object(
    'idempotency_key',v_key,'dealer_code','SYN-064','dealer_id',v_dealer,'service_id',v_service,
    'channel','web','privacy_notice_accepted',true,'privacy_notice_version','v2.5-syn',
    'customer',jsonb_build_object('first_name','Prueba','last_name','Expiracion','phone','+12025550999','email','expiry@example.invalid'),
    'vehicle',jsonb_build_object('model','Mazda 3','model_year',2021,'odometer_km',50000,'vin_demo','SYNEXP'||upper(substr(v_hash,1,11)))
  ));
  v_request := (v_reply->>'request_id')::uuid;
  v_hold := public.create_slot_hold(v_slot,'api',v_key,v_service,v_request,60);
  if (select held_count from public.availability_slots where id=v_slot) <> 1 then
    raise exception 'La fixture no consumió un cupo';
  end if;
  -- Solo se cambian fechas de esta fixture aleatoria, nunca las de la corrida real.
  update public.slot_holds set created_at=now()-interval '2 hours',expires_at=now()-interval '1 minute' where id=v_hold;
  insert into public.customer_email_confirmations(request_id,hold_id,dealer_id,email_to,token_hash,expires_at)
  values(v_request,v_hold,v_dealer,'expiry@example.invalid',v_hash,now()-interval '1 minute');
  begin
    perform public.confirm_preventive_appointment_by_token(v_hash,v_key);
  exception when sqlstate 'P0001' then
    if position('expir' in lower(sqlerrm))=0 then raise; end if;
    v_rejected := true;
  end;
  if not v_rejected then raise exception 'El token vencido fue aceptado'; end if;
  if exists(select 1 from public.appointments where request_id=v_request) then
    raise exception 'El token vencido creó una cita';
  end if;
  perform public.expire_stale_slot_holds();
  if (select status from public.slot_holds where id=v_hold) <> 'expired' then
    raise exception 'El job no expiró el hold';
  end if;
  if (select held_count+reserved_count from public.availability_slots where id=v_slot) <> 0 then
    raise exception 'No se liberó la capacidad';
  end if;
  if exists(select 1 from public.booking_continuation_outbox where request_id=v_request) then
    raise exception 'Expiración encoló confirmación';
  end if;
  raise notice 'OK: token vencido rechazado; job libera capacidad; cero citas/outbox. Fixture reversible.';
end;
$$;
rollback;
