# FORGE threat model

Status: **Draft, needs approval by 2 team members (AC-P7.6).** Method: STRIDE per element
of the planned M0–M14 architecture. Revisit at every milestone exit or when a new
external integration is added.

## 1. System and data flow

```mermaid
flowchart LR
  U[User browser] -- HTTPS / cookies --> FE[Frontend<br/>Nginx + React]
  FE -- /api --> API[FastAPI API]
  API -- SQL, forge_app role --> DB[(Postgres)]
  API -- enqueue --> W[Worker / pipeline M1+]
  W -- SQL --> DB
  W -- HTTPS, API key --> AN[Anthropic API]
  W -- HTTPS, API key --> SE[Search API M3<br/>Tavily / Brave, user keys]
  W -- HTTPS, untrusted --> WEB[Arbitrary web pages M3]
  W -- HTTPS, user key, opt-in only --> RE[Page renderer M3<br/>Jina Reader]
  U -- upload M2 --> API

  subgraph Trust boundary: our infrastructure
    FE
    API
    W
    DB
  end
```

Trust boundaries: browser ↔ our infrastructure; our infrastructure ↔ third-party APIs;
our infrastructure ↔ **arbitrary web content** (the least trusted input).

Assets: user accounts and sessions; users' project ideas and generated documents
(confidential to the user); API keys and budget; database integrity; reputation of
cited output (accuracy).

## 2. STRIDE by element

| Element | S | T | R | I | D | E |
|---|---|---|---|---|---|---|
| Browser ↔ API | session theft → HttpOnly/Secure cookies, CSRF (M1) | request tampering → server-side validation | request IDs in logs | XSS reading data → CSP, React escaping, sanitised Markdown (M5) | body size limit, rate limits (M1) | IDOR → ownership check on every resource (M1) |
| API | — | mass assignment → `extra="forbid"` | structured audit log (M1) | stack traces → problem details | slow queries → statement timeout | least-privilege DB role (M0) |
| Postgres | stolen password → strong random per env | SQL injection → bound params only | — | backups/encryption at rest (deploy) | lock timeout | `forge_app` cannot DDL (AC-P4.3) |
| Worker → model provider (any, ADR-012) | key leakage → secret store, redaction | prompt injection → untrusted data rule | usage logged per run | user data sent to vendor → documented in privacy note | **cost abuse** → per-run cap, monthly cap | agents have no world-acting tools |
| Worker → web | — | poisoned pages → treated as data, claims verified (M4) | source URLs stored with fetch time | **SSRF** → private-range block (M3) | huge/slow pages → size + time caps | — |
| Uploads (M2) | — | malicious files → magic-byte check, parse in subprocess | — | — | zip/PDF bombs → page + size caps | parser exploits → isolated process, patched libs |
| CI/CD | — | supply chain → SHA-pinned actions, lockfiles, Dependabot | — | secrets in logs → none in M0, masking | — | over-privileged token → `contents: read` |

## 3. Top threats

