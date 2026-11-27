"""Service layer: plain async functions used by the MCP tools (and by tests).

Nothing here labels a paper as supporting or opposing a claim. evaluate_claim
retrieves candidates through deliberately different query framings and returns
verbatim abstract sentences, so the calling model can classify and cite them.
"""

from __future__ import annotations

import asyncio
import math
import re
from datetime import date
from typing import Any, Awaitable, Callable

from .config import log
from .fulltext import parse_jats, parse_pdf_url
from .models import Paper, dedupe, matching_sentences, merge_into, normalize_doi
from .query import (CHALLENGE_TERMS, PUBLICATION_TYPES, SORTS, SUPPORT_TERMS, SearchSpec,
                    auto_concepts, parse_key_terms, render_arxiv, render_boolean, render_plain)
from .sources import arxiv, crossref, elsevier, europepmc, openalex, pubmed, semantic_scholar, unpaywall

SourceFn = Callable[[SearchSpec], Awaitable[list[Paper]]]

SOURCE_FUNCS: dict[str, SourceFn] = {
    "pubmed": pubmed.search,
    "europepmc": europepmc.search,
    "openalex": openalex.search,
    "arxiv": arxiv.search,
    "semantic_scholar": semantic_scholar.search,
    "sciencedirect": elsevier.search,
}
DOMAIN_SOURCES = {
    "biomedical": ["pubmed", "europepmc", "openalex", "semantic_scholar", "sciencedirect"],
    "cs_physics": ["arxiv", "openalex", "semantic_scholar"],
    "all": ["pubmed", "europepmc", "openalex", "arxiv", "semantic_scholar", "sciencedirect"],
}
_EVIDENCE_WEIGHT = {
    "systematic_review_or_meta_analysis": 3.0, "guideline": 2.5, "randomized_controlled_trial": 2.5,
    "clinical_trial": 2.0, "review": 1.5, "primary_research_or_untyped": 1.0,
    "case_report": 0.5, "editorial_or_comment": 0.3, "preprint_not_peer_reviewed": 0.5,
}
RANKING_NOTE = (
    "Order = score from: number of databases that returned the paper, database-tagged evidence type, "
    "citations per year (log), and recency. Retracted papers are placed last. The score is for ordering "
    "only; it is not a quality grade."
)
MAX_PER_SOURCE = 20


# ---------------------------------------------------------------- helpers

def _clamp(n: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(n)))


def resolve_sources(domain: str | None, sources: list[str] | None) -> list[str]:
    chosen = [s.lower() for s in sources] if sources else DOMAIN_SOURCES.get((domain or "all").lower(), DOMAIN_SOURCES["all"])
    unknown = [s for s in chosen if s not in SOURCE_FUNCS]
    if unknown:
        raise ValueError(f"Unknown sources {unknown}. Valid: {sorted(SOURCE_FUNCS)}")
    if not elsevier.enabled():
        chosen = [s for s in chosen if s != "sciencedirect"]
    return chosen


def _validate(spec: SearchSpec) -> None:
    if spec.sort not in SORTS:
        raise ValueError(f"sort must be one of {SORTS}")
    bad = [t for t in spec.publication_types if t not in PUBLICATION_TYPES]
    if bad:
        raise ValueError(f"Unknown publication_types {bad}. Valid: {PUBLICATION_TYPES}")


def _skip_reason(source: str, spec: SearchSpec) -> str | None:
    if source == "arxiv" and spec.publication_types:
        return "arXiv has no publication-type tags"
    if source == "sciencedirect" and spec.publication_types:
        return "publication-type filter not supported for ScienceDirect"
    if spec.preprints_only and source in ("semantic_scholar", "sciencedirect"):
        return "no preprint filter for this source"
    return None


