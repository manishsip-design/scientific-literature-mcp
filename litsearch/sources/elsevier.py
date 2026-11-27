"""Elsevier ScienceDirect Search API and Abstract Retrieval API. OPTIONAL.

Enabled only when ELSEVIER_API_KEY is set (free key from https://dev.elsevier.com).
- Search returns metadata; abstracts are then filled from PubMed/OpenAlex by DOI.
- Abstract Retrieval returns abstract text only if your key/IP/institution is entitled.
- Respect Elsevier's API terms (generally non-commercial / text-mining policy).
This adapter could not be tested without a key; verify it with the live smoke test.
"""

from __future__ import annotations

from typing import Any

from ..config import settings
from ..http import get_json, request
from ..models import Paper, clean_text, normalize_doi, parse_year, trim_authors
from ..query import SearchSpec, render_boolean

SD_SEARCH = "https://api.elsevier.com/content/search/sciencedirect"
ABSTRACT = "https://api.elsevier.com/content/abstract/doi"
NAME = "sciencedirect"


def enabled() -> bool:
    return bool(settings.elsevier_api_key)


def _headers() -> dict[str, str]:
    h = {"X-ELS-APIKey": settings.elsevier_api_key or "", "Accept": "application/json", "Content-Type": "application/json"}
    if settings.elsevier_insttoken:
        h["X-ELS-Insttoken"] = settings.elsevier_insttoken
    return h


async def search(spec: SearchSpec) -> list[Paper]:
    if not enabled():
        raise RuntimeError("ELSEVIER_API_KEY not set")
    body: dict[str, Any] = {
        "qs": render_boolean(spec),
        "display": {"offset": 0, "show": max(10, spec.max_results), "sortBy": "date" if spec.sort == "latest" else "relevance"},
    }
    if spec.year_from or spec.year_to:
        body["date"] = f"{spec.year_from or 1823}-{spec.year_to or 2100}"
    if spec.open_access_only:
        body["filters"] = {"openAccess": True}
    resp = await request("PUT", SD_SEARCH, headers=_headers(), json_body=body)
    data = resp.json()
    out = []
    for r in (data.get("results") or [])[: spec.max_results]:
        doi = normalize_doi(r.get("doi"))
        out.append(Paper(
            title=clean_text(r.get("title")),
            authors=trim_authors([a.get("name", "") for a in r.get("authors") or [] if isinstance(a, dict)]),
            year=parse_year(r.get("publicationDate")),
            pub_date=r.get("publicationDate") or "",
            journal=r.get("sourceTitle") or r.get("publicationName") or "",
            doi=doi,
            url=r.get("uri") or (f"https://doi.org/{doi}" if doi else ""),
            is_open_access=r.get("openAccess"),
            sources=[NAME],
        ))
    return out


async def abstract_for_doi(doi: str) -> str:
    if not enabled() or not doi:
        return ""
    data = await get_json(f"{ABSTRACT}/{normalize_doi(doi)}", headers=_headers())
    core = (data.get("abstracts-retrieval-response") or {}).get("coredata") or {}
    return clean_text(core.get("dc:description"))
