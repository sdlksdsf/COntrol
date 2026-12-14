-- PC Control Relay Schema for Supabase
-- Run this once in Supabase Dashboard -> SQL Editor

create table if not exists public.pc_commands (
  id uuid primary key default gen_random_uuid(),
  device_id text not null default 'my-pc',
  action text not null,
  params jsonb not null default '{}'::jsonb,
  status text not null default 'pending' check (status in ('pending', 'running', 'done', 'error')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.pc_results (
  id uuid primary key default gen_random_uuid(),
  command_id uuid not null references public.pc_commands(id) on delete cascade,
  device_id text not null,
  ok boolean not null default true,
  result jsonb not null default '{}'::jsonb,
  screenshot_b64 text,
  error text,
  duration_ms integer,
  created_at timestamptz not null default now()
);

create index if not exists idx_pc_commands_device_status
  on public.pc_commands (device_id, status, created_at);

create index if not exists idx_pc_results_command_id
  on public.pc_results (command_id);

-- Lock down public anon access (daemon uses service_role key)
alter table public.pc_commands enable row level security;
alter table public.pc_results enable row level security;

-- Fast relay functions: identical to fast_relay.sql for new installations.
-- Optional fast relay functions. Non-destructive and backwards compatible with
-- the legacy relay; deploy before running the updated Windows relay.
-- Restrict execution to service_role. Both functions run with invoker rights.
create or replace function public.pc_claim_next_v1(p_device_id text)
returns setof public.pc_commands
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
begin
  return query
  update public.pc_commands as command
  set status = 'running', updated_at = clock_timestamp()
  where command.id = (
    select pending.id from public.pc_commands as pending
    where pending.device_id = p_device_id and pending.status = 'pending'
    order by pending.created_at, pending.id
    for update skip locked
    limit 1
  )
  returning command.*;
end;
$$;

create or replace function public.pc_complete_v1(
  p_command_id uuid, p_device_id text, p_ok boolean, p_result jsonb,
  p_screenshot_b64 text, p_error text, p_duration_ms integer
)
returns boolean
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  current_status text;
begin
  -- The row lock serializes retries and makes the result insertion idempotent.
  select command.status into current_status
  from public.pc_commands as command
  where command.id = p_command_id and command.device_id = p_device_id
  for update;
  if not found then
    raise exception 'Unknown command or device';
  end if;
  if current_status in ('done', 'error') then
    if exists (select 1 from public.pc_results where command_id = p_command_id) then
      return true;
    end if;
    raise exception 'Completed command has no result';
  end if;
  if current_status <> 'running' then
    raise exception 'Command is not running';
  end if;
  insert into public.pc_results(command_id, device_id, ok, result, screenshot_b64, error, duration_ms)
  values (p_command_id, p_device_id, p_ok, coalesce(p_result, '{}'::jsonb), p_screenshot_b64, p_error, p_duration_ms);
  update public.pc_commands
  set status = case when p_ok then 'done' else 'error' end, updated_at = clock_timestamp()
  where id = p_command_id;
  return true;
end;
$$;

revoke all on function public.pc_claim_next_v1(text) from public, anon, authenticated;
revoke all on function public.pc_complete_v1(uuid, text, boolean, jsonb, text, text, integer) from public, anon, authenticated;
grant execute on function public.pc_claim_next_v1(text) to service_role;
grant execute on function public.pc_complete_v1(uuid, text, boolean, jsonb, text, text, integer) to service_role;
