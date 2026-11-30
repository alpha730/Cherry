# 🍒 Cherry

**See your product the way AI shopping agents see it.**

More and more buyers ask an AI assistant what to buy. Cherry shows Indian Amazon.in sellers whether AI shopping agents pick their product, explains why not, and rewrites the listing so it gets found and picked.

---

## The problem

A seller can rank well on Amazon and still never be recommended by an AI shopping agent. Agents read listings differently from people: they compare specs, prices, ratings and reviews across many products, then shortlist and pick. Sellers can't see this happen, so they can't fix it.

## What Cherry does

1. **Paste an Amazon.in link.** Cherry reads the live product page.
2. **8 AI buyers go shopping.** Each buyer persona searches Amazon in its own words, shortlists up to 5 products and picks one, like a real AI shopping agent.
3. **Checks real AI.** Cherry asks Google AI Mode the buyers' questions and checks whether your exact product is named.
4. **Scores you.** The Cherry Score shows how often you're found, shortlisted and picked.
5. **Explains why you lost.** Each reason is a measured gap against the winning products (price, rating, reviews, missing specs), and each number links to the web call it came from.
6. **Fixes your listing.** It rewrites the title, bullets and search terms using only your real product data, follows Amazon India's listing rules, and tests the new listing against the original with fresh buyers.

---

## Features

### Audit
- **8 AI buyer agents**, each with 2 steps: shortlist, then the final pick. Only the top 3 candidates are inspected in detail.
- **Head-to-head check:** if your product wasn't found, it's compared directly with the agent's pick.
- **Verified reasons:** every quote an agent gives is checked against the real product data. Reasons that can't be verified are dropped.
- **Live progress:** see each agent search, shortlist, pick, and switch models, as it happens.
- **Run again:** a failed audit can be rerun; searches already made are reused from a 24-hour cache at no extra cost.
- **Partial results:** if an audit stops early, the finished agents are still scored, labelled "Partial: X of Y agents".

### Cherry Score
`Score = 100 × (0.15 × Discovery + 0.25 × Shortlist + 0.40 × Pick + 0.20 × Real AI)`

- A real-AI mention counts only if it names **your** product (ASIN, link, or brand plus model). Brand-only mentions are shown but not scored.
- "Why you lost" only lists gaps big enough to matter: price more than 5% higher, rating at least 0.2 lower, reviews under half the median, or a spec that at least half the winners state.

### Fix
- **Rewrite from your data only:** title, bullets and search terms are built from the product data and your USP. Every claim is checked, and unsupported claims are dropped.
- **Amazon rule citations:** each change shows an "Amazon rule" chip with the rule text, a link to the official Amazon India source, and the date it was fetched. Hard rules such as title length, no ALL CAPS and no promotional words are enforced in code. If no rule covers a field, the chip says so.
- **Questions for you:** when a fact is missing (for example warranty or battery count), Cherry asks you. Your Yes/No answers and typed answers become seller-provided facts. Nothing you didn't confirm goes into the listing.
- **Tested before you use it:** the new listing is compared with the original on the same buyers, plus new buyers it hasn't seen. Each buyer votes up to 3 times; voting stops early when 2 votes already agree.

### Watchdog
- A daily check re-runs real-AI questions for your tracked products and emails you when mentions or your score change.
- Runs from a scheduled GitHub Action, so it works on a free server that sleeps.

### Transparency
- **API trail:** click any number to see the web call behind it.
- **Credit meter:** shows the real Scrapingdog credits each audit used.
- **Model quota:** shows which AI models are in use and how many free requests each has left today.

---

## How it uses web data

All web data comes from **Scrapingdog**:

| API | Used for |
|---|---|
| Amazon Product | Your product and competitor details |
| Amazon Search | What each AI buyer finds |
| Google Shopping | Market prices across sellers (one shared call per audit) |
| Google AI Mode | What real AI answers say |
| Web Scraping | Resolving short links; fetching Amazon India's public listing rules |

**Efficiency:** responses are cached for 24 hours, so reruns cost little. The listing rules are fetched at most once a week. Every call's real credit cost is logged.

---

## Tech stack

| Part | Tools |
|---|---|
| Frontend | Next.js, Tailwind, shadcn/ui, liquid-glass theme |
| Backend | FastAPI, LangGraph, Pydantic, Server-Sent Events |
| Database & auth | Supabase (Postgres, Auth, row-level security) |
| Search over rules | Postgres full-text search (no embeddings, no extra AI calls) |
| AI models | Free tiers of Gemini, Gemma, Groq (gpt-oss, Qwen) and OpenRouter free models, with automatic fallback |
| Email | Resend |
| Hosting | Vercel (frontend), Render (backend) |

**Reliability:** each step has a chain of free models. If one is busy or out of quota, Cherry moves to the next one, waits and retries, and only fails if every model is unavailable.

---

## AI tools used

- **Landing page template:** adapted from the 21st.dev community template
  [Botanical 3D Flower Landing Page ("Florilegium")](https://21st.dev/community/templates/botanical-3d-flower-landing-page)
  by **Kedhareswer Naidu** (MIT License), pulled through the 21st.dev MCP.

---

## Run it locally

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
.\scripts\serve.ps1               # Windows (macOS/Linux: sh scripts/serve.sh)

# Frontend
cd frontend
npm install
npm run dev
```

1. Copy `.env.example` to `.env` and fill in your keys. Keys stay in `.env` only.
2. Run the SQL files in `backend/supabase/migrations/` in order in the Supabase SQL editor.
3. Load the Amazon listing rules: `python backend/scripts/ingest_guidelines.py --max-credits 20`

For demos, start the backend with the serve script (no auto-reload), so a code change can't restart a running audit.

Deployment steps: see [`docs/DEPLOY.md`](docs/DEPLOY.md).

---

## Who it's for

Small and mid-size Amazon.in sellers who want to know why AI assistants recommend their competitors, and what to change.

## What's next

- More marketplaces (Flipkart) and more AI assistants
- Category-specific listing rules
- Tracking competitors over time
- Bulk audits for sellers with many products
