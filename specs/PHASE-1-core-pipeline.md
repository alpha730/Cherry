# Phase 1 — Core Pipeline (Hours 1–4)

> Read `00-PROJECT-CONTEXT.md` first. Uses the Scrapingdog client, LLM wrapper, schemas and DB from Phase 0.

## Goal
A logged-in seller adds a real Amazon.in product, starts an audit, and watches 8 buyer agents shop the live web on screen, each ending with a pick. **This is the most important gate of the whole build.**

## Backend tasks

### 1. Product ingestion
- **Link parser:** extract ASIN from `/dp/<ASIN>`, `/gp/product/<ASIN>`, and short `amzn.in` links. Short links are resolved **only** through Scrapingdog's Web Scraping API. Reject non-Amazon.in links with a clear error. (Flipkart is future work via Scrapingdog's Flipkart APIs.)
- **Fetch** with Amazon Product API (`domain=in`, `country=in`) → normalise into `ProductSnapshot` → save to `products`.
- **Listing checks (pure code, no LLM):** title length, bullet count, image count, A+ present, price vs median (median from the Scrapingdog response). "Missing specs" is NOT computed here: it is computed in Phase 2 from the real competitors' product data.
- **Category + seed keywords:** one small LLM call over title + bullets → category name and 3 seed keywords (used only to help write persona queries; never shown as a fact).

### 2. Tracked products API
- `POST /products` — body: link + optional target_buyer, price_band, usp, competitor_links, query_language. Creates `tracked_products` row, returns snapshot + checks.
- `GET /products`, `GET /products/{id}`, `DELETE /products/{id}` — scoped to the user.

### 3. Persona builder
- One LLM call (Gemini Flash primary) → exactly 8 `Persona` objects.
- Must vary on at least two of: budget, top priority, expertise, query style (short keyword / natural sentence / Hinglish).
- **Validation in code:** budgets within the price band; no duplicate first-3-words queries; no seller brand name in any query; every query mentions the category. Regenerate once if validation fails.
- Mark 6 as `train`, 2 as `held_out` (random but fixed with a seed per audit). Save to `personas`. Personas are frozen per audit.

### 4. Buyer agents (LangGraph)
One graph per persona; all 8 run concurrently. Route agents 1–4 → `buyer_agent_1_4` (Groq primary) and 5–8 → `buyer_agent_5_8` (Gemini primary), both from config. **Agents do not choose tools** — code runs every data step; the LLM only judges. This keeps calls predictable under free-tier rate limits.

Graph nodes (each emits an `AgentStep`):
1. `search` (code) — Amazon Search with the persona's query → compact records.
2. `widen` (code) — **one shared Google Shopping call per audit** (query = the product's category), started by the orchestrator. Offers are kept only if the title contains every category word AND the price is within 0.3×–3× of the live Amazon category-search median. Every agent receives the resulting **price range only** (comparable-offer count, min / p25 / median / p75 / max). Prices are parsed from the `price` string (Scrapingdog's `extracted_price` is wrong for Indian separators). Context only — offers cannot be shortlisted. If the call fails, every agent shows that and continues on Amazon data.
1b. `query_regenerated` (LLM, only if Amazon returns 0 results) — the persona's query is regenerated once (≤ 8 words, category word, no brand), logged as an AgentStep, and searched again; still 0 → the agent fails visibly.
3. `shortlist` (**LLM call a**) — input: persona + compact Amazon results + Google Shopping context → output: ≤5 ASINs (`agent_shortlist_max` in config), **ranked**, within budget and deal-breakers, each with a one-line reason. Unknown ASINs → one re-ask listing them; still unknown → dropped; none left → the agent fails honestly.
4. `inspect` (code) — Amazon Product for the **top 3** ranked shortlisted ASINs only (`agent_inspect_max` = 3 in config; served from `api_cache` when another agent already fetched it) → compact records with key bullets. Scrapingdog calls per agent: search 1 + shopping 1 + inspect ≤3 = **≤5** (≤40 per audit before cache hits).
5. `decide` (**LLM call b**) — input: persona + the inspected compact records → output: `pick_asin`, `top3`, `per_candidate_reasons`, `deciding_factor`.

