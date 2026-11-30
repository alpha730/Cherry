"""Live API contract check. Calls every Scrapingdog API and every LLM provider ONCE, for real,
and prints which fields actually exist in each response. Stores nothing; never used by the app.

Usage (from backend/):
    .venv/Scripts/python.exe scripts/verify_apis.py --asin <ASIN> --query "<query>" --short-link <amzn.in URL>

Scrapingdog credits used: up to 1 + 1 + 10 + 10 + 10 + 10 = 42; capped by --max-credits.
"""
import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.core.redact import redact, redact_headers, strip_secret_params  # noqa: E402
from app.scrapingdog.budget import CreditCap, CreditCapReached  # noqa: E402
from app.scrapingdog.http import build_params, raw_get  # noqa: E402
from app.scrapingdog.links import asin_from_html  # noqa: E402

# Field names the specs mention; reported as FOUND/MISSING anywhere in each response.
SPEC_FIELDS = [
    "organic_position", "sponsored", "is_amazon_choice", "amazons_choice", "customer_reviews",
    "text_blocks", "references", "title", "brand", "price", "rating", "review_count",
    "ratings_distribution", "feature_bullets", "bullets", "product_information", "images",
    "aplus", "prime",
]

RESULTS: list[tuple[str, bool, str]] = []
CAP: CreditCap | None = None  # set from --max-credits; every Scrapingdog call reserves before it is sent
MAX_DEPTH = 7
SAMPLE_LEN = 90


def line(s: str = "") -> None:
    print(redact(s))


def header(title: str) -> None:
    line()
    line("=" * 100)
    line(title)
    line("=" * 100)


def sample(v: Any) -> str:
    r = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else repr(v)
    r = r.replace("\n", "\\n")
    return r if len(r) <= SAMPLE_LEN else r[:SAMPLE_LEN] + f"... (len {len(r)})"


def tname(v: Any) -> str:
    return {dict: "object", list: "array", str: "string", bool: "bool", int: "int",
            float: "float", type(None): "null"}.get(type(v), type(v).__name__)


def walk(v: Any, path: str, depth: int, keys: set[str]) -> None:
    """Print every key path with its type and a sample value."""
    if depth > MAX_DEPTH:
        line(f"  {path}  (depth limit)")
        return
    if isinstance(v, dict):
        if path:
            line(f"  {path}  object({len(v)} keys)")
        for k, sub in v.items():
            keys.add(k)
            walk(sub, f"{path}.{k}" if path else k, depth + 1, keys)
    elif isinstance(v, list):
        line(f"  {path}[]  array(len={len(v)})")
        if not v:
            return
        dict_items = [i for i in v if isinstance(i, dict)]
        if dict_items:
            # Union of keys across items, showing the first non-null value for each key.
            merged: dict[str, Any] = {}
            for item in dict_items:
                for k, sub in item.items():
                    if k not in merged or merged[k] in (None, "", [], {}):
                        merged[k] = sub
            present = {k: sum(1 for i in dict_items if k in i) for k in merged}
            for k, sub in merged.items():
                keys.add(k)
                if present[k] != len(dict_items):
                    line(f"  {path}[].{k}  (present in {present[k]}/{len(dict_items)} items)")
                walk(sub, f"{path}[].{k}", depth + 1, keys)
        else:
            line(f"  {path}[]  item type {tname(v[0])} e.g. {sample(v[0])}")
    else:
        line(f"  {path}  {tname(v)} = {sample(v)}")


def report_spec_fields(keys: set[str]) -> None:
    found = [f for f in SPEC_FIELDS if f in keys]
    missing = [f for f in SPEC_FIELDS if f not in keys]
    line(f"  spec fields FOUND:   {', '.join(found) or '-'}")
    line(f"  spec fields MISSING: {', '.join(missing) or '-'}")


