# M0 — Evidence log

One entry per acceptance criterion. A phase is closed only when all its rows say PASS.

| AC | Result | Evidence | Date | By |
|---|---|---|---|---|
| AC-P0.4 | PASS | `git check-ignore -v .env` → `.gitignore:2:.env` | 2026-12-05 | Claude |
| AC-P0.5 | PASS (files) | SECURITY.md, LICENSE, CODEOWNERS, PR + issue templates committed; render check pending on GitHub | 2026-12-05 | Claude |
| AC-P0.1/2/3/6 | PENDING — admin | Needs repo-owner settings, see `scripts/github-setup.md` | | |
| AC-P1.2 | PASS | `detect-private-key` blocks a file with a PEM key header | 2026-12-05 | Claude |
| AC-P1.3 | PASS | "updated stuff" rejected (exit 1); "chore: add tooling" accepted | 2026-12-05 | Claude |
| AC-P1.5 | PASS | `make help` lists every target | 2026-12-05 | Claude |
| AC-P1.1, AC-P1.4 | PENDING | Re-checked once backend and frontend exist (end of P3) | | |
| AC-P2.1 | PASS | live curl: 200 + all security headers; test `test_live_returns_ok_with_security_headers` | 2026-12-05 | Claude |
| AC-P2.2 | PASS | startup without DATABASE_URL → "database_url · Field required" | 2026-12-05 | Claude |
| AC-P2.3 | PASS | test: 500 is problem+json with request_id, no trace, security headers present | 2026-12-05 | Claude |
| AC-P2.4 | PASS | test: foreign origin gets no CORS allow header | 2026-12-05 | Claude |
| AC-P2.5 | PASS | tests: redaction by key, by value pattern, and in rendered JSON log | 2026-12-05 | Claude |
| AC-P2.6 | PASS | `/docs` 200 local, 404 production (parametrised test) | 2026-12-05 | Claude |
| AC-P2.7 | PASS | ruff clean, mypy --strict clean, 24 tests pass, coverage 91% | 2026-12-05 | Claude |
| AC-P2.8 | PASS | tests: declared and streamed bodies over limit → 413 | 2026-12-05 | Claude |