async def run_sources(spec: SearchSpec, sources: list[str], bucket: str | None = None) -> tuple[list[Paper], dict[str, Any]]:
    """Run one spec against many sources concurrently. Never raises for a single source failure."""
    status: dict[str, Any] = {}
    active = []
    for s in sources:
        reason = _skip_reason(s, spec)
        if reason:
            status[s] = {"ok": None, "skipped": reason}
        else:
            active.append(s)
    results = await asyncio.gather(*(SOURCE_FUNCS[s](spec) for s in active), return_exceptions=True)
    papers: list[Paper] = []
    for s, res in zip(active, results):
        if isinstance(res, BaseException):
            log.info("source %s failed: %s", s, res)
            status[s] = {"ok": False, "error": f"{type(res).__name__}: {res}"[:300]}
            continue
        status[s] = {"ok": True, "count": len(res)}
        if s == "pubmed" and spec.sort == "most_cited":
            status[s]["note"] = "PubMed cannot sort by citations; relevance used"
        if s == "semantic_scholar" and spec.sort != "relevance":
            status[s]["note"] = "Semantic Scholar search is relevance-ranked only"
        for p in res:
            if bucket and bucket not in p.retrieved_by:
                p.retrieved_by.append(bucket)
        papers.extend(res)
    return papers, status


def score(p: Paper) -> float:
    s = 1.5 * len(p.sources) + _EVIDENCE_WEIGHT.get(p.evidence_type, 1.0)
    if p.citations and p.year:
        s += math.log1p(p.citations / max(1, date.today().year - p.year + 1))
    if p.year:
        s += max(0.0, 1.0 - (date.today().year - p.year) / 10)
    if p.is_retracted:
        s -= 100
    return round(s, 3)


def rank(papers: list[Paper]) -> list[Paper]:
    indexed = list(enumerate(papers))
    indexed.sort(key=lambda t: (-score(t[1]), t[0]))
    return [p for _, p in indexed]


async def enrich(papers: list[Paper], limit: int = 50) -> None:
    """Fill missing abstracts, citation counts, OA links and retraction flags via OpenAlex (by DOI),
    then PubMed (by PMID) for abstracts still missing. Mutates papers in place; failures are ignored."""
    by_doi = {normalize_doi(p.doi): p for p in papers[:limit] if p.doi}
    if by_doi:
        try:
            for extra in await openalex.lookup_dois(list(by_doi)):
                target = by_doi.get(extra.doi)
                if target:
                    merge_into(target, extra)
        except Exception as exc:  # noqa: BLE001
            log.info("OpenAlex enrichment failed: %s", exc)
    missing = [p for p in papers[:limit] if not p.abstract and p.pmid and "pubmed" not in p.sources]
    if missing:
        try:
            by_pmid = {p.pmid: p for p in missing}
            for extra in await pubmed.fetch_by_pmids(list(by_pmid)):
                if extra.pmid in by_pmid:
                    merge_into(by_pmid[extra.pmid], extra)
        except Exception as exc:  # noqa: BLE001
            log.info("PubMed enrichment failed: %s", exc)


def _out(papers: list[Paper], abstract_max_chars: int, extra: Callable[[Paper], dict] | None = None) -> list[dict]:
    rows = []
    for p in papers:
        d = p.to_dict(abstract_max_chars)
        if extra:
            d.update(extra(p))
        rows.append(d)
    return rows


# ---------------------------------------------------------------- tool: search_literature

async def search_literature(
    query: str,
    domain: str = "all",
    sources: list[str] | None = None,
    max_results_per_source: int = 5,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access_only: bool = False,
    sort: str = "relevance",
    publication_types: list[str] | None = None,
    abstract_max_chars: int = 2000,
) -> dict[str, Any]:
    spec = SearchSpec(
        text=query, year_from=year_from, year_to=year_to, sort=sort, open_access_only=open_access_only,
        publication_types=list(publication_types or []), max_results=_clamp(max_results_per_source, 1, MAX_PER_SOURCE),
    )
    _validate(spec)
    srcs = resolve_sources(domain, sources)
    papers, status = await run_sources(spec, srcs)
    papers = dedupe(papers)
    await enrich(papers)
    papers = rank(papers) if sort == "relevance" else papers
    return {
        "query": query,
        "filters": {"year_from": year_from, "year_to": year_to, "open_access_only": open_access_only,
                    "sort": sort, "publication_types": spec.publication_types},
        "source_status": status,
        "total_unique_papers": len(papers),
        "ranking": RANKING_NOTE if sort == "relevance" else f"Merged in source order; each source sorted by '{sort}'.",
        "papers": _out(papers, abstract_max_chars),
    }