async def check_scrapingdog(http: httpx.AsyncClient, name: str, api: str, params: dict) -> Any:
    header(f"SCRAPINGDOG  {name}   api={api}")
    line(f"  params (secrets stripped): {strip_secret_params(build_params(api, params))}")
    assert CAP is not None, "--max-credits is required for Scrapingdog checks"
    try:
        est = CAP.reserve(api, name)
    except CreditCapReached as e:  # nothing was sent
        line(f"  SKIPPED: {e}")
        RESULTS.append((f"scrapingdog:{api}", False, "skipped: credit cap"))
        return None
    t0 = time.perf_counter()
    try:
        resp = await raw_get(http, api, params)  # type: ignore[arg-type]
        CAP.spend(name, est)  # raw_get stores nothing; book the worst-case estimate
    except Exception as e:  # report and continue with the next API
        line(f"  ERROR {type(e).__name__}: {e}")
        RESULTS.append((f"scrapingdog:{api}", False, f"{type(e).__name__}"))
        return None
    ms = int((time.perf_counter() - t0) * 1000)
    ctype = resp.headers.get("content-type", "")
    line(f"  HTTP {resp.status_code}  {ms} ms  content-type={ctype}  bytes={len(resp.content)}")
    if resp.status_code != 200:
        line(f"  body: {resp.text[:1500]}")
        RESULTS.append((f"scrapingdog:{api}", False, f"HTTP {resp.status_code}"))
        return None

    if api == "scrape":
        return report_scrape(resp)

    try:
        data = resp.json()
    except ValueError:
        line(f"  NOT JSON. First 1500 chars:\n{resp.text[:1500]}")
        RESULTS.append((f"scrapingdog:{api}", False, "non-JSON body"))
        return None
    line(f"  top-level type: {tname(data)}")
    keys: set[str] = set()
    walk(data, "", 0, keys)
    report_spec_fields(keys)
    empty = isinstance(data, dict) and not any(v not in (None, "", [], {}) for v in data.values())
    if empty:
        line("  EMPTY: HTTP 200 but every top-level field is empty")
    RESULTS.append((f"scrapingdog:{api}", not empty,
                    f"HTTP 200, {len(keys)} distinct keys, {ms} ms" + (", EMPTY BODY" if empty else "")))
    return data


def report_scrape(resp: httpx.Response) -> str:
    html = resp.text
    line("  response headers (redacted):")
    for k, v in redact_headers(dict(resp.headers)).items():
        line(f"    {k}: {v}")
    title = re.search(r"<title[^>]*>([^<]{0,200})", html, flags=re.I)
    line(f"  <title>: {title.group(1).strip() if title else 'not found'}")
    asin, source, cands = asin_from_html(html)
    line("  ASIN candidates (priority: canonical > og:url > /dp/ in HTML):")
    for k, v in cands.items():
        line(f"    {k:10s}: {v if v else 'not found'}")
    line(f"  resolved ASIN: {asin or 'NONE'}   source used: {source or '-'}")
    RESULTS.append(("scrapingdog:scrape", bool(asin),
                    f"ASIN {asin} via {source}" if asin else "no ASIN resolvable"))
    return html


# ------------------------------------------------------------------------------------- LLMs
TINY_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "word": {"type": "string"}},
    "required": ["ok", "word"],
    "additionalProperties": False,
}
TINY_PROMPT = 'Return JSON with ok=true and word set to the single word "cherry".'


def ratelimit_headers(h: httpx.Headers) -> dict[str, str]:
    return {k: v for k, v in h.items() if "ratelimit" in k.lower() or k.lower() == "retry-after"}


