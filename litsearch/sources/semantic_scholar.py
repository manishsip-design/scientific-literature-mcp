"""Semantic Scholar Graph API: search, paper lookup, and citation contexts.

Without an API key the shared rate limit is strict and 429 errors are common;
the service layer reports those per source instead of failing the whole call.
"""

from __future__ import annotations

from typing import Any

from ..config import settings
from ..http import get_json
from ..models import Paper, normalize_doi, trim_authors
from ..query import SearchSpec, render_plain

BASE = "https://api.semanticscholar.org/graph/v1"
NAME = "semantic_scholar"
FIELDS = "title,abstract,year,venue,publicationDate,authors,citationCount,externalIds,isOpenAccess,openAccessPdf,publicationTypes"
_PT = {"review": "Review", "systematic_review": "Review", "meta_analysis": "MetaAnalysis",
       "rct": "ClinicalTrial", "clinical_trial": "ClinicalTrial"}


def _headers() -> dict[str, str] | None:
    return {"x-api-key": settings.semantic_scholar_api_key} if settings.semantic_scholar_api_key else None


async def search(spec: SearchSpec) -> list[Paper]:
    params: dict[str, Any] = {"query": render_plain(spec), "limit": spec.max_results, "fields": FIELDS}
    if spec.year_from or spec.year_to:
        params["year"] = f"{spec.year_from or ''}-{spec.year_to or ''}"
    pts = sorted({_PT[t] for t in spec.publication_types if t in _PT})
    if pts:
        params["publicationTypes"] = ",".join(pts)
    if spec.open_access_only:
        params["openAccessPdf"] = ""
    data = await get_json(f"{BASE}/paper/search", params=params, headers=_headers())
    return [parse_paper(p) for p in data.get("data") or []]


async def get_paper(s2_identifier: str) -> Paper | None:
    """s2_identifier: 'DOI:10.x', 'PMID:123', 'PMCID:123', 'ARXIV:2101.00001' or an S2 paper id."""
    data = await get_json(f"{BASE}/paper/{s2_identifier}", params={"fields": FIELDS}, headers=_headers())
    return parse_paper(data) if data.get("paperId") else None


async def citations(s2_identifier: str, direction: str, limit: int) -> list[dict[str, Any]]:
    """direction 'citing' -> papers citing this one; 'references' -> papers this one cites.

    Each item: {"paper": Paper, "contexts": [...], "intents": [...], "is_influential": bool}
    """
    endpoint, key = ("citations", "citingPaper") if direction == "citing" else ("references", "citedPaper")
    sub = ",".join(f"{f}" for f in ["title", "year", "venue", "externalIds", "citationCount", "abstract", "authors"])
    params = {"fields": f"contexts,intents,isInfluential,{sub}", "limit": min(limit, 100)}
    data = await get_json(f"{BASE}/paper/{s2_identifier}/{endpoint}", params=params, headers=_headers())
    out = []
    for item in data.get("data") or []:
        p = item.get(key) or {}
        if not p.get("title"):
            continue
        out.append({
            "paper": parse_paper(p),
            "contexts": item.get("contexts") or [],
            "intents": item.get("intents") or [],
            "is_influential": bool(item.get("isInfluential")),
        })
    return out


def parse_paper(p: dict[str, Any]) -> Paper:
    ext = p.get("externalIds") or {}
    pmc = str(ext.get("PubMedCentral") or "")
    oa_pdf = (p.get("openAccessPdf") or {}).get("url") or ""
    abstract = p.get("abstract") or ""
    ptypes = p.get("publicationTypes") or []
    return Paper(
        title=(p.get("title") or "").strip(),
        authors=trim_authors([a.get("name", "") for a in p.get("authors") or []]),
        year=p.get("year"),
        pub_date=p.get("publicationDate") or "",
        journal=p.get("venue") or "",
        doi=normalize_doi(ext.get("DOI")),
        pmid=str(ext.get("PubMed") or ""),
        pmcid=f"PMC{pmc}" if pmc and not pmc.upper().startswith("PMC") else pmc,
        arxiv_id=str(ext.get("ArXiv") or ""),
        s2_id=p.get("paperId") or "",
        url=f"https://www.semanticscholar.org/paper/{p['paperId']}" if p.get("paperId") else "",
        abstract=abstract,
        abstract_source=NAME if abstract else "",
        publication_types=list(ptypes),
        citations=p.get("citationCount"),
        is_open_access=p.get("isOpenAccess"),
        oa_pdf_url=oa_pdf,
        is_preprint=bool(ext.get("ArXiv")) and not ext.get("DOI") and not p.get("venue"),
        sources=[NAME],
    )
