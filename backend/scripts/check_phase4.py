"""Phase 4 acceptance checks (live; nothing mocked).

    .venv/Scripts/python.exe scripts/check_phase4.py --asin B00TE7QY7S [--frontend http://localhost:3000] [--only api|ui|eval]

1. Watchdog "Run now" (API) -> a new history point of kind watchdog_daily with a fresh (uncached) product fetch.
2. Alert email: a second daily run in-process with the score threshold lowered to 0 -> an alert row sent via Resend,
   then Resend's own record of that email is read back.
3. Usage limit: a throwaway e2e-test- user at the free-plan limit gets HTTP 402 with a clear message (user deleted after).
4. eval/results.md has real numbers for every metric.
5. Screens (headless Chrome via Playwright): loading, empty, error and phone width (390 px, no horizontal scroll).
   Every request that is not localhost or the Supabase project is blocked, so the browser fetches nothing from Amazon.
"""
import argparse
import asyncio
import re
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from supabase import acreate_client  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402

EVAL_EMAIL = "cherry-eval@example.com"
SHOTS = Path(__file__).resolve().parent.parent / "eval" / "screens"
RESULTS: list[tuple[str, bool, str]] = []


def rec(name, ok, ev):
    RESULTS.append((name, bool(ok), ev))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n       {ev}")


async def sign_in(email: str, create: bool = False) -> tuple[str, str, str]:
    """(user_id, password, access_token). The password is reset on every run and never printed."""
    s = get_settings()
    db = await get_service_client()
    u = next((x for x in await db.auth.admin.list_users() if x.email == email), None)
    pw = secrets.token_urlsafe(18)
    if u:
        await db.auth.admin.update_user_by_id(u.id, {"password": pw})
        uid = u.id
    elif create:
        uid = (await db.auth.admin.create_user({"email": email, "password": pw, "email_confirm": True})).user.id
    else:
        raise SystemExit(f"user {email} does not exist")
    c = await acreate_client(s.supabase_url, s.supabase_anon_key)
    return uid, pw, (await c.auth.sign_in_with_password({"email": email, "password": pw})).session.access_token


def mask_email(e: str) -> str:
    name, _, dom = e.partition("@")
    return f"{name[:2]}***@{dom}"


# ------------------------------------------------------------------------------------------- API
async def api_checks(backend: str, asin: str, alert_email: str, alert_only: bool = False) -> None:
    s = get_settings()
    db = await get_service_client()
    _, _, token = await sign_in(EVAL_EMAIL)
    H = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(base_url=backend, timeout=900) as h:  # run-now waits for the whole check
        tp = next((p for p in (await h.get("/products", headers=H)).json() if p["asin"] == asin), None)
        if not tp:
            rec("Watchdog run-now", False, f"{asin} is not tracked by the eval user")
            return
        pid = tp["id"]
        email = alert_email  # given by the user (their Resend account email); never invented
        print("   alert email:", mask_email(email))
        cap = 400  # test-only cap (several checks ran today on this product); restored to 120 after
        # ONE email per test run, globally: run-now executes in the server process, so it runs with NO alert
        # email (its alerts are recorded as skipped); only the in-process check below may send, once.
        w = await h.post(f"/products/{pid}/watch", headers=H,
                         json={"enabled": True, "cadence": "daily", "alert_email": None, "daily_credit_cap": cap})
        print("   watch:", w.status_code, {k: v for k, v in w.json().items() if k != "alert_email"})
        before = (await h.get(f"/products/{pid}/history", headers=H)).json()["points"]
        if alert_only:
            return await _alert_and_usage(h, H, db, s, pid, email, cap, asin, usage=False)
        r = await h.post(f"/products/{pid}/watch/run-now", headers=H)
        print("   run-now:", r.status_code, r.text[:200])
        t0, new = time.time(), None
        while time.time() - t0 < 900:
            await asyncio.sleep(10)
            pts = (await h.get(f"/products/{pid}/history", headers=H)).json()["points"]
            new = next((p for p in pts if p["audit_id"] not in {b["audit_id"] for b in before}), None)
            job = (await h.get(f"/products/{pid}/watch", headers=H)).json()
            if new or (job.get("last_status") or "").startswith(("failed", "skipped")):
                break
        calls = (await db.table("api_calls").select("api,cached,credits").eq("audit_id", new["audit_id"]).execute()).data if new else []
        fresh = [c for c in calls if c["api"] == "amazon_product" and not c["cached"]]
        rec("Watchdog \"Run now\" produces a new history point with real data",
            new and new["kind"] == "watchdog_daily" and fresh and new["credits_used"] > 0,
            f"points {len(before)} -> {len(before) + bool(new)}; new={new}; calls={calls}; last_status={job.get('last_status')}")

        return await _alert_and_usage(h, H, db, s, pid, email, cap, asin, usage=True)


