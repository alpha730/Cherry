"""Amazon.in link parsing. Short amzn.in links are resolved ONLY through Scrapingdog's Web Scraping API."""
from urllib.parse import urlparse

from app.scrapingdog.client import ScrapingdogClient, ScrapingdogError
from app.scrapingdog.links import asin_from_html, asin_from_url

AMAZON_IN_HOSTS = {"amazon.in", "www.amazon.in", "m.amazon.in", "smile.amazon.in"}
SHORT_HOSTS = {"amzn.in", "www.amzn.in"}


class LinkError(ValueError):
    """User-facing: the link is not a usable Amazon.in product link."""


def classify(link: str) -> tuple[str, str]:
    """('asin', ASIN) for full amazon.in product links, ('short', url) for amzn.in links."""
    raw = (link or "").strip()
    if not raw:
        raise LinkError("Paste an Amazon.in product link.")
    if "://" not in raw:
        raw = "https://" + raw
    u = urlparse(raw)
    host = (u.hostname or "").lower()
    if host in SHORT_HOSTS:
        if len(u.path.strip("/")) < 3:
            raise LinkError("This amzn.in link is incomplete.")
        return "short", raw
    if host in AMAZON_IN_HOSTS:
        asin = asin_from_url(u.path)
        if not asin:
            raise LinkError("This Amazon.in link is not a product page (no /dp/ or /gp/product/ ASIN found).")
        return "asin", asin
    if host.endswith("flipkart.com"):
        raise LinkError("Flipkart links are not supported yet — only Amazon.in product links.")
    if "amazon." in host:
        raise LinkError("Only Amazon.in links are supported (this is a different Amazon marketplace).")
    raise LinkError("Only Amazon.in product links are supported.")


async def resolve_asin(link: str, sd: ScrapingdogClient, *, user_id: str | None = None) -> str:
    kind, value = classify(link)
    if kind == "asin":
        return value
    try:
        r = await sd.scrape(value, user_id=user_id)
    except ScrapingdogError as e:
        raise LinkError(f"Could not resolve the short link through Scrapingdog ({e}).")
    html = (r.data or {}).get("html", "")
    asin, _source, _cands = asin_from_html(html)
    if not asin:
        raise LinkError("The short link did not lead to an Amazon.in product page.")
    return asin
