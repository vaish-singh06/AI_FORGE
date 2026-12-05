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
  W -- HTTPS, API key --> SE[Search API M3]
  W -- HTTPS, untrusted --> WEB[Arbitrary web pages M3]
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
| T1 | **Prompt injection** from fetched pages or uploads makes the model ignore instructions, invent citations or leak data | Wrong or harmful documents | Untrusted content delimited as documents; no world-acting tools; citation checker verifies claims against sources; schema-validated output; M2: idea text, pages and files only ever as documents (never the system prompt, both provider families); outputs schema-validated and rule-checked in code with one repair call; `stated` facts must quote the user's material, invented facts allowed only as assumptions/open questions; a prompt canary must never appear in output | M1, M3, M4 | Injection test set in eval; M2: `test_agents.py` (both families, canary, repair), TC-M2.7 on qwen2.5:7b (no leak) |
| T2 | **Cost abuse**: a user or bug triggers unbounded model calls | Budget exhausted | Per-run cap (US$15 default), monthly team cap, console spend limits, rate limits per user, retry limits | M0 (ADR-001), M1 | Gateway unit tests; cost dashboard |
| T3 | **SSRF** via the page fetcher reaches internal services or cloud metadata | Data/infra compromise | `retrieval/fetch.py` (M2): http/https on 80/443 only; no credentials in URLs; each hop resolved once and **every** answer must be public (private, loopback, link-local, CGNAT, multicast, reserved, IPv4-mapped/NAT64/6to4/Teredo unwrapped); connection **pinned to the checked IP** (Host and SNI keep the name); ≤ 3 redirects, each re-checked; 2 MB streamed cap; 10 s deadline; identity encoding only; no cookies, auth or proxy env; dev-only host allow-list ignored in staging/production | M2 (link inputs), M3 (research) | `test_fetch.py` (66 tests incl. rebinding and numeric-host tricks); live: internal Compose names, metadata, loopback refused (`docs/m2/evidence.md` AC-P1.4) |
| T4 | **XSS** from model output or fetched text rendered in the UI | Session/data theft | React escaping, no `dangerouslySetInnerHTML`, sanitising Markdown renderer, strict CSP | M0 (CSP, lint), M5 | ESLint rule; XSS payload tests |
| T5 | **IDOR** between users | Confidential ideas exposed | Deny-by-default ownership checks; tests for cross-user access | M1 | Authorisation tests |
| T6 | **Secret leakage** (git, images, logs, bundle, CI) | Key misuse, cost | gitleaks (hook + CI), `.dockerignore`, redaction, no `VITE_*` secrets, no CI secrets in M0 | M0 | AC-P5.4, AC-P3.7, AC-P7.3 |
| T7 | Vulnerable or malicious dependency | Compromise | Lockfiles, pip-audit, pnpm audit, Trivy, Dependabot, SHA-pinned actions, licence check | M0 | security.yml |
| T8 | Credential stuffing / brute force | Account takeover | Argon2id, throttling per account and per IP (Nginx overwrites `X-Forwarded-For`), generic errors; breached-password check with self-signup | M1 | `test_auth.py` |
| T9 | **Session riding / theft** via the new cookie session | Actions as the victim | Double-submit CSRF token + Origin check on unsafe methods; `HttpOnly` session cookie, only its hash stored; revoke on logout | M1 | `test_auth.py` CSRF cases |
| T10 | **SSE abuse**: streams held open or used to read others' events | Resource exhaustion, data exposure | Ownership check before streaming; stream ends at terminal state; Nginx timeouts; polling fallback | M1 | AC-P6.1 (SSE in 404 test), AC-P6.2 |
| T12 | **Stored provider keys** stolen from the DB, a backup or logs, or used by another user | Spend on the user's account | AES-256-GCM, AAD binds key to user+provider, master key outside the DB, last-4 hint only, never returned, redaction patterns for common key formats, ownership check (404) on every credential and on run start | M1 | AC-P10.2, AC-P10.5 |
| T13 | **SSRF via a user-supplied provider URL** (custom / local presets) | Internal service or metadata access from the server | https + public-address check, local hosts only by allow-list (`CUSTOM_PROVIDER_HOSTS`), no redirects, timeouts, error bodies truncated | M1 (partial), M3 | `test_unsafe_urls_refused`, `test_bad_keys_and_urls_store_nothing` |
| T11 | **Worker misuse**: a stale or cancelled job keeps writing, or a crash duplicates output | Wrong/duplicate artifacts, cost after cancel | `SKIP LOCKED` claim, heartbeat + stale release, stage-version check on checkpoint (`StaleStageError`), cancel watch | M1 | TC-M1.2, TC-M1.7 live; `test_worker.py` |
| T14 | **Malicious upload**: PDF parser exploit, decompression bomb, huge or disguised file | API hang or crash, memory exhaustion, code execution in the parser | Type allow-list (.pdf/.md/.txt) + `%PDF-` magic check; 10 MB per file, 3 files, 32 MB body only on the upload route (Nginx and app); one file per multipart request; pypdf in a **separate process** (`python -I`, minimal environment) with CPU 20 s, address space 768 MB, no file writes, 32 fds, 20 s wall clock; encrypted, scanned and > 50-page PDFs refused; only extracted text kept, raw files discarded; text normalised (controls and bidi/zero-width characters removed) | M2 | `test_intake_units.py` (limits enforced in Linux), `test_api_inputs.py`; live bomb in the container: refused in 0.3 s, API unaffected |

## 4. Accepted risks (M0, M1, M2)

- Local development uses plain HTTP on `127.0.0.1` only.
- Project data is sent to Anthropic for processing; this must be stated in the user-facing
  privacy note before real users (M11).
- M1: no breached-password check yet; accounts are created only by an admin through the CLI.
- M1: the worker container runs the same image as the API (no HTTP exposure). Since M2 its healthcheck reads a heartbeat file the worker touches every 10 s.
- M1: user base URLs are resolved at validation and again at call time; DNS rebinding between the two is not prevented yet (closed by the M3 fetcher work). Production should set `CUSTOM_PROVIDER_HOSTS` to an empty or minimal list.
- M2: link fetching runs inside the API request (≤ 10 s). A user can hold one worker slot per request for that long; the per-run limit of 5 links and the run rate limit bound it. Move to the worker if abuse appears.
- M2: provider base URLs (T13) still use the M1 check without IP pinning; switching them to the M2 fetcher's pinning is planned with M3.
- M2: answers and brief edits are stored as new artifact versions; a user can create many versions of their own run (bounded by the 1 MB body limit and contract caps; autosave writes only when answers change). Revisit if storage abuse appears.
- M2: the idle pause (30 min) relies on the worker's sweep; with no worker running, waiting runs stay waiting (harmless: no cost accrues while waiting).
- M1: losing `CREDENTIAL_ENCRYPTION_KEY` makes stored provider keys unreadable (users re-enter them); key rotation CLI is planned for M11.
