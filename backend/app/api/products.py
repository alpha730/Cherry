from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.auth import CurrentUser, current_user
from app.core.supabase import get_service_client
from app.pipeline.ingest import IngestError, fetch_product
from app.pipeline.links import LinkError, classify, resolve_asin
from app.schemas.api import TrackedProductCreate, TrackedProductOut
from app.schemas.product import ProductSnapshot
from app.scrapingdog.client import get_scrapingdog
from app.scrapingdog.normalize import listing_checks

router = APIRouter(prefix="/products", tags=["products"])


def _out(row: dict, snap: ProductSnapshot) -> TrackedProductOut:
    return TrackedProductOut(
        id=row["id"], asin=row["asin"], created_at=row["created_at"], target_buyer=row.get("target_buyer"),
        price_min=row.get("price_min"), price_max=row.get("price_max"), usp=row.get("usp"),
        competitor_links=row.get("competitor_links") or [], query_language=row.get("query_language") or "mixed",
        snapshot=snap, checks=listing_checks(snap))


@router.post("", response_model=TrackedProductOut)
async def add_product(body: TrackedProductCreate, user: CurrentUser = Depends(current_user)) -> TrackedProductOut:
    if body.price_min is not None and body.price_max is not None and body.price_min > body.price_max:
        raise HTTPException(422, "Price band: minimum is greater than maximum.")
    for c in body.competitor_links:
        try:
            classify(c)
        except LinkError as e:
            raise HTTPException(422, f"Competitor link “{c[:60]}”: {e}")
    sd = get_scrapingdog()
    try:
        asin = await resolve_asin(body.link, sd, user_id=user.id)
        snap, _checks, _c = await fetch_product(sd, asin, user_id=user.id)
    except LinkError as e:
        raise HTTPException(422, str(e))
    except IngestError as e:
        raise HTTPException(502, str(e))
    db = await get_service_client()
    row = (await db.table("tracked_products").upsert({
        "user_id": user.id, "asin": asin, "domain": "in", "link": body.link.strip(),
        "target_buyer": body.target_buyer, "price_min": body.price_min, "price_max": body.price_max,
        "usp": body.usp, "competitor_links": body.competitor_links, "query_language": body.query_language,
    }, on_conflict="user_id,asin,domain").execute()).data[0]
    return _out(row, snap)


async def _snapshots(db, asins: list[str]) -> dict[str, ProductSnapshot]:
    if not asins:
        return {}
    rows = (await db.table("products").select("asin,snapshot").eq("domain", "in").in_("asin", asins).execute()).data
    return {r["asin"]: ProductSnapshot.model_validate(r["snapshot"]) for r in rows}


@router.get("", response_model=list[TrackedProductOut])
async def list_products(user: CurrentUser = Depends(current_user)) -> list[TrackedProductOut]:
    db = await get_service_client()
    rows = (await db.table("tracked_products").select("*").eq("user_id", user.id)
            .order("created_at", desc=True).execute()).data
    snaps = await _snapshots(db, [r["asin"] for r in rows])
    return [_out(r, snaps[r["asin"]]) for r in rows if r["asin"] in snaps]


@router.get("/{product_id}", response_model=TrackedProductOut)
async def get_product(product_id: str, user: CurrentUser = Depends(current_user)) -> TrackedProductOut:
    db = await get_service_client()
    rows = (await db.table("tracked_products").select("*").eq("id", product_id).eq("user_id", user.id).execute()).data
    if not rows:
        raise HTTPException(404, "Product not found")
    snaps = await _snapshots(db, [rows[0]["asin"]])
    if rows[0]["asin"] not in snaps:
        raise HTTPException(404, "Product snapshot missing; add the product again")
    return _out(rows[0], snaps[rows[0]["asin"]])


@router.delete("/{product_id}", status_code=204)
async def delete_product(product_id: str, user: CurrentUser = Depends(current_user)) -> Response:
    db = await get_service_client()
    res = await db.table("tracked_products").delete().eq("id", product_id).eq("user_id", user.id).execute()
    if not res.data:
        raise HTTPException(404, "Product not found")
    return Response(status_code=204)
