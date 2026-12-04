# Security Policy

## Reporting a vulnerability

**Do not open a public issue for security problems.**

Report privately through GitHub: **Security → Report a vulnerability** on this
repository (private vulnerability reporting). Include:

- what you found and where (file, endpoint, commit);
- steps to reproduce, and the impact you expect;
- any suggested fix.

We acknowledge reports within **3 working days** and aim to fix HIGH and
CRITICAL issues within **7 days** of confirmation.

## Supported versions

Only the latest commit on `main` is supported while the project is pre-1.0.

## If a secret leaks

1. **Revoke it first**, then clean up. Removing a commit does not un-leak a secret.
   - Anthropic API key: revoke in the Anthropic Console → API keys, create a new one,
     update local `.env` files and GitHub Actions secrets.
   - GitHub token: revoke under Settings → Developer settings → Tokens.
   - Database passwords: rotate the role password and update `.env`.
2. Tell the team lead immediately.
3. Record what happened and what changed in `docs/security/incidents.md`.

## Security baseline

The rules every contribution follows are in
[`docs/security/SECURITY-BASELINE.md`](docs/security/SECURITY-BASELINE.md).
