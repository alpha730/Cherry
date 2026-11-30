"""Internal endpoints for the GitHub Actions cron (Render's free instance sleeps, so APScheduler alone would miss
daily checks). Protected by the X-Watchdog-Token header; disabled when WATCHDOG_TOKEN is not set."""
import asyncio
import hmac

from fastapi import APIRouter, Header, HTTPException

from app.core.config import get_settings
from app.jobs import watchdog

router = APIRouter(prefix="/internal", tags=["internal"])
_TASK: asyncio.Task | None = None


def _check(token: str | None) -> None:
    expected = get_settings().watchdog_token
    if not expected:
        raise HTTPException(503, "Watchdog endpoint disabled: WATCHDOG_TOKEN is not set on the server")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "Invalid watchdog token")


@router.post("/watchdog", status_code=202)
async def trigger(x_watchdog_token: str | None = Header(default=None)) -> dict:
    """Start one watchdog tick in the background and return immediately. Due jobs are claimed atomically in the
    DB, so this never double-runs with the local scheduler or an overlapping cron call."""
    global _TASK
    _check(x_watchdog_token)
    if _TASK is not None and not _TASK.done():
        return {"started": False, "reason": "a watchdog tick is already running", **_state()}
    _TASK = asyncio.get_running_loop().create_task(watchdog.tick(source="github-cron"))
    return {"started": True, **_state()}


@router.get("/watchdog")
async def status(x_watchdog_token: str | None = Header(default=None)) -> dict:
    """Polled by the cron job until the tick finishes (the polling also keeps a free Render instance awake)."""
    _check(x_watchdog_token)
    return _state()


def _state() -> dict:
    st = watchdog.TICK_STATE
    return {"running": st["running"] or (_TASK is not None and not _TASK.done()), "started_at": st["started_at"],
            "finished_at": st["finished_at"], "source": st["source"], "runs": st["results"]}
