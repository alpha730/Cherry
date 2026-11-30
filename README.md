# Cherry

**Will AI shopping agents pick your Amazon.in product?** Cherry sends 8 AI buyers to shop your category on live
marketplace data, asks Google AI Mode what it recommends, shows exactly why your product loses, and rewrites your
listing with every claim checked against your own product data.

**For:** Indian online sellers (small and mid-size brands on Amazon.in) who are losing visibility as buyers start
asking AI assistants what to buy. Built for the Scrapingdog "Build With Web Data" hackathon.

## Ground rules this build follows

1. Real data only. No mock, sample, seed or fallback data anywhere.
2. Scrapingdog is the only source of web data. Every web request goes through `backend/app/scrapingdog/`
   (a test fails the build if any other module makes HTTP calls to the web).
3. Free-tier LLMs only (Gemini, Groq; OpenRouter `:free` models as an emergency fallback, with a hard guard
   that refuses any non-free model).
4. Secrets never reach logs, the API call log or cache keys (tested).

## Architecture

```mermaid
flowchart TB
  UI["Next.js dashboard<br/>live agent cards · score · real-AI answers · fix diff · history"]
  subgraph BE["FastAPI backend (one worker)"]
    direction LR
    ING["Ingest<br/>1 product call"] --> PER["Personas<br/>8 buyers"] --> SHOP["Shop<br/>8 LangGraph buyers"] --> VER["Verdict<br/>evidence rows + score"] --> FIX["Fixer<br/>rewrite · verify · re-run"]
    PER --> RAI["Real AI<br/>Google AI Mode · ChatGPT"]
    RAI --> VER
    SD["Scrapingdog client<br/>24 h cache · retries · credit log · redaction"]
    WD["Watchdog (APScheduler)<br/>daily real-AI checks · weekly audits · alerts"]
  end
  UI -- "REST + live events (SSE)" --> BE
  SD --> SDA["Scrapingdog APIs"]
  BE --> LLM["Free LLM APIs<br/>Gemini · Groq · OpenRouter :free"]
  BE --> DB["Supabase<br/>auth · audits · traces · API cache · usage"]
  WD --> MAIL["Resend<br/>alert email"]
```

**Data flow of one audit**

1. **Ingest:** the seller pastes an Amazon.in link; Cherry fetches the live listing (Amazon Product API).
2. **Personas:** an LLM writes 8 realistic Indian buyers (budget, priorities, one search query each), validated by code.
3. **Shop:** each buyer is a LangGraph agent: search Amazon (Amazon Search API), widen if needed, shortlist,
   inspect the top products (Amazon Product API), decide, and compare its pick head-to-head with the seller's product.
   Every quote an agent uses is checked against the real data; agents that misquote are asked again.
4. **Market:** one shared Google Shopping call per audit gives the cross-store price range for the category.
5. **Real AI:** 4 buyer queries (2 of them held out from the fixer) go to Google AI Mode and ChatGPT; code (and an LLM
   only for ambiguous cases) decides whether the seller's product is named.
6. **Verdict:** code builds an evidence table (price, rating, reviews, specs, title, images, badges, discovery) and marks
   only the rows where the seller is behind. The LLM writes reasons that must cite those rows, use their numbers and
   units, and avoid vague words; failures are re-asked once, then dropped.
7. **Fix:** the fixer rewrites title, bullets, missing attributes and search terms. A claim verifier removes anything
   not supported by the seller's own data (removed claims become yes/no questions for the seller). Banned words
   (superlatives, health and safety claims, competitor brands) are blocked by code. The same buyers then re-run on
   the fixed listing **and** on the unchanged listing (control), 3 votes each, so the headline is "fixed vs control",
   held-out buyers first.
8. **Watchdog:** daily re-checks of the product and real-AI mentions, weekly full audits with the same frozen
   personas, and email alerts when the score, mentions or price position change.

## Scrapingdog APIs used

| API | Why | Credits per call |
|---|---|---|
| Amazon Product | The seller's live listing and every product a buyer inspects | 1 |
| Amazon Search | What each buyer actually sees when they search | 1 |
| Google Shopping | Cross-store price range for the category (one shared call per audit) | 10 |
| Google AI Mode | What a real AI assistant recommends for the buyer's query | 10 |
| ChatGPT | Same question to ChatGPT (one probe per audit; skipped when it returns nothing) | 10 |
| Account | Remaining plan credits (`scripts/credits.py`) | 0 |

