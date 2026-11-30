import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import internal, quota, audits, fix, health, products, watch
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.llm.router import get_router

setup_logging()
log = logging.getLogger("cherry")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:  # models exhausted before a restart stay skipped
        await get_router().registry.load_persisted()
    except Exception:
        log.exception("could not load llm_quota_state (run the migrations?)")
    from app.jobs.watchdog import start_scheduler, stop_scheduler
    start_scheduler()
    # audits left `running` by a previous process (e.g. uvicorn --reload): fail them honestly, score partials
    import asyncio
    from app.pipeline.recover import recover_all
    recovery = asyncio.create_task(recover_all())
    yield
    recovery.cancel()
    stop_scheduler()


app = FastAPI(title="Cherry API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(health.router)
app.include_router(products.router)
app.include_router(audits.router)
app.include_router(fix.router)
app.include_router(watch.router)
app.include_router(internal.router)
app.include_router(quota.router)
