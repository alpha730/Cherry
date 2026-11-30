"""Print the Scrapingdog account's plan usage exactly as the /account endpoint returns it (key redacted)."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.scrapingdog.client import get_scrapingdog  # noqa: E402


async def main() -> None:
    a = await get_scrapingdog().account()
    keep = ("pack", "pack_type", "requestLimit", "requestUsed", "validity", "dailyCreditLimit", "dailyCreditsUsed")
    print(json.dumps({k: a.get(k) for k in keep}, indent=2))
    if isinstance(a.get("requestLimit"), int) and isinstance(a.get("requestUsed"), int):
        print("remaining:", a["requestLimit"] - a["requestUsed"])


asyncio.run(main())
