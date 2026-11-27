"""Crossref: metadata and (when the publisher deposited it) the abstract for a DOI."""

from __future__ import annotations

from ..config import settings
from ..http import get_json
from ..models import Paper, clean_text, normalize_doi, trim_authors

BASE = "https://api.crossref.org/works"
NAME = "crossref"


async def lookup(doi: str) -> Paper | None:
    data = await get_json(f"{BASE}/{normalize_doi(doi)}", params={"mailto": settings.contact_email})
    m = data.get("message") or {}
    if not m:
        return None
    parts = (m.get("issued") or {}).get("date-parts") or [[None]]
    year = parts[0][0] if parts and parts[0] else None
    abstract = clean_text(m.get("abstract"))
    abstract = abstract[9:].strip() if abstract.lower().startswith("abstract ") else abstract
    authors = [f"{a.get('family', '')} {a.get('given', '')}".strip() for a in m.get("author") or []]
    return Paper(
        title=clean_text((m.get("title") or [""])[0]),
        authors=trim_authors(authors),
        year=year,
        journal=clean_text((m.get("container-title") or [""])[0]),
        doi=normalize_doi(m.get("DOI")),
        url=m.get("URL") or "",
        abstract=abstract,
        abstract_source=NAME if abstract else "",
        publication_types=[m.get("type")] if m.get("type") else [],
        citations=m.get("is-referenced-by-count"),
        is_preprint=m.get("type") == "posted-content",
        sources=[NAME],
    )