**Compact record** (the only product data sent to the LLM): asin, title, price, stars, review count, badges (Amazon's Choice, Prime, sponsored), organic position, key bullets (trimmed). Never send raw API JSON.

**Model switches are shown, not hidden.** When a call fails over (429, daily limit, HTTP 503, timeout), the agent emits an `AgentStep` with `step_type = model_switch` and the message "switched to backup model <model id>" (model id and reason taken from the real failure). The agent card shows it in the live log.

Budget: 2 LLM calls per agent (+1 head-to-head if not discovered, +1 re-ask per answer with unverified quotes) → 16–40 agent LLM calls per audit. Every call passes through the per-(provider, model) rate limiter, so parallel agents queue instead of hitting 429. **Time limit: 60 s of LLM time per agent** (`agent_timeout_s`; provider request time only — rate-limiter queueing is not counted). Time waiting for Scrapingdog (queue + request) does not count; each Scrapingdog call keeps its own 60 s timeout. Temperature 0.3 (`agent_temperature`).
Each reason **must quote a field value** (price, stars, review count, a bullet) from the compact records; code checks every quoted value literally occurs in that candidate's record. **If any quote is not found, the agent is re-asked once with the list of bad quotes** (one extra LLM call). Reasons still unverified after that are dropped (kept in step data as `dropped_reasons`). An agent with zero verified reasons is marked **failed** ("no reason survived quote verification"), shown honestly on its card, and excluded from the score. The same re-ask applies to the head-to-head answer; if its quotes still fail, the head-to-head pick is kept but its reason is dropped.

### 5. Discovery + head-to-head
- `discovered` = seller's ASIN appeared in that agent's own search results (record `organic_position`). Computed in code.
- If not discovered: one separate short **head-to-head** LLM call giving the agent its top 3 + the seller's product (compact record from the snapshot) → `head_to_head_pick`. Kept separate from call (b) so the agent's own pick is never influenced by seeing the seller's product. Adds at most 8 calls (only for agents that did not discover the product). Keep both results.

### 6. Audit orchestration + live stream
- `POST /audits` (tracked_product_id) → creates `audits` row (status `running`), starts pipeline in background, returns audit_id.
- `GET /audits/{id}/stream` → SSE events: `audit_started`, `persona_created`, `agent_step` (an `AgentStep`), `agent_done` (an `AgentResult`), `agent_failed`, `credits_update`, `audit_done`.
- Save every step and result to `agent_runs`.
- A failed agent is marked failed; the audit continues with the rest.

## Frontend tasks
1. **Add product page:** link input (validates Amazon.in format), collapsible optional fields (target buyer dropdown, price band ₹ min–max, USP textarea, up to 3 competitor links, query language). Submit → shows the real product card.
2. **Product card:** main image, title, price, rating, review count, badges, and listing checks as green/amber/red chips.
3. **Live audit screen** (`/audits/[id]`):
   - Header: product mini-card, progress bar (agents done / 8), live credit meter.
   - Grid of 8 **agent cards**: persona name + budget + query at top; a live log of steps built from each real `AgentStep` event (e.g. the actual result count returned and the actual number shortlisted — never fixed strings); final pick shown with product thumbnail and one-line reason; badge "Picked you" / "Picked competitor" / "Didn't find you".
   - Failed agents show a clear failed state.
   - Built on the SSE stream; reconnects if the connection drops.
4. Audits list page shows real past audits for the user.

## Out of scope
Score, verdict, real-AI checks, fixer.

## Acceptance checks
- [ ] Pasting any real Amazon.in link (full or short) creates a product with a real snapshot.
- [ ] 8 personas are created, distinct, valid, and saved.
- [ ] All 8 agents run in parallel and the live screen updates step by step.
- [ ] Each agent ends with a pick whose reasons quote real field values.
- [ ] Not-discovered products get a head-to-head result.
- [ ] Credits used per audit appear on screen and in `api_calls`.
- [ ] Full run completes in under 3 minutes on a typical product.
- [ ] Each agent makes 2 LLM calls (+1 head-to-head if not discovered, +1 re-ask per answer with unverified quotes); no 429 reaches the agents (the rate limiter queues).
- [ ] Every kept reason's quotes are verified against the product data; unverifiable agents are marked failed, not hidden.
- [ ] Killing one provider mid-run → agents fail over, audit still finishes.

## Handoff to Phase 2
`agent_runs` holds complete, structured results for every audit.
