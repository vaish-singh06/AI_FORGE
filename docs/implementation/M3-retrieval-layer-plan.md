# M3 — Retrieval layer: implementation plan

Status: **Draft for team review (2026-12-05).** Defaults in §1 apply unless the team changes them
with an ADR. Audit plan: `docs/AUDIT-PLAN.md` §3 M3 (expanded with this plan).
Roadmap: M3 (W7–W8). Depends on: M1 (gateway, worker, data model) and M2's safe fetcher
(`retrieval/fetch.py`) and extractor (`retrieval/extract.py`).

**Goal (roadmap):** a reliable, cached and auditable way to search the web and turn pages into
clean text with stable IDs, so every later claim can point to the exact text it came from.

**Out of scope (roadmap):** deciding *what* to search for. That is M4's planner and scouts. M3
gives them a library and a debug screen, not a pipeline stage.

## 0. How this plan works

Same rules as M0–M2:
- Phases run in order. **A phase starts only when every AC of the previous phase passes.**
  Evidence goes in `docs/m3/evidence.md`.
- Every phase ends green on `make lint typecheck test`, and from P5 on `make e2e`. Backend
  coverage stays ≥ 80% overall and ≥ 85% on `retrieval/`.
- **Every phase has a security AC.** §5 lists what M3 adds.
- One commit (or a small stack) per phase: `type(scope): … (M3 Pn)`.
- **No network in CI.** Search providers and pages are served by the existing `mock-llm` service
  (extended with mock search APIs and saved pages) or by recorded fixtures.
- **[external]** marks items that need people, real API keys or hand judgement. They block only
  the exit (P7).
- Lessons from M2 applied: read each AC's exact words at the end of its phase; every "nothing
  leaks" test first proves it sees the output; new event types and states always come with a
  migration and a downgrade test.