async def check_openai_compat(http: httpx.AsyncClient, provider: str, base: str, key: str, model: str) -> None:
    header(f"LLM  {provider}   model={model}")
    if not key:
        line("  SKIPPED: API key not set")
        RESULTS.append((f"llm:{provider}", False, "key not set"))
        return
    body = {
        "model": model,
        "messages": [{"role": "user", "content": TINY_PROMPT}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "tiny", "strict": True, "schema": TINY_SCHEMA}},
        "max_tokens": 1500,
    }
    t0 = time.perf_counter()
    try:
        r = await http.post(f"{base}/chat/completions", json=body,
                            headers={"Authorization": f"Bearer {key}"}, timeout=60)
    except Exception as e:
        line(f"  ERROR {type(e).__name__}: {e}")
        RESULTS.append((f"llm:{provider}", False, type(e).__name__))
        return
    ms = int((time.perf_counter() - t0) * 1000)
    line(f"  HTTP {r.status_code}  {ms} ms")
    line(f"  rate-limit headers: {ratelimit_headers(r.headers) or 'none returned'}")
    if r.status_code != 200:
        line(f"  body: {r.text[:1500]}")
        RESULTS.append((f"llm:{provider}", False, f"HTTP {r.status_code}"))
        return
    data = r.json()
    choice = data["choices"][0]
    content = choice["message"].get("content")
    line(f"  response model id: {data.get('model')}")
    line(f"  finish_reason: {choice.get('finish_reason')}")
    line(f"  content: {content}")
    line(f"  usage: {data.get('usage')}")
    ok = _valid_tiny(content)
    RESULTS.append((f"llm:{provider}", ok, f"model={data.get('model')} structured={'valid' if ok else 'INVALID'}"))


async def check_groq_models(http: httpx.AsyncClient) -> None:
    """List Groq models, then send one minimal request per active model to read its real
    rate-limit headers, so config limits come from Groq rather than from memory.
    Header names/values are printed raw; meaning (per-minute vs per-day) per Groq's docs."""
    s = get_settings()
    header("LLM  groq   list-models + per-model rate-limit headers")
    if not s.groq_api_key:
        line("  SKIPPED: GROQ_API_KEY not set")
        RESULTS.append(("llm:groq:models", False, "key not set"))
        return
    auth = {"Authorization": f"Bearer {s.groq_api_key}"}
    r = await http.get(f"{s.groq_base_url}/models", headers=auth, timeout=30)
    if r.status_code != 200:
        line(f"  list-models HTTP {r.status_code}: {r.text[:1500]}")
        RESULTS.append(("llm:groq:models", False, f"list-models HTTP {r.status_code}"))
        return
    models = r.json().get("data", [])
    line(f"  models returned: {len(models)}   fields on each: {sorted({k for m in models for k in m})}")
    for m in sorted(models, key=lambda m: m.get("id", "")):
        line(f"    {m.get('id', ''):48s} active={m.get('active')} owned_by={m.get('owned_by')} "
             f"context_window={m.get('context_window')} max_completion_tokens={m.get('max_completion_tokens')}")

    line()
    line("  probing each active model once (max_tokens=16) for rate-limit headers...")
    rows = []
    for m in models:
        if m.get("active") is False:
            continue
        mid = m["id"]
        pr = await http.post(f"{s.groq_base_url}/chat/completions", headers=auth, timeout=30, json={
            "model": mid, "messages": [{"role": "user", "content": "Reply with: ok"}], "max_tokens": 16})
        h = {k.lower(): v for k, v in ratelimit_headers(pr.headers).items()}
        rows.append((mid, pr.status_code, h))
    keys = sorted({k for _, _, h in rows for k in h if k.startswith("x-ratelimit-limit")})
    line(f"  {'model':48s} {'HTTP':5s} " + " ".join(f"{k:>28s}" for k in keys))

    def tpm_key(row):
        v = row[2].get("x-ratelimit-limit-tokens", "0")
        return int(v) if v.isdigit() else 0
    for mid, status, h in sorted(rows, key=tpm_key, reverse=True):
        line(f"  {mid:48s} {status:<5d} " + " ".join(f"{h.get(k, '-'):>28s}" for k in keys))
    primary = next((h for mid, _, h in rows if mid == s.groq_model), None)
    line()
    line(f"  configured GROQ_MODEL={s.groq_model}: full headers = {primary if primary is not None else 'NOT PROBED / not in list'}")
    RESULTS.append(("llm:groq:models", primary is not None,
                    f"{len(models)} models, {len(rows)} probed" + ("" if primary is not None else f"; {s.groq_model} missing")))


