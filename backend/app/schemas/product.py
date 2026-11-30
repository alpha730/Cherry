"""Product-side schemas. Field sources are the REAL Scrapingdog response names confirmed by
scripts/verify_apis.py on 2026-11-30 (see docs/CHANGELOG.md "Live field names")."""
from datetime import datetime

from pydantic import BaseModel, Field


class RatingBucket(BaseModel):
    stars: int  # ratings_distribution[].rating
    percent: int  # ratings_distribution[].distribution ("60" -> 60)


class CustomerReview(BaseModel):
    # customer_reviews[] in the Amazon Product response
    customer_name: str | None = None
    rating: str | None = None  # e.g. "5 out of 5 stars" (kept verbatim)
    stars: float | None = None  # parsed from rating
    review_title: str | None = None
    date: str | None = None
    review_snippet: str | None = None


class Badges(BaseModel):
    amazons_choice: bool  # Product: is_amazon_choice
    best_seller: bool | None = None  # Search only: is_best_seller
    prime: bool | None = None  # Search only: has_prime (the Product response has no prime field)


class ProductSnapshot(BaseModel):
    asin: str
    domain: str = "in"
    title: str
    main_title: str | None = None
    brand: str | None = None  # product_information["Brand Name"]
    brand_store: str | None = None  # brand (e.g. "<X> Store")
    price: int | None = None  # extracted_price (₹)
    median_price: int | None = None  # extracted_median_price
    old_price: int | None = None  # extracted_old_price
    rating: float | None = None  # average_rating
    review_count: int | None = None  # extracted_total_reviews
    ratings_distribution: list[RatingBucket] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)  # feature_bullets
    description: str | None = None
    product_information: dict[str, str] = Field(default_factory=dict)  # flattened to strings
    images: list[str] = Field(default_factory=list)
    main_image: str | None = None
    has_aplus: bool = False  # aplus
    badges: Badges
    customer_reviews: list[CustomerReview] = Field(default_factory=list)
    ai_summarized_review: str | None = None
    number_of_people_bought: str | None = None
    availability_status: str | None = None
    product_category: str | None = None
    best_sellers_rank: list[dict] = Field(default_factory=list)  # [{rank, category, link}]
    is_frequently_returned: bool | None = None
    parent_asin: str | None = None
    fetched_at: datetime


class ListingChecks(BaseModel):
    title_length: int
    bullet_count: int
    missing_specs: list[str] = Field(default_factory=list)  # computed in Phase 2 from competitors
    image_count: int
    has_aplus: bool
    price_vs_median_pct: float | None = None  # (price - median) / median * 100


class SearchResult(BaseModel):
    """One item of Amazon Search `results[]`."""
    asin: str
    title: str
    price: int | None = None  # extracted_price
    price_text: str | None = None  # price
    old_price: int | None = None  # extracted_old_price
    stars: float | None = None  # stars ("4.0")
    reviews: int | None = None  # reviews (Amazon's rounded count, e.g. "2.3K" -> 2300)
    reviews_text: str | None = None  # total_reviews ("2.3K")
    sponsored: bool = False
    organic_position: int | None = None
    absolute_position: int | None = None
    is_amazon_choice: bool = False
    is_best_seller: bool = False
    has_prime: bool = False
    badges: list[str] = Field(default_factory=list)
    number_of_people_bought: str | None = None
    image: str | None = None


class ShoppingResult(BaseModel):
    """One item of Google Shopping `shopping_results[]`.
    NOTE: Scrapingdog's extracted_price is wrong for Indian thousands separators
    ("₹36,047" -> 36.047), so price is parsed from the `price` string instead."""
    title: str
    source: str | None = None
    price: int | None = None
    price_text: str | None = None
    rating: float | None = None
    reviews_text: str | None = None
    position: int | None = None
    delivery: str | None = None
    product_id: str | None = None


class CompactRecord(BaseModel):
    """The ONLY product data sent to an LLM (context §6)."""
    asin: str
    title: str
    price: int | None = None
    stars: float | None = None
    review_count: int | None = None
    badges: list[str] = Field(default_factory=list)
    organic_position: int | None = None
    key_bullets: list[str] = Field(default_factory=list)
    specs: dict[str, str] | None = None  # only in Phase 3 re-run decisions (same for control and fixed)


class MarketContext(BaseModel):
    """ONE shared Google Shopping call per audit (category query). Only offers whose title contains the
    category words AND whose price is within 0.3x-3x of the live Amazon search median are kept; agents
    receive the resulting price range only."""
    query: str
    offer_count: int  # all offers returned
    kept_count: int  # offers that passed both filters
    amazon_median: int | None = None
    band_low: int | None = None  # 0.3 x amazon_median
    band_high: int | None = None  # 3 x amazon_median
    min: int | None = None
    p25: int | None = None
    median: int | None = None
    p75: int | None = None
    max: int | None = None
    api_call_id: int | None = None