Every call is logged (`api_calls`) with credits, latency and cache status, shown live as a credit meter and as an
API trail on every audit. Responses are cached for 24 h; the watchdog bypasses the cache so it always sees today's listing.

## Free LLM stack and fallback routing

Each job has an ordered route of free models (see `llm_routes` in `backend/app/core/config.py`):

| Job | First choice | Fallbacks |
|---|---|---|
| Buyer agents 1–2 | Gemini 3.5 Flash Lite | Gemini 3.1 Flash Lite → Gemma 4 31B → Groq gpt-oss-120b |
| Buyer agent 3 | Gemini 3.5 Flash Lite | Gemma 4 31B → Gemini 3.1 Flash Lite → Groq gpt-oss-120b |
| Buyer agents 4–6 | Gemini 3.1 Flash Lite | Gemma 4 31B → Gemini 3.5 Flash Lite → Groq gpt-oss-120b |
| Buyer agent 7 | Groq gpt-oss-120b | Gemma 4 31B → Gemini 3.1 / 3.5 Flash Lite |
| Buyer agent 8 | Groq Qwen 3.8 27B | Gemma 4 31B → Gemini 3.1 / 3.5 Flash Lite |
| Personas | Gemini 3.6 Flash | Gemma 4 31B → Gemini 3.1 / 3.5 Flash Lite → Groq gpt-oss-120b |
| Verdict / fixer | Gemini 3.8 Flash / 4 Hydrogen | Gemini Flash Lite → Gemma 4 31B |
| Claim verifier, mention check | Groq gpt-oss-120b | Gemma 4 31B → Gemini 3.5 Flash Lite |

Gemma 4 31B (Gemini API: 30 RPM, 16K TPM, 14.4K requests per day) is the main fallback because its daily quota is
the largest; the biggest buyer-agent request measured so far is about 6.5K tokens, well inside its 16K TPM. When every
model in a chain fails only briefly (HTTP 503, a per-minute 429, a timeout), the router waits (15 s, 45 s, 90 s) and
walks the chain again; models that are out for the day are skipped. A call fails only when every model is out for
the day or the last pass fails. The live audit screen shows each switch and a "quota today" line (requests left per model).

Every route ends with two emergency targets, OpenRouter `:free` models (`nvidia/nemotron-3-ultra-550b-a55b:free`, then
`nvidia/nemotron-3.5-super-vl:free`; OpenRouter listed no Qwen or DeepSeek `:free` model when this was set). They share
one account-wide free limit of 50 requests a day, which the limiter counts across both. `providers.py` refuses any
OpenRouter model that does not end in `:free`. Per-model token buckets enforce each provider's free RPM/TPM/RPD; daily exhaustion is
persisted so a restart does not hammer an exhausted model. `DEV_MODE=true` strips the premium Flash models (tiny daily
quota) from every route during development. Every model switch is shown in the live trail.

## How scoring works

Four rates, measured on the 8 buyers and the real-AI answers:

- **Discovery (D):** share of buyers whose search results contained the product
- **Shortlist (S):** share of buyers who shortlisted it
- **Pick (P):** share of buyers who picked it
- **Real AI (R):** share of real-AI answers that name the product (brand-only mentions do not count)

**Cherry Score = 100 × (0.15·D + 0.25·S + 0.40·P + 0.20·R)**

After a fix, the re-run gives *projected* shortlist and pick rates for the fixed listing next to a control run on the
unchanged listing; discovery and real AI stay at their live values, because they can only change once Amazon and the
AI assistants see the new listing.

## Amazon guidelines in the Fix step

The fixer follows official, public Amazon listing rules. `scripts/ingest_guidelines.py` fetches the pages in
`config.guideline_sources` **only through Scrapingdog**, cleans them to text and stores ~300–500-token chunks
(section heading, source URL, fetch date, region IN/US) in `guideline_chunks`. A source is re-ingested at most once a
week (the daily watchdog checks; inside that window a cached fetch is reused at 0 credits); a fix never scrapes.

- **Retrieval:** Postgres full-text search (`tsvector` + `ts_rank`, function `search_guidelines`): no LLM tokens, no
  embeddings. Query = product category + the fields being fixed + the "why you lost" reasons; top 5, India rules
  ranked above US ones.
- **Citations:** every change cites rule chunk IDs or says "no rule found"; cited IDs that were not retrieved are
  dropped in code.