## 1. Decisions (defaults, recorded in ADR-014 in P0)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | Which ADR | New **ADR-014 Retrieval layer**. The roadmap says "ADR-005 (retrieval design)", but ADR-005 is API conventions here. ADR-008 (citations) is amended, see D12 | Keep ADR numbers stable |
| D2 | Search providers | `SearchProvider` interface: `search(query, n, recency_days=None) → list[SearchResult]`. Two real adapters, **Tavily** and **Brave Search**, plus a **mock** adapter for tests and demos. Order is configurable; the first that errors, times out or returns 0 results falls through to the next. Each attempt logs provider, latency, result count and the fallback reason | AC-M3.1, TC-M3.2. Both have free tiers and plain REST APIs |
| D3 | Search keys | **Bring your own key**, like models (ADR-012). Reuse `provider_credentials` with a new `kind` column (`model` · `search` · `extract`), encrypted the same way, validated on save with a 1-result test query, never shown again. No server-wide search key | Same trust model as M1; no new secret store |
| D4 | Search cost | Each search writes a row to a new `search_calls` table (run, provider, query hash, result count, latency, cost estimate from a price table). Run cost = LLM cost + search cost, under the same cap | Roadmap O5 "recorded in the cost ledger" |
| D5 | Fetching | Reuse the M2 safe fetcher (public IPs only, IP pinning, redirect re-check, 2 MB, 10 s). M3 adds a **robots.txt** check (cached per host for the run; fail closed on 5xx, open on 404 per RFC 9309), a **per-domain limit of 4** parallel fetches, and a **per-run fetch budget** (default 150 pages, set per run) | Roadmap safety list; AC-M3.6, AC-M3.7 |
| D6 | Extractor chain | 1) `trafilatura` (local) with headings and lists kept. 2) A JavaScript renderer **only if the user opts in**: Jina Reader or Firecrawl with the user's key (it sends the URL to a third party, so it is off by default and the UI says so). 3) Otherwise record `unavailable` with the reason (`js_required`, `paywall`, `blocked`, `too_short`). Every snapshot records which extractor produced it | TC-M3.3; privacy: no third party sees a user's URLs without consent |
| D7 | Snapshot identity | `snapshot.id` = **SHA-256 of the cleaned text** (hex). Same text = same snapshot, even across URLs. Text is normalised once (Unicode NFC, line endings, trailing spaces) before hashing, and stored exactly as hashed | AC-M3.4; quotes in M4 point at a stable ID |
| D8 | Storage | Postgres for metadata; text in the `snapshots.text_content` column (pages are ≤ 2 MB and usually ~50 KB). No MinIO in M3. Migration 0007 reshapes the M1 placeholder tables (see §3) | One database, as in ADR-002; revisit if storage grows past 1 GB |
| D9 | Reuse rules | Within a run: one fetch per normalised URL (scheme/host lower-case, fragment dropped, tracking parameters `utm_*`, `fbclid`, `gclid` removed). Across runs: reuse a snapshot **younger than 7 days** for the same normalised URL. A reused snapshot is linked to the new run, not copied | AC-M3.3, TC-M3.4 |
| D10 | Cross-user reuse | Snapshots of **public** pages may be shared between users' runs (same URL, < 7 days). A user's own uploaded files and M2 inputs are **never** shared. Sharing is visible only as a "cached" label | Saves fetches; no private data crosses users because only public, unauthenticated fetches are cached |
| D11 | Paragraphs | Each snapshot is split into numbered paragraphs `p1`, `p2` … at blank lines and block elements; headings are their own paragraph; long blocks are split at ~1,200 chars on a sentence end. Stored in `snapshot_paragraphs` (snapshot_id, n, text, char_start, char_end). `GET …/snapshots/{id}/paragraphs/{n}` | AC-M3.8; M4 cites `snapshot_id#p7` |
| D12 | Citations without one vendor | ADR-008 relied on Claude's citations API. Under ADR-012 any model can be used, so M4 will verify quotes **in code** against stored paragraphs (as M2's provenance check does). Claude citations stay an optional optimisation. ADR-008 is amended in P0 | Provider neutrality; same checkable rule as M2 |
| D13 | Publish dates | In order: JSON-LD `datePublished`, `article:published_time`, `<time datetime>` in the article, `htmldate` on the page. Accept only if it parses and is not in the future and not before 1995. Otherwise `unknown`. **Never** use the fetch date or URL guesses | AC-M3.5 "no invented dates" |
| D14 | Source tiers | `backend/config/source_tiers.yaml`: domain patterns → T1 (official docs, standards, vendor pricing, peer-reviewed) · T2 (established tech media, engineering blogs, active GitHub repos) · T3 (forums, personal blogs, Q&A) · T4 (content farms, SEO listicles, unknown, **excluded from evidence by default**). Rules as built: host + path prefix (tied to a host), then exact host, then suffix (`*.gov`, `*.edu`, `*.ac.in`), else T4 (ADR-014 §6). Every tier assignment records the matching rule | Roadmap O4; explainable. The M1 placeholder values (`primary`…) are migrated |
| D15 | Recency | `recency_days` is passed to providers that support it; results without a date are kept but marked | Roadmap interface |
| D16 | Debug screen | `/runs/:id/sources` (owner only): snapshot list with URL, tier, date (or "unknown"), word count, extractor, cached flag; click for the clean text with paragraph numbers. A **search console** on the same page runs a test search against the user's providers (no run needed) | Roadmap deliverable; TC-M3.1 |
| D17 | Copyright | Snapshots are private to the run owner, used only for citation and audit. The UI shows text to the owner only; later documents quote short spans, never whole pages. Snapshots are deleted with the run | Roadmap risk; ASVS V8 data protection |
| D18 | Provider base URLs (M2 accepted risk) | Model and search provider base URLs go through the same IP-pinned fetcher transport. Closes the M2 accepted risk on T13 | Promised in M2's threat model |

## 2. Objectives → phases

