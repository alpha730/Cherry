"""Raw Scrapingdog JSON -> Cherry schemas, using the field names confirmed live (verify_apis.py)."""
import re
from datetime import UTC, datetime

from app.core.config import get_settings
from typing import Any

from app.schemas.product import (
    MarketContext,
    Badges,
    CompactRecord,
    CustomerReview,
    ListingChecks,
    ProductSnapshot,
    RatingBucket,
    SearchResult,
    ShoppingResult,
)

_NUM = re.compile(r"\d+(?:\.\d+)?")


def parse_inr(text: Any) -> int | None:
    """'₹36,047' / '₹1,599.00 with 59 percent savings' -> 36047 / 1599. First amount only."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    m = re.search(r"(\d[\d,]*)(?:\.\d+)?", str(text))
    return int(m.group(1).replace(",", "")) if m else None


def money(v: Any) -> int | None:
    """Scrapingdog price fields arrive as int, float (e.g. 773.75) or text ("₹1,599"). Whole rupees."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    return parse_inr(v)


def parse_float(text: Any) -> float | None:
    if text is None or text == "":
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = _NUM.search(str(text).replace(",", ""))
    return float(m.group()) if m else None


def parse_int(text: Any) -> int | None:
    if text is None or text == "":
        return None
    if isinstance(text, int):
        return text
    m = re.search(r"\d[\d,]*", str(text))
    return int(m.group().replace(",", "")) if m else None


def _flat(v: Any) -> str:
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_flat(x)}" for k, x in v.items())
    if isinstance(v, list):
        return ", ".join(_flat(x) for x in v)
    return "" if v is None else str(v)


def product_snapshot(raw: dict, asin: str, domain: str = "in") -> ProductSnapshot:
    info = raw.get("product_information") or {}
    return ProductSnapshot(
        asin=asin,
        domain=domain,
        title=raw.get("title") or "",
        main_title=raw.get("main_title"),
        brand=info.get("Brand Name") or info.get("Brand"),
        brand_store=raw.get("brand"),
        price=money(raw.get("extracted_price")) if raw.get("extracted_price") is not None else parse_inr(raw.get("price")),
        median_price=money(raw.get("extracted_median_price")) if raw.get("extracted_median_price") is not None
        else parse_inr(raw.get("median_price")),
        old_price=money(raw.get("extracted_old_price")),
        rating=parse_float(raw.get("average_rating")),
        review_count=money(raw.get("extracted_total_reviews")) if raw.get("extracted_total_reviews") is not None
        else parse_int(raw.get("total_reviews")),
        ratings_distribution=[
            RatingBucket(stars=int(b["rating"]), percent=parse_int(b.get("distribution")) or 0)
            for b in raw.get("ratings_distribution") or [] if b.get("rating") is not None
        ],
        bullets=[b for b in raw.get("feature_bullets") or [] if isinstance(b, str)],
        description=raw.get("description"),
        product_information={k: _flat(v) for k, v in info.items()},
        images=[i for i in raw.get("images") or [] if isinstance(i, str)],
        main_image=raw.get("main_image"),
        has_aplus=bool(raw.get("aplus")),
        badges=Badges(amazons_choice=bool(raw.get("is_amazon_choice"))),
        customer_reviews=[
            CustomerReview(customer_name=r.get("customer_name"), rating=r.get("rating"),
                           stars=parse_float(r.get("rating")), review_title=r.get("review_title"),
                           date=r.get("date"), review_snippet=r.get("review_snippet"))
            for r in raw.get("customer_reviews") or []
        ],
        ai_summarized_review=raw.get("ai_summarized_review"),
        number_of_people_bought=raw.get("number_of_people_bought"),
        availability_status=raw.get("availability_status"),
        product_category=raw.get("product_category"),
        best_sellers_rank=[b for b in raw.get("best_sellers_rank") or [] if isinstance(b, dict)],
        is_frequently_returned=raw.get("is_frequently_returned"),
        parent_asin=raw.get("parent_asin"),
        fetched_at=datetime.now(UTC),
    )


