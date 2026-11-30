"""Recompute the verdict of existing audits from their stored evidence table and agent results.
No Scrapingdog calls; one or two LLM calls per audit.

    .venv/Scripts/python.exe scripts/rebuild_verdict.py --audit <id> [--audit <id> ...]
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.logging import setup_logging  # noqa: E402
from app.core.supabase import get_service_client  # noqa: E402
from app.llm.router import get_router  # noqa: E402
from app.pipeline.scoring import build_verdict  # noqa: E402
from app.schemas.agent import AgentResult  # noqa: E402
from app.schemas.analysis import EvidenceRow  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", action="append", required=True)
    a = ap.parse_args()
    db = await get_service_client()
    for aid in a.audit:
        v = (await db.table("verdicts").select("id,user_id,data").eq("audit_id", aid).execute()).data[0]
        rows = [EvidenceRow.model_validate(r) for r in v["data"]["verdict"]["evidence_table"]]
        runs = (await db.table("agent_runs").select("persona_id,result").eq("audit_id", aid).eq("phase", "before")
                .eq("status", "done").execute()).data
        results = {r["persona_id"]: AgentResult.model_validate(r["result"]) for r in runs if r["result"]}
        verdict = await build_verdict(get_router(), rows, results, audit_id=aid, user_id=v["user_id"])
        v["data"]["verdict"] = verdict.model_dump(mode="json")
        await db.table("verdicts").update({"data": v["data"]}).eq("id", v["id"]).execute()
        print(f"\n{aid}")
        for i, r in enumerate(verdict.reasons, 1):
            print(f"  {i}. {r.reason}   [cites: {', '.join(e.source for e in r.evidence)}]")
        if verdict.summary and not verdict.reasons:
            print(f"  {verdict.summary}")
        for d in verdict.dropped_reasons:
            print(f"  dropped: {d.reason!r} -> {d.why}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    setup_logging()
    asyncio.run(main())