async def _alert_and_usage(h, H, db, s, pid, email, cap, asin, usage: bool) -> None:
    if True:
        # ---- alert with a lowered threshold (in-process, same code path the scheduler uses)
        await h.post(f"/products/{pid}/watch", headers=H,
                     json={"enabled": True, "cadence": "daily", "alert_email": email, "daily_credit_cap": cap})
        from app.jobs import watchdog
        s.alert_score_points = 0.0
        # exactly ONE real email in this test: the first alert is sent, any further ones are recorded as skipped
        real_send, sends = watchdog.send_alert, []

        async def one_email(db_, **kw):
            if sends:
                row = {k: kw[k] for k in ("user_id", "tracked_product_id", "audit_id", "kind", "message", "email")}
                row |= {"status": "skipped", "error": "acceptance test sends one email only"}
                await db_.table("alerts").insert(row).execute()
                return row
            sends.append(kw["kind"])
            return await real_send(db_, **kw)
        watchdog.send_alert = one_email
        try:
            out = await watchdog.run_daily(pid)
        finally:
            watchdog.send_alert = real_send
        alerts = out.get("alerts") or []
        sent = [a for a in alerts if a["status"] == "sent"]
        print("   daily #2:", {k: v for k, v in out.items() if k != "alerts"})
        for a in alerts:
            print("   alert:", a["kind"], a["status"], a.get("error") or a.get("provider_id"), "|", a["message"])
        delivered = None
        if sent:
            async with httpx.AsyncClient(timeout=30) as rh:
                rr = await rh.get(f"{s.resend_base_url}/emails/{sent[0]['provider_id']}",
                                  headers={"Authorization": f"Bearer {s.resend_api_key}"})
            delivered = {k: rr.json().get(k) for k in ("last_event", "created_at", "subject")} if rr.status_code == 200 else rr.status_code
        rec("An alert email is sent when a threshold is crossed (threshold lowered to 0 points)",
            bool(sent), f"alerts={[(a['kind'], a['status']) for a in alerts]}; Resend record={delivered}")
        await h.post(f"/products/{pid}/watch", headers=H,
                    json={"enabled": True, "cadence": "daily", "alert_email": email, "daily_credit_cap": 120})

        if not usage:
            return
        # ---- usage limit with a throwaway user
        e2e = f"e2e-test-{secrets.token_hex(4)}@example.com"
        uid, _, tok = await sign_in(e2e, create=True)
        H2 = {"Authorization": f"Bearer {tok}"}
        try:
            p2 = (await h.post("/products", headers=H2, json={"link": f"https://www.amazon.in/dp/{asin}"})).json()
            await db.table("audits").insert([{"user_id": uid, "tracked_product_id": p2["id"], "status": "done",
                                              "kind": "manual", "error": "e2e-test usage-limit fixture"}
                                             for _ in range(s.free_audits_per_month)]).execute()
            u = (await h.get("/usage", headers=H2)).json()
            r = await h.post("/audits", headers=H2, json={"tracked_product_id": p2["id"]})
            rec("Usage limit blocks the next audit with a clear message",
                r.status_code == 402 and "limit" in r.text.lower(),
                f"usage={u}; POST /audits -> {r.status_code} {r.json().get('detail')}")
        finally:
            await db.table("audits").delete().eq("user_id", uid).execute()
            await db.table("tracked_products").delete().eq("user_id", uid).execute()
            await db.table("usage").delete().eq("user_id", uid).execute()
            await db.auth.admin.delete_user(uid)
            print("   deleted", e2e)


# ------------------------------------------------------------------------------------------ eval
def eval_check() -> None:
    p = Path(__file__).resolve().parent.parent / "eval" / "results.md"
    if not p.exists():
        rec("eval/results.md contains real numbers for all metrics", False, "eval/results.md does not exist yet")
        return
    t = p.read_text(encoding="utf-8")
    need = ["Leaders vs small sellers", "Stability", "Agreement", "Fix", "injection"]
    missing = [n for n in need if n.lower() not in t.lower()]
    blanks = len(re.findall(r"\|\s*—\s*\|", t))
    rec("eval/results.md contains real numbers for all metrics", not missing and blanks == 0,
        f"sections missing={missing}; empty cells={blanks}; numbers={len(re.findall(r'\\d+', t))}")


