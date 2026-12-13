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
