"""arXiv API (Atom XML). All results are preprints; arXiv asks for one request every 3 seconds."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ..http import get_text
from ..models import Paper, clean_text, normalize_doi, parse_year, trim_authors
from ..query import SearchSpec, render_arxiv

URL = "https://export.arxiv.org/api/query"
NAME = "arxiv"
NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


async def search(spec: SearchSpec, category: str | None = None) -> list[Paper]:
    q = render_arxiv(spec)
    if category:
        q = f"({q}) AND cat:{category}"
    params = {
        "search_query": q,
        "start": 0,
        "max_results": spec.max_results,
        "sortBy": "submittedDate" if spec.sort == "latest" else "relevance",
        "sortOrder": "descending",
    }
    return parse_feed(await get_text(URL, params=params))


async def get_by_id(arxiv_id: str) -> Paper | None:
    papers = parse_feed(await get_text(URL, params={"id_list": arxiv_id, "max_results": 1}))
    return papers[0] if papers else None


def parse_feed(xml_text: str) -> list[Paper]:
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("atom:entry", NS):
        abs_url = (e.findtext("atom:id", "", NS) or "").strip()
        if "/abs/" not in abs_url:  # error entries have no /abs/ id
            continue
        arxiv_id = abs_url.split("/abs/")[-1]
        pdf = next((l.get("href", "") for l in e.findall("atom:link", NS)
                    if l.get("title") == "pdf" or l.get("type") == "application/pdf"), "")
        cat = e.find("arxiv:primary_category", NS)
        published = (e.findtext("atom:published", "", NS) or "")[:10]
        authors = [a.findtext("atom:name", "", NS) for a in e.findall("atom:author", NS)]
        abstract = clean_text(e.findtext("atom:summary", "", NS))
        out.append(Paper(
            title=clean_text(e.findtext("atom:title", "", NS)),
            authors=trim_authors(authors),
            year=parse_year(published),
            pub_date=published,
            journal=clean_text(e.findtext("arxiv:journal_ref", "", NS)) or f"arXiv [{cat.get('term', '') if cat is not None else ''}]",
            doi=normalize_doi(e.findtext("arxiv:doi", "", NS)),
            arxiv_id=arxiv_id,
            url=abs_url,
            abstract=abstract,
            abstract_source=NAME if abstract else "",
            publication_types=["preprint"],
            is_open_access=True,
            oa_pdf_url=pdf,
            is_preprint=True,
            sources=[NAME],
        ))
    return out
