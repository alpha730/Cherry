"""ASIN extraction from Amazon URLs and from HTML returned by Scrapingdog's /scrape.

Source priority for HTML (also used by the real link parser):
    1. <link rel="canonical" href>
    2. <meta property="og:url" content>
    3. first /dp/<ASIN> anywhere in the HTML (only if 1 and 2 are both missing)
"""
import re
from typing import Literal

AsinSource = Literal["canonical", "og:url", "html_dp"]

_ASIN_IN_URL = re.compile(r"/(?:dp|gp/product|gp/aw/d|product)/([A-Z0-9]{10})(?:[/?#]|$)", re.I)
_TAG = re.compile(r"<(link|meta)\b([^>]*)>", re.I)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_DP_IN_HTML = re.compile(r"/dp/([A-Z0-9]{10})")


def asin_from_url(url: str) -> str | None:
    m = _ASIN_IN_URL.search(url or "")
    return m.group(1).upper() if m else None


def _tag_urls(html: str) -> tuple[str | None, str | None]:
    """Return (canonical href, og:url content), regardless of attribute order."""
    canonical = og = None
    for tag, attrs_raw in _TAG.findall(html):
        attrs = {k.lower(): (v1 or v2) for k, v1, v2 in _ATTR.findall(attrs_raw)}
        if tag.lower() == "link" and attrs.get("rel", "").lower() == "canonical" and canonical is None:
            canonical = attrs.get("href")
        elif tag.lower() == "meta" and attrs.get("property", "").lower() == "og:url" and og is None:
            og = attrs.get("content")
    return canonical, og


def asin_from_html(html: str) -> tuple[str | None, AsinSource | None, dict[str, str | None]]:
    """Return (asin, source used, raw candidates) following the priority order above."""
    canonical, og = _tag_urls(html)
    dp = _DP_IN_HTML.search(html)
    candidates = {"canonical": canonical, "og:url": og, "html_dp": dp.group(1) if dp else None}

    if canonical or og:
        for src, url in (("canonical", canonical), ("og:url", og)):
            if url and (asin := asin_from_url(url)):
                return asin, src, candidates  # type: ignore[return-value]
        # A canonical/og URL exists but carries no ASIN (e.g. a non-product page): do not guess.
        return None, None, candidates
    if dp:
        return dp.group(1).upper(), "html_dp", candidates
    return None, None, candidates
