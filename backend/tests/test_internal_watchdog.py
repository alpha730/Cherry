"""POST /internal/watchdog is disabled without WATCHDOG_TOKEN and rejects a wrong token (no DB access needed)."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import internal
from app.core.config import get_settings


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(internal.router)
    return TestClient(app)


def test_disabled_without_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "watchdog_token", "")
    r = _client().post("/internal/watchdog", headers={"X-Watchdog-Token": "anything"})
    assert r.status_code == 503


def test_wrong_or_missing_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "watchdog_token", "s3cret-token-value")
    c = _client()
    assert c.post("/internal/watchdog").status_code == 401
    assert c.post("/internal/watchdog", headers={"X-Watchdog-Token": "nope"}).status_code == 401
    assert c.get("/internal/watchdog", headers={"X-Watchdog-Token": "nope"}).status_code == 401


def test_token_is_redacted(monkeypatch):
    monkeypatch.setattr(get_settings(), "watchdog_token", "s3cret-token-value")
    from app.core.redact import redact
    assert "s3cret" not in redact("header was s3cret-token-value")
