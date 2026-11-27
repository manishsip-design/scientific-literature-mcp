"""Live smoke test against the real APIs (needs internet). Run from the project folder:

    python tests/live_smoke.py

Prints one status line per check and exits non-zero if a core check fails.
Semantic Scholar 429 errors without an API key are reported but not treated as failure.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from litsearch import services  # noqa: E402
from litsearch.sources import elsevier  # noqa: E402

FAILED = []


def report(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILED.append(name)


async def main() -> None:
    r = await services.search_literature("CRISPR Cas9 off-target effects", domain="biomedical", max_results_per_source=3)
    for src, st in r["source_status"].items():
        print(f"       {src}: {st}")
    core_ok = all(r["source_status"].get(s, {}).get("ok") for s in ("pubmed", "europepmc", "openalex"))
    report("search_literature biomedical", core_ok and r["total_unique_papers"] > 0, f"{r['total_unique_papers']} papers")
    with_abs = sum(1 for p in r["papers"] if p["abstract_available"])
    report("abstracts present", with_abs > 0, f"{with_abs}/{len(r['papers'])}")

    r = await services.search_literature("quantum error correction surface codes", domain="cs_physics", max_results_per_source=2)
    report("search_literature arXiv", bool(r["source_status"].get("arxiv", {}).get("ok")), str(r["source_status"].get("arxiv")))

    r = await services.topic_overview("lipid nanoparticle mRNA vaccine", domain="biomedical", per_bucket=3)
    report("topic_overview", r["total_unique_papers"] > 0,
           ", ".join(f"{k}={v['count']}" for k, v in r["buckets"].items()))

    r = await services.evaluate_claim(
        "Vitamin C nanoemulsions improve skin penetration of ascorbic acid",
        key_terms=["vitamin C|ascorbic acid|ascorbate", "nanoemulsion|nanoparticle|nanocarrier", "skin|dermal|topical"],
        domain="biomedical", per_query=4,
    )
    buckets = {}
    for p in r["papers"]:
        for b in p.get("retrieved_by", []):
            buckets[b] = buckets.get(b, 0) + 1
    report("evaluate_claim", r["total_unique_papers"] > 0, f"{r['total_unique_papers']} papers, by framing {buckets}")

    r = await services.get_paper("10.1038/s41586-020-2649-2")  # NumPy paper, Nature 2020
    report("get_paper DOI", r.get("found", False), (r.get("paper") or {}).get("title", "")[:70])

    r = await services.get_fulltext("PMC7759461", section="introduction")  # NumPy paper, open access in PMC
    report("get_fulltext PMC XML", r.get("status") == "success", f"{r.get('format')} sections={r.get('available_sections')}")

    r = await services.citation_trail("10.1038/s41586-020-2649-2", limit=5)
    report("citation_trail", r.get("count", 0) > 0, f"source={r.get('source')} {r.get('semantic_scholar_error', '')}")

    if elsevier.enabled():
        r = await services.search_literature("ascorbic acid nanoemulsion", sources=["sciencedirect"], max_results_per_source=3)
        report("sciencedirect", bool(r["source_status"]["sciencedirect"].get("ok")), str(r["source_status"]["sciencedirect"]))
    else:
        print("[SKIP] sciencedirect (ELSEVIER_API_KEY not set)")


if __name__ == "__main__":
    asyncio.run(main())
    print("\nFAILED: " + ", ".join(FAILED) if FAILED else "\nAll live checks passed.")
    sys.exit(1 if FAILED else 0)
