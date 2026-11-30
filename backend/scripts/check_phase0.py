"""Phase 0 live acceptance checks (real Supabase, real Scrapingdog, real LLMs).

    .venv/Scripts/python.exe scripts/check_phase0.py --asin <ASIN> [--backend http://localhost:8000]

Creates two throwaway users (emails prefixed "rls-test-") with the service-role admin API for the
RLS check and deletes them afterwards (their rows cascade away). Prints evidence for each check.
"""
import argparse
import asyncio
import secrets
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from supabase import acreate_client  # noqa: E402

from app.core import config  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402
from app.llm.ratelimit import LimiterRegistry, SupabaseQuotaStore  # noqa: E402
from app.llm.router import LLMRouter, SupabaseLLMCallStore  # noqa: E402
from app.schemas import CategoryOutput  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, evidence: str) -> None:
    RESULTS.append((name, ok, evidence))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n        {evidence}")


async def check_tables(db) -> None:
    tables = ["profiles", "stores", "tracked_products", "products", "audits", "personas", "agent_runs",
              "real_ai_checks", "verdicts", "fixes", "api_cache", "api_calls", "watch_jobs", "usage",
              "llm_quota_state", "llm_calls"]
    missing = []
    for t in tables:
        try:
            await db.table(t).select("*", count="exact").limit(0).execute()
        except Exception:
            missing.append(t)
    record("All 16 tables exist", not missing, f"missing: {missing or 'none'}")


async def check_health_and_cache(db, backend: str, asin: str) -> None:
    async with httpx.AsyncClient(timeout=90) as h:
        r0 = await h.get(f"{backend}/health")
        record("GET /health", r0.status_code == 200 and r0.json() == {"status": "ok"}, f"{r0.status_code} {r0.text}")
        # clear any earlier cache row for this ASIN so the first call is a real Scrapingdog call
        from app.scrapingdog.client import cache_key_for
        from app.scrapingdog.http import build_params
        key = cache_key_for("amazon_product", build_params("amazon_product", {"asin": asin}))
        await db.table("api_cache").delete().eq("cache_key", key).execute()

        r1 = await h.get(f"{backend}/health/scrapingdog", params={"asin": asin})
        r2 = await h.get(f"{backend}/health/scrapingdog", params={"asin": asin})
    j1, j2 = r1.json(), r2.json()
    record("GET /health/scrapingdog returns the real title", r1.status_code == 200 and bool(j1.get("title")),
           f"HTTP {r1.status_code}: {j1}")
    calls = (await db.table("api_calls").select("id,api,params,credits,cached,status,latency_ms,cache_key")
             .eq("cache_key", key).order("id", desc=True).limit(2).execute()).data
    calls = list(reversed(calls))
    ok = (len(calls) == 2 and calls[0]["credits"] == 1 and not calls[0]["cached"]
          and calls[1]["cached"] and calls[1]["credits"] == 0 and j2.get("cached") is True)
    record("api_calls credits=1, second call served from api_cache", ok,
           f"api_calls rows: {calls} | second response cached={j2.get('cached')}")
    cache_row = (await db.table("api_cache").select("cache_key,api,params,created_at").eq("cache_key", key).execute()).data
    s = config.get_settings()
    leak = any(s.scrapingdog_api_key in str(x) for x in calls + cache_row)
    record("No Scrapingdog key in api_calls / api_cache rows", not leak and bool(cache_row),
           f"api_cache row: {cache_row}")


