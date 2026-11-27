"""PubMed via NCBI E-utilities (esearch + efetch XML).

Abstracts are returned for paywalled papers too, because PubMed indexes abstracts
regardless of the publisher's access model.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ..config import settings
from ..http import get_json, get_text
from ..models import Paper, clean_text, parse_year, trim_authors
from ..query import SearchSpec, render_boolean

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
NAME = "pubmed"

_PT = {
    "review": '"review"[pt]',
    "systematic_review": '"systematic review"[pt]',
    "meta_analysis": '"meta-analysis"[pt]',
    "rct": '"randomized controlled trial"[pt]',
    "clinical_trial": '"clinical trial"[pt]',
    "guideline": '"guideline"[pt]',
}


def _common() -> dict:
    return {"tool": "scientific_literature_mcp", "email": settings.contact_email, "api_key": settings.ncbi_api_key}


def build_term(spec: SearchSpec) -> str:
    term = render_boolean(spec)
    pts = [_PT[t] for t in spec.publication_types if t in _PT]
    if pts:
        term = f"({term}) AND ({' OR '.join(pts)})"
    if spec.open_access_only:
        term = f'({term}) AND "free full text"[sb]'
    if spec.preprints_only:
        term = f'({term}) AND "preprint"[pt]'
    return term


async def search(spec: SearchSpec) -> list[Paper]:
    params = {
        "db": "pubmed",
        "term": build_term(spec),
        "retmode": "json",
        "retmax": spec.max_results,
        "sort": "pub_date" if spec.sort == "latest" else "relevance",  # PubMed cannot sort by citations
        **_common(),
    }
    if spec.year_from or spec.year_to:
        params.update(datetype="pdat", mindate=str(spec.year_from or 1800), maxdate=str(spec.year_to or 3000))
    data = await get_json(f"{BASE}/esearch.fcgi", params=params)
    ids = data.get("esearchresult", {}).get("idlist", [])
    return await fetch_by_pmids(ids)


async def fetch_by_pmids(pmids: list[str]) -> list[Paper]:
    pmids = [p for p in pmids if p]
    if not pmids:
        return []
    xml_text = await get_text(
        f"{BASE}/efetch.fcgi", params={"db": "pubmed", "id": ",".join(pmids), "retmode": "xml", **_common()}
    )
    papers = parse_efetch(xml_text)
    order = {pid: i for i, pid in enumerate(pmids)}
    return sorted(papers, key=lambda p: order.get(p.pmid, 10**6))


def _text(el) -> str:
    return clean_text("".join(el.itertext())) if el is not None else ""


def parse_efetch(xml_text: str) -> list[Paper]:
    root = ET.fromstring(xml_text)
    out = []
    for art in root.findall(".//PubmedArticle"):
        mc = art.find("MedlineCitation")
        if mc is None:
            continue
        article = mc.find("Article")
        if article is None:
            continue
        pmid = (mc.findtext("PMID") or "").strip()

        parts = []
        for at in article.findall("Abstract/AbstractText"):
            txt = _text(at)
            if txt:
                label = at.get("Label")
                parts.append(f"{label}: {txt}" if label else txt)
        abstract = " ".join(parts)

        pd = article.find("Journal/JournalIssue/PubDate")
        y = pd.findtext("Year") if pd is not None else None
        medline_date = pd.findtext("MedlineDate") if pd is not None else None
        year = parse_year(y or medline_date or article.findtext("ArticleDate/Year"))
        pub_date = " ".join(x for x in [
            y or medline_date or "",
            pd.findtext("Month") if pd is not None else "",
            pd.findtext("Day") if pd is not None else "",
        ] if x)

        authors = []
        for a in article.findall("AuthorList/Author"):
            if a.findtext("CollectiveName"):
                authors.append(a.findtext("CollectiveName"))
            elif a.findtext("LastName"):
                authors.append(f"{a.findtext('LastName')} {a.findtext('Initials') or ''}".strip())

        pub_types = [_text(p) for p in article.findall("PublicationTypeList/PublicationType")]
        doi = pmcid = ""
        for aid in art.findall("PubmedData/ArticleIdList/ArticleId"):
            if aid.get("IdType") == "doi":
                doi = (aid.text or "").strip()
            elif aid.get("IdType") == "pmc":
                pmcid = (aid.text or "").strip()
        if not doi:
            for e in article.findall("ELocationID"):
                if e.get("EIdType") == "doi":
                    doi = (e.text or "").strip()

        retracted = "Retracted Publication" in pub_types or any(
            c.get("RefType") == "RetractionIn" for c in mc.findall("CommentsCorrectionsList/CommentsCorrections")
        )
        out.append(Paper(
            title=_text(article.find("ArticleTitle")).rstrip("."),
            authors=trim_authors(authors),
            year=year,
            pub_date=pub_date,
            journal=clean_text(article.findtext("Journal/Title") or ""),
            doi=doi,
            pmid=pmid,
            pmcid=pmcid,
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            abstract=abstract,
            abstract_source=NAME if abstract else "",
            publication_types=pub_types,
            is_open_access=True if pmcid else None,  # free full text in PMC
            is_retracted=retracted,
            is_preprint="Preprint" in pub_types,
            sources=[NAME],
        ))
    return out
