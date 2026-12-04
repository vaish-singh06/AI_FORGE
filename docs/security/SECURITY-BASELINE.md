# FORGE security baseline

These rules apply to every pull request from M0 onwards. Where a rule is enforced by a
tool, the tool is named; a red check blocks the merge. Rules marked **(M_n_)** are
fixed now but implemented in that milestone. Changing a rule needs an ADR.

Status: **Draft, needs approval by 2 team members (AC-P7.6).** Target: OWASP ASVS 5.0 Level 1
([checklist](ASVS-L1-checklist.md)). Threats: [THREAT-MODEL.md](THREAT-MODEL.md).

## 1. Secrets

| Rule | Enforced by |
|---|---|
| Secrets are never committed. Local secrets live in `.env` (git-ignored, `chmod 600`); `.env.example` holds names and `changeme` placeholders only | gitleaks in pre-commit **and** in CI over full history; GitHub push protection |
| CI secrets live in GitHub Actions secrets; production secrets in a cloud secret manager (chosen at deployment). M0 CI uses **no** secrets | Workflow review; `permissions: contents: read` |
| The app refuses to start with placeholder secrets outside `APP_ENV=local` | `scripts/check-env.sh`, settings validation |
| Secrets are `SecretStr` in settings and never logged | log redaction processor + unit test |
| Nothing secret goes into `VITE_*` variables: they are compiled into the public bundle | review checklist; bundle grep in P5/P10 |
| Each Anthropic key is per environment (dev, eval) with a spend limit set in the Anthropic Console | ADR-001 |
| A leaked secret is **revoked first**, then cleaned up (see [SECURITY.md](../../SECURITY.md)) | incident process |

## 2. Input

- Every API input is a Pydantic model derived from `forge.api.schemas.RequestModel` (which forbids unknown fields), with explicit types, `max_length` on strings,
  bounds on numbers, enums for fixed choices.
- No SQL built from strings: only SQLAlchemy expressions / bound parameters
  (Ruff `S608`, bandit, CodeQL).
- Request bodies are capped (`MAX_REQUEST_BODY_BYTES`, 413 from middleware); trusted hosts are enforced.
- **(M2)** File uploads: size limit, type checked by magic bytes (not extension or
  `Content-Type`), page-count limit for PDFs, parsed in a separate process with a timeout.
- **(M3) Outbound fetches (SSRF):** the fetcher resolves the host first and **blocks
  private, loopback, link-local and metadata ranges** (`10/8`, `172.16/12`, `192.168/16`,
  `127/8`, `169.254/16`, `::1`, `fc00::/7`, `fe80::/10`, `100.64/10`), re-checks after
  every redirect (max 3), allows only `http`/`https` on ports 80/443, and caps size and time.

## 3. Output

- Errors are RFC 9457 problem details with no stack traces, SQL or internal paths
  (middleware + tests).
- Security headers on every response: CSP, `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`; HSTS outside local.
- React escapes by default. `dangerouslySetInnerHTML` is banned by ESLint; an exception
  needs review and a sanitiser.
- **(M5)** Markdown and model output is rendered with a sanitising renderer (no raw HTML,
  safe link protocols only).

## 4. Authentication and authorisation (built in M1, rules fixed now)

- Passwords hashed with **Argon2id** (library defaults or stronger); minimum length 12,
  checked against a breached-password list; no composition rules.
- Session cookies: `HttpOnly; Secure; SameSite=Lax`, rotated on login, server-side
  invalidation on logout; idle and absolute timeouts.
- CSRF protection on every state-changing request.
- Login rate limiting per account and per IP, with exponential backoff; generic error messages.
- **Deny by default:** every resource access checks ownership (or role) on the server.
  Tests cover access to another user's resource (IDOR).

## 5. Transport

HTTPS everywhere outside local; TLS 1.2+ only; HSTS with `max-age` ≥ 1 year once the
domain is stable. CORS allows listed origins only (never `*` with credentials).

## 6. Logging and privacy

- Structured JSON logs with a request ID; secrets and auth headers redacted.
- **No idea text, prompts, model output or personal data at INFO level.** DEBUG is
  never enabled in shared environments.
- Retention: application logs 30 days; evaluation outputs kept in the repo by design.
- **(M11)** Deleting a project deletes its data, including stored sources and runs.

## 7. LLM-specific rules

- All model calls go through one gateway module **(M1)** that enforces model allow-list,
  timeouts, retries, token limits, logging of usage, and **per-run cost caps** (ADR-001).
- Fetched web pages, uploaded files and model output are **untrusted data**. They are
  passed as clearly delimited documents, never as instructions, and never decide which
  tools run (prompt-injection rule).
- Agents get **no tools that act on the world** (no sending email, no writing to external
  systems, no shell). Tools are read-only and allow-listed.
- Model output that becomes structured data is validated against a schema before use.
- Keys are never sent to the browser; the frontend never calls the Anthropic API directly.

## 8. Dependencies

- Lockfiles (`uv.lock`, `pnpm-lock.yaml`) are committed; CI installs with `--frozen`.
- Dependabot opens weekly grouped updates for Python, npm, GitHub Actions and Docker.
- **HIGH or CRITICAL vulnerabilities are fixed before merge** (pip-audit, pnpm audit, Trivy).
- No GPL/AGPL/SSPL licences in production dependencies without an ADR
  (`scripts/check-licenses.sh`).
- A new dependency needs a reason in the PR: what it does, licence, maintenance, size.

## 9. Containers and CI/CD

- Images run as non-root, base images pinned by digest, OS packages upgraded at build,
  minimal runtime stage, no secrets in layers (`.dockerignore`), scanned by Trivy (fail
  on fixable HIGH/CRITICAL), SBOM generated with Syft.
- Compose binds ports to `127.0.0.1`, uses `read_only`, `cap_drop: [ALL]`, `no-new-privileges`.
- Workflows: `permissions: contents: read` by default; extra rights per job only; every
  action pinned to a commit SHA (`scripts/check-action-pins.sh`); no `pull_request_target`
  with PR code; untrusted event text passed via `env`, never interpolated into scripts;
  job timeouts.

## 10. Process

- `main` is protected: PR, 1 review (CODEOWNERS for security-relevant paths), green CI.
- Security findings are tracked as issues labelled `security`; HIGH/CRITICAL fixed within 7 days.
- This baseline, the threat model and the ASVS checklist are reviewed at every milestone exit.
