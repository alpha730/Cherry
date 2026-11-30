-- Cherry — 0004: Amazon listing guidelines for the Fix step (RAG). Run after 0001–0003.
-- Chunks of public, official Amazon pages, fetched ONLY through Scrapingdog (app/guidelines/ingest.py).
-- Retrieval is Postgres full-text search (tsvector + ts_rank): no LLM tokens, no embeddings.

create table if not exists public.guideline_chunks (
  id           text primary key,                 -- stable, citable: "<REGION>-<source key>-<nn>", e.g. IN-aa-start-04
  region       text not null check (region in ('IN', 'US')),
  source_key   text not null,                    -- config.guideline_sources[].key
  source_url   text not null,
  source_title text,
  heading      text not null,                    -- section heading path the chunk sits under
  body         text not null,
  tokens       integer not null,                 -- approximate token count of heading + body
  fetched_at   timestamptz not null,             -- when Scrapingdog fetched the page
  api_call_id  bigint,                           -- public.api_calls row of that fetch (null when served from cache)
  tsv          tsvector generated always as (
                 setweight(to_tsvector('english', coalesce(heading, '')), 'A') ||
                 setweight(to_tsvector('english', body), 'B')) stored,
  created_at   timestamptz not null default now()
);
create index if not exists guideline_chunks_tsv_idx on public.guideline_chunks using gin (tsv);
create index if not exists guideline_chunks_source_idx on public.guideline_chunks (source_key, fetched_at desc);

-- Backend only. Client roles get nothing; the service role reads (RLS) and the ingest job writes.
alter table public.guideline_chunks enable row level security;
revoke all on public.guideline_chunks from anon, authenticated;
grant select, insert, update, delete on public.guideline_chunks to service_role;
drop policy if exists guideline_chunks_service_read on public.guideline_chunks;
create policy guideline_chunks_service_read on public.guideline_chunks for select to service_role using (true);

-- Ranked search. q is an OR-query of plain words built by the backend ("title | bullet | kettle ...").
-- India rules rank above US rules at equal relevance (the spec: prefer IN; US only as a note).
create or replace function public.search_guidelines(q text, k integer default 5)
returns table (id text, region text, source_key text, source_url text, source_title text, heading text, body text,
               fetched_at timestamptz, rank real)
language sql stable security invoker set search_path = public as $$
  select c.id, c.region, c.source_key, c.source_url, c.source_title, c.heading, c.body, c.fetched_at,
         (ts_rank(c.tsv, query) * case when c.region = 'IN' then 1.25 else 1.0 end)::real as rank
  from public.guideline_chunks c, to_tsquery('english', q) query
  where c.tsv @@ query
  order by rank desc, c.id
  limit greatest(1, least(k, 20));
$$;
revoke all on function public.search_guidelines(text, integer) from public, anon, authenticated;
grant execute on function public.search_guidelines(text, integer) to service_role;