def listing_checks(p: ProductSnapshot) -> ListingChecks:
    pct = None
    if p.price is not None and p.median_price:
        pct = round((p.price - p.median_price) / p.median_price * 100, 1)
    return ListingChecks(title_length=len(p.title), bullet_count=len(p.bullets), image_count=len(p.images),
                         has_aplus=p.has_aplus, price_vs_median_pct=pct)


def search_results(raw: dict) -> list[SearchResult]:
    out = []
    for r in raw.get("results") or []:
        if not r.get("asin") or r.get("type") not in (None, "search_product"):
            continue
        out.append(SearchResult(
            asin=r["asin"], title=r.get("title") or "",
            price=money(r.get("extracted_price")) if r.get("extracted_price") is not None else parse_inr(r.get("price")),
            price_text=r.get("price"), old_price=money(r.get("extracted_old_price")),
            stars=parse_float(r.get("stars")),
            reviews=money(r.get("reviews")),
            reviews_text=r.get("total_reviews"), sponsored=bool(r.get("sponsored")),
            organic_position=money(r.get("organic_position")), absolute_position=money(r.get("absolute_position")),
            is_amazon_choice=bool(r.get("is_amazon_choice")), is_best_seller=bool(r.get("is_best_seller")),
            has_prime=bool(r.get("has_prime")), badges=[b for b in r.get("badges") or [] if isinstance(b, str)],
            number_of_people_bought=r.get("number_of_people_bought"), image=r.get("image"),
        ))
    return out


def shopping_results(raw: dict) -> list[ShoppingResult]:
    return [
        ShoppingResult(title=r.get("title") or "", source=r.get("source"), price=parse_inr(r.get("price")),
                       price_text=r.get("price"), rating=parse_float(r.get("rating")),
                       reviews_text=None if r.get("reviews") is None else str(r.get("reviews")),
                       position=money(r.get("position")), delivery=r.get("delivery"), product_id=r.get("product_id"))
        for r in raw.get("shopping_results") or [] if r.get("title")
    ]


def compact_from_search(r: SearchResult) -> CompactRecord:
    badges = [b for b, on in (("Amazon's Choice", r.is_amazon_choice), ("Best Seller", r.is_best_seller),
                              ("Prime", r.has_prime), ("Sponsored", r.sponsored)) if on]
    return CompactRecord(asin=r.asin, title=r.title[:200], price=r.price, stars=r.stars, review_count=r.reviews,
                         badges=badges, organic_position=r.organic_position)


def compact_from_snapshot(p: ProductSnapshot, organic_position: int | None = None,
                          bullets: int = 5, bullet_chars: int = 220) -> CompactRecord:
    badges = ["Amazon's Choice"] if p.badges.amazons_choice else []
    if p.has_aplus:
        badges.append("A+ content")
    return CompactRecord(asin=p.asin, title=p.title[:200], price=p.price, stars=p.rating,
                         review_count=p.review_count, badges=badges, organic_position=organic_position,
                         key_bullets=[b[:bullet_chars] for b in p.bullets[:bullets]])


def category_words(category: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", category.lower()) if len(w) > 1]


def market_context(raw: dict, query: str, *, words: list[str], amazon_median: int | None,
                   api_call_id: int | None = None) -> MarketContext:
    import statistics
    s = get_settings()
    offers = shopping_results(raw)
    lo = int(round(amazon_median * s.market_band_low)) if amazon_median else None
    hi = int(round(amazon_median * s.market_band_high)) if amazon_median else None
    kept = []
    for o in offers:
        title = set(re.findall(r"[a-z0-9]+", o.title.lower()))
        if not o.price or not all(w in title for w in words):
            continue
        if lo is not None and not lo <= o.price <= hi:
            continue
        kept.append(o.price)
    kept.sort()
    q = statistics.quantiles(kept, n=4) if len(kept) >= 2 else None
    return MarketContext(
        query=query, offer_count=len(offers), kept_count=len(kept), amazon_median=amazon_median,
        band_low=lo, band_high=hi, min=kept[0] if kept else None, max=kept[-1] if kept else None,
        p25=int(round(q[0])) if q else None, median=int(statistics.median(kept)) if kept else None,
        p75=int(round(q[2])) if q else None, api_call_id=api_call_id)