async def check_openrouter(http: httpx.AsyncClient, test_models: list[str]) -> None:
    """Emergency-only fallback. Lists models live, keeps only ':free' ids from the allowed families,
    reads the key's real limits (/key) and tests JSON output on the given (or first allowed) models."""
    from app.llm.providers import PaidModelRefused, assert_free_openrouter_model
    s = get_settings()
    header("LLM  openrouter   list-models (free + allowed families only)")
    r = await http.get(f"{s.openrouter_base_url}/models", timeout=30)
    if r.status_code != 200:
        line(f"  list-models HTTP {r.status_code}: {r.text[:500]}")
        RESULTS.append(("llm:openrouter", False, f"list-models HTTP {r.status_code}"))
        return
    ms = r.json().get("data", [])
    free = [m for m in ms if m["id"].endswith(":free")]
    allowed = [m for m in free if m["id"].split("/")[0] in s.openrouter_allowed_families]
    line(f"  models: {len(ms)} | ':free': {len(free)} | free in {s.openrouter_allowed_families}: {len(allowed)}")
    for m in allowed:
        sp = m.get("supported_parameters") or []
        line(f"    {m['id']:55s} structured_outputs={'structured_outputs' in sp} tools={'tools' in sp}")
    if not s.openrouter_api_key:
        line("  OPENROUTER_API_KEY is not set: key limits + JSON test skipped")
        RESULTS.append(("llm:openrouter", False, "OPENROUTER_API_KEY not set"))
        return
    auth = {"Authorization": f"Bearer {s.openrouter_api_key}"}
    k = await http.get(f"{s.openrouter_base_url}/key", headers=auth, timeout=30)
    line(f"  /key HTTP {k.status_code}: {k.text[:600] if k.status_code != 200 else k.json().get('data')}")
    models = test_models or [m["id"] for m in allowed[:1]]
    if not models:
        RESULTS.append(("llm:openrouter", False, "no free model in the allowed families"))
        return
    for mid in models:
        header(f"LLM  openrouter   model={mid}")
        try:
            assert_free_openrouter_model(mid)
        except PaidModelRefused as e:
            line(f"  REFUSED by guard: {e}")
            RESULTS.append((f"llm:openrouter:{mid}", False, "refused by :free guard"))
            continue
        body = {"model": mid, "messages": [{"role": "user", "content": TINY_PROMPT}],
                "tools": [{"type": "function", "function": {"name": "submit_answer", "description": "Submit the answer.",
                                                            "parameters": TINY_SCHEMA}}],
                "tool_choice": {"type": "function", "function": {"name": "submit_answer"}},
                "max_tokens": 1500, "provider": {"allow_fallbacks": False, "require_parameters": True}}
        t0 = time.perf_counter()
        rr = await http.post(f"{s.openrouter_base_url}/chat/completions", json=body, headers=auth, timeout=90)
        line(f"  HTTP {rr.status_code}  {int((time.perf_counter() - t0) * 1000)} ms")
        line(f"  rate-limit headers: {ratelimit_headers(rr.headers) or 'none returned'}")
        if rr.status_code != 200:
            line(f"  body: {rr.text[:1000]}")
            RESULTS.append((f"llm:openrouter:{mid}", False, f"HTTP {rr.status_code}"))
            continue
        d = rr.json()
        msg = (d.get("choices") or [{}])[0].get("message", {})
        calls = msg.get("tool_calls") or []
        content = calls[0]["function"].get("arguments") if calls else msg.get("content")
        line(f"  mode: {'tool_call' if calls else 'content'} | finish_reason: {(d.get('choices') or [{}])[0].get('finish_reason')} | usage: {d.get('usage')}")
        line(f"  all response headers mentioning limit/rate: { {k: v for k, v in rr.headers.items() if 'limit' in k.lower() or 'rate' in k.lower()} }")
        line(f"  content: {content}")
        ok = _valid_tiny(content)
        RESULTS.append((f"llm:openrouter:{mid}", ok, f"structured={'valid' if ok else 'INVALID'}"))


def _valid_tiny(content: str | None) -> bool:
    try:
        obj = json.loads(content or "")
        return isinstance(obj.get("ok"), bool) and isinstance(obj.get("word"), str)
    except (ValueError, AttributeError):
        return False


