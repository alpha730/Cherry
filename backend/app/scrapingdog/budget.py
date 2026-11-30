"""Hard Scrapingdog credit cap for scripts (probes, verify_apis, guideline ingest).

`reserve()` is called BEFORE each paid call with a worst-case estimate (a scrape call is assumed to cost
SCRAPE_ASSUMED credits, plain or JS-rendered: Amazon pages charged 10 even with dynamic=false). It raises
CreditCapReached instead of making a call that could exceed the cap. `spend()` books what the call really cost.
"""
from dataclasses import dataclass, field

from app.core.config import get_settings

SCRAPE_ASSUMED = 10


class CreditCapReached(RuntimeError):
    """Raised before a call whose worst-case cost would exceed the cap. No request was sent."""


def estimate(api: str) -> int:
    if api == "scrape":
        return SCRAPE_ASSUMED
    return get_settings().scrapingdog_credits.get(api, SCRAPE_ASSUMED)


@dataclass
class CreditCap:
    max_credits: int
    spent: int = 0
    log: list[tuple[str, int]] = field(default_factory=list)

    def reserve(self, api: str, what: str = "") -> int:
        est = estimate(api)
        if self.spent + est > self.max_credits:
            raise CreditCapReached(f"stopped before {api} {what}: {self.spent} spent + {est} (worst case) "
                                   f"> --max-credits {self.max_credits}")
        return est

    def spend(self, what: str, credits: int) -> None:
        self.spent += max(0, int(credits))
        self.log.append((what, int(credits)))
