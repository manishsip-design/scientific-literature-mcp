"""Unpaywall: finds a legal open-access copy for a DOI. Requires CONTACT_EMAIL."""

from __future__ import annotations

from typing import Any

from ..config import settings
from ..http import get_json
from ..models import normalize_doi

BASE = "https://api.unpaywall.org/v2"
NAME = "unpaywall"


async def lookup(doi: str) -> dict[str, Any] | None:
    if not settings.contact_email or not doi:
        return None
    data = await get_json(f"{BASE}/{normalize_doi(doi)}", params={"email": settings.contact_email})
    best = data.get("best_oa_location") or {}
    return {
        "is_oa": bool(data.get("is_oa")),
        "oa_status": data.get("oa_status"),
        "pdf_url": best.get("url_for_pdf") or "",
        "landing_url": best.get("url") or "",
        "license": best.get("license"),
        "version": best.get("version"),
        "host_type": best.get("host_type"),
    }
