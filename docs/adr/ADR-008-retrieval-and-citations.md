# ADR-008: Own retrieval layer plus Claude citations

- **Status:** Proposed (roadmap decision D3; evidence from the M0 citation spike)
- **Date:** 2026-12-05

> **Amended by ADR-014 (M3):** citations are verified in FORGE's code against stored paragraphs,
> so any model works (ADR-012). Claude's citations API is an optional optimisation.
> **Amended by ADR-015 (M4):** the citation strategy (verbatim quotes checked in code, fuzzy
> threshold, unverified claims kept but not cited) is decided there.

## Context
FORGE must bind each claim to the exact source text that supports it, and evaluation runs
must be repeatable.

## Decision
FORGE fetches and stores pages itself (subject to the SSRF rules in the security baseline),
then passes the stored text to Claude as **document blocks with citations enabled**; Claude
returns the exact `cited_text` for each claim. Citations cannot be combined with structured
output in the same call, so claim extraction and structuring are separate calls. Claude's
built-in web search tool is the fallback if the search API fails.

## Evidence
`spikes/citation_spike.py` — accept this ADR once it prints at least one `cited_text`
found word for word in the stored page (roadmap AC-M0.4).

## Consequences
Stored snapshots make runs reproducible and allow the citation checker (M4) to verify quotes.
