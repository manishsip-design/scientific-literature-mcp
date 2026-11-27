"""Common paper record, identifier normalisation, de-duplication and evidence typing.

Evidence type is taken ONLY from publication-type tags supplied by the databases
(PubMed, Europe PMC, OpenAlex, arXiv). It is never guessed from abstract keywords.
"""

from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

MAX_AUTHORS = 6


@dataclass
class Paper:
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    pub_date: str = ""
    journal: str = ""
    doi: str = ""
    pmid: str = ""
    pmcid: str = ""
    arxiv_id: str = ""
    openalex_id: str = ""
    s2_id: str = ""
    url: str = ""
    abstract: str = ""
    abstract_source: str = ""
    publication_types: list[str] = field(default_factory=list)
    citations: int | None = None
    is_open_access: bool | None = None
    oa_pdf_url: str = ""
    is_retracted: bool = False
    is_preprint: bool = False
    sources: list[str] = field(default_factory=list)
    retrieved_by: list[str] = field(default_factory=list)  # which query bucket(s) found it

    @property
    def evidence_type(self) -> str:
        return classify_evidence_type(self.publication_types, self.is_preprint)

    def to_dict(self, abstract_max_chars: int | None = None) -> dict[str, Any]:
        d = asdict(self)
        d["evidence_type"] = self.evidence_type
        d["citations_per_year"] = citations_per_year(self.citations, self.year)
        d["abstract_available"] = bool(self.abstract)
        if abstract_max_chars and len(self.abstract) > abstract_max_chars:
            d["abstract"] = self.abstract[:abstract_max_chars].rstrip() + " [truncated]"
        d["doi_url"] = f"https://doi.org/{self.doi}" if self.doi else ""
        if not d["retrieved_by"]:
            d.pop("retrieved_by")
        keep_always = ("abstract", "is_retracted", "abstract_available")
        return {k: v for k, v in d.items() if k in keep_always or v not in ("", None, [])}


# ---------------------------------------------------------------- text helpers

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[\s -​ ]+")


def clean_text(text: str | None) -> str:
    """Strip HTML/JATS tags, unescape entities and normalise whitespace."""
    if not text:
        return ""
    text = html.unescape(_TAG_RE.sub(" ", text))
    return _WS_RE.sub(" ", text).strip()


def normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    doi = doi.strip().lower()
    doi = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi:\s*", "", doi)
    return doi


def normalize_title(title: str) -> str:
    t = re.sub(r"[^\w\s]", "", clean_text(title).lower())
    return re.sub(r"\s+", " ", t).strip()[:150]


def citations_per_year(citations: int | None, year: int | None) -> float | None:
    if citations is None or not year:
        return None
    age = max(1, date.today().year - year + 1)
    return round(citations / age, 1)


def parse_year(value: Any) -> int | None:
    m = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(m.group(0)) if m else None


def trim_authors(names: list[str]) -> list[str]:
    names = [n.strip() for n in names if n and n.strip()]
    return names[:MAX_AUTHORS] + (["et al."] if len(names) > MAX_AUTHORS else [])


# ---------------------------------------------------------------- evidence typing

_TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("systematic_review_or_meta_analysis", ("meta-analysis", "systematic review", "systematic-review")),
    ("randomized_controlled_trial", ("randomized controlled trial", "randomised controlled trial")),
    ("clinical_trial", ("clinical trial",)),
    ("guideline", ("guideline", "practice guideline", "consensus development conference")),
    ("review", ("review",)),
    ("case_report", ("case reports", "case report")),
    ("editorial_or_comment", ("editorial", "comment", "letter")),
]


def classify_evidence_type(publication_types: list[str], is_preprint: bool) -> str:
    """Map database publication-type tags to a coarse evidence type label."""
    tags = " | ".join(t.lower() for t in publication_types)
    for label, needles in _TYPE_RULES:
        if any(n in tags for n in needles):
            return label
    if is_preprint or "preprint" in tags:
        return "preprint_not_peer_reviewed"
    return "primary_research_or_untyped"


# ---------------------------------------------------------------- de-duplication

def _keys(p: Paper) -> list[str]:
    keys = []
    if p.doi:
        keys.append("doi:" + normalize_doi(p.doi))
    if p.pmid:
        keys.append("pmid:" + p.pmid)
    if p.pmcid:
        keys.append("pmcid:" + p.pmcid.upper())
    if p.arxiv_id:
        keys.append("arxiv:" + re.sub(r"v\d+$", "", p.arxiv_id.lower()))
    nt = normalize_title(p.title)
    if len(nt) > 20:
        keys.append("title:" + nt)
    return keys


def merge_into(base: Paper, other: Paper) -> Paper:
    """Fill empty fields of base from other and union list fields."""
    for name in ("title", "pub_date", "journal", "doi", "pmid", "pmcid", "arxiv_id",
                 "openalex_id", "s2_id", "url", "oa_pdf_url"):
        if not getattr(base, name) and getattr(other, name):
            setattr(base, name, getattr(other, name))
    if not base.year and other.year:
        base.year = other.year
    if len(other.authors) > len(base.authors):
        base.authors = other.authors
    if len(other.abstract) > len(base.abstract):
        base.abstract, base.abstract_source = other.abstract, other.abstract_source
    if other.citations is not None:
        base.citations = max(base.citations or 0, other.citations)
    if other.is_open_access:
        base.is_open_access = True
    elif base.is_open_access is None:
        base.is_open_access = other.is_open_access
    base.is_retracted = base.is_retracted or other.is_retracted
    # If any record is a peer-reviewed version, the merged record is not a preprint.
    base.is_preprint = base.is_preprint and other.is_preprint
    for name in ("publication_types", "sources", "retrieved_by"):
        merged = getattr(base, name)
        for item in getattr(other, name):
            if item not in merged:
                merged.append(item)
    return base


def dedupe(papers: list[Paper]) -> list[Paper]:
    """Merge duplicates (by DOI, PMID, PMCID, arXiv id or normalised title), keeping first-seen order."""
    out: list[Paper] = []
    index: dict[str, int] = {}
    for p in papers:
        if not p.title and not p.doi:
            continue
        keys = _keys(p)
        hit = next((index[k] for k in keys if k in index), None)
        if hit is None:
            out.append(p)
            hit = len(out) - 1
        else:
            merge_into(out[hit], p)
        for k in _keys(out[hit]):
            index.setdefault(k, hit)
    return out


# ---------------------------------------------------------------- evidence sentences

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(clean_text(text)) if s.strip()]


def matching_sentences(abstract: str, concept_groups: list[list[str]], limit: int = 4) -> list[dict[str, Any]]:
    """Return abstract sentences that mention terms from the claim's concepts (verbatim, for citation)."""
    results = []
    for sent in split_sentences(abstract):
        low = sent.lower()
        hits = [g[0] for g in concept_groups if any(term.lower() in low for term in g)]
        if hits:
            results.append({"sentence": sent, "concepts_mentioned": hits})
    results.sort(key=lambda r: len(r["concepts_mentioned"]), reverse=True)
    return results[:limit]
