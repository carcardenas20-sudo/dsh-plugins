-- Cola del robot de tareas. Pega TODO esto en Supabase → SQL Editor → Run. Se puede correr varias veces sin dañar nada.

create table if not exists public.robot_tareas (
  id           uuid primary key default gen_random_uuid(),
  orden        bigint generated always as identity,
  flujo        text not null,
  datos        jsonb not null default '{}'::jsonb,
  estado       text not null default 'pendiente'
               check (estado in ('pendiente','en_proceso','hecha','saltada','error','atencion')),
  prioridad    int not null default 0,
  clave        text unique,                 -- evita repetidas: dos tareas con la misma clave = una sola
  intentos     int not null default 0,
  max_intentos int not null default 3,
  comprometida boolean not null default false,
  pase         uuid,
  robot        text,
  vence        timestamptz,
  proxima      timestamptz not null default now(),
  resultado    jsonb,
  error        text,
  codigo       text,
  creada       timestamptz not null default now(),
  actualizada  timestamptz not null default now()
);
create index if not exists robot_tareas_siguiente on public.robot_tareas (prioridad desc, orden) where estado = 'pendiente';
create index if not exists robot_tareas_vencidas on public.robot_tareas (vence) where estado = 'en_proceso';
create index if not exists robot_tareas_recientes on public.robot_tareas (actualizada desc);

-- Quién puede usar la cola. Solo los usuarios que agregues aquí.
create table if not exists public.robot_miembros (
  usuario uuid primary key references auth.users(id) on delete cascade
);

-- Nadie entra directo a las tablas: todo pasa por las funciones de abajo.
alter table public.robot_tareas enable row level security;
alter table public.robot_miembros enable row level security;
revoke all on public.robot_tareas, public.robot_miembros from anon, authenticated;

create or replace function public.robot_permitido() returns void
language plpgsql stable security definer set search_path = '' as $$
begin
  if not exists (select 1 from public.robot_miembros m where m.usuario = (select auth.uid())) then
    raise exception 'robot_sin_permiso' using errcode = '42501';
  end if;
end $$;

create or replace function public.robot_tomar(p_robot text, p_flujos text[], p_pase uuid, p_minutos numeric default 5)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare t public.robot_tareas;
begin
  perform public.robot_permitido();
  select * into t from public.robot_tareas where pase = p_pase and estado = 'en_proceso';
  if found then return to_jsonb(t) - 'orden'; end if;

  -- Tareas de un robot que dejó de responder.
  update public.robot_tareas set
    estado = case when comprometida then 'atencion' when intentos >= max_intentos then 'error' else 'pendiente' end,
    error  = case when comprometida then 'El robot se interrumpió después de guardar. Revisa si quedó hecha.'
                  else 'El robot se interrumpió a mitad.' end,
    codigo = 'interrumpida', actualizada = now()
  where id in (select id from public.robot_tareas where estado = 'en_proceso' and vence < now() for update skip locked);

  -- 'skip locked': dos robots a la vez nunca toman la misma.
  update public.robot_tareas set estado = 'en_proceso', robot = p_robot, pase = p_pase, intentos = intentos + 1, comprometida = false,
         vence = now() + p_minutos * interval '1 minute', actualizada = now()
  where id = (select id from public.robot_tareas
              where estado = 'pendiente' and proxima <= now() and flujo = any (p_flujos)
              order by prioridad desc, orden limit 1 for update skip locked)
  returning * into t;
  if not found then return null; end if;
  return to_jsonb(t) - 'orden';
end $$;

create or replace function public.robot_latido(p_id uuid, p_pase uuid, p_minutos numeric default 5)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  perform public.robot_permitido();
  update public.robot_tareas set vence = now() + p_minutos * interval '1 minute'
  where id = p_id and pase = p_pase and estado = 'en_proceso';
  return found;
end $$;

create or replace function public.robot_comprometer(p_id uuid, p_pase uuid)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  perform public.robot_permitido();
  update public.robot_tareas set comprometida = true, actualizada = now()
  where id = p_id and pase = p_pase and estado = 'en_proceso';
  return found;
end $$;

create or replace function public.robot_terminar(p_id uuid, p_pase uuid, p_estado text, p_resultado jsonb default null,
                                                 p_error text default null, p_codigo text default null)
