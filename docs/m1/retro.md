# M1 retrospective (draft — complete with the team)

## What slowed us down
- **A late product decision changed the gateway.** "No dependency on one model or provider" arrived after
  P9. The single gateway kept the change contained: two adapters, an encrypted credential table and a
  model picker, and nothing outside `gateway/` needed to change. → Put "which vendors may we depend on"
  in the kickoff checklist.
- **The vendor-key blocker went away instead of being solved.** With bring-your-own-key and a local
  open model, P8 ran with no vendor account. A capable cloud model is still needed to judge output
  quality from M2 on.
- **A pinned dependency had known CVEs.** `cryptography` was pinned to 46.x in P10 and `make audit`
  found 7 known CVEs. → Run `make audit` at the end of every phase that adds a dependency, not only
  at exit.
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
- The end-to-end test caught a real UX bug unit tests missed: the header stayed signed out after login.
- Lighthouse caught a real accessibility bug (`role="log"` on a list) that unit tests could not see.
- Checking SDK parameters against the installed package, not from memory, kept the gateway correct.

## Change for M2
- Get one capable cloud model key from the team, so prompt quality can be judged (M2 P5). The
  0.5B local model proves the plumbing but not the quality.
- Push the M1 branches and get a green GitHub CI run before starting M2.
- Decide whether TC-M1.8 means 3 attempts (current) or 3 retries.

## To add as a team
- What was hard to understand? What would you do differently?