| Objective (roadmap) | Phase |
|---|---|
| O1 Search over ≥ 2 providers with fallback | P1 |
| O2 Extraction to clean text with title, author, date, URL | P2 |
| O3 Content-hash snapshot store, no double fetch, offline replay | P3 |
| O4 Source tiers | P4 |
| O5 Rate limits, timeouts, robots.txt, per-run fetch budget | P3 (budget), P2 (robots, per-domain) |
| Snapshot viewer (debug page) | P5 |
| Tests on 30 saved pages | P6 **[external: hand judgement]** |

## 3. Target layout added in M3

```
backend/src/forge/
  contracts/      retrieval.py (SearchResult, Snapshot, Paragraph)
  retrieval/      search/ (base.py, tavily.py, brave.py, mock.py, chain.py)
                  fetch.py (+ robots, per-domain limiter, budget hook)
                  extract.py (chain: trafilatura → optional JS renderer → unavailable)
                  dates.py, tiers.py, paragraphs.py, urls.py (normalise), store.py (snapshots)
  api/v1/         sources.py (snapshots, paragraphs, search console)
backend/config/   source_tiers.yaml
backend/migrations/versions/  0007_retrieval.py
backend/tests/fixtures/pages/  30 saved HTML pages + expected.yaml (text checks, date, tier)
frontend/src/pages/  SourcesPage (snapshot list, text view, search console)
eval/m3/          extraction.py (runs the 30 pages, writes a rating sheet), rate.md
```

**Migration 0007 (as built in P0):** the M1 placeholders `sources`, `snapshots`, `claim_sources`
(never written) are rebuilt. `snapshots` is keyed by the text's SHA-256 (CHECK hex-64) with
`snapshot_paragraphs`; `sources` becomes a **shared cache of public fetches** (no `run_id`):
normalised URL, final URL, status `ok`/`unavailable` + reason, title, author, `published_at` +
`date_source`, extractor, tier `T1`–`T4` + `tier_rule`, snapshot; `run_sources` links a run to a
source (unique per run and normalised URL, `cached` flag); `claim_sources` points at a snapshot SHA
and paragraph; `search_calls` (query stored as a hash only); `runs.fetch_budget` (150, 0–1000) and
`fetches_used`; `provider_credentials.kind`; events `source_added`, `fetch_refused`,
`budget_exhausted`. Sources and snapshots no run links to are purged after the 7-day window (P3),
so a deleted run's pages are gone within a week. A downgrade test runs on a database holding M3
rows, and a new test proves the ORM models and the migrations agree.

## 4. Phases

### P0 — Contracts, ADR-014, migration
**Tasks**
1. Contracts `SearchResult` (url, title, snippet, provider, rank, published_at?) and `Snapshot`
   (id, url, final_url, fetched_at, title, author?, published_at?, date_source, text, word_count,
   tier, tier_rule, extractor, http_status), `Paragraph`. JSON Schemas to `docs/schemas/`.
2. Migration 0007 as in §3; models; `provider_credentials.kind`.
3. ADR-014 (D1–D18); amend ADR-008 (D12); update `docs/architecture/data-model.md`.

| ID | Acceptance criterion |
|---|---|
| AC-P0.1 | Contracts validate the roadmap fields and caps (URL ≤ 2,048, title ≤ 500, text ≤ 2 MB); schemas committed and guarded by the up-to-date test |
| AC-P0.2 | Migration up/down/up on a database holding M2 and M3 rows; old tier values mapped |
| AC-P0.3 (security) | Snapshot and source rows are reachable only through the owning run (FK cascade, owner-only queries); the app role's rights cover the new tables |

### P1 — Search interface and two providers
**Tasks**
1. `SearchProvider` base, Tavily and Brave adapters (httpx through the pinned transport, 10 s
   timeout, 2 retries with backoff on 429/5xx), mock adapter, `SearchChain` with fallback order.
2. Search keys as `provider_credentials` of kind `search`: add, validate (1-result query), list,
   delete; Settings page section "Search providers".
3. `search_calls` rows and run cost; budget cap applies.

