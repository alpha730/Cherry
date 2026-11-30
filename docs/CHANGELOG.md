# Changelog

Schema, contract and architecture changes. Newest first.

## 2026-12-01 — Amazon guideline RAG for the Fix step (branch guideline-rag)
- New table `guideline_chunks` + function `search_guidelines` (migration `0004_guidelines.sql`; service role only, RLS on).
- Sources (public, official, no login; probed 2026-12-01): sell.amazon.in "list your products" and aboutamazon.in "how to start
  selling". Seller Central help pages (IN and US) returned only the site shell; the "Building your detail page" PDF returned binary.
- `FixChange.rule_ids` / `rule_note`, `FixResult.guidelines` (retrieved rules, parsed rules, code rule-fixes, dropped citations);
  `FixerOutput.rule_citations`.
- Credit table: a JS-rendered scrape (`dynamic=true`) is logged as 10 credits (was 1).

## 2026-11-30 — Phase 5 start
- Landing page v1 saved on branch landing-v1, not merged.
- Deploy: backend on Render free (`render.yaml`), frontend on Vercel. Daily watchdog triggered by a GitHub Actions cron calling `POST /internal/watchdog` (header `X-Watchdog-Token`); every due job is claimed with one conditional DB update, so the cron and APScheduler never double-run.
- Interrupted audits: recovered as failed with partial results; "Run again" reuses personas and the 24 h cache.

## 2026-11-30 — Verdict: every phrase must be measured
- **Vague quantities rejected**: a verdict reason containing all / always / every / most / many / never / none / usually / often / several / significantly / much (and similar) is dropped with the reason "vague comparison … instead of a computed count". Amounts must be stated as counts from the evidence ("in 2 of 8 searches"), using the row's own unit words.
- **Numbers must exist in the CITED rows** (or be an agent count from them / the number of agents) — previously any seller_behind row.
- Rejected reasons get **one re-ask** with the exact problems; still-failing ones stay in `dropped_reasons`.
- `scripts/rebuild_verdict.py` recomputes stored verdicts from stored evidence (no Scrapingdog calls).

## 2026-11-30 — Phase 3 (fix + proof)
- **Fixer** (route `fixer`): title, 5 bullets, attributes only for specs ≥2 winners state and the seller lacks (value must literally occur in the claimed source, else a question), search terms from lost train queries. Winners' titles/bullets are reference only.
- **Claim verifier** (route `claim_verifier`, Groq — different provider from the fixer): atomic claims → source + quote. A claim is supported only if ONE field of the seller's own data (title, a bullet, a spec line, a description/USP sentence) — or the verifier's quote, if it really occurs in the source — covers ≥80% of its content words and every number (`claim_min_coverage`). Unsupported → one fixer re-ask without them → re-verify → still unsupported: cut from the title / whole bullet dropped (no half sentences). All logged in `removed_claims`.
- **Banned words in code**: competitor brands (from fetched competitor products), superlatives/rankings, health claims, and safety wording (safe/safely/safety/shock-proof/risk-free/protect) unless the exact phrase is already in the seller's data (e.g. "Safety Lock").
- **Advice cards** in code from seller_behind business/ads evidence rows; the fixer never changes price.
- **Re-run with a control**: every completed agent decides between its OWN top 3 (stored snapshots, no Scrapingdog calls) and the seller listing — once FIXED, once ORIGINAL (control), identical prompt/order. S, P recomputed; D, R kept live ("updates after you publish"). Held-out rates stored separately (headline). `agent_runs` phase=after; full result in `fixes.data` (`FixResult`), projected score in `fixes.projected_score`.
- Endpoints: `POST/GET /audits/{id}/fix`, `POST /audits/{id}/fix/accept`, `GET /audits/{id}/fix/stream` (SSE `fix_step`, `fix_ready`, `rerun_step`, `rerun_done`, `fix_failed`). Copy text (`accepted_text`) is built server-side from accepted changes only.
- Fix screen: generate + live progress, per-change diff with accept/reject, needs-confirmation panel, advice cards, live vs projected vs control rates, held-out headline, copy button; "See the fix" link from listing reasons.

