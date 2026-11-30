"""Phase 3 live acceptance check (fix + verifier + re-run) on the eval user's latest finished audits.

    .venv/Scripts/python.exe scripts/check_phase3.py --asin <ASIN> [--asin ...] [--frontend http://localhost:3000]
"""
import argparse
import asyncio
import json
import secrets
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from supabase import acreate_client  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402
from app.pipeline.fixer import all_sources, banned_hits, contains  # noqa: E402
from app.schemas.product import ProductSnapshot  # noqa: E402

EVAL_EMAIL = "cherry-eval@example.com"
R: list[tuple[str, str, bool, str]] = []
TABLE: list[str] = []


def rec(p, n, ok, ev):
    R.append((p, n, ok, ev))
    print(f"[{'PASS' if ok else 'FAIL'}] {n}\n        {ev}")


async def wait_fix(h, audit_id, token):
    async with h.stream("GET", f"/audits/{audit_id}/fix/stream", params={"access_token": token}, timeout=None) as r:
        name = None
        async for line in r.aiter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:") and name:
                d = json.loads(line[5:].strip())
                if name in ("fix_ready", "rerun_done", "fix_failed"):
                    print(f"   {name}: {d.get('message')}")
                if name in ("rerun_done", "fix_failed"):
                    return name


async def one(h, db, token, asin, frontend):
    H = {"Authorization": f"Bearer {token}"}
    audits = [a for a in (await h.get("/audits", headers=H)).json() if a["asin"] == asin and a["status"] == "done"]
    if not audits:
        rec(asin, "Finished audit available", False, "no finished audit for this ASIN under the eval user")
        return
    aid = audits[0]["id"]
    print(f"\n######## {asin} audit {aid}")
    calls_before = {c["id"] for c in (await db.table("api_calls").select("id").eq("audit_id", aid).execute()).data}
    st = await h.post(f"/audits/{aid}/fix", headers=H)
    if st.status_code != 200:
        rec(asin, "Fix started", False, f"HTTP {st.status_code} {st.text[:200]}")
        return
    end = await wait_fix(h, aid, token)
    f = (await h.get(f"/audits/{aid}/fix", headers=H)).json()
    fx = f.get("fix") or {}
    rec(asin, "Fix generated (at least one verified change; unverifiable bullets stay as they are)",
        end == "rerun_done" and f["status"] == "done" and bool(fx.get("title")) and len(f["changes"]) >= 1,
        f"status={f['status']} error={f.get('error')} changes={len(f['changes'])} bullets={len(fx.get('bullets', []))} "
        f"attributes={[(a['name'], a['value'], a['source']) for a in fx.get('attributes', [])]}")
    if f["status"] != "done":
        return
    print("   NEW TITLE:", fx["title"])
    for i, b in enumerate(fx["bullets"]):
        print(f"   BULLET {i + 1}: {b}")
    print("   SEARCH TERMS:", fx["search_terms"])
    print("   QUESTIONS:", fx["questions_for_seller"])
    print("   REMOVED:", [(r["location"], r["text"], r["why"][:40]) for r in fx["removed_claims"]])

    # zero unsupported claims remain: every unsupported claim's text is gone from the final text
    final = " ".join([fx["title"], *fx["bullets"]])
    remaining = [c["text"] for c in fx["claims"] if not c["supported"] and contains(final, c["text"])]
    sup = [c for c in fx["claims"] if c["supported"]]
    print("   claim spot check (supported, first 6):")
    for c in sup[:6]:
        print(f"     - [{c['location']}] {c['text']!r} <- {c['source']}: {c['quote']!r}")
    rec(asin, "Zero unsupported claims remain after the verifier",
        not remaining, f"{len(fx['claims'])} claims checked, {len(sup)} supported, "
                       f"{len(fx['claims']) - len(sup)} unsupported (removed), still present: {remaining}")

    # no competitor brands / banned superlatives / health claims anywhere in the output
    a = (await db.table("audits").select("snapshot").eq("id", aid).execute()).data[0]
    seller = ProductSnapshot.model_validate(a["snapshot"])
    runs = (await db.table("agent_runs").select("persona_id,status,steps").eq("audit_id", aid).eq("phase", "before").execute()).data
    insp = sorted({x for r in runs for s in r["steps"] if s["step_type"] == "inspect" for x in s["data"].get("inspected") or []} - {seller.asin})
    prows = (await db.table("products").select("snapshot").in_("asin", insp).execute()).data if insp else []
    brands = sorted({p["snapshot"].get("brand") for p in prows if p["snapshot"].get("brand")} - {seller.brand})
    out_text = " ".join([fx["title"], *fx["bullets"], *[f"{x['name']} {x['value']}" for x in fx["attributes"]],
                         *fx["search_terms"]])
    usp = (await db.table("tracked_products").select("usp").eq("asin", seller.asin).limit(1).execute()).data
    hits = banned_hits(out_text, brands, all_sources(seller, (usp[0]["usp"] if usp else None)))
    rec(asin, "No competitor brand names or banned superlatives / health claims in any output",
        not hits, f"competitor brands checked={brands}; hits={hits}")

    # re-run: same personas, cached competitors (no new product fetches), separate projected rates
    done_ids = sorted(r["persona_id"] for r in runs if r["status"] == "done")
    dec = f["decisions"]
    fixed_ids = sorted(d["persona_id"] for d in dec if d["mode"] == "fixed")
    ctrl_ids = sorted(d["persona_id"] for d in dec if d["mode"] == "control")
    new_calls = (await db.table("api_calls").select("id,api,cached,credits").eq("audit_id", aid).execute()).data
    new_calls = [c for c in new_calls if c["id"] not in calls_before]
    after_rows = (await db.table("agent_runs").select("persona_id").eq("audit_id", aid).eq("phase", "after").execute()).data
    rec(asin, "Re-run uses the same personas and cached competitors; projected rates separate from live",
        fixed_ids == done_ids == ctrl_ids and not new_calls and f["after"]["projected"] and not f["before"]["projected"]
        and len(after_rows) == len(done_ids),
        f"personas={done_ids}; fixed decisions={len(fixed_ids)}, control={len(ctrl_ids)}; new Scrapingdog calls during fix={new_calls}; "
        f"agent_runs phase=after rows={len(after_rows)}; errors={[d['persona_id'] for d in dec if d['error']]}")

    b, af, c = f["before"], f["after"], f["control"]
    rec(asin, "Discovery and real-AI unchanged in the projection",
        af["discovery"] == b["discovery"] and af["real_ai"] == b["real_ai"],
        f"D {b['discovery']}→{af['discovery']}, R {b['real_ai']}→{af['real_ai']} | score live {b['cherry_score']} → "
        f"projected {af['cherry_score']} (control {c['cherry_score']}); S {b['shortlisted_n']}/{b['n_agents']}→{af['shortlisted_n']}/{af['n_agents']} "
        f"(control {c['shortlisted_n']}); P {b['picked_n']}→{af['picked_n']} (control {c['picked_n']})")
    hb, ha, hc = f["held_out_before"], f["held_out_after"], f["held_out_control"]
    stored = (await db.table("fixes").select("data").eq("audit_id", aid).order("created_at", desc=True).limit(1).execute()).data[0]["data"]
    rec(asin, "Held-out result displayed and stored",
        bool(ha) and ha["n"] > 0 and stored.get("held_out_after") == ha,
        f"held-out picks: live {hb['picked_n']}/{hb['n']} → projected {ha['picked_n']}/{ha['n']} (control {hc['picked_n']}/{hc['n']})")

    # 3 votes per buyer, majority
    votes_ok = all(len(d["votes"]) == 3 for d in dec if not d["error"])
    rec(asin, "Every re-run decision has 3 votes (majority decides) for fixed and control",
        votes_ok, f"vote counts: {sorted({len(d['votes']) for d in dec})}; example {dec[0]['persona_id']} {dec[0]['mode']}: {dec[0]['votes']}")
    hl = f["headline"]
    TABLE.append(f"{asin} | held-out {hl['held_out_fixed_picks']}/{hl['held_out_n']} vs {hl['held_out_control_picks']}/{hl['held_out_n']} | "
                 f"all picks {hl['all_fixed_picks']}/{hl['all_n']} vs {hl['all_control_picks']}/{hl['all_n']} | "
                 f"shortlists {hl['all_fixed_shortlists']} vs {hl['all_control_shortlists']} | {hl['verdict']} | "
                 f"missed searches matched {f['missed_matched_before']}→{f['missed_matched_after']} of {f['missed_searches']}")
    for m in f["search_match"]:
        TABLE.append(f"    missed: “{m['query']}” key terms {m['key_terms']} → matched after {m['matched_after']} "
                     f"({'ALL' if m['matches_after'] else 'partial'}; before {len(m['matched_before'])}/{len(m['key_terms'])})")

    # yes/no: a "yes" becomes a seller-provided fact
    if f["yes_no"]:
        q = f["yes_no"][0]
        ans = (await h.post(f"/audits/{aid}/fix/answers", json={"answers": {q["id"]: "yes"}}, headers=H)).json()
        rec(asin, "Yes/no question answered 'yes' is saved as a seller fact", q["claim"] in ans.get("seller_facts", []),
            f"{len(f['yes_no'])} yes/no questions; answered yes to “{q['claim']}” -> seller_facts={ans.get('seller_facts')}")

    # accept / reject state + copy text
    ids = [ch["id"] for ch in f["changes"]]
    accept = [x for x in ids if x == "title" or x == "bullet:1"]
    rejected = [x for x in ids if x not in accept]
    acc = (await h.post(f"/audits/{aid}/fix/accept", json={"accepted": accept}, headers=H)).json()
    again = (await h.get(f"/audits/{aid}/fix", headers=H)).json()
    by = {ch["id"]: ch for ch in f["changes"]}
    txt = again["accepted_text"]
    ok_in = all(by[x]["after"] in txt for x in accept)
    ok_out = all(by[x]["after"] not in txt for x in rejected if by[x]["after"] not in [by[y]["after"] for y in accept])
    pages = {}
    if frontend:
        async with httpx.AsyncClient(timeout=30) as fh:
            pages["fix"] = (await fh.get(f"{frontend}/audits/{aid}/fix")).status_code
    rec(asin, "Accept/reject state saved and copy text has only accepted changes",
        again["accepted_changes"] == accept == acc["accepted_changes"] and ok_in and ok_out and all(v == 200 for v in pages.values()),
        f"accepted={again['accepted_changes']} rejected={len(rejected)}; accepted text in copy={ok_in}; rejected text absent={ok_out}; page HTTP={pages}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asin", action="append", required=True)
    ap.add_argument("--backend", default="http://localhost:8000")
    ap.add_argument("--frontend", default="")
    a = ap.parse_args()
    s = get_settings()
    db = await get_service_client()
    u = next(x for x in await db.auth.admin.list_users() if x.email == EVAL_EMAIL)
    pw = secrets.token_urlsafe(18)
    await db.auth.admin.update_user_by_id(u.id, {"password": pw})
    c = await acreate_client(s.supabase_url, s.supabase_anon_key)
    token = (await c.auth.sign_in_with_password({"email": EVAL_EMAIL, "password": pw})).session.access_token
    async with httpx.AsyncClient(base_url=a.backend, timeout=180) as h:
        for asin in a.asin:
            await one(h, db, token, asin, a.frontend)
    print("\nFIXED vs CONTROL + SEARCH MATCH")
    for line in TABLE:
        print("  " + line)
    print("\nSUMMARY")
    for p, n, ok, _ in R:
        print(f"  {'PASS' if ok else 'FAIL'}  [{p}] {n}")
    return 0 if all(ok for *_, ok, _ in R) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main()))
