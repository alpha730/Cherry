-- Cherry — 0001: tables. Paste into the Supabase SQL editor and run (then run 0002).
-- User-owned rows cascade from auth.users and from their parent rows.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- user-owned
create table if not exists public.profiles (
  id          uuid primary key references auth.users(id) on delete cascade,
  email       text,
  full_name   text,
  plan        text not null default 'free',
  created_at  timestamptz not null default now()
);

create table if not exists public.stores (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name         text not null,
  marketplace  text not null default 'amazon.in',
  created_at   timestamptz not null default now()
);

create table if not exists public.tracked_products (
  id                uuid primary key default gen_random_uuid(),
  user_id           uuid not null default auth.uid() references auth.users(id) on delete cascade,
  store_id          uuid references public.stores(id) on delete cascade,
  asin              text not null,
  domain            text not null default 'in',
  link              text not null,
  target_buyer      text,
  price_min         integer check (price_min is null or price_min >= 0),
  price_max         integer check (price_max is null or price_max >= 0),
  usp               text,
  competitor_links  text[] not null default '{}',
  query_language    text not null default 'mixed',
  created_at        timestamptz not null default now(),
  unique (user_id, asin, domain)
);

create table if not exists public.audits (
  id                  uuid primary key default gen_random_uuid(),
  user_id             uuid not null default auth.uid() references auth.users(id) on delete cascade,
  tracked_product_id  uuid not null references public.tracked_products(id) on delete cascade,
  status              text not null default 'running' check (status in ('running','done','failed')),
  snapshot            jsonb,          -- ProductSnapshot frozen at audit start
  checks              jsonb,          -- ListingChecks
  category            jsonb,          -- CategoryOutput (helper for persona queries; never shown as fact)
  credits_used        integer not null default 0,
  error               text,
  created_at          timestamptz not null default now(),
  finished_at         timestamptz
);

create table if not exists public.personas (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  audit_id    uuid not null references public.audits(id) on delete cascade,
  persona_id  text not null,
  split       text not null check (split in ('train','held_out')),
  data        jsonb not null,         -- Persona
  created_at  timestamptz not null default now(),
  unique (audit_id, persona_id)
);

create table if not exists public.agent_runs (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  audit_id     uuid not null references public.audits(id) on delete cascade,
  persona_id   text not null,
  phase        text not null default 'before' check (phase in ('before','after')),
  status       text not null default 'running' check (status in ('running','done','failed')),
  steps        jsonb not null default '[]'::jsonb,   -- AgentStep[]
  result       jsonb,                                -- AgentResult
  error        text,
  started_at   timestamptz not null default now(),
  finished_at  timestamptz,
  unique (audit_id, persona_id, phase)
);

create table if not exists public.real_ai_checks (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null default auth.uid() references auth.users(id) on delete cascade,
  audit_id      uuid not null references public.audits(id) on delete cascade,
  engine        text not null check (engine in ('chatgpt','ai_mode')),
  query         text not null,
  mentioned     boolean not null,
  match_method  text not null,
  matched_text  text,
  answer        text not null,
  api_call_id   bigint,
  created_at    timestamptz not null default now()
);

create table if not exists public.verdicts (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  audit_id    uuid not null unique references public.audits(id) on delete cascade,
  data        jsonb not null,   -- Verdict
  score       jsonb,            -- ScoreRates
  created_at  timestamptz not null default now()
);

create table if not exists public.fixes (
  id               uuid primary key default gen_random_uuid(),
  user_id          uuid not null default auth.uid() references auth.users(id) on delete cascade,
  audit_id         uuid not null references public.audits(id) on delete cascade,
  data             jsonb not null,  -- ListingFix
  projected_score  jsonb,           -- ScoreRates (projected = true)
  created_at       timestamptz not null default now()
);

create table if not exists public.watch_jobs (
  id                  uuid primary key default gen_random_uuid(),
  user_id             uuid not null default auth.uid() references auth.users(id) on delete cascade,
  tracked_product_id  uuid not null references public.tracked_products(id) on delete cascade,
  schedule            text not null default 'daily',
  enabled             boolean not null default true,
  last_run_at         timestamptz,
  next_run_at         timestamptz,
  created_at          timestamptz not null default now()
);

create table if not exists public.usage (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  period      date not null,
  audits      integer not null default 0,
  credits     integer not null default 0,
  unique (user_id, period)
);

-- ------------------------------------------------- backend-written, user-readable
create table if not exists public.api_calls (
  id          bigserial primary key,
  user_id     uuid references auth.users(id) on delete cascade,
  audit_id    uuid references public.audits(id) on delete cascade,
  api         text not null,
  params      jsonb not null,          -- secrets stripped before insert
  cache_key   text,
  cached      boolean not null default false,
  credits     integer not null default 0,
  latency_ms  integer,
  status      integer,
  error       text,
  created_at  timestamptz not null default now()
);
create index if not exists api_calls_audit_idx on public.api_calls(audit_id);
create index if not exists api_calls_user_idx on public.api_calls(user_id, created_at desc);

create table if not exists public.llm_calls (
  id          bigserial primary key,
  user_id     uuid references auth.users(id) on delete cascade,
  audit_id    uuid references public.audits(id) on delete cascade,
  job         text not null,
  provider    text not null,
  model       text not null,
  attempt     integer not null default 1,
  status      text not null,           -- ok | invalid | http_<code> | timeout | daily_limit | ...
  latency_ms  integer,
  tokens_in   integer,
  tokens_out  integer,
  prompt      jsonb,
  output      text,
  error       text,
  created_at  timestamptz not null default now()
);
create index if not exists llm_calls_audit_idx on public.llm_calls(audit_id);

-- --------------------------------------------------------- shared / backend-only
create table if not exists public.products (
  asin                 text not null,
  domain               text not null default 'in',
  snapshot             jsonb not null,   -- latest ProductSnapshot
  source_api_call_id   bigint references public.api_calls(id) on delete set null,
  fetched_at           timestamptz not null,
  primary key (asin, domain)
);

create table if not exists public.api_cache (
  cache_key   text primary key,          -- sha256(api + secret-free params)
  api         text not null,
  params      jsonb not null,            -- secrets stripped
  response    jsonb not null,            -- secrets redacted, data: URIs dropped
  created_at  timestamptz not null default now()
);
create index if not exists api_cache_created_idx on public.api_cache(created_at);

create table if not exists public.llm_quota_state (
  provider         text not null,
  model            text not null,
  exhausted_until  timestamptz not null,
  reason           text,
  updated_at       timestamptz not null default now(),
  primary key (provider, model)
);
