-- Cherry — 0002: grants, row-level security, signup trigger. Run after 0001.

-- ------------------------------------------------------------------ grants
grant usage on schema public to anon, authenticated, service_role;

-- Start from nothing for client roles, then grant explicitly.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;

-- User-owned tables: full CRUD for signed-in users (RLS limits them to their own rows).
grant select, insert, update, delete on
  public.profiles, public.stores, public.tracked_products, public.audits, public.personas,
  public.agent_runs, public.real_ai_checks, public.verdicts, public.fixes, public.watch_jobs
to authenticated;

-- Backend-written, user-readable.
grant select on public.api_calls, public.llm_calls, public.usage to authenticated;

-- Shared read-only data.
grant select on public.products, public.api_cache to authenticated;

-- public.llm_quota_state: no grant to anon/authenticated (backend only).

-- Backend (service role bypasses RLS).
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;

-- ------------------------------------------------------------- RLS on all
alter table public.profiles          enable row level security;
alter table public.stores            enable row level security;
alter table public.tracked_products  enable row level security;
alter table public.audits            enable row level security;
alter table public.personas          enable row level security;
alter table public.agent_runs        enable row level security;
alter table public.real_ai_checks    enable row level security;
alter table public.verdicts          enable row level security;
alter table public.fixes             enable row level security;
alter table public.watch_jobs        enable row level security;
alter table public.usage             enable row level security;
alter table public.api_calls         enable row level security;
alter table public.llm_calls         enable row level security;
alter table public.products          enable row level security;
alter table public.api_cache         enable row level security;
alter table public.llm_quota_state   enable row level security;

-- profiles: keyed by id
drop policy if exists profiles_own on public.profiles;
create policy profiles_own on public.profiles
  for all to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

-- user tables: user_id = auth.uid() for every operation
do $$
declare t text;
begin
  foreach t in array array['stores','tracked_products','audits','personas','agent_runs',
                           'real_ai_checks','verdicts','fixes','watch_jobs']
  loop
    execute format('drop policy if exists %I on public.%I', t || '_own', t);
    execute format(
      'create policy %I on public.%I for all to authenticated
         using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()))',
      t || '_own', t);
  end loop;

  foreach t in array array['api_calls','llm_calls','usage']
  loop
    execute format('drop policy if exists %I on public.%I', t || '_read_own', t);
    execute format(
      'create policy %I on public.%I for select to authenticated
         using (user_id = (select auth.uid()))',
      t || '_read_own', t);
  end loop;
end $$;

-- products / api_cache: readable by any signed-in user; no write policy (service role only)
drop policy if exists products_read on public.products;
create policy products_read on public.products for select to authenticated using (true);
drop policy if exists api_cache_read on public.api_cache;
create policy api_cache_read on public.api_cache for select to authenticated using (true);

-- llm_quota_state: RLS on, no policies -> invisible to anon/authenticated.

-- --------------------------------------------------- profile on signup
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, email, full_name)
  values (new.id, new.email, new.raw_user_meta_data ->> 'full_name')
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
