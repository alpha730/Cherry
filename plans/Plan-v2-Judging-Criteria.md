# Cherry — Hackathon Plan v2 (built on the judging criteria)

Nov 30, 2026 · @Aarav Kulshrestha

Cherry shows Indian online sellers whether AI shopping agents pick their product, why not, and fixes the listing until they do. This plan is ordered by the judging criteria; the [detailed technical spec](https://claude.ai/artifact/7vJtqfosE5j34p2dczJ8Pj) stays as the build reference.

## Scorecard

Every judging criterion maps to something judges see live on stage, not a claim on a slide.

| Criterion               | Our answer in one line                                                                          | What judges see                                                              |
|-------------------------|-------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------|
| Problem identification  | AI agents now shop and pay for Indians; small sellers can't see whether those agents pick them  | A real ChatGPT answer for a seller's category that never names their product |
| Workable                | Runs end to end on any real Amazon.in link in about 3 minutes, on free tiers                    | A judge's own product link, audited live                                     |
| Approach                | 8 simulated buyers anchored to 16 real AI answers; every number traceable; every claim verified | Live agent cards, evidence on every reason                                   |
| Pros and cons           | Limits stated up front, each with a handling                                                    | One honest slide                                                             |
| Solution                | Score, reasons, rewritten listing, measured projected gain                                      | 22 → 58 projected, held-out buyers shown separately                          |
| Target audience         | Small D2C brands and marketplace sellers; agencies serving them                                 | Free audit, ₹999/month monitoring                                            |
| Benefit                 | Sellers see losses they couldn't see, and get the exact fix                                     | "Not found for ‘750 watt’ searches" → new title                              |
| Future                  | More marketplaces, Hindi WhatsApp alerts, agent-ready feeds                                     | Roadmap slide                                                                |
| Best use of Scrapingdog | Six APIs in one pipeline, including Scrapingdog auditing AI assistants themselves               | Live credit meter and an API trail behind every number                       |

## 1. Problem identification

**Problem statement:** AI shopping agents are becoming India's new storefront, and small online sellers have no way to know whether those agents pick their products, why they lose, or what to fix.

**Evidence**

- **Buyers already shop with AI.** 59% of Indian digital buyers use AI as an online shopping tool ([eMarketer, citing a February 2026 DHL survey](https://www.emarketer.com/content/data-drop-4-charts-on-ai-commerce-india)).

- **AI now completes the purchase.** Razorpay and NPCI announced Agentic Payments for Claude on 20 February 2026 ([Razorpay](https://razorpay.com/blog/agentic-payments-and-npci/)); OpenAI and Pine Labs announced agentic commerce on 19 February 2026 ([ICAI AI](https://ai.icai.org/articles_details.php?id=330)).

- **Brands feel it.** Brand managers now worry whether AI shopping agents will choose their products ([Inc42](https://inc42.com/?p=560701)).

**The gap:** tools that track AI visibility are built for large brands. India's small sellers on Amazon.in, Flipkart and Meesho have nothing, so they lose sales to AI agents without ever seeing the loss.

**Why now:** once agents pay as well as pick, being skipped by an agent means a lost order, not just a lost click.

## 2. Solution and approach

Cherry turns one product link into a score, the reasons behind it and a fixed listing, in about 3 minutes.

1.  **Paste a link.** The seller adds an Amazon.in product, optionally with target buyer, price band and USP.

2.  **8 AI buyers shop live.** Each has a budget, priorities and a real query; each searches, compares and picks one product.

3.  **Real AI is asked too.** The same 8 queries go to the real ChatGPT and Google AI Mode.

4.  **Score and reasons.** Cherry Score (0–100), a discovered → shortlisted → picked funnel, and the top 3 loss reasons with numbers.

5.  **Fix and proof.** A rewritten title and bullets, every claim verified, then the same buyers re-run to measure the projected gain.

6.  **Watch.** Daily checks show whether real AI starts mentioning the product after the seller publishes.

**Three rules behind every screen**

| Rule                   | What it means in the product                                                                 |
|------------------------|----------------------------------------------------------------------------------------------|
| Real data only         | Every product, price and AI answer comes from a live Scrapingdog call; no mock data anywhere |
| Every number traceable | Each figure on screen links to the API call that produced it                                 |
| No invented claims     | A verifier removes any listing claim not backed by product data or the seller's own words    |

**Why simulated buyers plus real AI:** real ChatGPT and AI Mode answers show *what* AI recommends today, but not *why*. The 8 simulated buyers give the why, using the same live data, and let us test a fix before the seller publishes it. Each side checks the other.

## 3. Workable

Cherry runs end to end on any real Amazon.in link in about 3 minutes, built in 12 hours on free tiers: Scrapingdog's hackathon credits, free LLM APIs and Supabase's free plan.

<img src="./media/image1.png" style="width:6in;height:3.75in" alt="Architecture · dashboard, backend pipeline, three free external services" />

Architecture · dashboard, backend pipeline, three free external services

The highlighted step is where live web data and real AI meet; everything left of it prepares the task, everything right of it turns picks into reasons and a fix.

| Component         | Input                | Scrapingdog                                    | LLM (free)                         | Output                                             |
|-------------------|----------------------|------------------------------------------------|------------------------------------|----------------------------------------------------|
| Ingest            | Product link         | Amazon Product                                 | —                                  | Product snapshot + listing checks                  |
| Personas          | Snapshot, buyer type | —                                              | Gemini Flash                       | 8 buyers with queries (6 build the fix, 2 test it) |
| Buyer agents      | Personas             | Amazon Search, Google Shopping, Amazon Product | Groq + Cerebras gpt-oss-120b       | Each buyer's pick and reasons                      |
| Real-AI check     | Same 8 queries       | ChatGPT Scraper, Google AI Mode                | Groq (mention check)               | 16 live answers, mentioned or not                  |
| Verdict and score | All picks + evidence | —                                              | Cerebras gpt-oss-120b, strict JSON | Cherry Score, funnel, top 3 reasons                |
| Fixer             | Reasons, seller USP  | —                                              | Gemini Flash + verifier            | Rewritten listing, projected score                 |
| Watchdog          | Tracked products     | Amazon Product, ChatGPT, AI Mode               | —                                  | Daily trend, email alerts                          |

**Proof it works, in numbers we measure on the day**

| Check                             | Target                                                                           |
|-----------------------------------|----------------------------------------------------------------------------------|
| Time per audit                    | Under 3 minutes                                                                  |
| Scrapingdog credits per audit     | ~270                                                                             |
| Same product, 3 runs              | Pick rate within ±1 of 8                                                         |
| Reasons backed by fetched numbers | 100% after the filter                                                            |
| Unsupported claims in the fix     | 0                                                                                |
| Category leaders vs small sellers | Leaders score higher in at least 2 of 3 categories                               |
| Agreement with real AI            | Share of buyer picks that real ChatGPT / AI Mode also name, reported as measured |

Golden set: 6 real Amazon.in products (2 each in kitchen appliances, phone accessories, skincare), run live at the event.

## 4. Best use of the Scrapingdog API

Scrapingdog is Cherry's only source of web data, and we use it in a way most teams won't: to audit what AI assistants say, not just to scrape products. That targets the ₹10,000 best-use prize as well as the main ones.

| Scrapingdog API                                                                    | Credits | Our use                                               | Why it stands out                                  |
|------------------------------------------------------------------------------------|---------|-------------------------------------------------------|----------------------------------------------------|
| [Amazon Product](https://www.scrapingdog.com/documentation/amazon-product-scraper) | 1       | Seller product + every candidate's details            | One shared cache across 8 agents cuts repeat calls |
| [Amazon Search](https://www.scrapingdog.com/documentation/amazon-search-scraper)   | 1       | What each buyer actually finds, with organic position | Discovery is measured, not guessed                 |
| [Google Shopping](https://www.scrapingdog.com/documentation/google-shopping-api)   | 10      | Prices beyond Amazon                                  | Price position against the real market             |
| [ChatGPT Scraper](https://www.scrapingdog.com/documentation/chatgpt-scraper-api)   | 10      | Real ChatGPT answer per buyer query                   | Web data used to audit AI itself                   |
| [Google AI Mode](https://www.scrapingdog.com/documentation/google-ai-mode-api)     | 10      | Real Google AI answer + its cited sources             | A second real-AI ground truth                      |
| Web Scraping                                                                       | 1+      | Resolves short amzn.in links                          | Keeps every request inside Scrapingdog             |

Credit costs from [Scrapingdog's documentation](https://www.scrapingdog.com/documentation/).

**Four things that show best use on stage**

1.  **Real-AI audit.** 16 live ChatGPT and AI Mode answers per product, with the seller's brand highlighted or marked absent.

2.  **API trail.** Click any number on the Results screen to see the Scrapingdog call behind it: endpoint, time, credits. (New screen element; added to the build.)

3.  **Credit meter.** Live credits per audit (~270) on screen, plus the share saved by the 24-hour cache.

4.  **Scrapingdog-only rule.** No direct request to any site; if Scrapingdog can't provide data, the feature is dropped.

**Known limit, handled:** Scrapingdog marks its Amazon Reviews API unavailable because Amazon moved reviews behind a login ([docs](https://www.scrapingdog.com/documentation/amazon-reviews-api)); we use the reviews already returned by the Amazon Product API.

## 5. Target audience and how they benefit

The first customer is a small seller with a few products on Amazon.in and no marketing team; agencies are the fastest way to reach many of them.

| Who                                                | Pain today                                          | What Cherry gives them                           | How they pay                      |
|----------------------------------------------------|-----------------------------------------------------|--------------------------------------------------|-----------------------------------|
| Small D2C brands and marketplace sellers (primary) | Invisible to AI shopping agents, with no signal why | Score, the 3 reasons, a ready-to-paste listing   | Free audit; ₹999/month monitoring |
| E-commerce agencies                                | No way to report AI visibility to clients           | History per product, alerts, a report to share   | Monitoring per client product     |
| Category teams at larger sellers                   | Manual checks across many products                  | Daily real-AI checks at a known cost per product | Monitoring at volume              |

**Benefit, before and after**

| Before Cherry                   | After Cherry                                                       |
|---------------------------------|--------------------------------------------------------------------|
| "Sales are down" with no reason | "3 of 8 AI buyers never found you for ‘750 watt’ searches"         |
| Guessing at listing changes     | A rewritten title and bullets with only verified claims            |
| No idea what ChatGPT says       | The actual ChatGPT and AI Mode answers for their buyers' questions |
| Changes without proof           | A projected score before publishing, then the live trend after     |

## 6. Pros and cons

We show the cons ourselves, each with how it's handled; judges trust a team that names its limits.

| Pros                                                 | Cons, and how we handle them                                                                                  |
|------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| Works on any real product, no setup                  | Amazon.in only for now → Flipkart next, through Scrapingdog's Flipkart APIs                                   |
| Anchored to what real ChatGPT and AI Mode say        | Simulated buyers aren't real buyers → we report how often their picks agree with real AI answers              |
| Every reason backed by fetched numbers               | The projected score isn't live → labelled "projected"; the watchdog measures the real change after publishing |
| Fix contains only verified claims                    | Reviews API unavailable → reviews from the product page are used                                              |
| Runs on free tiers; cost per audit shown             | Free-tier rate limits → automatic switch between Groq, Cerebras and Gemini                                    |
| Read-only: never touches the seller's Amazon account | Seller must paste the fix into Seller Central themselves → one-click copy of accepted text                    |

## 7. Future advantages

The more AI agents shop and pay, the more Cherry is worth.

| Next                                | What it adds                                                                                                     |
|-------------------------------------|------------------------------------------------------------------------------------------------------------------|
| Flipkart and Meesho                 | Same audit across the marketplaces Indian sellers use, through Scrapingdog's marketplace APIs                    |
| Hindi and Hinglish, WhatsApp alerts | Meets sellers where they already work                                                                            |
| Agent-ready product feeds           | As agents check out through Razorpay and Pine Labs rails, a listing agents can read becomes a listing agents buy |
| Category intelligence               | Anonymised trends of what AI agents prefer in each category, for brands and agencies                             |
| Agency white-label                  | Agencies run Cherry for all their clients under their own name                                                   |

## 8. The 2-minute story

The story moves problem → approach → live solution → honesty → audience and future, and the live audit starts within the first 40 seconds so it finishes while we talk.

| Time      | Beat                      | What we say                                                                                                                                                                                                     | On screen                                        |
|-----------|---------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------|
| 0:00–0:15 | Hook                      | "This February, AI in India started paying for what it buys. So when an AI agent shops for a mixer grinder under ₹2,000, does it pick yours? No small seller in India can answer that today."                   | Landing page                                     |
| 0:15–0:35 | Problem                   | "59% of Indian online buyers already shop with AI. Big brands have tools to track AI visibility. Lakhs of small sellers have nothing; they lose sales and never learn why." Paste the link and start the audit. | Real ChatGPT answer, seller absent; audit starts |
| 0:35–1:00 | Approach                  | "We built Cherry to answer that with real data only. Eight AI buyers, each with a budget and priorities, shop live through Scrapingdog. We also ask the real ChatGPT and Google AI Mode the same questions."    | Live agent cards                                 |
| 1:00–1:30 | Solution                  | "Score 22: picked by 1 of 8. Why: the title misses ‘750 watt’, and the price is ₹420 above the median. One click rewrites the listing, checks every claim, and re-runs the buyers: projected 58."               | Results → Fix                                    |
| 1:30–1:45 | Pros and cons             | "Every number links to the Scrapingdog call behind it. Projected scores are labelled projected; the real-AI score moves only after the seller publishes."                                                       | API trail, credit meter                          |
| 1:45–2:00 | Audience, benefit, future | "For small sellers and the agencies behind them: a free audit, ₹999 a month to monitor. Next: Flipkart, Hindi alerts on WhatsApp. As agents start paying, being picked is being paid."                          | Dashboard, roadmap                               |

**Rehearse twice with a timer.** If the live audit is slow, open the last recorded real run and say so, with its timestamp.

## 9. Build plan

We build for 12 hours at most, and each phase must pass its gate on a real product before the next starts; the rest of the event is buffer, mentors and rehearsal.

<img src="./media/image2.png" style="width:6in;height:3.59821in" alt="12-hour build · 6 phases, each ending in a gate" />

12-hour build · 6 phases, each ending in a gate

Hour 4 matters most: one real product audited end to end, however rough the UI. After it, we improve a working product instead of rescuing a broken one.

| Owner                  | Hours 0–4                                                  | Hours 4–8                                | Hours 8–12                                              |
|------------------------|------------------------------------------------------------|------------------------------------------|---------------------------------------------------------|
| A — Agents and LLM     | Persona builder, buyer agent graph                         | Verdict, fixer, claim verifier           | Golden-set evaluation, prompt tuning                    |
| B — Backend and data   | Scrapingdog client, cache, Supabase, FastAPI + live events | Real-AI checks, score, API trail, re-run | Watchdog, deploy, cost metrics                          |
| C — Frontend and pitch | App shell, auth, add-product and live audit screens        | Results, Real AI says, Fix screens       | Dashboard, landing page, deck, backup video, rehearsals |

**If behind, cut in this order** (never real data or the Scrapingdog-only rule): watchdog email alerts → history chart (show a list) → landing page down to one hero → Google Shopping step in the buyer agents.

**Hand-off to coding agents:** the phase spec files (00-PROJECT-CONTEXT.md + PHASE-0 to PHASE-5) match these phases and hours; designs are in the [Cherry UI canvas](https://claude.ai/artifact/4ibxTqc4LqwUM8j1H1EUaB).

## 10. Risks and likely judge questions

The two risks that could sink the demo are live-data failures and running out of free quota; both are handled without ever showing fake data.

| Risk                                | Handling                                                                      |
|-------------------------------------|-------------------------------------------------------------------------------|
| Scrapingdog timeout or 429 mid-demo | Concurrency cap, 2 retries with backoff, failed steps shown as failed         |
| Venue Wi-Fi fails                   | Phone hotspot; last real run stored with its timestamp; 2-minute backup video |
| Free LLM quota hit                  | Automatic switch between Groq, Cerebras and Gemini                            |
| Scrapingdog credits run out         | Credit meter, 24-hour cache, golden set run once                              |
| LLM invents a reason or claim       | Faithfulness filter on reasons; claim verifier on the fix                     |
| Prompt injection in product text    | Scraped text treated as data; one injected test listing in our test set       |

| Likely question                                     | Answer                                                                                                                                      |
|-----------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------|
| How do you know the simulated buyers are realistic? | We compare their picks with what real ChatGPT and AI Mode name for the same queries, and check that category leaders outscore small sellers |
| Can't sellers just ask ChatGPT themselves?          | They'd see one answer. Cherry runs 16 real answers plus 8 buyers, explains why, and fixes the listing                                       |
| Is the projected gain real?                         | It's measured by re-running the same buyers on cached real data; labelled projected; the live score is tracked after publishing             |
| What does an audit cost?                            | About 270 Scrapingdog credits, on free-tier LLMs, shown per audit                                                                           |
| Why would a seller pay ₹999 a month?                | A listing AI agents skip loses orders the seller never sees; monitoring shows and fixes that every day                                      |

## Sources

- [eMarketer: AI commerce in India](https://www.emarketer.com/content/data-drop-4-charts-on-ai-commerce-india)

- [Razorpay: Agentic payments and NPCI](https://razorpay.com/blog/agentic-payments-and-npci/)

- [ICAI AI: OpenAI and Pine Labs alliance](https://ai.icai.org/articles_details.php?id=330)

- [Inc42: When AI is your shopping wingman](https://inc42.com/?p=560701)

- [Scrapingdog documentation](https://www.scrapingdog.com/documentation/)

- [Build With Web Data hackathon page](https://luma.com/krhgootf)

- [Detailed technical spec (plan v1)](https://claude.ai/artifact/7vJtqfosE5j34p2dczJ8Pj)

- [Cherry UI designs](https://claude.ai/artifact/4ibxTqc4LqwUM8j1H1EUaB)
