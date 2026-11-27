"""
Scientific Literature MCP Server (v2)

Sources: PubMed, Europe PMC (incl. bioRxiv/medRxiv preprints), OpenAlex, arXiv,
Semantic Scholar, Unpaywall, Crossref, and optionally Elsevier ScienceDirect.

Rules:
- This file only defines MCP tools. All logic lives in the `litsearch` package.
- The server retrieves and structures evidence; it never decides whether a paper
  supports or opposes a claim. The calling model does that, citing returned text.
- Never print() to stdout: stdout carries the MCP protocol. Logging goes to stderr.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Literal, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastmcp import FastMCP  # noqa: E402

from litsearch import services  # noqa: E402

mcp = FastMCP(
    "scientific-literature",
    instructions=(
        "Literature retrieval tools. Workflow: topic_overview for an introduction to a field; "
        "evaluate_claim to test a statement (pass key_terms with synonyms); get_paper / get_fulltext "
        "to read a specific paper; citation_trail to see how later work responded. Only state findings "
        "that appear in returned abstracts or full text, cite every paper with its DOI or URL, and never "
        "cite a paper that a tool did not return. Papers are not pre-labelled as supporting or opposing: "
        "classify them yourself from the text."
    ),
)

Domain = Literal["all", "biomedical", "cs_physics"]
Sort = Literal["relevance", "latest", "most_cited"]
PubType = Literal["review", "systematic_review", "meta_analysis", "rct", "clinical_trial", "guideline"]
Source = Literal["pubmed", "europepmc", "openalex", "arxiv", "semantic_scholar", "sciencedirect"]


def _error(exc: Exception) -> dict[str, Any]:
    return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


@mcp.tool()
async def search_literature(
    query: str,
    domain: Domain = "all",
    sources: Optional[list[Source]] = None,
    max_results_per_source: int = 5,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    open_access_only: bool = False,
    sort: Sort = "relevance",
    publication_types: Optional[list[PubType]] = None,
    abstract_max_chars: int = 2000,
) -> dict[str, Any]:
    """Search several literature databases at once and return de-duplicated papers with abstracts.

    Abstracts of paywalled papers are included when PubMed/Europe PMC/OpenAlex/Semantic Scholar have them.
    query: keywords; boolean AND/OR/NOT and "quoted phrases" are passed to databases that support them.
    domain: 'biomedical' (PubMed, Europe PMC, OpenAlex, Semantic Scholar, ScienceDirect if key set),
            'cs_physics' (arXiv, OpenAlex, Semantic Scholar) or 'all'. `sources` overrides domain.
    sort: 'relevance', 'latest' (newest first) or 'most_cited'.
    publication_types: filter by database tags, e.g. ['systematic_review','meta_analysis'] or ['rct'].
    Each paper has evidence_type (from database tags), citations, is_retracted, is_preprint,
    is_open_access, oa_pdf_url. source_status shows which databases failed or were skipped.
    """
    try:
        return await services.search_literature(
            query, domain, sources, max_results_per_source, year_from, year_to,
            open_access_only, sort, publication_types, abstract_max_chars,
        )
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool()
async def topic_overview(
    topic: str,
    domain: Domain = "all",
    per_bucket: int = 5,
    recent_years: int = 2,
    abstract_max_chars: int = 1500,
) -> dict[str, Any]:
    """Build the literature base for an introduction or state-of-the-field summary on a topic.

    Returns four buckets, each paper appearing once:
      reviews_and_meta_analyses, landmark_most_cited, recent (last `recent_years` years), preprints.
    Write the overview only from the returned abstracts and cite each paper (DOI/URL).
    """
    try:
        return await services.topic_overview(topic, domain, per_bucket, recent_years, abstract_max_chars)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool()
async def evaluate_claim(
    claim: str,
    key_terms: Optional[list[str]] = None,
    domain: Domain = "all",
    per_query: int = 5,
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    include_preprints: bool = True,
    max_papers: int = 30,
    abstract_max_chars: int = 2500,
) -> dict[str, Any]:
    """Collect literature that may SUPPORT and literature that may OPPOSE a scientific claim or statement.

    Runs four query framings (neutral, supporting, challenging, evidence synthesis) across databases and
    returns merged candidates with verbatim claim-relevant abstract sentences.
    key_terms: strongly recommended. One string per concept, synonyms separated by '|', e.g.
      ["vitamin C|ascorbic acid|ascorbate", "nanoemulsion|nanoparticle|liposome", "skin penetration|dermal delivery|permeation"]
    The result does NOT label stance. You must classify each paper (supports / opposes / mixed / not relevant)
    from its abstract, quote the sentence you rely on, weigh evidence_type/year/citations/retraction,
    and say plainly if no opposing (or supporting) evidence was found.
    """
    try:
        return await services.evaluate_claim(
            claim, key_terms, domain, per_query, year_from, year_to, include_preprints, max_papers, abstract_max_chars,
        )
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool()
async def get_paper(identifier: str) -> dict[str, Any]:
    """Get full metadata and the abstract for one paper, merged from several databases.

    identifier: DOI (10.xxxx/...), PMID, PMCID (PMC...), arXiv id, or a doi.org / PubMed / arXiv URL.
    Also returns the legal open-access copy (Unpaywall) and retraction status.
    """
    try:
        return await services.get_paper(identifier)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool()
async def get_fulltext(
    identifier: Optional[str] = None,
    pdf_url: Optional[str] = None,
    section: Optional[str] = None,
    max_pages: int = 20,
    max_chars_per_section: int = 6000,
) -> dict[str, Any]:
    """Read the open-access full text of a paper, split into sections.

    Prefers Europe PMC structured XML (when the paper is in PMC), then a legal open-access PDF.
    section: optional, e.g. 'methods', 'results', 'discussion', 'conclusion', 'limitations'.
    Returns status 'unavailable' for paywalled papers with no legal OA copy.
    """
    try:
        return await services.get_fulltext(identifier, pdf_url, section, max_pages, max_chars_per_section)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


@mcp.tool()
async def citation_trail(
    identifier: str,
    direction: Literal["citing", "references"] = "citing",
    limit: int = 20,
) -> dict[str, Any]:
    """See how later papers cite a paper ('citing') or what it cites ('references').

    Uses Semantic Scholar citation contexts (the verbatim citing sentences) when available,
    which help find replications, extensions and refutations. Falls back to OpenAlex without contexts.
    """
    try:
        return await services.citation_trail(identifier, direction, limit)
    except Exception as exc:  # noqa: BLE001
        return _error(exc)


if __name__ == "__main__":
    mcp.run()
