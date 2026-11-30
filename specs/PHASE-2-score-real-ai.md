# Phase 2 — Score, Verdict and Real AI (Hours 4–6)

> Read `00-PROJECT-CONTEXT.md` first. Builds on the audit pipeline from Phase 1.

> **2026-11-30 decision — ChatGPT scraper unavailable.** Scrapingdog's ChatGPT API returned an empty body (`conversation: []`) on every live attempt. Until it works: Real-AI runs on **Google AI Mode only**; the UI shows "ChatGPT check unavailable" (with the real error) instead of answers; **R is computed over the engines that actually answered** (e.g. 8 AI Mode answers → R = mentions / 8), and the denominator is shown. The ChatGPT code path stays and is **retried on every audit**; if it answers, it counts again automatically.

## Goal
After the agents finish, the seller sees a Cherry Score, the four rates as a funnel, the top 3 reasons they lost (with real numbers), and what the **real** ChatGPT and Google AI Mode say for the same queries.

## Backend tasks

### 1. Real-AI checks
- For each of the 8 persona queries call **ChatGPT Scraper** and **Google AI Mode** through the Scrapingdog client (16 calls, 10 credits each).
- ChatGPT has no country param → append India context to the prompt (e.g. "in India, budget ₹X").
- Run these in parallel with the buyer agents (start them as soon as personas exist).
- **Mention detection (code first):** (1) exact match of ASIN, Amazon links and brand name; (2) fuzzy match of brand + product-name keywords in the answer text (AI Mode `text_blocks` + `references`; ChatGPT `conversation` blocks — confirm field names against verify_apis output). Only when the fuzzy score falls in the ambiguous band (thresholds in config) is one LLM call made (route `mention_check`). This keeps Groq's per-model daily token budget (TPD) for the agents. Save `RealAICheck` rows with the full answer.

### 2. Evidence table (pure code, no LLM)
For the seller's product vs each agent's pick, compute from stored data:
- discovered + organic position
- price vs median of all candidates (₹ and %)
- rating gap and review-count gap
- spec coverage: attributes present in the `product_information` / bullets of at least 2 picked competitors but absent from the seller's (computed only from fetched data; no LLM-made spec list)
- title clarity: has category word, key spec, use case
- image count, A+ content
- Amazon's Choice, Prime
- whether the winner was sponsored (flag separately as "ads")
Each signal tagged `fixable_by`: `listing`, `business`, or `ads`.

### 3. Verdict analyzer
- One LLM call (route `verdict`: Gemini Flash with responseSchema, Groq strict JSON fallback) reading all agents' structured reasons + the evidence table → top 3 loss reasons: `{reason, agents_affected, evidence[], fixable_by, confidence}`.
- **Faithfulness filter (code):** every number in a reason must exist in the stored evidence. Drop any reason that cites an unknown number; save it in `dropped_reasons`.
- Save to `verdicts`.

### 4. Score
- Compute D, S, P, R and Cherry Score per context section 9 (weights from config). Save to `audits.score` and `audits.rates`, status `complete`.
- Store per-query breakdown (which queries the product won or lost).

### 5. Endpoints
- `GET /audits/{id}/results` → score, rates, funnel counts, verdict, evidence table, agent results.
- `GET /audits/{id}/real-ai` → all 16 answers with mention flags.
- SSE adds events: `real_ai_done`, `verdict_done`, `score_done`.

## Frontend tasks
1. **Results screen** (`/audits/[id]/results`, auto-opens when the audit finishes):
   - Big Cherry Score (0–100) with a short plain-language label. No projected score here until a fix has actually been generated and re-run.
   - Funnel: Discovered → Shortlisted → Picked (out of 8), plus Real-AI mentions (out of 16).
   - Top 3 loss reasons as cards: reason, "affects X of 8 buyers", evidence numbers, tag (Listing fix / Business / Ads).
   - Table: your product vs the products that won (price, rating, reviews, badges, spec coverage).
   - Per-query list: query text → won / lost / not found.
2. **Real AI says screen** (`/audits/[id]/real-ai`):
   - One card per query, two tabs: ChatGPT, Google AI Mode.
   - Answer text rendered cleanly; seller's brand highlighted if mentioned, or a clear "You're not mentioned" banner.
   - AI Mode references listed as links.
3. **API trail** (judging "best use of Scrapingdog"): every number on the Results screen is clickable and opens a side panel showing the Scrapingdog call(s) behind it — API name, endpoint, params (no key), time fetched, credits, cached or live — read from `api_calls` + `api_cache`. Backend: `GET /audits/{id}/trail?field=<name>`.
4. Navigation between Live → Results → Real AI.

## Out of scope
Fixer, re-run, watchdog.

## Acceptance checks
- [ ] 16 real AI answers stored and displayed for an audit.
- [ ] Mention detection is correct on a manual check of 5 answers.
- [ ] Every number in every shown reason exists in the evidence table (faithfulness filter on).
- [ ] Score and rates are computed from stored data and match a hand calculation for one audit.
- [ ] Results and Real AI screens render for 3 different real products.

## Handoff to Phase 3
`verdicts` and `audits.rates` exist for every completed audit.
