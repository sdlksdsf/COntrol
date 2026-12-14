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
