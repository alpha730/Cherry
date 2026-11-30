"""Rule 2: no direct requests to Amazon/Flipkart/Google outside app/scrapingdog/."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAN = [ROOT / "backend" / "app", ROOT / "frontend" / "app", ROOT / "frontend" / "components",
        ROOT / "frontend" / "lib"]
ALLOWED_DIR = ROOT / "backend" / "app" / "scrapingdog"
# A URL to a retail/search site used as a request target (not just text mentioning the domain).
PATTERN = re.compile(r"https?://(?:[\w-]+\.)*(?:amazon\.(?:in|com)|amzn\.(?:in|to)|flipkart\.com|google\.(?:com|co\.in))",
                     re.I)
HTTP_CALL = re.compile(r"(httpx|requests|fetch|axios|urllib)", re.I)


def test_no_direct_retail_or_google_requests():
    offenders = []
    for base in SCAN:
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if f.suffix not in {".py", ".ts", ".tsx", ".js"} or ALLOWED_DIR in f.parents:
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if PATTERN.search(line) and HTTP_CALL.search(line):
                    offenders.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
    assert offenders == []


def test_no_scraping_libraries():
    banned = re.compile(r"^\s*(?:import|from)\s+(bs4|playwright|selenium|scrapy)\b", re.M)
    hits = [str(f) for f in (ROOT / "backend" / "app").rglob("*.py") if banned.search(f.read_text(encoding="utf-8"))]
    assert hits == []
