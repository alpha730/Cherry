"""Phase 1 live end-to-end check through the real API + SSE stream.

    .venv/Scripts/python.exe scripts/check_phase1.py --link <amazon.in product link> [--keep]

Creates a temporary user (email prefix "e2e-test-") with the service-role admin API, adds the
product, runs one audit, consumes the SSE stream, verifies the Phase 1 acceptance items, then
deletes the user (all rows cascade) unless --keep.
"""
import argparse
import asyncio
import json
import secrets
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from supabase import acreate_client  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402

R: list[tuple[str, bool, str]] = []


def rec(name, ok, ev):
    R.append((name, ok, ev))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n        {ev}")


async def sse(h: httpx.AsyncClient, url: str, token: str):
    async with h.stream("GET", url, params={"access_token": token}, timeout=None) as r:
        name, data = None, []
        async for line in r.aiter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
            elif line == "" and name:
                yield name, json.loads("\n".join(data))
                name, data = None, []


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--link", required=True)
    ap.add_argument("--backend", default="http://localhost:8000")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    s = get_settings()
    db = await get_service_client()
    email = f"e2e-test-{uuid.uuid4().hex[:8]}@example.com"
    pw = secrets.token_urlsafe(18)
    u = await db.auth.admin.create_user({"email": email, "password": pw, "email_confirm": True})
    uid = u.user.id
    try:
        c = await acreate_client(s.supabase_url, s.supabase_anon_key)
        token = (await c.auth.sign_in_with_password({"email": email, "password": pw})).session.access_token
        H = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(base_url=a.backend, timeout=120) as h:
            bad = await h.post("/products", json={"link": "https://www.flipkart.com/x/p/itm1"}, headers=H)
            rec("Non-Amazon.in link rejected with a clear error", bad.status_code == 422, f"{bad.status_code} {bad.json()}")
            noauth = await h.get("/products")
            rec("API requires a session", noauth.status_code == 401, f"{noauth.status_code} {noauth.json()}")

            t0 = time.perf_counter()
            p = await h.post("/products", json={"link": a.link}, headers=H)
            pj = p.json()
            ok = p.status_code == 200 and pj["snapshot"]["title"]
            rec("Product link -> real snapshot + listing checks", bool(ok),
                f"{p.status_code} asin={pj.get('asin')} title={pj.get('snapshot', {}).get('title', '')[:70]!r} "
                f"price={pj.get('snapshot', {}).get('price')} rating={pj.get('snapshot', {}).get('rating')} "
                f"reviews={pj.get('snapshot', {}).get('review_count')} checks={pj.get('checks')} ({time.perf_counter() - t0:.1f}s)")
            if not ok:
                return 1

            au = (await h.post("/audits", json={"tracked_product_id": pj["id"]}, headers=H)).json()
            t0 = time.perf_counter()
            counts: Counter = Counter()
            first_step_at: dict[str, float] = {}
            agent_meta: dict[str, dict] = {}
            done_at: dict[str, float] = {}
            last_credit = 0
            final = None
            async for name, data in sse(h, f"/audits/{au['id']}/stream", token):
                counts[name] += 1
                el = time.perf_counter() - t0
                if name == "agent_step":
                    first_step_at.setdefault(data["persona_id"], el)
                    print(f"   {el:6.1f}s {data['persona_id']} [{data['step_type']}] {data['message']}")
                elif name in ("agent_done", "agent_failed"):
                    done_at[data["persona_id"]] = el
                    if name == "agent_done":
                        agent_meta[data["persona_id"]] = {"llm_calls": data.get("llm_calls"), "llm_s": data.get("llm_seconds")}
                    print(f"   {el:6.1f}s {data['persona_id']} {name.upper()} {data.get('pick_asin') or data.get('error')}")
                elif name == "credits_update":
                    last_credit = data["credits_used"]
                elif name in ("audit_step", "persona_created", "audit_started"):
                    msg = data.get("message") or data.get("query") or ""
                    print(f"   {el:6.1f}s {name} {msg}")
                elif name in ("audit_done", "audit_failed"):
                    final = (name, data)
                    print(f"   {el:6.1f}s {name} {data}")
                    break
            wall = time.perf_counter() - t0
            print(f"   events: {dict(counts)}")

            d = (await h.get(f"/audits/{au['id']}", headers=H)).json()
        personas = d["personas"]
        qs = [p["query"] for p in personas]
        rec("8 personas created, distinct, saved", len(personas) == 8 and len(set(qs)) == 8,
            f"{len(personas)} personas; splits={Counter(p['split'] for p in personas)}; budgets={[p['budget_inr'] for p in personas]}; "
            f"styles={Counter(p['query_style'] for p in personas)}; queries={qs}")
        starts = sorted(first_step_at.values())
        rec("All 8 agents run in parallel, live steps streamed",
            len(first_step_at) == 8 and counts["agent_step"] >= 8 * 5 and (starts[-1] - starts[0] if starts else 99) < 30,
            f"first-step times (s): {[round(x, 1) for x in starts]}; agent_step events: {counts['agent_step']}")
        runs = d["runs"]
        okruns = [r for r in runs if r["status"] == "done"]
        quote_lines, reasks, dropped_total = [], 0, 0
        for r in okruns:
            dec = next(st for st in r["steps"] if st["step_type"] == "decide")
            qc = dec["data"]["quote_check"]
            reasks += bool(dec["data"].get("reasked"))
            dropped_total += len(dec["data"].get("dropped_reasons") or [])
            kept = r["result"]["per_candidate_reasons"]
            quote_lines.append(f"{r['persona_id']}: {len(kept)} verified reasons"
                               + (f", {len(dec['data']['dropped_reasons'])} dropped" if dec["data"].get("dropped_reasons") else "")
                               + (" (re-asked)" if dec["data"].get("reasked") else ""))
        failed_runs = [(r["persona_id"], r["error"]) for r in runs if r["status"] == "failed"]
        rec("Each agent ends with a pick whose reasons quote real field values",
            len(okruns) == 8 and all(r["result"]["pick_asin"] and r["result"]["per_candidate_reasons"] for r in okruns),
            f"done={len(okruns)}/8, failed={failed_runs}; re-asked={reasks}, reasons dropped={dropped_total}; " + "; ".join(quote_lines))
        undiscovered = [r for r in okruns if not r["result"]["discovered"]]
        rec("Not-discovered products get a head-to-head result",
            bool(okruns) and all(r["result"]["head_to_head_pick"] for r in undiscovered),
            f"not discovered: {[r['persona_id'] for r in undiscovered]}; h2h picks: "
            f"{[(r['persona_id'], r['result']['head_to_head_pick']) for r in undiscovered]}; "
            f"discovered: {[(r['persona_id'], r['result']['organic_position']) for r in okruns if r['result']['discovered']]}")
        def expected(r):
            base = 2 if r["result"]["discovered"] else 3
            return base, base * 2
        llm_ok = bool(okruns) and all(expected(r)[0] <= (agent_meta.get(r["persona_id"], {}).get("llm_calls") or 0) <= expected(r)[1]
                                      for r in okruns)
        rec("LLM calls per agent: 2 (+1 head-to-head if not discovered, +1 re-ask per unverified answer); LLM time <= 60 s",
            llm_ok and all((m.get("llm_s") or 0) <= 60 for m in agent_meta.values()),
            f"{ {k: v for k, v in sorted(agent_meta.items())} }")
        calls = (await db.table("api_calls").select("api,credits,cached").eq("audit_id", au["id"]).execute()).data
        total = sum(c["credits"] for c in calls)
        rec("Credits per audit on screen (SSE) and in api_calls",
            total == d["audit"]["credits_used"] and total > 0 and final and final[1].get("credits_used") == total
            and last_credit == total,
            f"api_calls: {len(calls)} calls, {total} credits ({Counter((c['api'], c['cached']) for c in calls)}); "
            f"audit.credits_used={d['audit']['credits_used']}; last SSE credits_update={last_credit}; audit_done credits={final and final[1].get('credits_used')}")
        llm = (await db.table("llm_calls").select("job,provider,model,status").eq("audit_id", au["id"]).execute()).data
        switches = sum(1 for r in runs for st in r["steps"] if st["step_type"] == "model_switch")
        shopping = sum(1 for c in calls if c["api"] == "google_shopping")
        rec("One shared Google Shopping call per audit", shopping == 1, f"google_shopping calls logged for this audit: {shopping}")
        rec("Full run under 3 minutes", wall < 180 and final is not None and final[0] == "audit_done",
            f"wall time {wall:.1f}s; llm_calls={len(llm)} {Counter((x['model'], x['status']) for x in llm)}; model_switch steps={switches}")
    finally:
        if not a.keep:
            await db.auth.admin.delete_user(uid)
            print(f"deleted temporary user {email}")
    print("\nSUMMARY")
    for n, ok, _ in R:
        print(f"  {'PASS' if ok else 'FAIL'}  {n}")
    return 0 if all(ok for _, ok, _ in R) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main()))
