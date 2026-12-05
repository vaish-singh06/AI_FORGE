# M2 retrospective (draft — complete with the team)

## What slowed us down
- **Small local models can't meet FORGE's quoting rules.** qwen2.5:3b marked everything assumed;
  qwen2.5:7b paraphrased quotes, then marked stated features as assumed. FORGE refused both, as
  designed, but that leaves question quality unmeasured. → Choose the evaluation model at the start
  of a milestone, not at the end.
- **Machine limits.** 7B needed more Docker memory than was set (4.7 GB free); raising it to
  11.9 GB fixed that. Ollama's JSON-schema mode also failed on our contracts (grammar errors), so
  the Ollama preset uses schema-in-prompt.
- **A test that proved nothing.** The M1 secrets-in-logs test ran at WARNING with the logger bound
  to an old stdout, so it saw an empty log and passed. → Every "nothing leaks" test first asserts it
  can see the output.
- **An AC read too loosely.** "Skip all" produced a brief to review, but AC-M2.8 says a confirmed
  brief in one click. Found only in the exit audit. → Check each AC's exact words at the end of the
  phase that implements it.
- **Migration CHECK lists.** A new event type failed the `run_events` CHECK until the migration
  updated it. → New event types and states always come with a migration and a downgrade test.

## What worked
- Contract-first (P0) made the validators, stubs and UI agree from the start.
- The safe fetcher and sandboxed PDF parsing were tested against real attacks (rebinding, PDF bomb)
  in the container, not only in unit tests.
- Stubs that pass the same validators let the full flow, including e2e, run without any model.
- Running Lighthouse and keyboard-only e2e during P4 kept accessibility at 100.

## Try next milestone
- Write the milestone's audit section (`docs/AUDIT-PLAN.md`) together with its implementation plan.
- Agree the real model and the raters in the kickoff.
