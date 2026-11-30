-- Cherry — 0003: Phase 4 (watchdog, history, usage). Run after 0001 and 0002.

-- what kind of run produced an audit row (manual audit, daily watchdog check, weekly full audit)
alter table public.audits
  add column if not exists kind text not null default 'manual'
    check (kind in ('manual', 'watchdog_daily', 'watchdog_weekly'));
create index if not exists audits_tracked_created_idx on public.audits(tracked_product_id, created_at desc);

-- watchdog settings + last observed values (for change alerts)
alter table public.watch_jobs
  add column if not exists cadence          text not null default 'daily' check (cadence in ('daily', 'weekly', 'both')),
  add column if not exists alert_email      text,
  add column if not exists daily_credit_cap integer not null default 120 check (daily_credit_cap > 0),
  add column if not exists last_status      text,
  add column if not exists last_values      jsonb,
  add column if not exists last_weekly_at   timestamptz;
create unique index if not exists watch_jobs_product_uidx on public.watch_jobs(tracked_product_id);

-- usage: one row per user per month (period = first day of the month); backend-written
alter table public.usage
  add column if not exists watchdog_runs integer not null default 0;

-- alerts sent (what changed, to whom, Resend message id)
create table if not exists public.alerts (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  tracked_product_id uuid not null references public.tracked_products(id) on delete cascade,
  audit_id     uuid references public.audits(id) on delete cascade,
  kind         text not null,          -- real_ai_change | price_crossed_median | score_moved
  message      text not null,
  email        text,
  provider_id  text,                   -- Resend email id
  status       text not null,          -- sent | failed | skipped
  error        text,
  created_at   timestamptz not null default now()
);
alter table public.alerts enable row level security;
grant select on public.alerts to authenticated;
grant all on public.alerts to service_role;
drop policy if exists alerts_read_own on public.alerts;
create policy alerts_read_own on public.alerts for select to authenticated using (user_id = (select auth.uid()));
