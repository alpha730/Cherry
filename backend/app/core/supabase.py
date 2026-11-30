"""Service-role Supabase client (backend only; bypasses RLS — use for backend-owned tables)."""
from supabase import AsyncClient, acreate_client

from app.core.config import get_settings

_client: AsyncClient | None = None


async def get_service_client() -> AsyncClient:
    global _client
    if _client is None:
        s = get_settings()
        if not s.supabase_url or not s.supabase_service_role_key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set")
        _client = await acreate_client(s.supabase_url, s.supabase_service_role_key)
    return _client
