"""Ingest the Amazon guideline sources (config.guideline_sources) into public.guideline_chunks.

    .venv/Scripts/python.exe scripts/ingest_guidelines.py --max-credits 20 [--force] [--only sell-list,aa-start]

Fetches ONLY through Scrapingdog. A source fresher than guideline_refresh_days is skipped; a cached Scrapingdog
response inside that window is reused (0 credits). Prints the real credits used (Scrapingdog /account delta, free).
Run migration 0004_guidelines.sql first.
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.logging import setup_logging  # noqa: E402
from app.guidelines.ingest import ingest  # noqa: E402
from app.scrapingdog.client import get_scrapingdog  # noqa: E402


async def main() -> None:
    setup_logging()
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-ingest even if fresh (still reuses a cached fetch < 7 days)")
    ap.add_argument("--only", default="", help="comma-separated source keys")
    ap.add_argument("--max-credits", type=int, required=True,
                    help="hard cap: stop BEFORE a fetch that could exceed it (10 assumed per scrape call)")
    a = ap.parse_args()
    sd = get_scrapingdog()
    before = (await sd.account()).get("requestUsed")
    rep = await ingest(force=a.force, only=[x for x in a.only.split(",") if x] or None, max_credits=a.max_credits)
    after = (await sd.account()).get("requestUsed")
    for s in rep.sources:
        print(f"{s.key:10} {s.status:8} chunks={s.chunks:<3} cache={s.from_cache!s:5} fetched_at={s.fetched_at} "
              f"{'error=' + s.error if s.error else ''}\n           {s.url}")
    real = None if before is None or after is None else after - before
    print(f"chunks={sum(s.chunks for s in rep.sources)}  credits: logged={rep.credits} real(account delta)={real}")


asyncio.run(main())