- **Hard rules** (title length, no ALL CAPS, promotional words, bullet count/length) are parsed from the fetched text,
  never hardcoded, and enforced in code; a rule that cannot be parsed is skipped and logged. If IN and US text
  disagree, the IN rule is used and the US one is shown as a note.
- **Fallback:** with no guidelines loaded the Fix step works as before and says "guidelines not loaded".

## Evaluation results

The evaluation (`backend/eval/run_eval.py`) picks a golden set by code from live searches in three categories
(kitchen appliance, phone accessory, skincare): the leader (most reviews) and a comparable small seller (same product
type, price 0.5×–2× of the leader, a different brand confirmed from the product's brand field).

_Results will be copied here from `backend/eval/results.md` once the evaluation run is complete._

## Run locally

Requirements: Python 3.14, Node 22+, a Supabase project, and free API keys (Scrapingdog, Gemini, Groq; optional
OpenRouter and Resend).

```bash
# 1. one env file at the repo root (key names in .env.example)
cp .env.example .env            # then fill in the values

# 2. database: run in the Supabase SQL editor, in order
#    backend/supabase/migrations/0001_tables.sql, 0002_security.sql, 0003_phase4.sql
#    and 0004_guidelines.sql (Amazon listing guidelines for the Fix step), then once:
#    backend/.venv/Scripts/python.exe backend/scripts/ingest_guidelines.py

# 3. backend
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt    # (macOS/Linux: .venv/bin/pip); production uses requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m uvicorn app.main:app --port 8000 --reload   # development only
# for demos use scripts/serve.ps1 (Windows) or scripts/serve.sh: NO --reload, one worker

# 4. frontend
cd ../frontend
npm install
npm run dev                     # http://localhost:3000
```

> **Demos: run the backend without `--reload`.** A reload restarts the process and stops every running audit. Cherry
> then marks such audits failed, scores the agents that finished ("Partial: 7 of 8 agents") and offers **Run again**,
> which reuses the same personas so calls already made come from the 24 h cache at no new credit cost.

Useful scripts (all in `backend/scripts/`): `verify_apis.py` (confirms real API field names),
`credits.py` (remaining Scrapingdog credits), `check_phase0.py` … `check_phase4.py` (acceptance checks on live data).

## Deploy

Backend on Render (free), frontend on Vercel (free), daily watchdog via a GitHub Actions cron, Supabase as is: step by step in [docs/DEPLOY.md](docs/DEPLOY.md).

## How AI coding tools were used

Cherry was built with **Claude Code** (Anthropic's coding agent) working from the written specs in `specs/`, phase by
phase. The human team wrote the product plan, the specs and the rules (real data only, Scrapingdog only, free LLMs
only, no secrets in logs) and made every product decision; Claude Code wrote the code, tests and acceptance scripts,
ran them against live APIs and reported the results back after each phase. Decisions such as how mentions are
matched, how a loss reason is accepted, and the fixed-vs-control headline were made by the team after reviewing real
outputs.

**Landing page:** adapted from the 21st.dev community template
[Botanical 3D Flower Landing Page ("Florilegium")](https://21st.dev/community/templates/botanical-3d-flower-landing-page)
by **Kedhareswer Naidu** (MIT License), pulled through the 21st.dev MCP. Cherry keeps its idea of one 3D object that never
cuts and changes at every scroll step, plus its scroll-to-scene math (credited with the MIT notice in
`frontend/components/landing/scroll-math.ts`). The flower became a procedural, realistic cherry in react-three-fiber (seed → soil → sprout →
roots → blossom → fruit → harvest → crate). The page makes no API calls: its numbers are copied from one real audit into
`frontend/content/example-audit.json` and labelled as such.

## Known limits

- Amazon reviews API is not available, so reasons use rating and review counts, not review text.
- Fix results are **projected** (the same AI buyers re-run on the rewritten listing); the live score only changes
  after the seller updates the listing and the next audit runs.
- Amazon.in only for now.
- Free-tier LLM rate limits make a full audit take several minutes; agents fall back between models when a quota runs out.
- ChatGPT answers through Scrapingdog are sometimes empty; Cherry then reports ChatGPT as unavailable instead of guessing.

## Repo map

| Folder | Contents |
|---|---|
| `backend/` | FastAPI app, pipeline, Scrapingdog client, LLM router, watchdog, tests, migrations, eval |
| `frontend/` | Next.js dashboard and landing page |
| `specs/`, `plans/`, `designs/` | Build specs, product plan and UI designs (design values are samples, never used in code) |