# -------------------------------------------------------------------------------------------- UI
async def ui_checks(frontend: str, backend: str, asin: str) -> None:
    from playwright.async_api import async_playwright
    s = get_settings()
    SHOTS.mkdir(parents=True, exist_ok=True)
    allowed = {urlparse(frontend).netloc, urlparse(backend).netloc, urlparse(s.supabase_url).netloc}
    _, pw, token = await sign_in(EVAL_EMAIL)
    async with httpx.AsyncClient(base_url=backend, timeout=60) as h:
        H = {"Authorization": f"Bearer {token}"}
        tp = next(p for p in (await h.get("/products", headers=H)).json() if p["asin"] == asin)
        aud = next(a for a in (await h.get("/audits", headers=H)).json() if a["asin"] == asin and a["status"] == "done"
                   and a.get("kind", "manual") == "manual")
    pid, aid = tp["id"], aud["id"]
    pages = {"products": "/products", "add product": "/products/new", "audits": "/audits", "live": f"/audits/{aid}",
             "results": f"/audits/{aid}/results", "real-ai": f"/audits/{aid}/real-ai", "fix": f"/audits/{aid}/fix",
             "history": "/history", "product history": f"/products/{pid}/history"}

    async with async_playwright() as pwr:
        # Edge is not installed on this machine; the installed Google Chrome is used (headless)
        browser = await pwr.chromium.launch(channel="chrome", headless=True)

        async def ctx(width, height, email=EVAL_EMAIL, password=pw, mode="ok"):
            c = await browser.new_context(viewport={"width": width, "height": height})
            blocked = []

            async def route(r):
                host = urlparse(r.request.url).netloc
                if host not in allowed:
                    blocked.append(host)
                    return await r.abort()
                if host == urlparse(backend).netloc and mode == "error":
                    return await r.abort()
                if host == urlparse(backend).netloc and mode == "slow":
                    await asyncio.sleep(4)
                await r.continue_()
            await c.route("**/*", route)
            p = await c.new_page()
            await p.goto(frontend + "/login")
            await p.fill("#email", email)
            await p.fill("#password", password)
            await p.click("button[type=submit]")
            await p.wait_for_url(re.compile(r"/products"), timeout=30000)
            return c, p, blocked

        # phone width, every screen, real data
        c, p, blocked = await ctx(390, 844)
        overflow = {}
        for name, path in [("login", None), *pages.items()]:
            if path:
                await p.goto(frontend + path)
            await p.wait_for_load_state("networkidle")
            await p.wait_for_timeout(1500)
            ov = await p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            overflow[name] = ov
            await p.screenshot(path=str(SHOTS / f"phone-{name.replace(' ', '-')}.png"), full_page=True)
        await c.close()
        rec("Phone width (390 px): every screen renders without horizontal scroll",
            all(v <= 1 for v in overflow.values()), f"overflow px per screen={overflow}; blocked hosts={sorted(set(blocked))}; screenshots in {SHOTS}")

        # loading state: backend responses delayed 4 s -> skeleton visible first
        c, p, _ = await ctx(1280, 900, mode="slow")
        loading = {}
        for name in ("products", "audits", "results", "real-ai", "fix", "history", "product history"):
            await p.goto(frontend + pages[name])
            await p.wait_for_timeout(1200)
            loading[name] = await p.locator("[data-slot=skeleton]").count() > 0
        await c.close()
        rec("Loading state: skeletons while data loads", all(loading.values()), f"{loading}")

        # error state: backend unreachable -> an error message (role=alert)
        c, p, _ = await ctx(1280, 900, mode="error")
        errors = {}
        for name in ("products", "audits", "live", "results", "real-ai", "fix", "history", "product history"):
            await p.goto(frontend + pages[name])
            await p.wait_for_timeout(2500)
            al = p.locator("main [role=alert]")  # not Next.js's route announcer
            errors[name] = (await al.first.inner_text())[:60] if await al.count() else None
        await c.close()
        rec("Error state: a clear message when the backend is unreachable", all(errors.values()), f"{errors}")

        # empty state: a brand-new e2e-test user
        db = await get_service_client()
        e2e = f"e2e-test-{secrets.token_hex(4)}@example.com"
        uid, epw, _ = await sign_in(e2e, create=True)
        try:
            c, p, _ = await ctx(390, 844, email=e2e, password=epw)
            empty = {}
            for name, path, text in (("products", "/products", "No products yet"), ("audits", "/audits", None),
                                     ("history", "/history", "No history yet")):
                await p.goto(frontend + path)
                await p.wait_for_timeout(2500)
                body = await p.inner_text("main")
                empty[name] = (text in body) if text else bool(re.search(r"\bNo\b", body))
                await p.screenshot(path=str(SHOTS / f"empty-{name}.png"))
            await c.close()
            rec("Empty state on list screens for a new user", all(empty.values()), f"{empty}")
        finally:
            await db.auth.admin.delete_user(uid)
            print("   deleted", e2e)
        await browser.close()


async def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser()
    ap.add_argument("--asin", required=True)
    ap.add_argument("--backend", default="http://localhost:8000")
    ap.add_argument("--frontend", default="http://localhost:3000")
    ap.add_argument("--only", choices=["api", "alert", "ui", "eval"])
    ap.add_argument("--alert-email", default=get_settings().alert_test_email,
                    help="recipient for the ONE test alert (default ALERT_TEST_EMAIL; ask the user, never invent one)")
    a = ap.parse_args()
    if a.only in (None, "api"):
        if not a.alert_email:  # noqa: SIM102
            raise SystemExit("set ALERT_TEST_EMAIL in .env or pass --alert-email (ask the user for it)")
        await api_checks(a.backend, a.asin, a.alert_email)
    if a.only == "alert":
        await api_checks(a.backend, a.asin, a.alert_email, alert_only=True)
    if a.only in (None, "eval"):
        eval_check()
    if a.only in (None, "ui"):
        await ui_checks(a.frontend, a.backend, a.asin)
    print("\n================ PHASE 4 ACCEPTANCE ================")
    for n, ok, ev in RESULTS:
        print(f"{'PASS' if ok else 'FAIL'} | {n} | {ev[:220]}")


asyncio.run(main())
