# ADR-013: Clarification flow, idea inputs and safe link fetching

- **Status:** Accepted (M2, P0)
- **Date:** 2026-12-05
- **Deciders:** FORGE team (proposed by Claude; for team review)
- **Extends:** ADR-007 (state machine), ADR-009 (data model). Uses ADR-012 documents for untrusted text.

## Context
M2 turns a rough idea into a confirmed `IdeaBrief`. A user gives idea text, up to 5 links
and up to 3 files. FORGE asks only the questions that change the design, the user answers or
skips them, and the user confirms or edits the brief before research starts. The flow needs:
- **Waiting for the user** in two places, which must survive restarts and must not be skipped by
  a worker.
- **Untrusted input** from pages and files: a server-side request forgery (SSRF) risk when FORGE
  fetches links, parser risks with PDFs, and prompt injection in all of it.
- **Rules that hold on weak models**: question count and shape, and "nothing invented".

## Options considered
1. **One `Clarifying` stage that blocks inside the worker until answers arrive.** Simple, but
   it holds a job for minutes or days, breaks the stale-job rule (ADR-011) and loses state on restart.
2. **Clarification outside the state machine (only a UI wizard before the run starts).** No
   checkpoints or events, and research could start from an unconfirmed brief.
3. **Two user-input states in the transition table (chosen).** Works like the gates, but each
   state has its own endpoints.

## Decision
1. **States.** `Clarifying` (work) → `AwaitingAnswers` (user) → `Briefing` (work) →
   `AwaitingBrief` (user) → `Researching`. `USER_INPUT_STATES` holds the two waiting states.
   The service refuses to move a run out of them unless a user action asks for it
   (`UserActionRequiredError`): `submit_answers` and `confirm_brief`. Pause and cancel work from
   every new state. Waiting states do no work, so they cannot fail. `AwaitingAnswers → Clarifying`
   exists only for the size override (re-ask questions).
2. **Contracts.** `ClarificationSet` v1.0 (`clarification_set`) holds the draft brief, size and reason, and the
   questions. Each question has `decision`, 2–4 suggestions and a default. Answers are saved as a
   **new version** of the set, never by editing the old one in place. `IdeaBrief` v1.0 (`idea_brief`) has the
   roadmap fields plus `provenance`: `stated` needs a quote, and `answered`/`default` need a
   question id. Every string and list is capped. The M1 `IntakeBrief` 0.1 stays readable (legacy)
   so older runs still validate and deliver.
3. **Inputs.** Table `run_inputs` keeps **extracted text only**, plus metadata (SHA-256, size,
   status, truncated). Raw files are discarded. Rows are reachable only through the owning run.
4. **Safe fetcher** (`retrieval/fetch.py`, P1; the seed of M3). Only http/https is allowed. Every resolved
   address must be public, and the connection is pinned to the checked IP. Each redirect (≤ 3) is
   re-checked. Bodies are capped at 2 MB, the timeout is 10 s, and only HTML, text and PDF are accepted.
5. **PDFs** are parsed by `pypdf` in a separate process with a timeout and memory limit, after a
   magic-byte check. Encrypted and scanned PDFs are refused with a clear message.
6. **Untrusted text** (idea, pages, files) is sent only as ADR-012 `Document`s, never in the
   system prompt. Outputs are schema-validated, and question rules and provenance quotes are checked
   in code, with one repair call before the stage fails.
7. **Idle pause.** `runs.last_user_activity_at` starts when a run begins waiting. After 30
   minutes without activity a sweeper pauses the run with reason `idle`. Resume returns to the same
   waiting state.
8. **Size override** (D10, migration 0005). `runs.size_override` holds the size the user chose.
   The run goes back to `Clarifying`; the draft brief is kept and only the questions are asked
   again for the new size. A `size_changed` event records it.
9. **One-click "Skip all"** (AC-M2.8, migration 0006). Submitting with `skip_rest` and `confirm`
   fills every answer with its default and sets `runs.auto_confirm_brief`. When the merge step
   finishes, the run passes `AwaitingBrief` and is confirmed at once (`brief_confirmed` with
   `auto: true`), so research starts without a second click. The flag is cleared after use. The
   brief stays viewable and editable; an edit makes a new version. "Skip the rest" (some
   questions answered) still stops for review.
10. **Brief versions.** The brief the model proposes is v1. Edits made before confirming create v2
    (artifacts are never edited in place), so the confirmed version can be v2. The roadmap's
    TC-M2.5 says "v1 is saved with the edits"; this is a recorded deviation.

## Consequences
- The one transition table still drives the service, the worker and the stepper. Skipping
  clarification or researching an unconfirmed brief fails in one place.
- A stub run now needs two user actions before Gate A. Tests use the `through_intake` helper. The
  web flow gets its own pages in P4, and until then the e2e run test stops at `AwaitingAnswers`.
- Downgrading past `0004_intake` deletes M2-only rows (runs in the new states, their events and
  jobs). This is acceptable before any production data exists.
- Revisit when M3 builds full retrieval on the fetcher, and if users ask to keep original files.