async def check_gemini(http: httpx.AsyncClient, test_models: list[str]) -> None:
    s = get_settings()
    header("LLM  gemini   list-models")
    if not s.gemini_api_key:
        line("  SKIPPED: GEMINI_API_KEY not set")
        RESULTS.append(("llm:gemini", False, "key not set"))
        return
    hdr = {"x-goog-api-key": s.gemini_api_key}
    flash: list[dict] = []
    other: list[dict] = []
    page_token = None
    while True:
        params = {"pageSize": 1000, **({"pageToken": page_token} if page_token else {})}
        r = await http.get(f"{s.gemini_base_url}/models", params=params, headers=hdr, timeout=30)
        if r.status_code != 200:
            line(f"  list-models HTTP {r.status_code}: {r.text[:1500]}")
            RESULTS.append(("llm:gemini", False, f"list-models HTTP {r.status_code}"))
            return
        data = r.json()
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                (flash if "flash" in m.get("name", "").lower() else other).append(m)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    line(f"  Flash models supporting generateContent ({len(flash)}):")
    for m in flash:
        line(f"    {m['name'].removeprefix('models/'):45s} {m.get('displayName', '')}  "
             f"in={m.get('inputTokenLimit')} out={m.get('outputTokenLimit')}")

    line(f"  Other models supporting generateContent ({len(other)}):")
    for m in other:
        line(f"    {m['name'].removeprefix('models/'):45s} {m.get('displayName', '')}  "
             f"in={m.get('inputTokenLimit')} out={m.get('outputTokenLimit')}")

    models = test_models or ([s.gemini_model] if s.gemini_model else [])
    if not models:
        line("  no model to test: pass --gemini-models or set GEMINI_MODEL.")
        RESULTS.append(("llm:gemini", False, "no model to test (list-models OK)"))
        return
    for model in models:
        await gemini_generate(http, hdr, model)


