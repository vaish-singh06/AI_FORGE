# M3 retrospective (draft — complete with the team)

## What slowed us down
- **A migration edited after it was applied.** `runs.js_renderer_opt_in` was added to 0007's
  downgrade but not its upgrade; the dev database had the old 0007, so the downgrade failed and 44
  tests broke. The ORM/migration drift test would have caught it on a fresh database. → Never edit
  an applied migration without re-running down/up on a clean database before committing.
- **A route that refused its own feature.** Renderer presets were listed but the add-key route only
  accepted `search` kinds; the API test written from the preset list found it. → For every new
  catalogue entry, one test goes through the public route.
- **Extraction leaks only real-looking pages show.** `<p hidden>` and `<noscript>` text went straight
  through trafilatura; forum replies were dropped as "comments". The 30-page set found all three. →
  Build the page set before tuning the extractor, not after.
- **A design decision missed until exit.** D11's heading/long-block splitting was in the plan but not
  in P3's acceptance criteria, so nothing tested it. → Every D-row needs either an AC or a test name
  in the plan.
- **E2E selectors and the sign-in throttle.** P1's search-key form made the providers spec's labels
  ambiguous (unnoticed because e2e was not rerun in P1), and back-to-back full e2e runs tripped FORGE's
  own brute-force limit. → Run e2e at the end of every UI phase; use exact or scoped selectors.

## What worked
- Contract and tables first (P0) with a drift test that proves it can fail.
- Recording/replay with sockets blocked, and a guard test showing the block catches real traffic.
- Proving "nothing leaks" tests can fail (hidden-text stripping disabled → 4 failures).
- Mock providers that speak the real Tavily/Brave APIs, so the real adapters ran end to end.
- The live driver (`eval/m3/live_check.py`) made the manual test plan repeatable in one command.

## Try next milestone
- Agree real search keys (Tavily or Brave free tier) and a renderer key at the M4 kickoff.
- Two raters for AC-M3.2 together with M4's claim-sample rating (one session).
- Move "fetch into run" to the worker when M4's research agents arrive.