returns text language plpgsql security definer set search_path = '' as $$
declare t public.robot_tareas; v_estado text := p_estado; v_proxima timestamptz;
begin
  perform public.robot_permitido();
  if p_estado not in ('hecha','saltada','error','atencion','reintentar') then raise exception 'estado no válido'; end if;
  select * into t from public.robot_tareas where id = p_id and pase = p_pase for update;
  if not found then return null; end if;
  if t.estado <> 'en_proceso' and not (t.estado in ('atencion','pendiente') and t.codigo is not distinct from 'interrumpida') then
    return t.estado;
  end if;
  v_proxima := t.proxima;
  if p_estado = 'reintentar' then
    v_estado := case when t.intentos >= t.max_intentos then 'error' else 'pendiente' end;
    v_proxima := now() + (array[30, 120, 600])[least(greatest(t.intentos, 1), 3)] * interval '1 second';
  end if;
  update public.robot_tareas set estado = v_estado, resultado = p_resultado, error = p_error, codigo = p_codigo, proxima = v_proxima,
         vence = null, actualizada = now(), comprometida = case when v_estado = 'pendiente' then false else comprometida end
  where id = p_id;
  return v_estado;
end $$;

create or replace function public.robot_agregar(p_tareas jsonb)
returns int language plpgsql security definer set search_path = '' as $$
declare n int;
begin
  perform public.robot_permitido();
  insert into public.robot_tareas (flujo, datos, prioridad, clave, max_intentos)
  select t->>'flujo', coalesce(nullif(t->'datos', 'null'::jsonb), '{}'::jsonb), coalesce((t->>'prioridad')::int, 0),
         nullif(t->>'clave', ''), coalesce((t->>'max_intentos')::int, 3)
  from jsonb_array_elements(p_tareas) with ordinality as x(t, i) order by i
  on conflict (clave) do nothing;
  get diagnostics n = row_count;
  return n;
end $$;

create or replace function public.robot_listar(p_estado text default null, p_buscar text default null, p_limite int default 200)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  perform public.robot_permitido();
  return (select coalesce(jsonb_agg(to_jsonb(x) - 'orden' order by x.actualizada desc, x.orden), '[]'::jsonb) from (
    select * from public.robot_tareas t
    where (p_estado is null or t.estado = p_estado)
      and (p_buscar is null or strpos(lower(t.datos::text || ' ' || t.flujo || ' ' || coalesce(t.error, '')), lower(p_buscar)) > 0)
    order by t.actualizada desc, t.orden limit least(p_limite, 1000)) x);
end $$;

create or replace function public.robot_contar()
returns jsonb language plpgsql stable security definer set search_path = '' as $$
begin
  perform public.robot_permitido();
  return (select coalesce(jsonb_object_agg(estado, n), '{}'::jsonb)
          from (select estado, count(*) n from public.robot_tareas group by estado) x);
end $$;

create or replace function public.robot_cambiar(p_id uuid, p_accion text)
returns boolean language plpgsql security definer set search_path = '' as $$
declare v text := case p_accion when 'reintentar' then 'pendiente' when 'hecha' then 'hecha' when 'descartar' then 'saltada' end;
begin
  perform public.robot_permitido();
  if v is null then raise exception 'acción no válida'; end if;
  update public.robot_tareas set estado = v, intentos = case when v = 'pendiente' then 0 else intentos end, comprometida = false,
         proxima = now(), pase = null, codigo = 'a_mano', error = case when v = 'pendiente' then null else error end, actualizada = now()
  where id = p_id and estado not in ('en_proceso', v);
  return found;
end $$;

revoke execute on function public.robot_permitido(), public.robot_tomar(text, text[], uuid, numeric), public.robot_latido(uuid, uuid, numeric),
  public.robot_comprometer(uuid, uuid), public.robot_terminar(uuid, uuid, text, jsonb, text, text), public.robot_agregar(jsonb),
  public.robot_listar(text, text, int), public.robot_contar(), public.robot_cambiar(uuid, text) from public, anon;
grant execute on function public.robot_tomar(text, text[], uuid, numeric), public.robot_latido(uuid, uuid, numeric),
  public.robot_comprometer(uuid, uuid), public.robot_terminar(uuid, uuid, text, jsonb, text, text), public.robot_agregar(jsonb),
  public.robot_listar(text, text, int), public.robot_contar(), public.robot_cambiar(uuid, text) to authenticated;

notify pgrst, 'reload schema';