## 2026-11-30 — Phase 2 decisions + live-screen fixes
- **Mention = the seller's product**: ASIN/link, or brand + distinctive model words (share ≥ `mention_fuzzy_high`) in one sentence; brand + some model words → one LLM confirmation (quote compared ignoring markdown). Brand alone → `brand_mentioned` ("your brand appears, but not this product"), **not counted in R**. `ScoreRates.real_ai_brand_only` added.
- **`seller_behind`** on evidence rows, gaps in config: price > 5% above the candidates' median, rating ≥ 0.2 lower, reviews < 50% of the winners' median, a spec stated by ≥ 2 winners. Other rows (discovery, title, images, A+, Amazon's Choice, Prime, ads, market) use "seller lacks what > 50% of winners have" (`gap_majority_share`). The verdict sees and may cite **only** seller_behind rows; none → "No clear listing weakness found; buyers chose competitors on brand or preference."
- **`REAL_AI_QUERIES`** (default 4 = 2 train + 2 held-out; 8 for the demo); R over answers fetched.
- Evidence numbers keep integers (no "2199.0" in reasons).
- Agent failure reasons are persisted in `agent_runs.error`; evaluation runs use the permanent `cherry-eval@example.com` user (password reset per run, never stored).
- **Head-to-head compares the agent's OWN final pick vs the seller only** (was: its top 3 + seller). Test added.
- **SSE**: `retry: 3000` hint, `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`, 15 s heartbeat; reconnect resumes by Last-Event-ID from the live channel, else replays from the DB with credits re-read from `api_calls`.
- **Agent cards**: no per-card market step (header only); head-to-head only in the card footer; names cut at a word boundary with "…" and full name on hover; every finished agent shows its pick card (pick data also sent in `agent_done`).

## 2026-11-30 — Phase 2 (score, verdict, real AI)
- **Storage without a migration**: score/rates are stored in `verdicts.score` (ScoreRates incl. counts and weights) and the verdict, evidence table, per-query outcomes, engine status and full Real-AI checks in `verdicts.data` — instead of new `audits.score` / `audits.rates` columns. Audit status stays `done` (= complete). `real_ai_checks` rows are also written.
- **Real AI**: Google AI Mode for all 8 queries (answer text = `markdown`; links from `references`, `text_blocks[].citation_links/links/inline_product`, `shopping_results`). ChatGPT: one probe per audit with no retries; fans out only if it answers (still empty on every live audit → "ChatGPT check unavailable", R over AI Mode answers).
- **Mention detection**: exact (ASIN / brand) → fuzzy over *distinctive* product-name tokens (tokens in ≥20% of the live category-search titles are generic and excluded) → LLM only in the ambiguous band; LLM quote must exist in the answer.
- **Evidence table (code)**: discovery, price vs median of all opened candidates, rating/review gaps, spec coverage (keys in ≥2 winners missing from seller; admin keys excluded), title clarity, images, A+, Amazon's Choice, Prime, ads (sponsored winners), market range. Each row carries the only numbers a reason may cite and `trail` keys.
- **Verdict**: LLM over evidence + agent reasons; faithfulness filter drops any reason citing a number not in the evidence or citing no existing row.
- **Endpoints**: `/audits/{id}/results`, `/real-ai`, `/trail?field=product:<ASIN>|search:<pid>|market|ai_mode:<pid>|chatgpt:<pid>`; SSE `real_ai_done`, `verdict_done`, `score_done`.
- Persona builder keeps the first 8 when the model returns more (an audit failed on "got 9").

## 2026-11-30 — Phase 1 decisions, round 2
- **OpenRouter emergency fallback wired**: `nvidia/nemotron-3-ultra-550b-a55b:free` is appended LAST to every route (`llm_emergency_target`). Tool-call mode (forced `submit_answer` tool, no strict JSON) + Pydantic repair. Allowed families: qwen, deepseek, nvidia; hard `:free` guard. Live test passed (tool_call, `cost: 0`). OpenRouter returns no rate-limit headers → `OPENROUTER_LIMITS` = rpm 20 (user-given), rpd 50 (`/key` free_model_daily_requests); `tpm` is now optional in `ModelLimits`.
- **Market context filter**: Google Shopping offers kept only if the title contains every category word AND the price is within 0.3×–3× of the live Amazon category-search median (always fetched now). Agents receive the price range (min/p25/median/p75/max + count) only — no example offers.
- **Shortlist re-ask**: unknown ASINs → one re-ask with the list, then dropped; none left → agent fails honestly.
- **Persona queries ≤ 8 words** (`agent_query_max_words`, validated); 0 Amazon results → the query is regenerated once (new `AgentStep.step_type = query_regenerated`), validated, searched again. Every failure path emits a visible step.
- **LLM budget excludes rate-limiter queue time**: the router charges only provider request time (`LLMBudget`); Scrapingdog time was already excluded.

## 2026-11-30 — Phase 1 decisions (after the first live audits)
- **Google Shopping: one shared call per audit** (category query) instead of one per agent. It was 80 of 98 credits and the main latency. New `MarketContext` schema (offer count, min/p25/median/p75/max from parsed `price` strings, top 8 offers) is given to all 8 agents.
- **Per-agent 60 s limit = LLM time only.** Scrapingdog queue/request time no longer counts; each Scrapingdog call keeps its own 60 s timeout. The outer `asyncio.wait_for` around the agent was removed. `SCRAPINGDOG_CONCURRENCY` stays 5 until the plan's limit is confirmed.
- **Quote verification enforced**: one re-ask with the list of bad quotes, then unverified reasons are dropped; an agent with zero verified reasons fails and is excluded from the score. Head-to-head uses the same re-ask; its reason is dropped if still unverified.
- **Agent 8 → `qwen/qwen3.8-27b`** (strict JSON passed live: tiny schema and full `DecideOutput`, 9/9 quotes verified). Groq `reasoning_effort` is now per model (gpt-oss only).
- **Real-AI = Google AI Mode only while Scrapingdog's ChatGPT API returns empty bodies.** UI shows "ChatGPT check unavailable"; R is computed over engines that answered; ChatGPT is retried every audit.
- Restore point before these changes: commit `95dabc4`.
- **OpenRouter emergency fallback scaffolded, not wired.** Provider `call_openrouter` with a hard guard (model id must end in `:free` and be in `openrouter_allowed_families`; refused before any request — tested). `verify_apis.py --only openrouter` lists models live and reads `/key`. Live result: 472 models, 10 `:free`, **0 free Qwen/DeepSeek** → no route uses OpenRouter. `/key`: `is_free_tier: true`, `free_model_daily_requests.limit: 50`; RPM not exposed (deprecated field). `OPENROUTER_LIMITS` not set until a model is chosen and a test call returns headers.
- Live rerun findings: Amazon.in returns 0 results for some long Hinglish sentences (real outcome; agent marked failed); one shortlist named ASINs not in the results; Google Shopping category query returns a wide, appliance-heavy price spread (mixer grinder median ₹18,216) — market context needs review.

## 2026-11-30 — Phase 0
- **Live field names (verify_apis.py, query "mixer grinder 750 watt under 2000", ASIN B0GWCRPGDB)** — schemas in `backend/app/schemas/` use these:
  - Amazon Search `results[]`: `asin, title, extracted_price, price, stars ("4.0"), rating (int), reviews (int, rounded from "2.3K"), total_reviews ("2.3K"), sponsored, organic_position, absolute_position, is_amazon_choice, is_best_seller, has_prime, badges[], number_of_people_bought, image`.
  - Amazon Product: `title, product_information{"Brand Name",…}, brand ("<X> Store"), extracted_price, extracted_median_price, average_rating, extracted_total_reviews, ratings_distribution[{rating, distribution}], feature_bullets[], images[], main_image, aplus, is_amazon_choice, customer_reviews[{customer_name, rating, review_title, date, review_snippet}], ai_summarized_review, best_sellers_rank[]`.
  - Google Shopping `shopping_results[]`: `title, source, price, rating, reviews, position, product_id, delivery`. **`extracted_price` is wrong for Indian separators ("₹36,047" → 36.047): we parse `price` ourselves.**
  - Google AI Mode: `text_blocks[]{type, snippet, citation_links[], inline_product{}, links[]}`, `references[]{title, link, snippet, source, index}`, `shopping_results[]`, `markdown`.
  - ChatGPT: returned `{"conversation": [], "markdown": ""}` on 3 attempts (HTTP 200, ~27–30 s). Documented shape `conversation[]{role, content[]}` is unconfirmed live. Empty 200 bodies are now treated as failures (not cached, 0 credits).
- **Spec fields that do not exist under that name**: `amazons_choice` (real: `is_amazon_choice`), `review_count` (real: `extracted_total_reviews` / search `reviews`), `bullets` (real: `feature_bullets`), `prime` (absent from Product; search has `has_prime`), `rating` in Product (real: `average_rating`).
- **Scrapingdog echoes our api_key inside response links** (`product_api_link`, `scrapingdog_link`, `scrapingdog_immersive_product_link`). The client redacts every string in responses before caching/returning; inline `data:` thumbnails are dropped.
- New table `llm_calls` (prompt, output, provider, model, latency, tokens per call).
- **Agents inspect the top 3 only**: shortlist stays ≤5 (ranked); Amazon Product is fetched for the top 3 (`agent_inspect_max`). ≤5 Scrapingdog calls per agent, ≤40 per audit before cache hits. Agent 8 confirmed on `openai/gpt-oss-20b`.
- **Model switches are visible**: new `AgentStep.step_type` values `model_switch` (message "switched to backup model <id>", emitted on 429/daily limit/503/timeout) and `head_to_head`.
- **Mention check is code-first** (exact ASIN/link/brand → fuzzy brand + product keywords → LLM only in the ambiguous band), to protect Groq's per-model daily token budget. Phase 2 updated.
- **Per-agent routes + DEV_MODE**: agents 1–3 → `gemini-3.5-flash-lite`, 4–6 → `gemini-3.1-flash-lite`, 7 → Groq `openai/gpt-oss-120b`, 8 → Groq `openai/gpt-oss-20b`; persona → `gemini-3.6-flash`, verdict → `gemini-3.8-flash`, fixer → `gemini-4-hydrogen`; verifier + mention check → Groq 120b. Fallbacks: Flash Lite ↔ `gemma-4-31b-it` ↔ Groq; full-Flash jobs → Flash Lite. `DEV_MODE=true` strips the 20-RPD full-Flash models from all routes. 503/timeout → fail over. Context §6 table replaced.
- **LLM stack: Groq + Gemini only.** Cerebras removed (requires a payment method, breaks the free/no-card rule). GitHub Models was considered as a replacement but was retired by GitHub on 30 Jul 2026. Routing moved into config (`llm_routes`): buyer agents 1–4 → Groq, 5–8 → Gemini; category, personas, verdict, fixer → Gemini (responseSchema); claim verifier + mention check → Groq; Groq ↔ Gemini fall back to each other on 429. Updated context §6, Phase 0, Phase 1, Phase 2, PITCH-AND-JUDGING, README. `plans/` left unchanged as historical documents.
- **Buyer agents no longer choose tools.** Code runs Amazon Search, Google Shopping and Amazon Product (for shortlisted ASINs); the LLM makes exactly 2 calls per agent (shortlist ≤5, then pick + reasons) over compact records. Target 16 agent LLM calls per audit, plus ≤8 head-to-head calls for agents that did not discover the product. Phase 1 §4–5 rewritten.
- **Rate limiter keyed by (provider, model)** in `backend/app/llm/ratelimit.py` — both Groq and Gemini limit per model. Limits are JSON maps `GROQ_LIMITS` / `GEMINI_LIMITS` (model → rpm, tpm, rpd); no defaults, a model without an entry cannot be called. Route targets may pin a model (`groq:<model-id>`).
- **Daily-limit exhaustion is persisted**: a 429 that reports a daily limit marks (provider, model) exhausted until the provider's reset hint (Retry-After; Groq `x-ratelimit-reset-requests`; Gemini retryDelay; else the documented reset — Gemini: midnight Pacific; Groq documents none, so without a hint nothing is persisted) in new table `llm_quota_state`, loaded at startup. In-memory per-day counter kept too.
- **Head-to-head stays a separate LLM call** (avoids biasing the agent's own pick): up to 24 agent LLM calls per audit.
- **Env**: a single `.env` at the repo root holds all real values (backend and frontend).