| ID | Acceptance criterion |
|---|---|
| AC-P1.1 | Mock primary returns ≥ 5 results with provider, rank and snippet (AC-M3.1) |
| AC-P1.2 | Primary disabled, erroring, timing out or returning 0 → results from the fallback; a warning names the reason (TC-M3.2) |
| AC-P1.3 | Every search writes a `search_calls` row; a search over the run's cost cap is refused before the request |
| AC-P1.4 (security) | Search keys encrypted, never returned or logged (tested at INFO with capture proven); provider URLs fixed per preset (no user-set search URL in M3); results treated as untrusted text (length caps, no HTML kept) |

### P2 — Fetch safety and extraction
**Tasks**
1. robots.txt (cached per host per run; user agent `FORGE-research/0.x (+project URL)`);
   per-domain limiter (4); fetch reasons recorded.
2. Extractor chain (D6) with metadata: title, author, publish date (D13), final URL, status.
3. Optional JS renderer adapter (Jina or Firecrawl) behind the user's `extract` key and an
   explicit per-run opt-in.

| ID | Acceptance criterion |
|---|---|
| AC-P2.1 | Robots-disallowed, private-IP and `file://` URLs are refused with a reason and an event (AC-M3.6, TC-M3.5) |
| AC-P2.2 | A fifth parallel fetch to one domain waits; total time respects the 10 s per-fetch timeout |
| AC-P2.3 | A JS-only page gives `unavailable: js_required` without opt-in, and clean text naming the renderer with opt-in (mocked) (TC-M3.3) |
| AC-P2.4 | Dates: correct, or `unknown` with no fallback to fetch date (unit cases incl. future dates and junk) |
| AC-P2.5 (security) | The renderer is never called without opt-in (request count 0); M2 fetcher tests still pass; provider base URLs now use the pinned transport (closes the M2 T13 risk) |

### P3 — Snapshot store, paragraphs, budget
**Tasks**
1. URL normalisation; store with hash IDs; in-run and 7-day reuse; `run_snapshots` links.
2. Paragraph splitter and storage; lookup by `snapshot_id` + `n`.
3. Per-run fetch budget; `budget_exhausted` event; callers get a typed refusal and continue.
4. Replay: in replay mode retrieval reads only stored snapshots and recorded search results; any
   network attempt fails the test.

| ID | Acceptance criterion |
|---|---|
| AC-P3.1 | Same URL twice in a run (also with `utm_` noise and a fragment) → one HTTP request, one snapshot (AC-M3.3, TC-M3.4) |
| AC-P3.2 | `snapshot.id == sha256(stored text)` for every stored snapshot (property test over random pages) (AC-M3.4) |
| AC-P3.3 | Budget 3, request 5 → 3 fetched, 2 refused with reason `budget`; the caller continues (AC-M3.7, TC-M3.7) |
| AC-P3.4 | Paragraphs are numbered from p1, cover the text without gaps (char offsets), and each is retrievable by ID (AC-M3.8) |
| AC-P3.5 | Replay of a recorded retrieval session runs with sockets blocked and returns identical snapshots |
| AC-P3.6 (security) | Cross-run reuse never links a user's uploaded or M2 input text to another user; another user gets 404 on every snapshot route |

### P4 — Source tiers
**Tasks**
1. `source_tiers.yaml` with a starter list (~150 domains) and suffix/path rules; loader validates
   it at start-up; `tier_rule` stored.
2. T4 excluded from evidence by default (flag on the snapshot list for M4).

| ID | Acceptance criterion |
|---|---|
| AC-P4.1 | Each tier rule type works (exact, suffix, path) and the rule is recorded |
| AC-P4.2 | An invalid YAML file stops start-up with a clear error |
| AC-P4.3 (security) | The tier file is read-only config (not user-editable through the API); a domain can't gain a tier by a look-alike (`docs.python.org.evil.com` → T4) |

### P5 — Sources page and search console
**Tasks**
1. API: `GET /runs/{id}/snapshots`, `GET …/snapshots/{sid}`, `…/paragraphs/{n}`,
   `POST /search/test` (rate limited: 10/min per user).
