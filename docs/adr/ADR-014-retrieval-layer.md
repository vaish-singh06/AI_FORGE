# ADR-014: Retrieval layer

- **Status:** Accepted (M3, P0)
- **Date:** 2026-12-05
- **Deciders:** FORGE team (proposed by Claude; for team review)
- **Extends:** ADR-013 §4 (safe fetcher), ADR-012 (bring-your-own-key), ADR-009 (data model).
  **Amends:** ADR-008 (citations). The roadmap calls this "ADR-005 (retrieval design)"; ADR-005
  is API conventions in this repository, so retrieval gets a new number.

## Context
From M4 on, every claim must point at the exact text it came from. M3 provides search, fetching,
clean text, a cache, source tiers and limits as a library and a debug screen. FORGE is
provider-neutral (ADR-012), so nothing may depend on one vendor's search or citation feature.

## Options considered
1. **Use a model vendor's built-in web search and citations.** Least code, but ties FORGE to one
   vendor and stores nothing we can verify later.
2. **One search API, fetch on demand, no cache.** Simple, but one outage stops research, and runs
   cannot be replayed.
3. **Two search APIs behind one interface, own fetcher and content-addressed store (chosen).**

## Decision
The decisions D1–D18 in `docs/implementation/M3-retrieval-layer-plan.md` §1 are accepted. In short:
1. `SearchProvider.search(query, n, recency_days)`; Tavily and Brave adapters plus a mock; the
   first that errors, times out or returns nothing falls through to the next, and the reason is
   logged. Keys are the user's own (`provider_credentials.kind = 'search'`), encrypted as in
   ADR-012. Each search is a `search_calls` row and counts toward the run's cost cap.
2. All page, search and provider requests use the IP-pinned, public-only fetcher (ADR-013 §4),
   now with robots.txt, at most 4 parallel fetches per domain and a per-run fetch budget
   (default 150).
3. Extraction: trafilatura; a third-party JavaScript renderer only with the user's key **and**
   explicit opt-in per run; otherwise the page is `unavailable` with a reason.
4. Snapshots are keyed by the SHA-256 of their cleaned text, split into numbered paragraphs, and
   kept in Postgres. `sources` is a shared cache of public fetches reused for 7 days; runs link to
   sources through `run_sources`. Unlinked sources and snapshots are purged after 7 days.
5. Publish dates come only from page metadata or visible dates; otherwise `unknown`.
6. Source tiers T1–T4 come from `backend/config/source_tiers.yaml`, with the matching rule stored. Rule order (P4): host + path prefix (path rules are tied to a host, so `evil.com/pricing` gains nothing), then exact host (`www.` ignored, subdomains do not inherit), then suffix at a label boundary, else T4. Hosts are compared after IDNA, so look-alikes are T4. The file is validated at API and worker start-up; an invalid file stops start-up. No API changes it.

## ADR-008 amendment
Citations are verified **in FORGE's code**: a claim's quote must appear in the stored paragraph it
cites (as M2's provenance check does). Claude's citations API may still be used as an optimisation
when the user chose Claude, but no stage depends on it.

## Consequences
- M4 can cite `<snapshot sha>#p<n>` and check every quote without the network.
- The search console and snapshot viewer give the team a way to debug retrieval before M4 exists.
- Two more keys for a user to manage; the mock provider keeps development and CI key-free.
- Cached public pages are shared between users' runs. Private material (uploads, M2 inputs) never
  enters this cache.
- Revisit if snapshot storage passes 1 GB (move text to object storage), or if a search provider
  changes its terms.
