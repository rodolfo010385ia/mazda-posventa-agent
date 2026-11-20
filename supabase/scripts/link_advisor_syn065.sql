-- Script manual (NO es migración) para vincular un usuario real de Supabase Auth
-- a la concesionaria sintética SYN-065.
--
-- Instrucciones:
-- 1. Crear primero el usuario (ej. asesor.demo2@example.com) en Supabase Dashboard
--    -> Authentication -> Users -> Add user.
-- 2. Copiar el UUID real generado en auth.users.
-- 3. Reemplazar '00000000-0000-0000-0000-000000000000' en el bloque DO y en el SELECT final
--    por ese UUID real.
-- 4. Ejecutar este script en Supabase SQL Editor.

do $$
declare
  v_user_id uuid := '00000000-0000-0000-0000-000000000000';
  v_dealer_id uuid;
  v_user_email text;
  v_existing_dealer_code text;
begin
  if v_user_id = '00000000-0000-0000-0000-000000000000'::uuid then
    raise exception 'Reemplaza el UUID placeholder por el UUID real de auth.users antes de ejecutar.';
  end if;

  -- Validar que el usuario existe en auth.users.
  select email
  into v_user_email
  from auth.users
  where id = v_user_id;

  if not found then
    raise exception 'No existe ningún usuario en auth.users con id %.', v_user_id;
  end if;

  -- Validar que la concesionaria SYN-065 existe y está activa.
  select id
  into v_dealer_id
  from public.dealers
  where code = 'SYN-065'
    and is_active = true;

  if not found then
    raise exception 'La concesionaria SYN-065 no existe o no está activa en public.dealers.';
  end if;

  -- Evitar duplicados si el usuario ya tiene un perfil en advisor_profiles.
  select d.code
  into v_existing_dealer_code
  from public.advisor_profiles as ap
  left join public.dealers as d on d.id = ap.dealer_id
  where ap.user_id = v_user_id;

  if found then
    raise notice 'El usuario % (%) ya tiene perfil en advisor_profiles vinculado a la concesionaria %; no se insertó duplicado.',
      v_user_id, v_user_email, coalesce(v_existing_dealer_code, 'SIN_DEALER');
    return;
  end if;

  insert into public.advisor_profiles (
    user_id,
    dealer_id,
    role,
    display_name,
    is_active
  )
  values (
    v_user_id,
    v_dealer_id,
    'advisor',
    'Asesor Demo 2 (SYN-065)',
    true
  );

  raise notice 'Perfil creado: usuario % (%) vinculado a SYN-065.', v_user_id, v_user_email;
end;
$$;

-- Verificación del vínculo resultante (reemplazar el mismo UUID real):
select
  ap.user_id,
  u.email,
  ap.display_name,
  ap.role,
  ap.is_active as profile_active,
  d.code as dealer_code,
  d.name as dealer_name,
  d.is_active as dealer_active,
  ap.created_at
from public.advisor_profiles as ap
join auth.users as u on u.id = ap.user_id
join public.dealers as d on d.id = ap.dealer_id
where ap.user_id = '00000000-0000-0000-0000-000000000000'::uuid;
