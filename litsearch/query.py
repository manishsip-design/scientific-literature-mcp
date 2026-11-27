"""Search specification and per-source query rendering.

A query is either raw text (passed through as typed) or a list of concept groups:
    [["vitamin C", "ascorbic acid"], ["nanoemulsion", "nanoparticle"]]
Terms inside a group are OR-ed (synonyms); groups are AND-ed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

SORTS = ("relevance", "latest", "most_cited")
PUBLICATION_TYPES = ("review", "systematic_review", "meta_analysis", "rct", "clinical_trial", "guideline")

# Extra concept groups used by evaluate_claim. Explicit word forms, no wildcards,
# because OpenAlex / Semantic Scholar do not support truncation.
SUPPORT_TERMS = [
    "effective", "efficacy", "improved", "improves", "enhanced", "enhances", "increased",
    "beneficial", "benefit", "significantly", "superior", "confirmed", "demonstrated",
]
CHALLENGE_TERMS = [
    "no effect", "no significant", "not significant", "ineffective", "failed", "no benefit",
    "adverse", "toxicity", "limitation", "limitations", "contradict", "contrary", "controversy",
    "inconsistent", "lack of", "not associated", "negative results",
]

_STOP = set("""a an the of in on for to and or with without by from as at is are was were be been being
that this these those it its into than then via vs versus can could may might will would should
does do did has have had not no more less most least very also both each such which who whom whose
whether if when while their there our your his her they we you i about over under between among
causes cause caused improves improve improved increases increase increased reduces reduce reduced
leads lead prevents prevent enhances enhance effective effect effects better worse associated
helps help shows show showed""".split())


@dataclass
class SearchSpec:
    text: str = ""
    groups: list[list[str]] | None = None
    extra_group: list[str] | None = None
    year_from: int | None = None
    year_to: int | None = None
    sort: str = "relevance"
    open_access_only: bool = False
    publication_types: list[str] = field(default_factory=list)
    preprints_only: bool = False
    max_results: int = 5

    def with_(self, **kw) -> "SearchSpec":
        return replace(self, **kw)


def parse_key_terms(key_terms: list[str]) -> list[list[str]]:
    """["vitamin C|ascorbic acid", "nanoemulsion"] -> [["vitamin C","ascorbic acid"],["nanoemulsion"]]"""
    groups = []
    for item in key_terms:
        terms = [t.strip().strip('"') for t in str(item).split("|") if t.strip().strip('"')]
        if terms:
            groups.append(terms)
    return groups


def auto_concepts(claim: str, max_groups: int = 4) -> list[list[str]]:
    """Crude fallback: split the claim into content phrases at stop words and claim verbs.

    The calling model should normally pass explicit key_terms with synonyms instead.
    """
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-+/.]*", claim)
    phrases, current = [], []
    for tok in tokens:
        if tok.lower() in _STOP:
            if current:
                phrases.append(current)
            current = []
        else:
            current.append(tok)
    if current:
        phrases.append(current)
    out = []
    for words in phrases:
        if len(words) > 3:  # very long chunks are too strict; keep the last 3 words
            words = words[-3:]
        phrase = " ".join(words).strip(".")
        if len(phrase) >= 3 or (len(phrase) >= 1 and phrase.isupper()):
            out.append([phrase])
    return out[:max_groups] or [[claim.strip()]]


def _quote(term: str) -> str:
    term = term.replace('"', "")
    return f'"{term}"' if re.search(r"\s|-", term) else term


def _bool_groups(groups: list[list[str]], fmt=_quote) -> str:
    parts = []
    for g in groups:
        rendered = [fmt(t) for t in g]
        parts.append(rendered[0] if len(rendered) == 1 else "(" + " OR ".join(rendered) + ")")
    return " AND ".join(parts)


def render_boolean(spec: SearchSpec) -> str:
    """Boolean query for PubMed, Europe PMC, OpenAlex and ScienceDirect."""
    base = _bool_groups(spec.groups) if spec.groups else spec.text.strip()
    if spec.extra_group:
        extra = _bool_groups([spec.extra_group])
        base = f"({base}) AND {extra}" if base else extra
    return base


def render_arxiv(spec: SearchSpec) -> str:
    fmt = lambda t: f'all:"{t}"' if " " in t else f"all:{t}"  # noqa: E731
    if spec.groups:
        q = _bool_groups(spec.groups, fmt)
    else:
        words = re.findall(r"[\w\-]+", spec.text)
        q = " AND ".join(fmt(w) for w in words) or 'all:""'
    if spec.extra_group:
        q = f"({q}) AND {_bool_groups([spec.extra_group], fmt)}"
    if spec.year_from or spec.year_to:
        q += f" AND submittedDate:[{spec.year_from or 1991}01010000 TO {spec.year_to or 2100}12312359]"
    return q


def render_plain(spec: SearchSpec) -> str:
    """Plain keyword query for Semantic Scholar (no boolean syntax supported)."""
    if spec.groups:
        words = [g[0] for g in spec.groups]
    else:
        words = [re.sub(r"\b(AND|OR|NOT)\b|[()\"]", " ", spec.text)]
    if spec.extra_group:
        words.append(spec.extra_group[0])
    return re.sub(r"\s+", " ", " ".join(words)).strip()
