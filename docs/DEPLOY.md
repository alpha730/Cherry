# Deploying Cherry (free tiers only, no card)

| Piece | Where | Plan |
|---|---|---|
| Backend (FastAPI) | **Render** web service, from `render.yaml` | Free |
| Frontend (Next.js) | **Vercel**, root directory `frontend/` | Hobby (free) |
| Database + auth | Supabase (already set up; migrations 0001–0003 run) | Free |
| Daily watchdog trigger | **GitHub Actions** cron, `.github/workflows/watchdog.yml` | Free |

**Why a GitHub cron:** Render's free instance sleeps after about 15 minutes without traffic, so the in-process
scheduler (APScheduler) cannot be relied on in production. Every day at 09:00 IST the GitHub workflow wakes the
backend, calls `POST /internal/watchdog` with a secret header, then polls until the run finishes; the polling also
keeps the instance awake meanwhile. APScheduler still runs locally and whenever the instance is awake. Each due job is
claimed with one conditional database update before it runs, so the cron and the scheduler never run the same job twice.

## 1. Backend on Render

1. Sign up at render.com with GitHub (free; no card needed for free web services).
2. **New → Blueprint** → pick the repo `alpha730/Cherry-`. Render reads `render.yaml` and proposes one free web
   service, `cherry-backend` (root `backend/`, build `pip install -r requirements.txt`, start `sh scripts/serve.sh`:
   no `--reload`, one worker).
3. Render then asks for every variable marked `sync: false`. Copy values from your local `.env`:

   | Variable | Value |
   |---|---|
   | `SCRAPINGDOG_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | from `.env` |
   | `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY` | from `.env` |
   | `RESEND_API_KEY` | from `.env` |
   | `REAL_AI_QUERIES`, `SCRAPINGDOG_CONCURRENCY`, `SCRAPINGDOG_TIMEOUT_S`, `API_CACHE_TTL_HOURS`, `LLM_TIMEOUT_S` | from `.env` |
   | `WATCHDOG_TOKEN` | a new long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"`; the same value goes into GitHub (step 4) |
   | `CORS_ORIGINS` | `["https://<your-app>.vercel.app"]`, set after step 2 gives you the Vercel URL |

   **Leave `GROQ_LIMITS`, `GEMINI_LIMITS` and `OPENROUTER_LIMITS` unset on Render.** The backend has built-in
   defaults matching the measured free-tier limits (RPM / TPM / requests per day per model). Set one only to override
   a model; quotes and surrounding spaces are tolerated, and an invalid value logs a one-line warning naming the
   variable (never its value) and falls back to the defaults instead of crashing the deploy.

   Already set by `render.yaml`: `HOST=0.0.0.0`, `PYTHON_VERSION=3.14.4`, **`DEV_MODE=true`**. Keep `DEV_MODE=true`
   for the hackathon (it keeps the tiny-quota premium Flash models out of every route); switch it to `false` after the
   hackathon to use the full Flash models for personas, verdict and fixer.
4. Deploy. Check `https://cherry-backend.onrender.com/health` (your URL may differ) returns OK. The first request
   after sleeping takes about a minute.

## 2. Frontend on Vercel

1. Sign up at vercel.com with GitHub (Hobby plan, free).
2. **Add New → Project** → import `alpha730/Cherry-` → **Root Directory** `frontend` (framework Next.js is detected).
3. Environment variables (Production and Preview):

   | Variable | Value |
   |---|---|
   | `NEXT_PUBLIC_SUPABASE_URL` | from `.env` |
   | `NEXT_PUBLIC_SUPABASE_ANON_KEY` | from `.env` |
   | `NEXT_PUBLIC_BACKEND_URL` | the Render URL, e.g. `https://cherry-backend.onrender.com` |

   Nothing else: `next.config.ts` only passes `NEXT_PUBLIC_*` keys to the browser, and backend secrets must never be
   added to Vercel.
4. Deploy and note the URL (e.g. `https://cherry-xyz.vercel.app`). Put it into Render's `CORS_ORIGINS` as a JSON
   list and let Render redeploy.

## 3. Supabase URL settings

1. Supabase dashboard → Authentication → **URL Configuration**:
   - **Site URL**: the Vercel URL.
   - **Redirect URLs**: add `https://<your-app>.vercel.app/**`; keep `http://localhost:3000/**` for local work.
2. Google sign-in (optional, untested so far): Authentication → Providers → Google needs a Google Cloud OAuth
   client ID and secret, with Supabase's callback URL as an authorised redirect URI.
3. Free projects pause after about a week without activity: open the dashboard before the demo. RLS is on for all
   tables (`0002_security.sql`).

## 4. GitHub Actions secrets (daily watchdog)

Repo `alpha730/Cherry-` → Settings → Secrets and variables → Actions → **New repository secret**:

| Secret | Value |
|---|---|
| `BACKEND_URL` | the Render URL, no trailing slash, e.g. `https://cherry-backend.onrender.com` |
| `WATCHDOG_TOKEN` | exactly the same string as Render's `WATCHDOG_TOKEN` |

Test it once: Actions → **watchdog** → **Run workflow**. The log shows the backend waking, `HTTP 202`, then the
status every minute until `"running":false` with the runs listed. Scheduled runs happen daily at 03:30 UTC (09:00 IST).
GitHub may delay scheduled runs by some minutes and pauses them in repos with no activity for 60 days.

## 5. Final checks before the demo

- [ ] `/health` on the Render URL returns OK.
- [ ] From an incognito window on the Vercel URL: sign up, add a product, run one audit to the end.
- [ ] A request from any other origin is refused by CORS (only the Vercel domain is allowed).
- [ ] The watchdog workflow ran once manually and finished green.
- [ ] `backend/tests/test_no_direct_http.py` passes (no web requests outside `app/scrapingdog/`).
- [ ] A demo account exists for judges.
- [ ] Open the Render URL a minute before presenting so the instance is awake.
- [ ] The last successful audit is kept as the recorded fallback (label it with its timestamp; never present it as live).

## Local runs

`backend/scripts/serve.ps1` (Windows) or `backend/scripts/serve.sh`: no `--reload`, one worker, APScheduler checks
due watchdog jobs every 15 minutes. Use `--reload` only while developing, never during a demo: a reload stops every
running audit (they come back as failed with partial results and a **Run again** button).