async def gemini_generate(http: httpx.AsyncClient, hdr: dict, model: str) -> None:
    s = get_settings()
    header(f"LLM  gemini   generateContent model={model}")
    body = {
        "contents": [{"role": "user", "parts": [{"text": TINY_PROMPT}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": {"type": "OBJECT",
                               "properties": {"ok": {"type": "BOOLEAN"}, "word": {"type": "STRING"}},
                               "required": ["ok", "word"]},
        },
    }
    t0 = time.perf_counter()
    try:
        r = await http.post(f"{s.gemini_base_url}/models/{model}:generateContent", json=body, headers=hdr, timeout=60)
    except Exception as e:  # timeouts etc.: report and continue
        line(f"  ERROR {type(e).__name__} after {int((time.perf_counter() - t0) * 1000)} ms")
        RESULTS.append((f"llm:gemini:{model}", False, type(e).__name__))
        return
    ms = int((time.perf_counter() - t0) * 1000)
    line(f"  HTTP {r.status_code}  {ms} ms")
    gh = ratelimit_headers(r.headers)
    line(f"  rate-limit headers: {gh or 'none returned'}")
    if not gh:
        line("  -> Gemini does not expose limits in headers here: take RPM/TPM/RPD for this model "
             "from your AI Studio rate-limit page and put them in GEMINI_LIMITS.")
    if r.status_code != 200:
        line(f"  body: {r.text[:1500]}")
        RESULTS.append((f"llm:gemini:{model}", False, f"HTTP {r.status_code}"))
        return
    data = r.json()
    try:
        content = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        content = None
    line(f"  modelVersion: {data.get('modelVersion')}")
    line(f"  finishReason: {(data.get('candidates') or [{}])[0].get('finishReason')}")
    line(f"  content: {content}")
    line(f"  usage: {data.get('usageMetadata')}")
    ok = _valid_tiny(content)
    RESULTS.append((f"llm:gemini:{model}", ok, f"modelVersion={data.get('modelVersion')} {ms} ms structured={'valid' if ok else 'INVALID'}"))


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asin")
    ap.add_argument("--query")
    ap.add_argument("--short-link", help="an amzn.in short link to resolve via /scrape")
    ap.add_argument("--only", choices=["scrapingdog", "llm", "groq", "gemini", "openrouter"], help="run only one group")
    ap.add_argument("--openrouter-models", default="", help="comma-separated ':free' OpenRouter model ids to test")
    ap.add_argument("--gemini-models", default="", help="comma-separated Gemini model ids to test (default: GEMINI_MODEL)")
    ap.add_argument("--asin-from-search", action="store_true",
                    help="take --asin from the first organic result (sponsored=false, lowest organic_position) of the live Amazon Search")
    ap.add_argument("--apis", default="", help="comma-separated subset of Scrapingdog apis to call")
    ap.add_argument("--max-credits", type=int, default=None,
                    help="hard Scrapingdog credit cap (required for Scrapingdog checks): stops BEFORE a call that "
                         "could exceed it; a scrape call is assumed to cost 10")
    ap.add_argument("--groq-models", default="", help="comma-separated Groq model ids for the strict-JSON test (default: GROQ_MODEL)")
    a = ap.parse_args()
    wanted = set(filter(None, a.apis.split(","))) or {
        "amazon_product", "amazon_search", "google_shopping", "google_ai_mode", "chatgpt", "scrape"}
    if not a.short_link:
        wanted.discard("scrape")  # short-link test skipped when no link is given
    if a.only in (None, "scrapingdog"):
        if a.max_credits is None:
            ap.error("--max-credits is required when Scrapingdog APIs are called")
        global CAP
        CAP = CreditCap(a.max_credits)
        if "amazon_product" in wanted and not a.asin and not a.asin_from_search:
            ap.error("--asin is required for amazon_product")
        if wanted & {"amazon_search", "google_shopping", "google_ai_mode", "chatgpt"} and not a.query:
            ap.error("--query is required")
    s = get_settings()

    async with httpx.AsyncClient(follow_redirects=True) as http:
        if a.only in (None, "scrapingdog"):
            search_data = None
            if "amazon_search" in wanted:
                search_data = await check_scrapingdog(http, "Amazon Search", "amazon_search", {"query": a.query})
            if a.asin_from_search:
                organic = [r for r in (search_data or {}).get("results", [])
                           if r.get("sponsored") is False and isinstance(r.get("organic_position"), int)]
                organic.sort(key=lambda r: r["organic_position"])
                if not organic:
                    line("  no organic result in search response: cannot derive ASIN")
                    RESULTS.append(("asin-from-search", False, "no organic result"))
                    wanted.discard("amazon_product")
                else:
                    a.asin = organic[0]["asin"]
                    line()
                    line(f">>> ASIN from first organic result: {a.asin}  (organic_position={organic[0]['organic_position']}, "
                         f"title={organic[0].get('title', '')[:80]!r})")
            calls = [
                ("Amazon Product", "amazon_product", {"asin": a.asin}),
                ("Google Shopping", "google_shopping", {"query": a.query}),
                ("Google AI Mode", "google_ai_mode", {"query": a.query}),
                ("ChatGPT", "chatgpt", {"prompt": f"{a.query} in India. Give prices in ₹."}),
                ("Web Scraping (short-link resolve)", "scrape", {"url": a.short_link}),
            ]
            for name, api, params in calls:
                if api in wanted and api != "amazon_search":
                    await check_scrapingdog(http, name, api, params)
        if a.only in (None, "llm", "groq"):
            await check_groq_models(http)
            for gm in [m for m in a.groq_models.split(",") if m] or [s.groq_model]:
                await check_openai_compat(http, f"groq:{gm}", s.groq_base_url, s.groq_api_key, gm)
        if a.only in (None, "llm", "gemini"):
            await check_gemini(http, [m for m in a.gemini_models.split(",") if m])
        if a.only in (None, "llm", "openrouter"):
            await check_openrouter(http, [m for m in a.openrouter_models.split(",") if m])

    header("SUMMARY")
    for name, ok, note in RESULTS:
        line(f"  {'PASS' if ok else 'FAIL'}  {name:40s} {note}")
    return 0 if RESULTS and all(ok for _, ok, _ in RESULTS) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    setup_logging()  # pins httpx/httpcore to WARNING so api_key URLs are never logged
    sys.exit(asyncio.run(main()))