2. `SourcesPage`: list, filters (tier, status), text view with paragraph numbers, search console
   with provider, rank and snippet; link from the run page.
3. Playwright: search console with the mock provider; fallback warning; snapshot view.

| ID | Acceptance criterion |
|---|---|
| AC-P5.1 | TC-M3.1 and TC-M3.2 pass through the UI (mock providers) |
| AC-P5.2 | Lighthouse accessibility 100; keyboard-only search and open snapshot |
| AC-P5.3 (security) | Page text is rendered as text (no HTML), owner-only routes (404), CSRF on the search console, rate limit tested |

### P6 — 30-page evaluation [external for the hand judgement]
**Tasks**
1. Save 30 pages into `tests/fixtures/pages/` (mix: docs, pricing, news, blogs, forums, JS app,
   paywall, undated landing pages) with `expected.yaml` (key sentences that must appear, boilerplate
   that must not, true date or `unknown`, expected tier).
2. Automatic test over the 30: text checks, dates, tiers.
3. `eval/m3/extraction.py` writes a side-by-side sheet for two people to judge "clean main text".

| ID | Acceptance criterion |
|---|---|
| AC-P6.1 | Automatic checks: date correct or unknown on ≥ 85%, 0 invented dates (AC-M3.5); tiers match expected |
| AC-P6.2 [external] | Two people judge ≥ 90% of pages as clean main text (AC-M3.2) |
| AC-P6.3 (security) | Pages with injected instructions, hidden text and huge inline scripts are extracted as plain text without scripts; no fixture page needs the network |

### P7 — M3 exit review
1. Run TC-M3.1–TC-M3.7 (live with real keys where the team has them, else mock) and log them in
   `docs/m3/test-log.md`. Fill in the evidence.
2. Update the threat model (search keys, third-party renderer, cached public content, robots) and
   ASVS rows V8 (data protection), V12/V13 (outbound requests), V6 (key storage).
3. Retrospective; exit review; audit status in `docs/AUDIT-PLAN.md`. Tag `v0.3.0-m3` after team
   review.

**Acceptance criteria:** every AC above and AC-M3.1–AC-M3.8 passed and logged. External items are
listed with owners if still open.

## 5. Security additions in M3

| Area | Requirement | Enforced by |
|---|---|---|
| SSRF | All page, search and provider requests through the pinned public-only transport | AC-P2.1, AC-P2.5 |
| Robots and politeness | robots.txt respected; ≤ 4 parallel per domain; identified user agent | AC-P2.1, AC-P2.2 |
| Keys | Search/extract keys encrypted, validated, never shown or logged | AC-P1.4 |
| Privacy | Third-party renderer only with explicit opt-in; private inputs never shared across users | AC-P2.5, AC-P3.6 |
| Untrusted content | Page text stored and shown as plain text; later sent to models only as documents | AC-P5.3, AC-P6.3 |
| Cost / DoS | Fetch budget per run; search counted in the cost cap; search console rate limited | AC-P1.3, AC-P3.3, AC-P5.3 |
| Integrity | Snapshot ID = hash of stored text; paragraphs cover the text exactly | AC-P3.2, AC-P3.4 |
| Copyright | Owner-only snapshots, deleted with the run; short quotes only in later documents | D17 |
| Dependencies | `htmldate` (new, pinned); pip-audit, licence check, Trivy green | CI |

## 6. Order and effort

P0 (1 d) → P1 (1.5 d) → P2 (2 d) → P3 (1.5 d) → P4 (0.5 d) → P5 (1.5 d) → P6 (1 d + judging time)
→ P7 (0.5 d). About 9.5 days, in line with the roadmap's W7–W8.

## 7. Open questions for the team

1. Which search providers will the team get keys for (Tavily, Brave, or another with a free tier)?
   The mock covers development either way.
2. Is the opt-in third-party renderer acceptable at all, or should JS-only pages simply be
   `unavailable` in the college version?
3. Is cross-user reuse of public snapshots acceptable (D10), or should every run fetch its own?