# ---------------------------------------------------------------- tool: topic_overview

async def topic_overview(
    topic: str,
    domain: str = "all",
    per_bucket: int = 5,
    recent_years: int = 2,
    abstract_max_chars: int = 1500,
) -> dict[str, Any]:
    per_bucket = _clamp(per_bucket, 1, 10)
    srcs = resolve_sources(domain, None)
    this_year = date.today().year
    base = SearchSpec(text=topic, max_results=per_bucket)
    no_arxiv = [s for s in srcs if s != "arxiv"]
    preprint_srcs = [s for s in srcs if s in ("arxiv", "europepmc", "openalex")]

    plans = {
        "reviews_and_meta_analyses": (base.with_(publication_types=["systematic_review", "meta_analysis", "review"]), no_arxiv),
        "landmark_most_cited": (base.with_(sort="most_cited"), [s for s in srcs if s in ("openalex", "europepmc")]),
        "recent": (base.with_(year_from=this_year - max(1, recent_years) + 1), srcs),
        "preprints": (base.with_(preprints_only=True, year_from=this_year - 2), preprint_srcs),
    }
    results = await asyncio.gather(*(run_sources(spec, s, name) for name, (spec, s) in plans.items()))

    buckets: dict[str, Any] = {}
    seen: set[str] = set()
    all_papers: list[Paper] = []
    for (name, _), (papers, status) in zip(plans.items(), results):
        unique = dedupe(papers)
        await enrich(unique)
        if name == "landmark_most_cited":
            unique.sort(key=lambda p: -(p.citations or 0))
        elif name == "recent":
            unique = rank(unique)
        if name == "preprints":
            unique = [p for p in unique if p.is_preprint]
        kept = []
        for p in unique:
            key = normalize_doi(p.doi) or p.pmid or p.title.lower()
            if key in seen:
                continue
            seen.add(key)
            kept.append(p)
        kept = kept[: per_bucket * 2]
        all_papers.extend(kept)
        buckets[name] = {"source_status": status, "count": len(kept), "papers": _out(kept, abstract_max_chars)}

    return {
        "topic": topic,
        "domain": domain,
        "bucket_definitions": {
            "reviews_and_meta_analyses": "Papers tagged by the database as review, systematic review or meta-analysis.",
            "landmark_most_cited": "Highest all-time citation counts (OpenAlex / Europe PMC).",
            "recent": f"Published {this_year - max(1, recent_years) + 1} or later, ranked.",
            "preprints": "Not peer reviewed; arXiv / Europe PMC preprints / OpenAlex preprints from the last ~2 years.",
        },
        "note": "Each paper appears once, in the first bucket that found it.",
        "total_unique_papers": len(all_papers),
        "buckets": buckets,
    }


# ---------------------------------------------------------------- tool: evaluate_claim

