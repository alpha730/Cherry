# Phase 0 — Foundations (Hours 0–1)

> Read `00-PROJECT-CONTEXT.md` first. Follow every rule in its section 2.

## Goal
A user can sign up, and the backend can fetch one real Amazon.in product through Scrapingdog and save it. Every later phase builds on what is set up here.

## Backend tasks
1. **Repo and config**
   - Create the `backend/` layout from context section 4.
   - Config loaded from environment variables: `SCRAPINGDOG_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, model IDs, LLM routes, LLM rate limits (RPM/TPM/RPD), score weights, concurrency limits.
   - Provide `.env.example` with every key name and no values.
2. **Pydantic schemas**
   - Define every object in context section 7 in `app/schemas/`. These are the contract for the frontend.
   - Export the schemas as JSON Schema / OpenAPI so the frontend can generate TypeScript types.
3. **Supabase**
   - Create all tables from context section 8 with sensible types, foreign keys and `ON DELETE CASCADE` from user-owned rows.
   - Enable row-level security on every user table: users can read/write only rows where `user_id = auth.uid()`.
   - `products` and `api_cache`: readable by authenticated users, writable only by the service role.
   - Trigger: create a `profiles` row when a new auth user signs up.
4. **Scrapingdog client (`app/scrapingdog/`)** — the only module allowed to touch web data.
   - One async client with methods for: Amazon Product, Amazon Search, Google Shopping, Google AI Mode, ChatGPT, Web Scraping (short-link resolve only).
   - Default `domain=in`, `country=in` where supported.
   - Concurrency cap (config), 2 retries with exponential backoff on 429 / timeout, then raise a typed error.
   - Cache: check `api_cache` by hash of endpoint + params; reuse if younger than 24 h.
   - Log every call to `api_calls` (api, credits, latency_ms, status, audit_id, user_id).
   - Credit cost table in config, matching context section 5.
5. **LLM wrapper (`app/llm/`)**
   - One function per "job" (e.g. `run_structured(job_name, messages, schema)`), routed by config to primary → fallback provider.
   - Supports: OpenAI-compatible provider (Groq) and Gemini.
   - Per-provider token-bucket rate limiter (RPM/TPM/RPD from config); calls queue instead of hitting 429.
   - Structured output: use provider strict JSON schema where supported; otherwise tool calling; always validate with Pydantic; on failure send one repair retry with the validation error; then fall back to the next provider.
   - On 429 switch provider immediately.
   - Log prompt, output, provider, latency per call.
6. **Health endpoints**
   - `GET /health` → ok.
   - `GET /health/scrapingdog?asin=<ASIN>` → fetches the product whose ASIN is passed in and returns its title. No ASIN is stored in code. This is the phase gate test.
7. **Live API contract check (`backend/scripts/verify_apis.py`)** — run it first, before writing the pipeline:
   - Calls each Scrapingdog API once for real (Amazon Product, Amazon Search, Google Shopping, Google AI Mode, ChatGPT, Web Scraping) with a query/ASIN passed on the command line.
   - Prints which fields actually exist in each response (e.g. `organic_position`, `sponsored`, `is_amazon_choice`, `customer_reviews`, `text_blocks`, `references`).
   - Calls each LLM provider (Groq, Gemini) once with a tiny structured-output request and reports success, model ID and rate-limit headers. Lists Groq models and probes each for its rate-limit headers; lists Gemini Flash models that support generateContent.
   - **Adjust the Pydantic schemas to the real field names it reports.** Field names in these specs come from Scrapingdog's docs and must be confirmed against live responses.
   - The script stores nothing and is never used by the app.

## Frontend tasks
1. Next.js App Router + TypeScript + Tailwind + shadcn/ui.
2. Design tokens: colours, type scale, spacing, radius. Clean, premium, light theme first.
3. Supabase Auth: sign up and login with email + Google. Protected routes redirect to login.
4. App shell: sidebar with **Products**, **Audits**, **History**; top bar with user menu and logout.
5. API client in `lib/` that attaches the Supabase session token to backend calls.
6. TypeScript types generated from the backend schemas (no hand-written duplicates).
7. Placeholder pages for each sidebar item showing a real "nothing here yet" empty state (no fake rows).

## Out of scope
Agents, scoring, fixer, watchdog, landing page.

## Acceptance checks
- [ ] A new user signs up with email and with Google; a `profiles` row appears.
- [ ] User A cannot read User B's rows (test RLS with two accounts).
- [ ] `GET /health/scrapingdog?asin=…` returns the real product title for any ASIN passed in.
- [ ] `verify_apis.py` passes for all 6 Scrapingdog APIs and both LLM providers; schemas match the real field names.
- [ ] The call appears in `api_calls` with credits = 1; a second call within 24 h is served from `api_cache`.
- [ ] One LLM call through the wrapper returns a validated Pydantic object; forcing the primary to fail uses the fallback.
- [ ] No secret appears in the frontend bundle.
- [ ] `grep` for direct HTTP calls to amazon/flipkart/google domains outside `app/scrapingdog/` finds nothing.

## Handoff to Phase 1
Schemas, Scrapingdog client, LLM wrapper, DB tables and auth are stable. Document any schema change in `docs/CHANGELOG.md`.
