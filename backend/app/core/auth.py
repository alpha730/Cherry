"""Supabase session verification for API routes. The frontend sends the user's access token
as `Authorization: Bearer <jwt>`; the backend asks Supabase Auth who it belongs to."""
from dataclasses import dataclass

from fastapi import Header, HTTPException, Query

from app.core.supabase import get_service_client


@dataclass
class CurrentUser:
    id: str
    email: str | None


async def _user_from_token(token: str) -> CurrentUser:
    db = await get_service_client()
    try:
        res = await db.auth.get_user(token)
    except Exception:
        raise HTTPException(401, "invalid or expired session")
    if not res or not res.user:
        raise HTTPException(401, "invalid or expired session")
    return CurrentUser(id=res.user.id, email=res.user.email)


async def current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    return await _user_from_token(authorization.split(" ", 1)[1])


async def current_user_sse(authorization: str | None = Header(default=None),
                           access_token: str | None = Query(default=None)) -> CurrentUser:
    """EventSource cannot send headers, so SSE also accepts ?access_token=."""
    if authorization and authorization.lower().startswith("bearer "):
        return await _user_from_token(authorization.split(" ", 1)[1])
    if access_token:
        return await _user_from_token(access_token)
    raise HTTPException(401, "missing token")
