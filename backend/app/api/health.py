from fastapi import APIRouter, HTTPException, Query

from app.scrapingdog.client import ScrapingdogError, get_scrapingdog
from app.schemas.api import HealthScrapingdog

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/scrapingdog", response_model=HealthScrapingdog)
async def health_scrapingdog(asin: str = Query(..., pattern=r"^[A-Za-z0-9]{10}$")) -> HealthScrapingdog:
    """Phase 0 gate: fetch the product whose ASIN is passed in and return its real title."""
    asin = asin.upper()
    try:
        r = await get_scrapingdog().amazon_product(asin)
    except ScrapingdogError as e:
        raise HTTPException(502, f"Scrapingdog failed: {e}")
    title = (r.data or {}).get("title")
    if not title:
        raise HTTPException(502, "Scrapingdog returned no title for this ASIN")
    return HealthScrapingdog(asin=asin, title=title, cached=r.cached, credits=r.credits, latency_ms=r.latency_ms)
