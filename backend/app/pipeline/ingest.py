from datetime import UTC, datetime

from app.core.supabase import get_service_client
from app.schemas.product import ListingChecks, ProductSnapshot
from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError
from app.scrapingdog.normalize import listing_checks, product_snapshot


class IngestError(RuntimeError):
    pass


async def fetch_product(sd: ScrapingdogClient, asin: str, *, user_id: str | None = None,
                        audit_id: str | None = None, save: bool = True) -> tuple[ProductSnapshot, ListingChecks, int]:
    """Live Amazon Product fetch -> ProductSnapshot + ListingChecks; saved to `products`.
    Returns (snapshot, checks, credits charged)."""
    try:
        r = await sd.amazon_product(asin, user_id=user_id, audit_id=audit_id)
    except ScrapingdogError as e:
        raise IngestError(f"Scrapingdog could not fetch ASIN {asin}: {e}")
    if not isinstance(r.data, dict) or not r.data.get("title"):
        raise IngestError(f"Amazon returned no product for ASIN {asin} on amazon.in.")
    snap = product_snapshot(r.data, asin)
    if save:
        db = await get_service_client()
        await db.table("products").upsert({
            "asin": snap.asin, "domain": snap.domain, "snapshot": snap.model_dump(mode="json"),
            "source_api_call_id": r.api_call_id, "fetched_at": datetime.now(UTC).isoformat(),
        }, on_conflict="asin,domain").execute()
    return snap, listing_checks(snap), r.credits
