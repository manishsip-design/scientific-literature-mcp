"""Offline tests: no network. Run with:  python -m pytest tests/test_offline.py -q"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures as fx  # noqa: E402
from litsearch import fulltext, http, models, query, services  # noqa: E402
from litsearch.sources import pubmed  # noqa: E402

CALLS: list[str] = []


def handler(request: httpx.Request) -> httpx.Response:
    host, path = request.url.host, request.url.path
    CALLS.append(f"{host}{path}")
    if host == "eutils.ncbi.nlm.nih.gov" and path.endswith("esearch.fcgi"):
        return httpx.Response(200, json=fx.PUBMED_ESEARCH)
    if host == "eutils.ncbi.nlm.nih.gov" and path.endswith("efetch.fcgi"):
        return httpx.Response(200, text=fx.PUBMED_EFETCH)
    if host == "api.openalex.org":
        return httpx.Response(200, json=fx.OPENALEX_WORKS)
    if host == "www.ebi.ac.uk":
        return httpx.Response(200, json=fx.EUROPEPMC_SEARCH)
    if host == "export.arxiv.org":
        return httpx.Response(200, text=fx.ARXIV_FEED)
    if host == "api.semanticscholar.org":
        return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def mock_network(monkeypatch):
    monkeypatch.setattr(http, "_MIN_INTERVAL", {})
    http.set_transport_for_tests(httpx.MockTransport(handler))
    CALLS.clear()
    yield
    http.set_transport_for_tests(None)


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- pure functions

def test_normalize_doi():
    assert models.normalize_doi("https://doi.org/10.1000/ABC.111") == "10.1000/abc.111"
    assert models.normalize_doi("doi: 10.1/X") == "10.1/x"


def test_evidence_type_uses_tags_only():
    assert models.classify_evidence_type(["Journal Article", "Meta-Analysis"], False) == "systematic_review_or_meta_analysis"
    assert models.classify_evidence_type(["Randomized Controlled Trial"], False) == "randomized_controlled_trial"
    assert models.classify_evidence_type(["article"], True) == "preprint_not_peer_reviewed"
    assert models.classify_evidence_type(["Journal Article"], False) == "primary_research_or_untyped"


def test_dedupe_merges_by_doi_and_keeps_best_fields():
    a = models.Paper(title="X study", doi="10.1/A", abstract="short", sources=["pubmed"], citations=None)
    b = models.Paper(title="X study (OA copy)", doi="https://doi.org/10.1/a", abstract="a much longer abstract",
                     sources=["openalex"], citations=7, is_open_access=True)
    out = models.dedupe([a, b])
    assert len(out) == 1
    assert out[0].abstract == "a much longer abstract"
    assert out[0].citations == 7 and out[0].is_open_access is True
    assert out[0].sources == ["pubmed", "openalex"]


def test_query_rendering():
    spec = query.SearchSpec(groups=[["vitamin C", "ascorbic acid"], ["nanoemulsion"]], extra_group=["no effect", "failed"])
    assert query.render_boolean(spec) == '(("vitamin C" OR "ascorbic acid") AND nanoemulsion) AND ("no effect" OR failed)'
    assert query.render_arxiv(query.SearchSpec(text="quantum error correction")) == "all:quantum AND all:error AND all:correction"
    assert query.render_plain(spec) == "vitamin C nanoemulsion no effect"


def test_parse_key_terms_and_auto_concepts():
    assert query.parse_key_terms(["vitamin C|ascorbic acid", " nanoemulsion "]) == [["vitamin C", "ascorbic acid"], ["nanoemulsion"]]
    groups = query.auto_concepts("Nanoemulsion improves skin penetration of vitamin C")
    flat = [g[0].lower() for g in groups]
    assert "nanoemulsion" in flat and "skin penetration" in flat and "vitamin c" in flat


def test_parse_identifier():
    assert services.parse_identifier("https://doi.org/10.1038/s41586-020-2649-2") == ("doi", "10.1038/s41586-020-2649-2")
    assert services.parse_identifier("PMC1234567") == ("pmcid", "PMC1234567")
    assert services.parse_identifier("31452104") == ("pmid", "31452104")
    assert services.parse_identifier("https://pubmed.ncbi.nlm.nih.gov/31452104/") == ("pmid", "31452104")
    assert services.parse_identifier("2401.00001v2") == ("arxiv", "2401.00001v2")
    with pytest.raises(ValueError):
        services.parse_identifier("not an id")


def test_pubmed_parser_structured_abstract_and_retraction():
    papers = pubmed.parse_efetch(fx.PUBMED_EFETCH)
    assert [p.pmid for p in papers] == ["111", "222"]
    p1, p2 = papers
    assert p1.abstract.startswith("BACKGROUND: Vitamin C") and "RESULTS:" in p1.abstract
    assert p1.doi == "10.1000/ABC.111" and p1.pmcid == "PMC999" and p1.year == 2022
    assert p1.evidence_type == "randomized_controlled_trial"
    assert p2.year == 2019 and p2.is_retracted is True


def test_pubmed_term_filters():
    spec = query.SearchSpec(text="vitamin c", publication_types=["meta_analysis"], open_access_only=True)
    term = pubmed.build_term(spec)
    assert '"meta-analysis"[pt]' in term and '"free full text"[sb]' in term


def test_pdf_section_split_ignores_words_inside_sentences():
    text = "Title\nAbstract\nThese results show a gain.\n1. Introduction\nWe discuss results here.\n2. Methods\nHPLC.\nResults\nGain of 2x.\n"
    secs = fulltext.split_pdf_sections(text, 1000)
    assert secs["abstract"] == "These results show a gain."
    assert secs["introduction"] == "We discuss results here."
    assert secs["methods"] == "HPLC." and secs["results"] == "Gain of 2x."


def test_jats_parser():
    secs = fulltext.parse_jats(fx.JATS, 1000)
    assert list(secs) == ["abstract", "introduction", "methods", "results_and_discussion", "conclusion"]
    assert "ANOVA" in secs["methods"]


def test_pdf_url_safety():
    with pytest.raises(ValueError):
        fulltext._assert_public_http_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        fulltext._assert_public_http_url("http://127.0.0.1/x.pdf")


# ---------------------------------------------------------------- services with mocked network

def test_search_literature_merges_sources_and_reports_failures():
    res = run(services.search_literature("vitamin C nanoemulsion", domain="all", max_results_per_source=3))
    st = res["source_status"]
    assert st["pubmed"]["ok"] and st["openalex"]["ok"] and st["europepmc"]["ok"] and st["arxiv"]["ok"]
    assert st["semantic_scholar"]["ok"] is False and "429" in st["semantic_scholar"]["error"]
    assert "sciencedirect" not in st  # disabled without ELSEVIER_API_KEY
    titles = [p["title"] for p in res["papers"]]
    assert sum("Ascorbic acid nanoemulsion" in t for t in titles) == 1  # PubMed + OpenAlex merged
    merged = next(p for p in res["papers"] if p["title"].startswith("Ascorbic acid nanoemulsion"))
    assert set(merged["sources"]) >= {"pubmed", "openalex"} and merged["citations"] == 40
    assert res["papers"][-1]["is_retracted"] is True  # retracted placed last
    json.dumps(res)  # must be JSON serialisable


def test_evaluate_claim_has_no_stance_labels_and_returns_sentences():
    res = run(services.evaluate_claim(
        "Nanoemulsion improves skin penetration of vitamin C",
        key_terms=["vitamin C|ascorbic acid", "nanoemulsion|nanoparticles", "skin permeation|dermal delivery"],
        domain="biomedical",
    ))
    assert set(res["queries_run"]) == {"neutral", "supporting_framing", "challenging_framing", "evidence_synthesis"}
    blob = json.dumps(res).lower()
    for banned in ("consensus", "verdict", "positive / favorable", "outcome_direction"):
        assert banned not in blob
    p = next(p for p in res["papers"] if p.get("pmid") == "111")
    assert p["claim_relevant_sentences"] and p["concepts_matched"] >= 2
    assert set(p["retrieved_by"]) >= {"neutral", "challenging_framing"}


def test_topic_overview_buckets_unique():
    res = run(services.topic_overview("vitamin C nanoemulsion", domain="all", per_bucket=3))
    assert set(res["buckets"]) == {"reviews_and_meta_analyses", "landmark_most_cited", "recent", "preprints"}
    keys = [p.get("doi") or p["title"] for b in res["buckets"].values() for p in b["papers"]]
    assert len(keys) == len(set(keys))
    assert all(p["is_preprint"] for p in res["buckets"]["preprints"]["papers"])


def test_bad_arguments_raise_clear_errors():
    with pytest.raises(ValueError):
        run(services.search_literature("x", sort="newest"))
    with pytest.raises(ValueError):
        run(services.search_literature("x", sources=["scopus"]))


# ---------------------------------------------------------------- MCP registration

def test_mcp_tools_registered():
    import server
    from fastmcp import Client

    async def list_tools():
        async with Client(server.mcp) as c:
            return sorted(t.name for t in await c.list_tools())

    assert run(list_tools()) == sorted([
        "citation_trail", "evaluate_claim", "get_fulltext", "get_paper", "search_literature", "topic_overview",
    ])
