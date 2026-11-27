"""Europe PMC REST API: biomedical literature, preprints (SRC:PPR) and structured full text (JATS XML)."""

from __future__ import annotations

from typing import Any

from ..http import get_json, get_text
from ..models import Paper, clean_text, normalize_doi, parse_year, trim_authors
from ..query import SearchSpec, render_boolean

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
NAME = "europepmc"

_PT = {
    "review": 'PUB_TYPE:"review"',
    "systematic_review": 'PUB_TYPE:"systematic review"',
    "meta_analysis": 'PUB_TYPE:"meta-analysis"',
    "rct": 'PUB_TYPE:"randomized controlled trial"',
    "clinical_trial": 'PUB_TYPE:"clinical trial"',
    "guideline": 'PUB_TYPE:"guideline"',
}


def build_query(spec: SearchSpec) -> str:
    q = f"({render_boolean(spec)})"
    pts = [_PT[t] for t in spec.publication_types if t in _PT]
    if pts:
        q += f" AND ({' OR '.join(pts)})"
    if spec.open_access_only:
        q += " AND OPEN_ACCESS:y"
    if spec.preprints_only:
        q += " AND SRC:PPR"
    if spec.year_from or spec.year_to:
        q += f" AND PUB_YEAR:[{spec.year_from or 1800} TO {spec.year_to or 3000}]"
    return q


async def search(spec: SearchSpec) -> list[Paper]:
    params: dict[str, Any] = {"query": build_query(spec), "format": "json", "resultType": "core", "pageSize": spec.max_results}
    if spec.sort == "latest":
        params["sort"] = "P_PDATE_D desc"
    elif spec.sort == "most_cited":
        params["sort"] = "CITED desc"
    data = await get_json(f"{BASE}/search", params=params)
    return [parse_result(r) for r in data.get("resultList", {}).get("result", [])]


async def lookup(field_query: str) -> Paper | None:
    """field_query e.g. 'DOI:"10.1/x"', 'EXT_ID:123 AND SRC:MED', 'PMCID:PMC123'."""
    data = await get_json(f"{BASE}/search", params={"query": field_query, "format": "json", "resultType": "core", "pageSize": 1})
    res = data.get("resultList", {}).get("result", [])
    return parse_result(res[0]) if res else None


async def fulltext_xml(pmcid: str) -> str:
    return await get_text(f"{BASE}/{pmcid.upper()}/fullTextXML")


def parse_result(r: dict[str, Any]) -> Paper:
    pub_types = (r.get("pubTypeList") or {}).get("pubType") or []
    if isinstance(pub_types, str):
        pub_types = [pub_types]
    journal = ((r.get("journalInfo") or {}).get("journal") or {}).get("title") or r.get("journalTitle") or ""
    if not journal and r.get("source") == "PPR":
        journal = ((r.get("bookOrReportDetails") or {}).get("publisher")) or "Preprint server"
    pdf = ""
    for u in (r.get("fullTextUrlList") or {}).get("fullTextUrl", []) or []:
        if u.get("documentStyle") == "pdf" and u.get("availabilityCode") in ("OA", "F"):
            pdf = u.get("url", "")
            break
    pmcid = r.get("pmcid") or ""
    if not pdf and pmcid and r.get("isOpenAccess") == "Y":
        pdf = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"
    pmid = r.get("pmid") or ""
    doi = normalize_doi(r.get("doi"))
    abstract = clean_text(r.get("abstractText"))
    if pmid:
        url = f"https://europepmc.org/article/MED/{pmid}"
    elif r.get("source") and r.get("id"):
        url = f"https://europepmc.org/article/{r['source']}/{r['id']}"
    else:
        url = f"https://doi.org/{doi}" if doi else ""
    authors = [a.strip() for a in (r.get("authorString") or "").rstrip(".").split(",")]
    return Paper(
        title=clean_text(r.get("title")).rstrip("."),
        authors=trim_authors(authors),
        year=parse_year(r.get("pubYear")),
        pub_date=r.get("firstPublicationDate") or "",
        journal=journal,
        doi=doi,
        pmid=pmid,
        pmcid=pmcid,
        url=url,
        abstract=abstract,
        abstract_source=NAME if abstract else "",
        publication_types=list(pub_types),
        citations=r.get("citedByCount"),
        is_open_access=r.get("isOpenAccess") == "Y",
        oa_pdf_url=pdf,
        is_retracted=any("retracted publication" in t.lower() for t in pub_types),
        is_preprint=r.get("source") == "PPR",
        sources=[NAME],
    )