async def evaluate_claim(
    claim: str,
    key_terms: list[str] | None = None,
    domain: str = "all",
    per_query: int = 5,
    year_from: int | None = None,
    year_to: int | None = None,
    include_preprints: bool = True,
    max_papers: int = 30,
    abstract_max_chars: int = 2500,
) -> dict[str, Any]:
    groups = parse_key_terms(key_terms) if key_terms else auto_concepts(claim)
    srcs = resolve_sources(domain, None)
    if not include_preprints:
        srcs = [s for s in srcs if s != "arxiv"]
    base = SearchSpec(groups=groups, year_from=year_from, year_to=year_to, max_results=_clamp(per_query, 1, 10))

    plans = {
        "neutral": base,
        "supporting_framing": base.with_(extra_group=SUPPORT_TERMS),
        "challenging_framing": base.with_(extra_group=CHALLENGE_TERMS),
        "evidence_synthesis": base.with_(publication_types=["systematic_review", "meta_analysis", "review"]),
    }
    results = await asyncio.gather(*(run_sources(spec, srcs, name) for name, spec in plans.items()))
    status = {name: st for name, (_, st) in zip(plans, results)}
    papers = dedupe([p for ps, _ in results for p in ps])
    if not include_preprints:
        papers = [p for p in papers if not p.is_preprint]
    await enrich(papers)
    papers = rank(papers)[: _clamp(max_papers, 1, 60)]

    def extra(p: Paper) -> dict[str, Any]:
        sents = matching_sentences(f"{p.title}. {p.abstract}" if p.abstract else p.title, groups)
        return {"claim_relevant_sentences": sents, "concepts_matched": len({c for s in sents for c in s["concepts_mentioned"]})}

    rendered = {name: {"boolean (PubMed/Europe PMC/OpenAlex/ScienceDirect)": render_boolean(spec),
                       "arxiv": render_arxiv(spec), "semantic_scholar": render_plain(spec)}
                for name, spec in plans.items()}
    return {
        "claim": claim,
        "concept_groups_used": groups,
        "concepts_source": "caller key_terms" if key_terms else "automatic extraction (pass key_terms with synonyms for better recall)",
        "queries_run": rendered,
        "source_status": status,
        "total_unique_papers": len(papers),
        "how_to_use_this_result": (
            "1) 'retrieved_by' only says which query framing found a paper; it is NOT a stance label. "
            "2) Read each abstract and classify it yourself as supports / opposes / mixed / not relevant, "
            "quoting 'claim_relevant_sentences' or the abstract verbatim. "
            "3) Weigh evidence_type, year, citations, is_retracted and is_preprint openly. "
            "4) If no opposing evidence is found, say so and list the queries that were run; do not invent any. "
            "5) Use get_fulltext for key papers whose abstract is missing or ambiguous."
        ),
        "ranking": RANKING_NOTE,
        "papers": _out(papers, abstract_max_chars, extra),
    }


# ---------------------------------------------------------------- tool: get_paper

_DOI_RE = re.compile(r"10\.\d{4,9}/\S+", re.I)
_ARXIV_RE = re.compile(r"^(?:arxiv:)?(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)$", re.I)


def _strip_version(arxiv_id: str) -> str:
    return re.sub(r"v\d+$", "", arxiv_id)


def parse_identifier(identifier: str) -> tuple[str, str]:
    """Return (kind, value) with kind in doi | pmid | pmcid | arxiv."""
    s = identifier.strip()
    m = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", s)
    if m:
        return "pmid", m.group(1)
    m = re.search(r"arxiv\.org/(?:abs|pdf)/([^\s?#]+?)(?:\.pdf)?$", s, re.I)
    if m:
        return "arxiv", m.group(1)
    m = _DOI_RE.search(s)
    if m:
        return "doi", normalize_doi(m.group(0).rstrip(".,;)"))
    if re.fullmatch(r"(?i)pmc\d+", s):
        return "pmcid", s.upper()
    if re.fullmatch(r"(?i)(pmid:?\s*)?\d{1,9}", s):
        return "pmid", re.sub(r"\D", "", s)
    m = _ARXIV_RE.match(s)
    if m:
        return "arxiv", m.group(1)
    raise ValueError("Identifier not recognised. Use a DOI (10.xxxx/...), PMID, PMCID (PMC123...), arXiv id, or a PubMed/arXiv/doi.org URL.")


