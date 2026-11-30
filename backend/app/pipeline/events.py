"""In-process event channels for live audits (SSE). Each event gets a sequential id so a
reconnecting client (Last-Event-ID) receives only what it missed."""
import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    id: int
    name: str
    data: dict[str, Any]

    def sse(self) -> str:
        return f"id: {self.id}\nevent: {self.name}\ndata: {json.dumps(self.data, default=str, ensure_ascii=False)}\n\n"


@dataclass
class AuditChannel:
    history: list[Event] = field(default_factory=list)
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    done: bool = False

    def publish(self, name: str, data: dict[str, Any]) -> None:
        ev = Event(len(self.history) + 1, name, data)
        self.history.append(ev)
        for q in list(self.subscribers):
            q.put_nowait(ev)
        if name in ("audit_done", "audit_failed", "rerun_done", "fix_failed"):
            self.done = True
            for q in list(self.subscribers):
                q.put_nowait(None)

    async def stream(self, last_id: int = 0, heartbeat_s: float = 15.0) -> AsyncIterator[str]:
        q: asyncio.Queue = asyncio.Queue()
        self.subscribers.add(q)
        try:
            yield "retry: 3000\n\n"  # browser reconnect delay; it resends Last-Event-ID
            for ev in self.history[last_id:]:
                yield ev.sse()
            if self.done:
                return
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=heartbeat_s)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if ev is None:
                    return
                if ev.id > last_id:
                    yield ev.sse()
        finally:
            self.subscribers.discard(q)


CHANNELS: dict[str, AuditChannel] = {}


def channel(audit_id: str) -> AuditChannel:
    return CHANNELS.setdefault(audit_id, AuditChannel())


def drop_later(audit_id: str, after_s: float = 900) -> None:
    async def _drop():
        await asyncio.sleep(after_s)
        CHANNELS.pop(audit_id, None)
    asyncio.get_running_loop().create_task(_drop())
