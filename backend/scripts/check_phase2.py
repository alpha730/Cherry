"""Phase 2 live acceptance check: full audit (agents + Real-AI + evidence + verdict + score) per product.

    .venv/Scripts/python.exe scripts/check_phase2.py --link <url> [--link <url> ...] [--frontend http://localhost:3000]

Temporary users (prefix "e2e-test-") are created with the service-role admin API and deleted afterwards.
"""
import argparse
import asyncio
import json
import secrets
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from supabase import acreate_client  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402
from app.pipeline.scoring import faithful  # noqa: E402

R: list[tuple[str, str, bool, str]] = []


def rec(product, name, ok, ev):
    R.append((product, name, ok, ev))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n        {ev}")


async def sse_until_done(h, url, token):
    events = []
    async with h.stream("GET", url, params={"access_token": token}, timeout=None) as r:
        name = None
        async for line in r.aiter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:") and name:
                data = json.loads(line[5:].strip())
                events.append((name, data))
                if name in ("real_ai_done", "verdict_done", "score_done", "audit_done", "audit_failed"):
                    print(f"   event {name}: {json.dumps(data, ensure_ascii=False)[:220]}")
                if name in ("audit_done", "audit_failed"):
                    return events
    return events


async def one(h, db, token, link, frontend):
    H = {"Authorization": f"Bearer {token}"}
    p = await h.post("/products", json={"link": link}, headers=H)
    pj = p.json()
    tag = pj.get("asin", link)
    print(f"\n######## {tag} {pj.get('snapshot', {}).get('title', '')[:70]}")
    au = (await h.post("/audits", json={"tracked_product_id": pj["id"]}, headers=H)).json()
    t0 = time.perf_counter()
    ev = await sse_until_done(h, f"/audits/{au['id']}/stream", token)
    wall = time.perf_counter() - t0
    names = [n for n, _ in ev]
    res = (await h.get(f"/audits/{au['id']}/results", headers=H)).json()
    rai = (await h.get(f"/audits/{au['id']}/real-ai", headers=H)).json()
    s = res.get("score") or {}

    # 1) real-AI answers stored + displayed
    db_rows = (await db.table("real_ai_checks").select("engine,mentioned,match_method").eq("audit_id", au["id"]).execute()).data
    eng = {e["engine"]: e for e in rai["engines"]}
    ai_n = sum(1 for c in rai["checks"] if c["engine"] == "ai_mode")
    rec(tag, "Real-AI answers stored and returned (AI Mode; ChatGPT while unavailable)",
        ai_n == len(rai["personas"]) == 8 and len(db_rows) == len(rai["checks"]),
        f"AI Mode answers {ai_n}/8, ChatGPT {eng.get('chatgpt', {}).get('answered')} "
        f"(available={eng.get('chatgpt', {}).get('available')}, error={eng.get('chatgpt', {}).get('error')}); "
        f"real_ai_checks rows={len(db_rows)}; methods={sorted({c['match_method'] for c in rai['checks']})}")

    # 2) mention samples for manual review
    print("   mention samples (manual check):")
    brand = (rai.get("seller_brand") or "").lower()
    for c in rai["checks"][:5]:
        ans = c["answer"].lower()
        print(f"     - {c['persona_id']} [{c['engine']}] mentioned={c['mentioned']} method={c['match_method']} "
              f"fuzzy={c.get('fuzzy_score')} | brand '{brand}' in answer: {brand in ans if brand else 'n/a'} | "
              f"asin in answer: {res['snapshot']['asin'].lower() in ans} | matched: {(c.get('matched_text') or '')[:90]!r}")

    # 3) faithfulness: every number in every shown reason exists in the evidence
    v = res.get("verdict") or {}
    allowed = {round(abs(float(x)), 1) for r in v.get("evidence_table", []) for x in r["numbers"]}
    allowed |= {float(len(r["agents"])) for r in v.get("evidence_table", [])} | {float(s.get("n_agents", 0))}
    bad = [(x["reason"], faithful(x["reason"], allowed)) for x in v.get("reasons", [])]
    bad = [b for b in bad if b[1]]
    rec(tag, "Every number in every shown reason exists in the evidence table",
        bool(v.get("reasons")) and not bad,
        f"{len(v.get('reasons', []))} reasons shown, {len(v.get('dropped_reasons', []))} dropped by filter, "
        f"{len(v.get('evidence_table', []))} evidence rows; violations={bad}; verdict error={v.get('error')}; "
        f"reasons={[x['reason'] for x in v.get('reasons', [])]}")

    # 4) score = hand calculation from stored runs + checks
    seller = res["snapshot"]["asin"]
    done = [r["result"] for r in res["runs"] if r["status"] == "done" and r["result"]]
    n = len(done)
    if not n:
        rec(tag, "Score and rates match a hand calculation from stored data", False,
            f"no completed agents; audit status={res['audit']['status']} error={res['audit'].get('error')}")
        return
    D = sum(r["discovered"] for r in done) / n
    S_ = sum(seller in r["top3"] for r in done) / n
    P = sum(r["pick_asin"] == seller for r in done) / n
    Rr = sum(c["mentioned"] for c in rai["checks"]) / len(rai["checks"]) if rai["checks"] else 0
    w = get_settings()
    hand = round(100 * (w.weight_discovery * D + w.weight_shortlist * S_ + w.weight_pick * P + w.weight_real_ai * Rr), 1)
    rec(tag, "Score and rates match a hand calculation from stored data",
        abs(hand - s.get("cherry_score", -1)) < 0.11,
        f"hand: 100*(0.15*{D:.3f}+0.25*{S_:.3f}+0.40*{P:.3f}+0.20*{Rr:.3f}) = {hand}; API cherry_score={s.get('cherry_score')}; "
        f"D={s.get('discovered_n')}/{n} S={s.get('shortlisted_n')}/{n} P={s.get('picked_n')}/{n} R={s.get('real_ai_mentions')}/{s.get('real_ai_answers')}")

    # 5) results + real-ai render data + SSE events + trail
    tr_fields = [f"product:{seller}", "market", "search:p1", "ai_mode:p1"]
    trails = {}
    for f in tr_fields:
        t = (await h.get(f"/audits/{au['id']}/trail", params={"field": f}, headers=H)).json()
        trails[f] = [(c["api"], c["credits"], c["cached"]) for c in t.get("calls", [])]
    pages = {}
    if frontend:
        async with httpx.AsyncClient(timeout=30) as fh:
            for path in (f"/audits/{au['id']}/results", f"/audits/{au['id']}/real-ai"):
                pages[path.split("/")[-1]] = (await fh.get(frontend + path)).status_code
    ok5 = (res["audit"]["status"] == "done" and s and len(res["per_query"]) == 8 and all(trails.values())
           and all(e in names for e in ("real_ai_done", "verdict_done", "score_done")) and all(v == 200 for v in pages.values()))
    rec(tag, "Results + Real AI data served; SSE real_ai_done/verdict_done/score_done; API trail resolves",
        bool(ok5), f"status={res['audit']['status']} score={s.get('cherry_score')} picks={len(res['picks'])} "
                   f"per_query={[q['outcome'] for q in res['per_query']]}; trail={trails}; page HTTP={pages}; "
                   f"credits={res['audit']['credits_used']}; wall={wall:.0f}s")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--link", action="append", required=True)
    ap.add_argument("--backend", default="http://localhost:8000")
    ap.add_argument("--frontend", default="")
    a = ap.parse_args()
    s = get_settings()
    db = await get_service_client()
    email, pw = f"e2e-test-{uuid.uuid4().hex[:8]}@example.com", secrets.token_urlsafe(18)
    u = await db.auth.admin.create_user({"email": email, "password": pw, "email_confirm": True})
    try:
        c = await acreate_client(s.supabase_url, s.supabase_anon_key)
        token = (await c.auth.sign_in_with_password({"email": email, "password": pw})).session.access_token
        async with httpx.AsyncClient(base_url=a.backend, timeout=180) as h:
            for link in a.link:
                await one(h, db, token, link, a.frontend)
    finally:
        await db.auth.admin.delete_user(u.user.id)
        print(f"\ndeleted temporary user {email}")
    print("\nSUMMARY")
    for prod, n, ok, _ in R:
        print(f"  {'PASS' if ok else 'FAIL'}  [{prod}] {n}")
    return 0 if all(ok for *_, ok, _ in R) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main()))
