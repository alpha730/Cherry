"""Alert emails via Resend (free tier). Every attempt is recorded in `alerts` (sent / failed / skipped)."""
import logging

import httpx

from app.core.config import get_settings
from app.core.redact import redact

log = logging.getLogger(__name__)


async def send_alert(db, *, user_id: str, tracked_product_id: str, audit_id: str | None, email: str | None,
                     kind: str, subject: str, message: str) -> dict:
    s = get_settings()
    row = {"user_id": user_id, "tracked_product_id": tracked_product_id, "audit_id": audit_id, "kind": kind,
           "message": message, "email": email}
    if not email:
        row |= {"status": "skipped", "error": "no alert email set for this product"}
    elif not s.resend_api_key:
        row |= {"status": "skipped", "error": "RESEND_API_KEY is not set"}
    else:
        try:
            async with httpx.AsyncClient(timeout=30) as h:
                r = await h.post(f"{s.resend_base_url}/emails",
                                 headers={"Authorization": f"Bearer {s.resend_api_key}"},
                                 json={"from": s.resend_from, "to": [email], "subject": subject, "text": message})
            if r.status_code in (200, 201):
                row |= {"status": "sent", "provider_id": r.json().get("id")}
            else:
                row |= {"status": "failed", "error": redact(f"Resend HTTP {r.status_code}: {r.text[:300]}")}
        except httpx.HTTPError as e:
            row |= {"status": "failed", "error": f"Resend {type(e).__name__}"}
    await db.table("alerts").insert(row).execute()
    log.info("alert %s -> %s: %s", kind, row["status"], row.get("error") or row.get("provider_id"))
    return row
