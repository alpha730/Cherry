# Deploying Cherry

Two services plus the existing Supabase project:

| Piece | Where | Notes |
|---|---|---|
| Backend (FastAPI, scheduler) | **Railway** (recommended) or Render | One instance, one worker, no `--reload` |
| Frontend (Next.js) | **Vercel** | Root directory `frontend/` |
| Database + auth | Supabase (already set up) | Migrations 0001–0003 already run |

## Railway or Render: which one

| | Railway | Render (free web service) |
|---|---|---|
| Cost | Trial credit, then Hobby plan ($5/month) | Free |
| Always on | Yes | Sleeps after 15 min without traffic; ~1 min cold start |
| Watchdog scheduler | Runs on time | Only runs while the service is awake, so daily checks can be missed |
| Live audits | Fine | Fine once awake (the SSE stream keeps it awake during an audit) |

**Recommendation: Railway**, because the watchdog scheduler needs an always-on process and a cold start in front
of judges is risky. Render free works for the demo itself if the instance is opened a minute before presenting.

## Backend (Railway)

1. New project → Deploy from GitHub repo `alpha730/Cherry-` → set **Root Directory** to `backend`.
2. Railway detects Python from `requirements.txt` and `.python-version` (3.14) and starts it from `Procfile`:
   `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (one worker, so jobs never run twice).
3. Variables (copy values from the local `.env`; key names are in `.env.example`):
   `SCRAPINGDOG_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_LIMITS`, `GEMINI_LIMITS`,
   `OPENROUTER_LIMITS`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY`, `RESEND_API_KEY`,
   `REAL_AI_QUERIES`, `SCRAPINGDOG_CONCURRENCY`, `SCRAPINGDOG_TIMEOUT_S`, `API_CACHE_TTL_HOURS`, `LLM_TIMEOUT_S`,
   `DEV_MODE=false` (production uses the full Flash models), and
   `CORS_ORIGINS=["https://<your-app>.vercel.app"]` (only the Vercel domain).
4. Generate a public domain (Settings → Networking) and check `https://<backend>/health`.

Render instead: New → Web Service → same repo, Root Directory `backend`, Build `pip install -r requirements.txt`,
Start = the `Procfile` command, same variables, plus `PYTHON_VERSION=3.14` if the `.python-version` file is not picked up.

## Frontend (Vercel)

1. Import the GitHub repo → **Root Directory** `frontend` → framework Next.js (auto-detected).
2. Environment variables (Production): `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`,
   `NEXT_PUBLIC_BACKEND_URL=https://<backend domain>`. Nothing else: `next.config.ts` only passes `NEXT_PUBLIC_*`
   keys, and backend secrets must never be added to Vercel.
3. Deploy, then put the final Vercel URL into the backend's `CORS_ORIGINS` and redeploy the backend.

## Supabase settings

1. Authentication → URL Configuration: **Site URL** = the Vercel URL; add `https://<your-app>.vercel.app/**` to
   Redirect URLs (keep `http://localhost:3000/**` for local work).
2. Google sign-in (optional; untested so far): Authentication → Providers → Google needs a Google Cloud OAuth
   client (ID + secret) with the Supabase callback URL as an authorised redirect URI.
3. Check the project is not paused (free projects pause after a week without activity) and that RLS is on for all
   tables (`0002_security.sql`).

## Final checks before the demo

- [ ] `https://<backend>/health` returns OK; the backend log shows the scheduler started once.
- [ ] Sign up, add a product and run one audit from an incognito window on the Vercel URL.
- [ ] Browser devtools: no request goes to the backend from any origin other than the Vercel domain (CORS).
- [ ] `backend/tests/test_no_direct_http.py` passes (no web requests outside `app/scrapingdog/`).
- [ ] Demo account created for judges.
- [ ] The last successful audit is kept as the recorded fallback (label it with its timestamp; never present it as live).
