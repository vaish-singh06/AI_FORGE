# M3 manual test log

Format from the roadmap appendix A5. One row per execution; failed runs stay in the log. Live
runs used the Compose stack through Nginx (`localhost:5173`), rebuilt at the P6 commit, with
throwaway users from `scripts/e2e-user.sh`, the dev mock search providers (`mock` = Tavily API,
`mock-brave` = Brave API) and mock pages from the e2e mock server. The team has no Tavily, Brave or
Jina keys yet, so real-provider runs are listed as open. Driver: `eval/m3/live_check.py`
(`--internet` adds two real pages).

| ID | Linked AC | Preconditions | Steps | Expected result | Actual result | Status | Evidence | Tester and date |
|---|---|---|---|---|---|---|---|---|
| TC-M3.1 | AC-M3.1, AC-P1.1, AC-P5.1 | Mock providers A then B | Search console: "open source invoice software for small businesses" | Results show provider, rank and snippet | 7 results from `mock`, ranks 1–7, snippets shown; no warning | **Pass (mock)** | `live_check.py`; Playwright `sources.spec.ts` | Claude, 2026-12-05 |
| TC-M3.1 | AC-M3.1 | Real Tavily/Brave keys | Same | Same | Not run: no team keys yet. Adapters tested against the documented request/response shapes (`test_search.py`) | Open (keys) | — | — |
| TC-M3.2 | AC-M3.1, AC-P1.2 | Mock providers; primary down | Same query with "provider down" (mock A answers 503) | Results from the fallback; a warning is logged | Results from `mock-brave`; warning `mock: server_error` shown and logged (`search_fallback`) | **Pass (mock)** | `live_check.py`; Playwright | Claude, 2026-12-05 |
| TC-M3.2 | AC-M3.1 | Primary key invalid after saving | Revoke the primary's key, repeat | Fallback + warning | Integration test: primary returns 401 after saving → results from Brave, `tavily: auth_rejected`. (Through the UI an invalid key cannot be saved: it is checked first) | **Pass (integration)** | `test_console_search_primary_then_fallback` | Claude, 2026-12-05 |
| TC-M3.3 | AC-P2.3, TC-M3.3 | Internet; no renderer key | Fetch a Wikipedia page, a vendor pricing page, a JS-only app | Clean text for all three; the third names the fallback extractor | `en.wikipedia.org/wiki/Invoice` ok, 3,069 words, T2; `github.com/pricing` ok, 2,488 words, T1 (`path:github.com/pricing`); SPA → `unavailable: js_required` (no renderer key on the account, so nothing is sent to a third party) | **Pass for 1–2; 3 as designed without a key** | `live_check.py --internet` | Claude, 2026-12-05 |
| TC-M3.3 | AC-P2.3 | Renderer opted in + key | SPA with the renderer | Clean text, extractor `jina-reader` | Mocked renderer: clean text, extractor `jina-reader`; request count 0 without opt-in. Live Jina not run (no key) | Pass (mocked); live open (key) | `test_js_page_rendered_with_opt_in_names_the_renderer`, `test_renderer_only_with_opt_in_and_key` | Claude, 2026-12-05 |
| TC-M3.4 | AC-M3.3, AC-P3.1 | Mock pages | Fetch the same URL twice (second with `utm_source` and a fragment) | Second is a cache hit, no HTTP request | Second `cached: true`, same snapshot id, `fetches_used` +1 only | **Pass** | `live_check.py`; `test_same_url_with_noise_is_fetched_once` (counts HTTP requests) | Claude, 2026-12-05 |
| TC-M3.5 | AC-M3.6, AC-P2.1 | — | Fetch `http://127.0.0.1:8000` and `file:///etc/passwd` | Both refused with a reason | `refused: port` (the non-standard port is checked before the address; a private address on a standard port gives `private_address`, `test_private_file_and_robots_disallowed_are_refused`) and `refused: bad_url`; two `fetch_refused` events | **Pass** | `live_check.py`; `test_refusals_are_events_return_budget_and_store_nothing` | Claude, 2026-12-05 |
| TC-M3.6 | AC-M3.5, AC-P2.4 | Mock pages | Fetch a dated article and an undated landing page | First shows the correct date; second shows unknown | `2026-09-02` (JSON-LD); undated → unknown | **Pass** | `live_check.py`; 30-page fixtures (30/30 correct or unknown, 0 invented) | Claude, 2026-12-05 |
| TC-M3.7 | AC-M3.7, AC-P3.3 | New run | Set budget 3, request 5 pages | 3 fetched, 2 refused with reason budget | 3 ok, 2 `refused: budget`, one `budget_exhausted` event; the request still returns all five outcomes | **Pass** | `live_check.py`; `test_budget_three_of_five_and_caller_continues` | Claude, 2026-12-05 |

## Automated suites (same day)

| Suite | Result |
|---|---|
| Backend pytest | 625 passed, 5 skipped (3 = real-model replay, no fixtures yet; 2 = Linux-only limits); 94% coverage |
| Frontend Vitest | 61 passed; 91.4% statements, 94.1% lines; SourcesPage 100% lines |
| Playwright e2e | 8 passed on the rebuilt stack (incl. new `sources.spec.ts`) |
| Lighthouse 13.7 | Accessibility 100 on Sources, Run, Model providers (signed in) |
| Audit | pip-audit and pnpm audit 0 vulnerabilities; bandit `-ll` clean; licences OK; gitleaks no leaks |

Note: repeated full e2e runs within 15 minutes trip FORGE's own sign-in throttle (5 failed attempts
per IP per 15 minutes) because `smoke.spec.ts` deliberately signs in with a wrong password. That is
the brute-force control working; CI runs the suite once.

## What the results mean
FORGE's retrieval behaviour (fallback, reuse, hashing, paragraphs, budget, refusals, robots, dates,
tiers, isolation) passes on mocks, saved pages and two real pages. Open: runs with the team's real
Tavily/Brave/Jina keys, and the two-person judgement of clean text (AC-M3.2).
