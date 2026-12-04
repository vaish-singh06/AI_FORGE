# ADR-010: Authentication, sessions and CSRF

- **Status:** Accepted (M1 plan)
- **Date:** 2026-12-05

## Decision
- **Accounts:** no public sign-up in M1; admins create users with `make create-user`
  (`python -m forge.cli create-user`), which prompts for the password.
- **Passwords:** Argon2id (argon2-cffi defaults), length 12–128, rehash on login when parameters change.
  Unknown users are verified against a dummy hash so timing does not reveal which emails exist.
- **Sessions:** server-side rows; cookie `forge_session` holds a 256-bit random token
  (`HttpOnly; SameSite=Lax; Path=/`, `Secure` outside local/test); the database stores only its SHA-256.
  Idle timeout 12 h, absolute 7 d; rotated on every login; revoked server-side on logout.
- **CSRF:** double-submit token (`forge_csrf` cookie, `X-CSRF-Token` header, constant-time compare) on every
  unsafe request including login, plus an Origin allow-list check. `GET /api/v1/auth/csrf` issues the token.
- **Throttling:** failures counted per account and per IP in `login_attempts`; after 5 failures in 15 min each
  attempt waits 30 s, doubling to a 15 min cap; `429` with `Retry-After`; a correct password is also refused
  while locked. Generic error message for every failure.
- **Client IP:** Nginx overwrites `X-Forwarded-For` with `$remote_addr`; uvicorn trusts it (`--proxy-headers`).
- **Authorisation:** every resource lookup goes through `owned_project` / `owned_run`, which return **404** for
  other users' resources.

## Alternatives rejected
JWT in localStorage (XSS-stealable, no revocation); JWT cookies (revocation needs a denylist anyway).

## Consequences
Every request costs one indexed session lookup. Login lockout can be triggered by an attacker against a known
email (accepted for M1; mitigated by the 15-minute cap).
