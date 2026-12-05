# ADR-015: Research agents and citation strategy

- **Status:** Accepted (M4, P0)
- **Date:** 2026-12-06
- **Deciders:** FORGE team
- **Extends:** ADR-014 (retrieval layer), ADR-012 (provider-neutral gateway), ADR-001 (cost cap),
  ADR-011 (worker). **Amends:** ADR-008 (citations). The roadmap calls this "ADR-006 (citation
  strategy)"; ADR-006 is the evaluation protocol in this repository, so it gets a new number.

## Context
M4 turns a confirmed brief into a store of claims, each tied to the exact source text that
supports it. The roadmap's design assumes Claude's citations feature. FORGE runs on whatever
model the user brings (ADR-012), so citations must work, and be checkable, with any model.
Research is also the most expensive stage: several agents, many pages, many calls.

## Options considered
1. **Vendor citations only** (document blocks with citations enabled). Exact spans for free on
   one vendor; nothing for every other provider, and citations cannot be combined with
   structured output in one call.
2. **Free-form research agent with tools.** Flexible, but cost and behaviour are unbounded and
   injected instructions in pages could steer tool use.
3. **Code-driven scout loop, structured claims with verbatim quotes, verified in code (chosen).**

## Decision
The full decision table is §1 of `docs/implementation/M4-research-agents-plan.md` (D1–D22).
The parts that bind later milestones:

1. **Planner → scouts.** A planner call turns the brief into missions A–F with 3–6 queries and
   2–5 questions each, validated in code with one repair call. Scouts per size: S 3 (A, C, D),
   M 5 (A, B, C, D, E+F), L 8 (A1, A2, B, C1, C2, D, E, F).
2. **Scout loop in code.** Search (M3, fallback, run cap) → rank (T1/T2 first; T4 only when
   fewer than 3 others) → fetch through the run's `RunRetriever` → one extraction call with the
   pages as documents (paragraphs marked `[pN]`) → claims → optional follow-up round. Two rounds
   at most. Scouts have no tools.
3. **Citations.** A claim names a page by short key (`S3`), paragraph numbers and a verbatim
   quote of 20–400 characters. FORGE checks the quote against the stored paragraphs: exact match
   after normalising whitespace, quotes and dashes, otherwise `rapidfuzz.partial_ratio ≥ 90`
   within the cited paragraphs and their neighbours. Below that the claim is **unverified**, kept
   with a reason, and not cited by M5 by default. Vendor citations may be added later behind the
   same contract; they are not required.
4. **Claim store.** `claims`, `claim_sources` (paragraphs, quote, match offsets, score),
   `contradictions` (both claims kept), `research_missions` (per-scout plan, budget, spend,
   checkpoint). Kinds: fact, statistic, pricing, opinion, comparison. Status: verified,
   unverified, contradicted, stale.
5. **Freshness and confidence.** Pricing and statistics older than 12 months, anything older
   than 36 months → stale (against the research start time). No date → undated. Confidence from
   independent verified domains and their tiers.
6. **Deduplication and contradictions.** rapidfuzz ≥ 92 merges, 80–91 goes to one batched
   cheap model call; a deterministic price/number pass plus a per-mission model pass find
   contradictions.
7. **Cost.** At most 4 concurrent model calls per run; per-scout USD and page budgets carved
   from the run cap and fetch budget; a scout that runs out stops with `budget_reached`, the
   others continue. Prompt caching: the system prompt and brief form a shared prefix
   (Anthropic `cache_control`; automatic prefix caching on OpenAI-compatible APIs).
8. **Artifact.** `research_findings` v1.0 holds a per-scout summary and the claim IDs; claims
   live in their tables.

## Consequences
- Any model that can produce JSON can run research; quality differences show up as a lower
  verified rate, not as missing citations.
- Quotes are short by design (copyright, ADR-014 D17) and checked mechanically. Whether a quote
  really **supports** its claim is measured by two raters (G2), not by code.
- One research job per run with per-scout checkpoints: a worker crash resumes without
  duplicate claims (idempotency keys).
- Stub mode runs the full pipeline against an in-process mock web (no network, no model), so
  the checker, deduplication, contradictions and the evidence viewer are tested end to end.
