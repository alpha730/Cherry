"""Ingest public, official Amazon guideline pages into public.guideline_chunks.

Pages are fetched ONLY through the Scrapingdog client (app/scrapingdog). A source is re-ingested at most once per
`guideline_refresh_days`; within that window a cached Scrapingdog response is reused (0 credits). Audits and fixes
never call this; only the ingest script and the weekly watchdog hook do.
"""
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.core.supabase import get_service_client
from app.scrapingdog.budget import CreditCap, CreditCapReached
from app.scrapingdog.client import cache_key_for, get_scrapingdog
from app.scrapingdog.http import build_params
from app.core.redact import strip_secret_params

from .chunk import chunk_page, page_title

log = logging.getLogger(__name__)


@dataclass
class SourceReport:
    key: str
    url: str
    status: str  # "fresh" (skipped) | "ingested" | "failed"
    chunks: int = 0
    credits: int = 0
    from_cache: bool = False
    fetched_at: str | None = None
    error: str | None = None


@dataclass
class IngestReport:
    sources: list[SourceReport] = field(default_factory=list)

    @property
    def credits(self) -> int:
        return sum(s.credits for s in self.sources)


def _params(src: dict) -> dict:
    # plain fetch; same params as the 2026-12-01 probe so its cached responses are reused
    return {"url": src["url"], "dynamic": "false", "country": src["region"].lower() if src["region"] == "IN" else "us"}


async def _latest_ingest(db, key: str) -> datetime | None:
    rows = (await db.table("guideline_chunks").select("fetched_at").eq("source_key", key)
            .order("fetched_at", desc=True).limit(1).execute()).data
    return datetime.fromisoformat(rows[0]["fetched_at"]) if rows else None


async def _cached(db, src: dict, max_age: timedelta) -> tuple[str, datetime] | None:
    """A Scrapingdog response for this exact request already in api_cache and younger than max_age."""
    key = cache_key_for("scrape", strip_secret_params(build_params("scrape", _params(src))))
    rows = (await db.table("api_cache").select("response,created_at").eq("cache_key", key)
            .gte("created_at", (datetime.now(UTC) - max_age).isoformat()).limit(1).execute()).data
    if not rows or not isinstance(rows[0]["response"], dict) or not rows[0]["response"].get("html"):
        return None
    return rows[0]["response"]["html"], datetime.fromisoformat(rows[0]["created_at"])


async def ingest(force: bool = False, only: list[str] | None = None, *, max_credits: int) -> IngestReport:
    """max_credits: hard cap; ingest stops BEFORE a fetch whose worst case (10 per scrape) would exceed it."""
    s = get_settings()
    cap = CreditCap(max_credits)
    db = await get_service_client()
    window = timedelta(days=s.guideline_refresh_days)
    report = IngestReport()
    for src in s.guideline_sources:
        if only and src["key"] not in only:
            continue
        rep = SourceReport(src["key"], src["url"], "failed")
        report.sources.append(rep)
        try:
            last = await _latest_ingest(db, src["key"])
            if last and not force and datetime.now(UTC) - last < window:
                rep.status, rep.fetched_at = "fresh", last.isoformat()
                continue
            hit = await _cached(db, src, window)
            api_call_id = None
            if hit:
                page, fetched = hit
                rep.from_cache = True
            else:
                cap.reserve("scrape", src["key"])  # raises CreditCapReached before sending anything
                res = await get_scrapingdog().call("scrape", _params(src), use_cache=False, max_retries=0)
                cap.spend(src["key"], res.credits)
                page = (res.data or {}).get("html", "") if isinstance(res.data, dict) else ""
                fetched, rep.credits, api_call_id = datetime.now(UTC), res.credits, res.call_id
            chunks = chunk_page(page)
            if not chunks:
                raise ValueError("no text after cleaning (login wall, empty page or binary)")
            title = page_title(page)
            rows = [{"id": f"{src['region']}-{src['key']}-{i:02d}", "region": src["region"], "source_key": src["key"],
                     "source_url": src["url"], "source_title": title, "heading": c.heading[:300], "body": c.body,
                     "tokens": c.tokens, "fetched_at": fetched.isoformat(), "api_call_id": api_call_id}
                    for i, c in enumerate(chunks)]
            await db.table("guideline_chunks").delete().eq("source_key", src["key"]).execute()
            await db.table("guideline_chunks").insert(rows).execute()
            rep.status, rep.chunks, rep.fetched_at = "ingested", len(rows), fetched.isoformat()
        except CreditCapReached as e:  # nothing was sent; stop here (later sources would need credits too)
            rep.status, rep.error = "capped", str(e)
            log.warning("guideline ingest stopped: %s", e)
            break
        except Exception as e:
            rep.error = f"{type(e).__name__}: {str(e)[:200]}"
            log.warning("guideline ingest failed for %s: %s", src["key"], rep.error)
    return report


async def refresh_if_stale() -> IngestReport:
    """Weekly hook (watchdog tick): re-ingests only sources older than the refresh window, within a credit cap."""
    s = get_settings()
    return await ingest(force=False, max_credits=s.guideline_refresh_max_credits)
