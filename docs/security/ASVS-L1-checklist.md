# OWASP ASVS 5.0 Level 1 — FORGE checklist

Status: **Draft, needs approval by 2 team members (AC-P7.6).**

This list is grouped by the ASVS 5.0 chapters. Each row summarises what the Level 1
requirements in that area ask of FORGE. **Before the M11 security review, map each row
to the exact requirement IDs from the official ASVS 5.0 document**
(<https://owasp.org/www-project-application-security-verification-standard/>). The IDs
are not copied here from memory, so none are invented.

Legend: ✅ done (with evidence) · 🔜 planned in milestone · N/A not applicable.

| Chapter | Requirement (summary) | Status | Where / evidence |
|---|---|---|---|
| V1 Encoding & Sanitization | Output encoded for its context; no raw HTML from users or models | ✅ M0 (React escaping, ESLint ban) · ✅ M2 brief/questions rendered as text (`<img onerror>` test) · ✅ M3 snapshot text and titles rendered as text only (Vitest: no `<img>`/`<b>` from page text; API keeps `<img …>` as literal text) · ✅ M4 claims, quotes and page titles rendered as text; the quote highlight is a `<mark>` over text slices (Vitest: `<img onerror>` literal, no HTML) · 🔜 M5 sanitised Markdown | AC-P3.5; M2 AC-P4.3; M3 AC-P5.3; M4 AC-P6.4 |
| V1 | Parameterised queries only; no string-built SQL or shell commands | ✅ M0 | SQLAlchemy; Ruff `S`, bandit, CodeQL |
| V2 Validation & Business Logic | Server-side validation of all input against an allow-list schema | ✅ M0 (pattern) · ✅ M2 intake endpoints: answers ≤ 2,000 chars and ≤ 15, size enum, brief must pass the IdeaBrief contract (422 with locations only, no values echoed), unknown fields refused; idea text ≤ 20,000; input/token caps | Pydantic `extra="forbid"`; M2 AC-P3.5, AC-P1.3 |
| V2 | Business limits (run cost caps, rate limits) enforced server-side | ✅ M1 · ✅ M3: search calls checked against the run cap before sending; search console 10/min per user (11th → 429); fetch budget 0–1000 atomic; ≤ 5 URLs per fetch request · ✅ M4: at most 4 concurrent model calls per run, per-scout USD/page budgets, ≤ 2 rounds, claim and quote length caps, evidence filters allow-listed (422), research shares 0–1 and locked once research starts | AC-P5.2 budget pause before any request; run-creation rate limit (AC-P6); M3 AC-P1.3, AC-P1.4, AC-P3.3, AC-P5.3; M4 AC-P2.4, AC-P2.5, AC-P6.4 |
| V3 Web Frontend Security | CSP, `X-Content-Type-Options`, frame protection, referrer policy | ✅ M0 | AC-P2.x, AC-P3.4 |
| V3 | Cookies `Secure`, `HttpOnly`, `SameSite`; HSTS | ✅ M1 cookies (`HttpOnly`, `SameSite=Lax`, `Secure` outside local) · 🔜 deploy HSTS | `test_auth.py` |
| V4 API & Web Service | Correct content types; reject unexpected methods; body size limits | ✅ M0 | middleware tests |
| V5 File Handling | Size, type (magic bytes) and count limits on uploads; files not executed or served from web root | ✅ M2: allow-listed extensions + magic bytes, 10 MB/file, 3 files, 32 MB body on the upload route only, sandboxed parser, raw files discarded (never stored or served), display names stripped of paths | AC-P1.2, AC-P1.5 |
| V6 Authentication | Password length ≥ 12, breached-password check, no composition rules, rate-limited login | ⚠️ M1 partial: length 12–128, no composition rules, throttling per account and per IP, generic errors ✅ · breached-password check 🔜 with self-signup (M1 accounts are admin-created via CLI) | `test_auth_units.py`, `test_auth.py` |
| V6 | Default credentials absent; secure password storage (Argon2id) | ✅ M0 no default creds · ✅ M1 Argon2id, constant-time dummy verify for unknown emails | `check-env.sh`, ADR-010 |
| V7 Session Management | Session tokens random, rotated at login, invalidated at logout, timeouts | ✅ M1: 256-bit tokens, only SHA-256 stored, new token per login, server-side revoke on logout, 12 h idle / 7 d absolute; CSRF double-submit + Origin check | ADR-010, `test_auth.py` |
| V8 Authorization | Deny by default; checks on every resource on the server (no IDOR) | ✅ M1: every route requires a session; ownership checked in the query; 404 for others' resources · ✅ M3: sources, snapshot, paragraph, fetch and retrieval-settings routes owner-only through the run (404, hash never echoed); search keys scoped by `kind`; tiers are read-only config (no write route) · ✅ M4: claims, contradictions, scouts and research settings owner-only through the run (404, signed out 401); a claim is not reachable through another run's URL | `test_other_user_gets_404_everywhere` (13 endpoints), TC-M1.6 live; M3 AC-P3.6, AC-P4.3, `test_owner_only_and_csrf`; M4 `test_other_user_and_signed_out` |
| V9 Self-contained Tokens | Signed, validated tokens if used | N/A unless JWTs adopted (ADR needed) | — |
| V10 OAuth and OIDC | Secure OAuth flows | N/A (no OAuth planned) | — |
| V11 Cryptography | Approved algorithms only; no home-made crypto | ✅ M1: provider keys AES-256-GCM (`cryptography`), random 96-bit nonce, user+provider bound AAD, master key from env only; Argon2id passwords · ✅ M3: search and renderer keys stored the same way (a key copied to another provider's row does not decrypt); snapshot IDs are SHA-256 of the stored text | `test_providers_units.py`, ADR-012; M3 AC-P1.4, AC-P3.2 |
| V12 Secure Communication | TLS 1.2+ for all external traffic, certificate validation on outbound calls | ✅ outbound (SDK defaults; M3 pinned transport keeps TLS verification with the real host name as SNI) · 🔜 deploy for inbound | Baseline §5; M3 `test_public_address_is_pinned_with_host_and_sni` |
| V13 Configuration | No secrets in code; production disables debug/docs; dependencies patched | ✅ M0 | gitleaks, `/docs` off outside local, security.yml |
| V13 | Outbound requests restricted (SSRF) | ✅ M2 link inputs: pinned, public-only safe fetcher (T3) · ✅ M3: provider base URLs, search and renderer calls through `PinnedTransport` (T13 closed); research fetches add robots.txt, refusal events, per-host limit 4 | AC-P1.4; `test_fetch.py`; M3 AC-P2.1, AC-P2.5, `test_transport.py` |
| V14 Data Protection | Sensitive data not in logs, URLs or caches; minimal data sent to third parties | ✅ M0 (redaction) · ✅ M3: search queries stored only as SHA-256; no query text or keys in logs (INFO logs captured and checked); research URLs reach the third-party renderer only with per-run opt-in and the user's key; private inputs never enter the shared page cache · 🔜 M11 privacy note | log redaction test; M3 AC-P1.4, AC-P2.5, AC-P3.6 |
| V15 Secure Coding & Architecture | Dependencies inventoried (SBOM) and free of known high-risk vulnerabilities | ✅ M0 | Syft SBOM, Trivy, pip-audit, pnpm audit |
| V16 Security Logging & Error Handling | Errors without internal detail; security events logged with request ID | ✅ M0 errors · ✅ M1 auth events (`login_ok`, `login_failed`, `login_throttled`) | problem-details tests |
| V17 WebRTC | — | N/A | — |