async def check_rls(db) -> None:
    s = config.get_settings()
    tag = uuid.uuid4().hex[:8]
    users = []
    try:
        for who in ("a", "b"):
            email = f"rls-test-{who}-{tag}@example.com"
            pw = secrets.token_urlsafe(18)
            u = await db.auth.admin.create_user({"email": email, "password": pw, "email_confirm": True})
            users.append((u.user.id, email, pw))
        await asyncio.sleep(1)
        prof = (await db.table("profiles").select("id,email").in_("id", [u[0] for u in users]).execute()).data
        record("Signup trigger creates a profiles row", len(prof) == 2, f"profiles rows: {prof}")

        clients = []
        for uid, email, pw in users:
            c = await acreate_client(s.supabase_url, s.supabase_anon_key)
            await c.auth.sign_in_with_password({"email": email, "password": pw})
            clients.append(c)
        a, b = clients
        ins = await a.table("tracked_products").insert(
            {"asin": f"RLS{tag[:7]}".upper(), "link": "rls-check", "domain": "in"}).execute()
        row_id = ins.data[0]["id"]
        a_sees = (await a.table("tracked_products").select("id").eq("id", row_id).execute()).data
        b_sees = (await b.table("tracked_products").select("id").eq("id", row_id).execute()).data
        b_profiles = (await b.table("profiles").select("id").execute()).data
        b_upd = (await b.table("tracked_products").update({"usp": "hijack"}).eq("id", row_id).execute()).data
        try:
            await b.table("tracked_products").insert({"asin": "X", "link": "x", "user_id": users[0][0]}).execute()
            b_forge = "INSERTED (bad)"
        except Exception as e:
            b_forge = f"rejected ({str(e)[:70]})"
        try:
            q = (await b.table("llm_quota_state").select("*").execute()).data
            quota = f"returned {len(q)} rows"
        except Exception as e:
            quota = f"denied ({str(e)[:60]})"
        ok = (len(a_sees) == 1 and b_sees == [] and b_upd == [] and len(b_profiles) == 1
              and b_profiles[0]["id"] == users[1][0] and b_forge.startswith("rejected"))
        record("RLS: user B cannot read/update/forge user A's rows", ok,
               f"A sees own row: {len(a_sees)} | B sees A's row: {len(b_sees)} | B update affected: {len(b_upd)} | "
               f"B sees profiles: {len(b_profiles)} (own only) | B insert as A: {b_forge} | B on llm_quota_state: {quota}")
    finally:
        for uid, email, _ in users:
            await db.auth.admin.delete_user(uid)
        left = (await db.table("profiles").select("id").in_("id", [u[0] for u in users] or ["-"]).execute()).data
        record("Test users deleted (rows cascaded)", left == [], f"deleted {[u[1] for u in users]}; profiles left: {left}")


async def check_llm() -> None:
    s = config.get_settings()
    router = LLMRouter(LimiterRegistry(SupabaseQuotaStore()), SupabaseLLMCallStore())
    await router.registry.load_persisted()
    system = "You label e-commerce products. Return the product category and 3 short search keywords."
    user = "Product title: <data label=\"title\">stainless steel pressure cooker 5 litre</data>"
    obj, meta = await router.run_structured("category", system, user, CategoryOutput, max_output_tokens=1500)
    record("LLM wrapper returns a validated Pydantic object", isinstance(obj, CategoryOutput),
           f"{type(obj).__name__}={obj.model_dump()} via {meta.provider}:{meta.model} in {meta.latency_ms} ms")

    # Force the primary to fail: point the route's first target at a model id that does not exist.
    real_first = config.route_targets("category")[1]
    s.llm_routes["category_forced_fail"] = ["groq:does-not-exist-model", f"{real_first[0]}:{real_first[1]}"]
    s.groq_limits["does-not-exist-model"] = config.ModelLimits(rpm=5, tpm=1000, rpd=5)
    switches = []

    async def on_switch(frm, to, reason):
        switches.append((frm, to, reason))

    obj2, meta2 = await router.run_structured("category_forced_fail", system, user, CategoryOutput,
                                              max_output_tokens=1500, on_switch=on_switch)
    record("Forcing the primary to fail uses the fallback", meta2.model == real_first[1] and len(switches) == 1,
           f"switch event: {switches} -> answered by {meta2.provider}:{meta2.model}: {obj2.model_dump()}")
    db = await get_service_client()
    rows = (await db.table("llm_calls").select("job,provider,model,status,latency_ms").order("id", desc=True)
            .limit(3).execute()).data
    record("LLM calls logged to llm_calls", len(rows) >= 2, f"latest rows: {rows}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asin", required=True)
    ap.add_argument("--backend", default="http://localhost:8000")
    ap.add_argument("--skip", default="", help="comma list: tables,health,rls,llm")
    a = ap.parse_args()
    skip = set(filter(None, a.skip.split(",")))
    db = await get_service_client()
    if "tables" not in skip:
        await check_tables(db)
    if "health" not in skip:
        await check_health_and_cache(db, a.backend, a.asin)
    if "rls" not in skip:
        await check_rls(db)
    if "llm" not in skip:
        await check_llm()
    print("\nSUMMARY")
    for n, ok, _ in RESULTS:
        print(f"  {'PASS' if ok else 'FAIL'}  {n}")
    return 0 if all(ok for _, ok, _ in RESULTS) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    setup_logging()
    sys.exit(asyncio.run(main()))
