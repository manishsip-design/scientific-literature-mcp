"""OpenAlex works API: all disciplines, citation counts, OA status, retraction flag."""

from __future__ import annotations

from typing import Any

from ..config import settings
from ..http import get_json
from ..models import Paper, normalize_doi, trim_authors
from ..query import SearchSpec, render_boolean

BASE = "https://api.openalex.org"
NAME = "openalex"
_SELECT = ",".join([
    "id", "doi", "display_name", "publication_year", "publication_date", "primary_location",
    "authorships", "cited_by_count", "open_access", "best_oa_location", "abstract_inverted_index",
    "type", "is_retracted", "ids",
])


def _common() -> dict:
    return {"mailto": settings.contact_email, "api_key": settings.openalex_api_key}


def build_filters(spec: SearchSpec) -> list[str]:
    f = []
    if spec.year_from:
        f.append(f"from_publication_date:{spec.year_from}-01-01")
    if spec.year_to:
        f.append(f"to_publication_date:{spec.year_to}-12-31")
    if spec.open_access_only:
        f.append("is_oa:true")
    if spec.preprints_only:
        f.append("type:preprint")
    elif {"review", "systematic_review", "meta_analysis"} & set(spec.publication_types):
        f.append("type:review")  # OpenAlex cannot filter RCTs / clinical trials
    return f


async def search(spec: SearchSpec) -> list[Paper]:
    params: dict[str, Any] = {"search": render_boolean(spec), "per-page": spec.max_results, "select": _SELECT, **_common()}
    if spec.sort == "latest":
        params["sort"] = "publication_date:desc"
    elif spec.sort == "most_cited":
        params["sort"] = "cited_by_count:desc"
    filters = build_filters(spec)
    if filters:
        params["filter"] = ",".join(filters)
    data = await get_json(f"{BASE}/works", params=params)
    return [parse_work(w) for w in data.get("results", [])]


async def lookup_dois(dois: list[str]) -> list[Paper]:
    """Batch lookup by DOI (max 50 per request)."""
    dois = [normalize_doi(d) for d in dois if d][:50]
    if not dois:
        return []
    params = {"filter": "doi:" + "|".join(dois), "per-page": len(dois), "select": _SELECT, **_common()}
    data = await get_json(f"{BASE}/works", params=params)
    return [parse_work(w) for w in data.get("results", [])]


async def get_work(identifier: str) -> Paper | None:
    """identifier: 'doi:10.x/..', 'pmid:123', 'pmcid:PMC123' or an OpenAlex id like 'W123'."""
    data = await get_json(f"{BASE}/works/{identifier}", params={"select": _SELECT, **_common()})
    return parse_work(data) if data.get("id") else None


async def citing_works(openalex_id: str, limit: int) -> list[Paper]:
    wid = openalex_id.rsplit("/", 1)[-1]
    params = {"filter": f"cites:{wid}", "sort": "cited_by_count:desc", "per-page": limit, "select": _SELECT, **_common()}
    data = await get_json(f"{BASE}/works", params=params)
    return [parse_work(w) for w in data.get("results", [])]


async def referenced_works(openalex_id: str, limit: int) -> list[Paper]:
    wid = openalex_id.rsplit("/", 1)[-1]
    data = await get_json(f"{BASE}/works/{wid}", params={"select": "referenced_works", **_common()})
    refs = [r.rsplit("/", 1)[-1] for r in data.get("referenced_works", [])][: min(limit, 50)]
    if not refs:
        return []
    params = {"filter": "openalex_id:" + "|".join(refs), "per-page": len(refs), "select": _SELECT, **_common()}
    data = await get_json(f"{BASE}/works", params=params)
    return [parse_work(w) for w in data.get("results", [])]


def rebuild_abstract(inv: dict[str, list[int]] | None) -> str:
    if not inv or not isinstance(inv, dict):
        return ""
    positions = sorted((pos, word) for word, poses in inv.items() for pos in poses)
    return " ".join(word for _, word in positions)


def parse_work(w: dict[str, Any]) -> Paper:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    oa = w.get("open_access") or {}
    best = w.get("best_oa_location") or {}
    ids = w.get("ids") or {}
    pmid = str(ids.get("pmid") or "").rstrip("/").rsplit("/", 1)[-1]
    pmcid = str(ids.get("pmcid") or "").rstrip("/").rsplit("/", 1)[-1]
    abstract = rebuild_abstract(w.get("abstract_inverted_index"))
    wtype = w.get("type") or ""
    oid = w.get("id") or ""
    return Paper(
        title=(w.get("display_name") or "").strip(),
        authors=trim_authors([(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []]),
        year=w.get("publication_year"),
        pub_date=w.get("publication_date") or "",
        journal=src.get("display_name") or "",
        doi=normalize_doi(w.get("doi")),
        pmid=pmid if pmid.isdigit() else "",
        pmcid=pmcid if pmcid.upper().startswith("PMC") else "",
        openalex_id=oid.rsplit("/", 1)[-1],
        url=loc.get("landing_page_url") or (w.get("doi") or "") or oid,
        abstract=abstract,
        abstract_source=NAME if abstract else "",
        publication_types=[wtype] if wtype else [],
        citations=w.get("cited_by_count"),
        is_open_access=oa.get("is_oa"),
        oa_pdf_url=best.get("pdf_url") or "",
        is_retracted=bool(w.get("is_retracted")),
        is_preprint=wtype == "preprint",
        sources=[NAME],
    )
