# Phase 5 — Ship (Hours 10–12)

> Read `00-PROJECT-CONTEXT.md` first. No new features in this phase — only deploy, landing page, docs and demo readiness.

## Goal
A live URL that works for any judge, a clear README, a pitch deck, a backup video, and a rehearsed 2-minute story (see `PITCH-AND-JUDGING.md`).

## Backend tasks
1. Deploy to Railway or Render. Set all environment variables from `.env.example`.
2. Configure CORS to allow only the Vercel domain.
3. Confirm the scheduler runs in production (one worker only, so jobs do not run twice).
4. Confirm Supabase project is not paused and RLS is on.
5. Final check: no direct web requests outside `app/scrapingdog/`; no mock or seed data anywhere.

## Frontend tasks
1. **Landing page** (`/`):
   - Hero: the problem in one line ("AI shopping agents are choosing what India buys. Are they choosing you?") + "Audit my product" button.
   - How it works: 3 steps (paste link → AI buyers shop live → get score and fix).
   - A real screenshot of the live audit screen.
   - Footer: "Built with Scrapingdog" credit.
2. Deploy to Vercel with production env vars (Supabase URL + anon key, backend URL).
3. Create a demo account live during the event for judges.
4. Final visual pass across all screens.

## README (repo root)
- What Cherry does (3 lines) and who it is for.
- Architecture diagram (export from the plan doc) and data flow.
- Scrapingdog APIs used and why each one.
- Free LLM stack and fallback routing.
- How scoring works (formula + rates).
- Evaluation results (copy from `eval/results.md`).
- How to run locally (env vars, commands).
- **How AI coding tools were used** (hackathon rule).
- Known limits: Amazon reviews API unavailable; projected vs live score; Amazon.in only for now.

## Demo readiness
1. **Pitch deck** (9 slides, one per judging criterion): Problem (with sources) → Solution and approach → Live demo → Workable (eval numbers) → Best use of Scrapingdog (6 APIs, credit meter, API trail) → Target audience and benefit → Pros and cons → Future → Team.
2. **Backup video** (2 min): screen recording of a full real audit → results → fix.
3. **Recorded live run:** keep the last successful real audit in the DB; if venue Wi-Fi fails, open it and label it with its timestamp. Never present it as live.
4. **Rehearse twice** with a timer: 2 minutes total, following the script in `PITCH-AND-JUDGING.md`; live audit started in the first 40 seconds so it finishes during the talk.
5. Have a phone hotspot ready.

## Submission checklist
- [ ] GitHub repo link (public or shared with organisers)
- [ ] Live URL works in an incognito window
- [ ] Pitch deck uploaded
- [ ] Backup video uploaded
- [ ] README complete, including AI-tool usage
- [ ] Submitted before the deadline