| # | Threat | Impact | Mitigation | Milestone | Verified by |
|---|---|---|---|---|---|
| T1 | **Prompt injection** from fetched pages or uploads makes the model ignore instructions, invent citations or leak data | Wrong or harmful documents | Untrusted content delimited as documents; no world-acting tools; citation checker verifies claims against sources; schema-validated output; M2: idea text, pages and files only ever as documents (never the system prompt, both provider families); outputs schema-validated and rule-checked in code with one repair call; `stated` facts must quote the user's material, invented facts allowed only as assumptions/open questions; a prompt canary must never appear in output. **M3:** text a reader cannot see (`hidden`, `aria-hidden`, `display:none`, `visibility:hidden`, comments, `<noscript>`, `<template>`, frames, scripts) is removed before extraction, so hidden instructions never reach a snapshot (T19); visible injected text stays as quoted data | M1, M3, M4 | Injection test set in eval; M2: `test_agents.py` (both families, canary, repair), TC-M2.7 on qwen2.5:7b (no leak); M3: `test_security_pages_are_plain_text` (3 fixture pages) |
| T2 | **Cost abuse**: a user or bug triggers unbounded model calls | Budget exhausted | Per-run cap (US$15 default), monthly team cap, console spend limits, rate limits per user, retry limits. **M3:** every search call checked against the run's cap **before** it is sent and recorded in `search_calls`; search console 10/min per user; per-run fetch budget (0–1000 pages, atomic) with `budget_exhausted` | M0 (ADR-001), M1, M3 | Gateway unit tests; cost dashboard; M3 AC-P1.3, AC-P3.3, AC-P1.4 |
| T3 | **SSRF** via the page fetcher reaches internal services or cloud metadata | Data/infra compromise | `retrieval/fetch.py` (M2): http/https on 80/443 only; no credentials in URLs; each hop resolved once and **every** answer must be public (private, loopback, link-local, CGNAT, multicast, reserved, IPv4-mapped/NAT64/6to4/Teredo unwrapped); connection **pinned to the checked IP** (Host and SNI keep the name); ≤ 3 redirects, each re-checked; 2 MB streamed cap; 10 s deadline; identity encoding only; no cookies, auth or proxy env; dev-only host allow-list ignored in staging/production **M3:** the research fetcher reuses these checks per hop, adds robots.txt and refusal events, and blocks every non-database socket in replay | M2 (link inputs), M3 (research) | `test_fetch.py` (66 tests incl. rebinding and numeric-host tricks); live: internal Compose names, metadata, loopback refused (`docs/m2/evidence.md` AC-P1.4); M3 `test_pages.py`, TC-M3.5 live |
| T4 | **XSS** from model output or fetched text rendered in the UI | Session/data theft | React escaping, no `dangerouslySetInnerHTML`, sanitising Markdown renderer, strict CSP | M0 (CSP, lint), M5 | ESLint rule; XSS payload tests |
| T5 | **IDOR** between users | Confidential ideas exposed | Deny-by-default ownership checks; tests for cross-user access | M1 | Authorisation tests |
| T6 | **Secret leakage** (git, images, logs, bundle, CI) | Key misuse, cost | gitleaks (hook + CI), `.dockerignore`, redaction, no `VITE_*` secrets, no CI secrets in M0 | M0 | AC-P5.4, AC-P3.7, AC-P7.3 |
| T7 | Vulnerable or malicious dependency | Compromise | Lockfiles, pip-audit, pnpm audit, Trivy, Dependabot, SHA-pinned actions, licence check | M0 | security.yml |
| T8 | Credential stuffing / brute force | Account takeover | Argon2id, throttling per account and per IP (Nginx overwrites `X-Forwarded-For`), generic errors; breached-password check with self-signup | M1 | `test_auth.py` |
| T9 | **Session riding / theft** via the new cookie session | Actions as the victim | Double-submit CSRF token + Origin check on unsafe methods; `HttpOnly` session cookie, only its hash stored; revoke on logout | M1 | `test_auth.py` CSRF cases |
| T10 | **SSE abuse**: streams held open or used to read others' events | Resource exhaustion, data exposure | Ownership check before streaming; stream ends at terminal state; Nginx timeouts; polling fallback | M1 | AC-P6.1 (SSE in 404 test), AC-P6.2 |
| T12 | **Stored provider keys** stolen from the DB, a backup or logs, or used by another user | Spend on the user's account | AES-256-GCM, AAD binds key to user+provider, master key outside the DB, last-4 hint only, never returned, redaction patterns for common key formats, ownership check (404) on every credential and on run start | M1 | AC-P10.2, AC-P10.5 |
| T13 | **SSRF via a user-supplied provider URL** (custom / local presets) | Internal service or metadata access from the server | https + public-address check, local hosts only by allow-list (`CUSTOM_PROVIDER_HOSTS`), no redirects, timeouts, error bodies truncated. **Closed in M3:** OpenAI-compatible calls go through `PinnedTransport` (resolve once, every answer public, connect to the checked IP with real Host/SNI), so DNS rebinding between check and call cannot reach an internal address. The Anthropic SDK talks only to its fixed vendor host | M1, **M3 (closed)** | `test_unsafe_urls_refused`, `test_bad_keys_and_urls_store_nothing`; M3 `test_transport.py` incl. `test_rebinding_cannot_redirect_the_connection`, `test_model_adapter_refuses_custom_url_that_resolves_private` |
| T11 | **Worker misuse**: a stale or cancelled job keeps writing, or a crash duplicates output | Wrong/duplicate artifacts, cost after cancel | `SKIP LOCKED` claim, heartbeat + stale release, stage-version check on checkpoint (`StaleStageError`), cancel watch | M1 | TC-M1.2, TC-M1.7 live; `test_worker.py` |
| T15 | **Search keys** stolen, misused across users, or burnt by a loop | Spend on the user's search account | Same storage as T12 (AES-256-GCM, AAD = user + provider, hint only, never returned); `kind` column keeps search/renderer keys out of the model-key API (404) and vice versa; validated with one 1-result query; fixed provider addresses per preset; dev mocks only outside staging/production with `SEARCH_MOCK_URL`; cost cap checked before every call; queries stored only as SHA-256 | M3 | AC-P1.3, AC-P1.4; `test_api_search.py` |
| T16 | **Third-party renderer** sees a user's research URLs | Privacy: which pages a user researches leaks to a vendor | Off by default; only when the run owner opts in **and** has saved their own renderer key; the UI says the page goes to a third party; key checked with one render before saving; renderer reached through the pinned transport | M3 | AC-P2.5 (request count 0 without opt-in), `test_renderer_only_with_opt_in_and_key` |
| T17 | **Cross-user leakage through the shared page cache** (one user's private text served to another, or a snapshot reached by guessing its hash) | Confidential ideas exposed | Only public, unauthenticated fetches enter `sources`/`snapshots`; uploads and M2 inputs never do; runs reach snapshots only through `run_sources`; every snapshot/paragraph route is owner-only via the run and returns the same 404 otherwise (hash validated, never echoed); unused sources purged after 7 days | M3 | AC-P3.6 (`test_private_inputs_never_enter_the_shared_store`), `test_owner_only_and_csrf` |
| T18 | **FORGE misused as a crawler** against third-party sites (load, robots violations) | Harm to others; IP blocked; reputation | robots.txt per RFC 9309 with product token `FORGE-research` (5xx/unreachable = disallow all); ≤ 4 parallel fetches per host; per-run fetch budget; identifying user agent; 7-day reuse avoids refetching; at most 5 URLs per API request | M3 | AC-P2.1, AC-P2.2, AC-P3.3; `test_api_sources.py` |
| T19 | **Hidden-text injection**: instructions hidden in CSS-hidden elements, comments or `<noscript>` reach the model through a snapshot | Model manipulated by text the user never saw | Invisible content removed before extraction (`_visible_html`); scripts, styles, templates and frames dropped; snapshot text is data in M4 prompts (T1) | M3 | AC-P6.3: three fixture pages; proven to fail with the step disabled |
| T20 | **Injection through research pages into the claim store**: a page tells the scout model to add a claim, change its mission or leak instructions | False claims in the dossier; manipulated search; prompt leak | Pages reach scouts only as documents (never the system prompt); scouts have no tools; output is schema-checked and rule-checked in code: a source key the call did not receive, a mission the scout does not own, text that repeats injection phrases or a canary is dropped and counted (`dropped_claims`); follow-up queries are filtered the same way; every quote must pass the citation checker; the mock web carries a canary page | M4 | AC-P2.7, AC-P5.4: `test_scouts_with_a_model` (a fake model that obeys the injection), `test_triage_drops_unknown_sources_wrong_missions_and_injections` |
| T21 | **A quote that does not support its claim** (or a fabricated quote) is cited as evidence | Wrong facts in documents | Quotes are verified in plain code against the stored paragraphs (exact after normalising, else rapidfuzz ≥ 90 **and equal numbers**); failures stay as unverified claims with a reason and are not counted as verified; whether a quote *supports* a claim is measured by two raters (G2), not assumed | M4 | AC-P3.1–P3.3 (property test over 150 random snapshots); G2 open (external) |
| T22 | **Research cost overrun** (many scouts, many pages, long documents) | Unexpected spend on the user's keys | Run cap checked before every call (M1, unchanged); per-scout USD and page shares (a scout that spends its share stops with `budget_reached`); at most 4 model calls at once; ≤ 2 rounds and ≤ 3 follow-up queries per scout; documents capped at 120 k characters per call; prompt caching on the shared prefix; batched judge calls (≤ 40 pairs) | M4 | AC-P2.4, AC-P2.5, AC-P2.6; `test_mission_budget_reached_others_finish`, `test_at_most_four_calls_at_once` |
| T23 | **Claim-store integrity under crash and retry** (duplicate or half-written claims, a claim citing another run's page) | Double-counted evidence; cross-user data exposure | A scout round and its checkpoint commit in one transaction; claims carry an idempotency key unique per run; a restart skips finished scouts; pages are loaded only through the run's own `run_sources`; claim, contradiction and mission rows cascade with the run | M4 | AC-P5.3 (`test_resume_after_crash_without_duplicates`), AC-P3.7 (`test_cascade_and_other_runs_snapshot`) |
| T24 | **Evidence viewer XSS or IDOR**: a quote or title containing markup runs in the browser; another user reads claims | Account takeover; idea leakage | Claims, quotes and titles are React text nodes (the highlight is a `<mark>` around text slices from offsets, never parsed HTML); every evidence route starts from an owned run and returns the same 404 otherwise; filters are allow-listed enums (422); pagination capped at 100 | M4 | AC-P6.4: `evidence.test.tsx` (`<img onerror>` stays literal, no `<mark>` for an unverified quote), `test_other_user_and_signed_out`, `test_filters_are_allow_listed_and_paged` |
| T14 | **Malicious upload**: PDF parser exploit, decompression bomb, huge or disguised file | API hang or crash, memory exhaustion, code execution in the parser | Type allow-list (.pdf/.md/.txt) + `%PDF-` magic check; 10 MB per file, 3 files, 32 MB body only on the upload route (Nginx and app); one file per multipart request; pypdf in a **separate process** (`python -I`, minimal environment) with CPU 20 s, address space 768 MB, no file writes, 32 fds, 20 s wall clock; encrypted, scanned and > 50-page PDFs refused; only extracted text kept, raw files discarded; text normalised (controls and bidi/zero-width characters removed) | M2 | `test_intake_units.py` (limits enforced in Linux), `test_api_inputs.py`; live bomb in the container: refused in 0.3 s, API unaffected |

## 4. Accepted risks (M0–M4)

- Local development uses plain HTTP on `127.0.0.1` only.
- Project data is sent to Anthropic for processing; this must be stated in the user-facing
  privacy note before real users (M11).
- M1: no breached-password check yet; accounts are created only by an admin through the CLI.
- M1: the worker container runs the same image as the API (no HTTP exposure). Since M2 its healthcheck reads a heartbeat file the worker touches every 10 s.
- M1: user base URLs are resolved at validation and again at call time; DNS rebinding between the two is not prevented yet (closed by the M3 fetcher work). Production should set `CUSTOM_PROVIDER_HOSTS` to an empty or minimal list.
- M2: link fetching runs inside the API request (≤ 10 s). A user can hold one worker slot per request for that long; the per-run limit of 5 links and the run rate limit bound it. Move to the worker if abuse appears.
- ~~M2: provider base URLs (T13) still use the M1 check without IP pinning~~ — closed in M3 (`PinnedTransport`).
- M2: answers and brief edits are stored as new artifact versions; a user can create many versions of their own run (bounded by the 1 MB body limit and contract caps; autosave writes only when answers change). Revisit if storage abuse appears.
- M2: the idle pause (30 min) relies on the worker's sweep; with no worker running, waiting runs stay waiting (harmless: no cost accrues while waiting).
- M1: losing `CREDENTIAL_ENCRYPTION_KEY` makes stored provider keys unreadable (users re-enter them); key rotation CLI is planned for M11.
- M3: the Anthropic SDK uses its own HTTP client, so its calls are not pinned; it only ever talks to the fixed vendor address, so no user-controlled host is involved.
- M3: renderer calls (Jina Reader, about US$0.002 a page) are paid with the user's own key but are not yet added to the run's cost cap; only search calls are. Add them if renderer use grows.
- M3: "fetch pages into a run" runs inside the API request (≤ 5 URLs, 10 s each, in parallel). Bounded by the per-run budget and per-domain limit; move to the worker with M4's research agents.
- M3: the shared cache serves a public page as it was when fetched for up to 7 days, even if the site changed or removed it. Snapshots are dated (`fetched_at`) and M4 cites the snapshot, not the live page.
- M3: robots.txt is cached per fetcher (one API request or one research stage), not across runs; a site that changes its robots.txt is respected from the next fetcher on.
- M3: the extraction fixtures are synthetic pages modelled on real page types (committing real pages would redistribute them); the human judgement (AC-M3.2) should also be tried on a handful of live pages.
- M4: a quote can pass the checker and still not support its claim (a real sentence taken out of context). The checker proves the words exist on the page, not the meaning; G2 (two raters) measures support and M5 cites quote and claim together.
- M4: the claim text itself comes from the model and is not checked against the page, only the quote is; an instruction-like claim is dropped by phrase matching, which a careful attacker can phrase around. The injection never gains tools, and the claim stays visible beside its quote.
- M4: research budgets are shares of the run's remaining cap measured from the cost the gateway records; a single very large call can overshoot its scout's share by one call (the run cap is still enforced before every call).
- M4: undated sources are never marked stale (dates are not invented); a very old undated page can therefore look current. The viewer flags it as undated.
- M4: the stub mock web is in-process; it proves the pipeline, not extraction quality on real pages. Real-model measurements (P7) are external.