async def _safe(coro: Awaitable[Any], status: dict, name: str) -> Any:
    try:
        res = await coro
        status[name] = {"ok": True, "found": bool(res)}
        return res
    except Exception as exc:  # noqa: BLE001
        status[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
        return None


async def resolve_paper(identifier: str) -> tuple[Paper | None, dict[str, Any], dict[str, Any] | None]:
    kind, value = parse_identifier(identifier)
    status: dict[str, Any] = {}
    calls: dict[str, Awaitable[Any]] = {}
    if kind == "doi":
        calls = {
            "openalex": openalex.get_work(f"doi:{value}"),
            "europepmc": europepmc.lookup(f'DOI:"{value}"'),
            "semantic_scholar": semantic_scholar.get_paper(f"DOI:{value}"),
            "crossref": crossref.lookup(value),
        }
    elif kind == "pmid":
        calls = {
            "pubmed": pubmed.fetch_by_pmids([value]),
            "openalex": openalex.get_work(f"pmid:{value}"),
            "europepmc": europepmc.lookup(f"EXT_ID:{value} AND SRC:MED"),
        }
    elif kind == "pmcid":
        calls = {
            "europepmc": europepmc.lookup(f"PMCID:{value}"),
            "openalex": openalex.get_work(f"pmcid:{value}"),
        }
    else:
        calls = {
            "arxiv": arxiv.get_by_id(value),
            "semantic_scholar": semantic_scholar.get_paper(f"ARXIV:{_strip_version(value)}"),
        }
    found = await asyncio.gather(*(_safe(c, status, n) for n, c in calls.items()))
    records: list[Paper] = []
    for res in found:
        if isinstance(res, list):
            records.extend(res)
        elif isinstance(res, Paper):
            records.append(res)
    if not records:
        return None, status, None
    paper = records[0]
    for r in records[1:]:
        merge_into(paper, r)

    # Second round: PubMed abstract if we learned a PMID, Elsevier abstract as last resort.
    if paper.pmid and "pubmed" not in paper.sources:
        pm = await _safe(pubmed.fetch_by_pmids([paper.pmid]), status, "pubmed")
        for r in pm or []:
            merge_into(paper, r)
    if not paper.abstract and paper.doi and elsevier.enabled():
        abs_text = await _safe(elsevier.abstract_for_doi(paper.doi), status, "sciencedirect_abstract")
        if abs_text:
            paper.abstract, paper.abstract_source = abs_text, "sciencedirect"
    oa = await _safe(unpaywall.lookup(paper.doi), status, "unpaywall") if paper.doi else None
    if oa:
        if oa.get("pdf_url") and not paper.oa_pdf_url:
            paper.oa_pdf_url = oa["pdf_url"]
        if oa.get("is_oa"):
            paper.is_open_access = True
    return paper, status, oa


async def get_paper(identifier: str) -> dict[str, Any]:
    paper, status, oa = await resolve_paper(identifier)
    if not paper:
        return {"identifier": identifier, "found": False, "source_status": status}
    out = paper.to_dict()
    if not paper.abstract:
        out["abstract_note"] = "No source returned an abstract (some publishers do not release abstracts to aggregators)."
    return {"identifier": identifier, "found": True, "source_status": status, "open_access": oa, "paper": out}


# ---------------------------------------------------------------- tool: get_fulltext

async def get_fulltext(
    identifier: str | None = None,
    pdf_url: str | None = None,
    section: str | None = None,
    max_pages: int = 20,
    max_chars_per_section: int = 6000,
) -> dict[str, Any]:
    if not identifier and not pdf_url:
        raise ValueError("Give an identifier (DOI/PMID/PMCID/arXiv id) or a pdf_url")
    max_chars_per_section = _clamp(max_chars_per_section, 500, 30000)
    attempts: list[dict[str, str]] = []
    paper: Paper | None = None
    result: dict[str, Any] | None = None

    if identifier:
        paper, _, _ = await resolve_paper(identifier)
        if paper and paper.pmcid:
            try:
                xml_text = await europepmc.fulltext_xml(paper.pmcid)
                result = {"format": "jats_xml", "sections": parse_jats(xml_text, max_chars_per_section)}
                attempts.append({"method": "europepmc_xml", "result": "ok"})
            except Exception as exc:  # noqa: BLE001
                attempts.append({"method": "europepmc_xml", "result": f"failed: {exc}"[:200]})
        if result is None and paper and not pdf_url:
            pdf_url = paper.oa_pdf_url or (f"https://arxiv.org/pdf/{paper.arxiv_id}" if paper.arxiv_id else None)

    if result is None and pdf_url:
        try:
            result = await parse_pdf_url(pdf_url, _clamp(max_pages, 1, 60), max_chars_per_section)
            result["pdf_url"] = pdf_url
            attempts.append({"method": "pdf", "result": "ok"})
        except Exception as exc:  # noqa: BLE001
            attempts.append({"method": "pdf", "result": f"failed: {exc}"[:200]})

    base = {"identifier": identifier, "paper": paper.to_dict(800) if paper else None, "attempts": attempts}
    if result is None:
        return {**base, "status": "unavailable",
                "note": "No legal open-access full text found. Use the abstract from get_paper instead."}
    if section:
        key = section.lower()
        matched = {k: v for k, v in result["sections"].items() if k.startswith(key)}
        result["sections"] = matched or result["sections"]
        if not matched:
            result["section_note"] = f"Section '{section}' not found; all sections returned."
    result["available_sections"] = list(result["sections"])
    return {**base, "status": "success", **result}


# ---------------------------------------------------------------- tool: citation_trail

async def citation_trail(identifier: str, direction: str = "citing", limit: int = 20) -> dict[str, Any]:
    if direction not in ("citing", "references"):
        raise ValueError("direction must be 'citing' or 'references'")
    limit = _clamp(limit, 1, 100)
    kind, value = parse_identifier(identifier)
    s2_id = {"doi": f"DOI:{value}", "pmid": f"PMID:{value}", "pmcid": f"PMCID:{value[3:]}",
             "arxiv": f"ARXIV:{_strip_version(value)}"}[kind]
    try:
        items = await semantic_scholar.citations(s2_id, direction, limit)
        rows = []
        for it in items:
            d = it["paper"].to_dict(600)
            d.update(citation_contexts=it["contexts"][:3], citation_intents=it["intents"], is_influential=it["is_influential"])
            rows.append(d)
        return {"identifier": identifier, "direction": direction, "source": "semantic_scholar", "count": len(rows),
                "note": "citation_contexts are the verbatim sentences in which the citing paper refers to this one; "
                        "read them to see whether it agrees, extends or disputes it.",
                "papers": rows}
    except Exception as exc:  # noqa: BLE001
        s2_error = f"{type(exc).__name__}: {exc}"[:200]

    oa_key = {"doi": f"doi:{value}", "pmid": f"pmid:{value}", "pmcid": f"pmcid:{value}"}.get(kind)
    if not oa_key:
        return {"identifier": identifier, "status": "unavailable", "semantic_scholar_error": s2_error}
    try:
        work = await openalex.get_work(oa_key)
        if not work:
            return {"identifier": identifier, "status": "not_found", "semantic_scholar_error": s2_error}
        fn = openalex.citing_works if direction == "citing" else openalex.referenced_works
        papers = await fn(work.openalex_id, limit)
    except Exception as exc:  # noqa: BLE001
        return {"identifier": identifier, "status": "unavailable", "semantic_scholar_error": s2_error,
                "openalex_error": f"{type(exc).__name__}: {exc}"[:200]}
    return {"identifier": identifier, "direction": direction, "source": "openalex (fallback, no citation contexts)",
            "semantic_scholar_error": s2_error, "count": len(papers), "papers": _out(papers, 600)}
