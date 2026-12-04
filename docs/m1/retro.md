# M1 retrospective (draft — complete with the team)

## What slowed us down
- **The external key is still missing.** Q10 (Anthropic key and budget) was open at M0 and is still open,
  so P8 and two test cases are blocked again. M0's lesson, "settle external dependencies at kickoff",
  was not acted on. → Make the key a named owner's task with a date, before M2 starts.
- **A new lint rule broke old code nobody re-checked.** The P5 ban on `import anthropic` also hit
  M0's standalone scripts, which only CI's hygiene job lints. Found in P8. → After adding a lint rule,
  run every lint command CI runs, not only the backend one.
- **A rollback swallowed a write.** The first budget check raised its error inside the transaction,
  so its `llm_calls` row was rolled back. The integration test caught it. → Record first, commit, then raise.
- **Async coverage was under-reported** until coverage used greenlet concurrency.

## What worked
- One transition table drives the service, the worker and the UI stepper. Illegal moves fail in one place.
- Testing against the live stack (SIGKILL the worker, cancel mid-stage, cross-user URLs) on top of
  pytest confirmed resume, cancel and 404 behaviour under real conditions.
- Lighthouse caught a real accessibility bug (`role="log"` on a list) that unit tests could not see.
- Checking SDK parameters against the installed package, not from memory, kept the gateway correct.

## Change for M2
- Get the Anthropic key, then run `scripts/smoke_llm.py` before any M2 agent work. Record
  cost and latency in `docs/m1/measurements.md` (O8) and recheck ADR-001's per-run cap.
- Push the M1 branches and get a green GitHub CI run before starting M2.
- Decide whether TC-M1.8 means 3 attempts (current) or 3 retries.

## To add as a team
- What was hard to understand? What would you do differently?
