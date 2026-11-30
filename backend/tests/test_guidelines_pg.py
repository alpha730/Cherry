"""Real Postgres full-text search for guideline retrieval: applies migration 0004 to a throwaway database.

Runs only when CHERRY_TEST_PG_DSN points at a scratch Postgres (e.g. `docker run -e POSTGRES_PASSWORD=test
-p 55432:5432 postgres:16-alpine` and CHERRY_TEST_PG_DSN=postgresql://postgres:test@localhost:55432/postgres).
Never point it at Supabase: it drops and recreates the guideline table.
"""
import os
from pathlib import Path

import pytest

from app.guidelines.retrieve import build_query, retrieve

DSN = os.environ.get("CHERRY_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="set CHERRY_TEST_PG_DSN to a scratch Postgres to run")
MIGRATION = Path(__file__).resolve().parents[1] / "supabase" / "migrations" / "0004_guidelines.sql"

# Test fixture chunks shaped like ingested guideline sections (ids follow the real "<REGION>-<key>-<nn>" form).
CHUNKS = [
    ("IN-t-00", "IN", "Step 2: Creating your first listing › Titles",
     "### Titles\n- Maximum 200 characters (including spaces).\n- Use a logical order: Brand + Product Type + Key Feature."),
    ("IN-t-01", "IN", "Kitchen and home appliances",
     "For kitchen appliances such as kettles, mixers and pressure cookers state capacity in litres and power in watts in the title and bullet points."),
    ("IN-t-02", "IN", "Mobile accessories › Chargers",
     "Chargers and cables: state the wattage, fast charging standard and connector type (USB-C, Lightning). Mention compatible phones only if verified."),
    ("IN-t-03", "IN", "Beauty and skincare",
     "Skincare and cosmetics: list skin type, key ingredients and volume. Do not make medical claims such as cures acne in the title or description."),
    ("IN-t-04", "IN", "Step 3: Understanding fees", "Referral fees depend on the category and the selling price."),
    ("US-t-00", "US", "Product title requirements", "Titles must not exceed 200 characters including spaces."),
]


class PgStore:
    def __init__(self, conn):
        self.c = conn

    async def all_chunks(self):
        cur = self.c.execute("select id, region, source_key, source_url, source_title, heading, body, fetched_at::text "
                             "from guideline_chunks")
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    async def search(self, q, k):
        cur = self.c.execute("select id, region, source_key, source_url, source_title, heading, body, fetched_at::text "
                             "from search_guidelines(%s, %s)", (q, k))
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


@pytest.fixture(scope="module")
def pg():
    import psycopg
    conn = psycopg.connect(DSN, autocommit=True)
    for role in ("anon", "authenticated", "service_role"):  # Supabase roles the migration grants to
        conn.execute(f"do $$ begin create role {role}; exception when duplicate_object then null; end $$;")
    conn.execute("drop table if exists public.guideline_chunks cascade")
    conn.execute(MIGRATION.read_text(encoding="utf-8"))
    for cid, region, heading, body in CHUNKS:
        conn.execute("insert into guideline_chunks (id, region, source_key, source_url, heading, body, tokens, fetched_at) "
                     "values (%s, %s, 't', 'https://example.test', %s, %s, 50, now())", (cid, region, heading, body))
    yield conn
    conn.execute("drop table if exists public.guideline_chunks cascade")
    conn.close()


@pytest.mark.parametrize("category,reason,expect", [
    ("Home & Kitchen › Kettles", "Your product does not state capacity in litres", "IN-t-01"),
    ("Electronics › Mobile Accessories › Chargers", "Winners state the wattage and USB-C fast charging", "IN-t-02"),
    ("Beauty › Skincare › Face serum", "Missing skin type and key ingredients", "IN-t-03"),
])
async def test_fulltext_retrieval_is_relevant_per_category(pg, category, reason, expect):
    gl = await retrieve(category, ["title", "bullets", "description"], [reason], k=5, store=PgStore(pg))
    assert gl.status == "loaded"
    ids = [r.id for r in gl.rules]
    assert ids[0] == expect, (build_query(category, ["title", "bullets", "description"], [reason]), ids)
    assert "IN-t-04" not in ids[:3]  # the fees chunk is not relevant to a listing fix


async def test_india_rule_ranks_above_us_at_equal_relevance(pg):
    gl = await retrieve(None, ["title"], ["characters including spaces"], k=5, store=PgStore(pg))
    ids = [r.id for r in gl.rules]
    assert ids.index("IN-t-00") < ids.index("US-t-00")


async def test_function_is_not_granted_to_client_roles(pg):
    rows = pg.execute("select grantee from information_schema.routine_privileges "
                      "where routine_name = 'search_guidelines'").fetchall()
    grantees = {r[0] for r in rows}
    assert "service_role" in grantees and not grantees & {"anon", "authenticated", "PUBLIC"}
