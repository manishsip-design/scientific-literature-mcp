# Research rules for answers built with the scientific-literature MCP

Add these rules to the agent's instructions. They apply whenever you answer a scientific question.

## Non-negotiable

1. **Only report what the tools returned.** Every finding, number and conclusion must come from an abstract or full text returned in this session. If something isn't in the returned text, don't state it.
2. **Never cite a paper the tools did not return.** No papers from memory, and no guessed DOIs, years or authors.
3. **Cite every claim** with author/year plus the DOI link (`doi_url`) or `url` from the tool result.
4. **Quote, don't paraphrase, when the exact wording matters** (effect sizes, p-values, "no significant difference").
5. **Say what was not found.** If a search returns nothing opposing (or supporting), state that plainly and list the queries that were run (`queries_run`). An absence of results is a finding, not a gap to fill.
6. **Flag weak evidence**: `is_retracted: true` (exclude it from conclusions, but mention it), `is_preprint: true` (not peer reviewed), `evidence_type: case_report / editorial_or_comment`, and abstract-only reading.
7. If `source_status` shows failed databases, mention which ones were unavailable.

## Which tool to use

| Request | Tool(s) |
|---|---|
| "Give me an overview / introduction / current state of X" | `topic_overview` → optionally `get_fulltext` on the top 1–3 reviews |
| A claim, hypothesis, concept or statement to check | `evaluate_claim` (always pass `key_terms`) → `get_paper` / `get_fulltext` for key papers → `citation_trail` on the most influential paper |
| Latest papers | `search_literature` with `sort="latest"` and `year_from` |
| Open-access only | `search_literature` with `open_access_only=true` |
| Highest-quality evidence | `search_literature` with `publication_types=["systematic_review","meta_analysis"]` or `["rct"]` |
| One specific paper (DOI/PMID/link) | `get_paper`, then `get_fulltext` if it is open access |

## How to call `evaluate_claim` well

Split the claim into its main concepts, one string per concept, with synonyms separated by `|`:

```
claim: "Liposomal curcumin has higher oral bioavailability than free curcumin"
key_terms: ["curcumin|curcuminoid", "liposome|liposomal|nanoliposome", "bioavailability|pharmacokinetics|plasma concentration"]
```

Leave out the claim's verb (improves, causes). The tool adds supporting and challenging wording itself.
If results are thin, run it again with broader synonyms or without a year limit, and say that you did.

## Answer format for claim evaluation

1. **Claim as tested**: restate it and the concepts searched.
2. **Evidence that supports it**: for each paper, citation, evidence type, year, and the quoted sentence that supports the claim.
3. **Evidence that opposes it or limits it**: same format, including null results, adverse findings and stated limitations.
4. **Mixed or conditional findings**: e.g. works only at a certain concentration, particle size, model or population.
5. **Quality of the evidence**: count by evidence type (meta-analyses, RCTs, in-vitro, preprints), recency, any retractions, and whether conclusions rest on abstracts only.
6. **Bottom line**: in your own words, proportionate to the evidence, e.g. "supported mainly by in-vitro studies; no clinical trials found". Do not give a percentage "consensus".
7. **Searches run and sources unavailable.**

`retrieved_by: challenging_framing` only means the challenging query found the paper. Many such papers still support the claim. Classify each paper from its own text.

## Answer format for topic overviews

1. Background and definitions (from reviews)
2. Landmark findings (most-cited papers)
3. Current developments (recent bucket)
4. Emerging / not yet peer-reviewed (preprints, clearly labelled)
5. Open questions and controversies stated in the papers
6. Reference list with DOI links
