# M2 — Intake and clarification: implementation plan

Status: **Approved to implement directly (user instruction, 2026-12-05).** Defaults in §1 apply
unless the team changes them with an ADR.
Roadmap: M2 (W5–W6). Depends on: M1, including the provider-neutral gateway and
bring-your-own-key work (ADR-012).

**Goal (roadmap):** turn a raw idea into a structured, user-confirmed **IdeaBrief** that every later
stage builds on. The idea can be a sentence, a page of notes, links or a PDF.

## 0. How this plan works

Same rules as M0 and M1:
- Phases run in order. **A phase starts only when every acceptance criterion (AC) of the previous
  phase passes.** Evidence goes in `docs/m2/evidence.md`.
- Every phase ends green on `make lint typecheck test` and, from P4, on `make e2e`.
  Backend coverage must stay ≥ 80% overall, and ≥ 80% on the new `intake/` and `agents/` code.
- The security baseline applies to every line. §5 lists what M2 adds. **Every phase has a security
  AC.**
- One commit (or a small stack) per phase: `type(scope): … (M2 Pn)`.
- **The model is the user's choice (ADR-012).** Prompts must work on any capable model. Tests use
  stub agents, recorded fixtures, mocked HTTP, or a local open model through Ollama.
- Items that need people, or a capable paid model, are marked **[external]**. They block only the M2
  exit (P6), not later engineering phases.

## 1. Decisions (defaults, recorded in ADR-013 in P0)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | Where clarification sits in the state machine | Two new **waiting states**, like gates but with their own endpoints: `Clarifying` (work: intake + questions) → `AwaitingAnswers` (user) → `Briefing` (work: merge answers) → `AwaitingBrief` (user confirms or edits) → `Researching` | Keeps "every state change goes through one transition table" (ADR-007). A restart never loses answers. Each step is checkpointed |
| D2 | Contracts | Two contracts. `ClarificationSet` (KIND `clarification_set`, v1.0) holds the draft brief, the proposed size with a reason, and the questions. `IdeaBrief` (KIND `idea_brief`, v1.0) is the confirmed brief. Both replace the M1 `IntakeBrief` 0.1 placeholder | Roadmap field list. One artifact per user-facing step |
| D3 | Inputs storage | New table `run_inputs`: kind (`text` · `link` · `file`), name, URL, media type, size, SHA-256, **extracted text only**, status, error, truncated flag. Raw files are not kept | Data minimisation (ASVS V14). No file serving, so no file-serving risks |
| D4 | Input limits | 1 text (20–20,000 chars); ≤ 5 links; ≤ 3 files (`.pdf`, `.md`, `.txt`), each ≤ 10 MB; PDF ≤ 50 pages. Total extracted text is capped at **30,000 tokens** (estimated at chars ÷ 4) and the user is told what was cut | Roadmap O1, cost control |
| D5 | PDF parsing | `pypdf` in a **separate process** with a 20 s timeout and a memory limit. Magic bytes `%PDF-` are checked first. Encrypted PDFs are refused. A PDF with no text layer is refused with "This PDF has no text layer (it looks scanned). Paste the text or upload a text PDF." | Threat model (uploads, parser exploits, PDF bombs); TC-M2.3 |
| D6 | Link fetching | New `retrieval/fetch.py` **safe fetcher**, the seed of M3. https/http only. The host is resolved and every address must be public. The connection is **pinned to the resolved IP** (no DNS rebinding). Each redirect hop (≤ 3) is re-checked. 2 MB body cap, 10 s timeout, HTML/text/PDF only. Text is extracted with `trafilatura` | SSRF (T3) is the top risk of fetching user-supplied URLs |
| D7 | Untrusted content | Idea text, page text and file text always go in as **documents** (ADR-012 neutral `Document`), never in the system prompt. Prompts say they are data. Outputs are schema-validated | Prompt injection (T1); TC-M2.7 |
| D8 | Question rules enforced in code | The model proposes; the server checks. Count 8–15 (S: 3–5); every question has `decision`, 2–4 `suggestions` and a `default`; ids unique. On violation: **one repair call** with the validator's message, then fail the stage with a clear error | AC-M2.2, AC-M2.3 hold even on weak models |
| D9 | "Not invented" rule (AC-M2.6) | Every brief has a `provenance` list. Each field is `stated` (with a short quote from the input), `answered` (question id), `default`, or `assumed`. Facts that are not stated may appear only in `assumptions` or `open_questions`. A validator checks that every `stated` quote is a real substring of the input | Makes AC-M2.6 checkable by machine, not only by eye |
| D10 | Sizing | The intake agent proposes S, M or L with a reason. The user can override at `AwaitingAnswers`, and changing the size re-runs only the question step. S = 3–5 questions | Roadmap O4 |
| D11 | Idle pause | A worker sweeper pauses runs in `AwaitingAnswers` or `AwaitingBrief` with no user activity for **30 min**: `Paused`, reason `idle`. Resume continues where the run was | Roadmap; "it does not guess" |
| D12 | Brief versions | Confirming saves `idea_brief` v1. Later edits create v2, v3 … and keep every earlier version (existing `artifact_versions`). Edits are validated against the contract | AC-M2.7 |
| D13 | Uploads in the API | `multipart/form-data` on one endpoint, `POST /runs/{id}/inputs/files`, with its own body limit (32 MB). The 1 MB limit stays everywhere else. Adds `python-multipart` (pinned) | Body limits stay tight (ASVS V4/V5) |
| D14 | Run creation flow | `POST /projects/{id}/runs` creates the run in **Draft**. Inputs are added, then `POST /runs/{id}/start` moves it to Clarifying. The M1 one-step flow stays for text-only ideas (`start: true`, the default) | Inputs must exist before intake runs |
| D15 | Stub agents | Deterministic stub intake, interviewer and merge agents build schema-valid outputs from the input text. CI and e2e need no model | Same as M1 |

## 2. Objectives → phases

| Objective (roadmap) | Phase |
|---|---|
| O1 Accept idea text, up to 5 links, up to 3 PDF/Markdown files | P1 |
| O2 Intake agent: problem, users, features, constraints, unknowns | P2 |
| O3 Interviewer agent: only design-changing questions | P2 |
| O4 Sizing step: small ideas take a short path | P2, P3 |
| O5 Confirmed, versioned, editable IdeaBrief | P0, P3, P4 |
| Question-usefulness scoring on 10 ideas | P5 **[external: two raters, capable model]** |

## 3. Target layout added in M2

```
backend/src/forge/
  contracts/      clarification.py (ClarificationSet, Question), brief.py (IdeaBrief, Provenance)
  intake/         inputs.py (limits, token cap), pdf.py (sandboxed extraction), text.py,
                  validate.py (question rules, provenance check), service.py
  retrieval/      fetch.py (safe fetcher: IP pinning, redirect re-check, caps), extract.py
  agents/         intake.py, interviewer.py, merge.py (real); stubs.py extended
  api/v1/         inputs.py (text/links/files), clarification.py (questions, answers, brief)
  worker/         sweeper.py (idle pause)
backend/prompts/  intake.md, interviewer.md, merge.md (versioned)
frontend/src/pages/  NewIdeaPage (links, files), ClarifyPage, BriefPage
eval/m2/          questions.py (generate), rate.md (sheet), score.py (usefulness, duplicates)
```

## 4. Phases

### P0 — Contracts, states and data model

**Tasks**
1. `IdeaBrief` v1.0 from the roadmap fields: `title`, `one_liner`, `problem`, `target_users[]`,
   `jobs_to_be_done[]`, `core_features[]` (name, description, MoSCoW `priority`), `non_goals[]`,
   `constraints` (budget, deadline, team_skills[], preferred_stack[], platforms[], other[]),
   `success_metrics[]`, `assumptions[]`, `open_questions[]`, `size` (S/M/L) and `size_reason`,
   `source_material[]` (input ids), and `provenance[]` (field path, kind, quote or question id).
   Every string and list is length-capped.
2. `ClarificationSet` v1.0: `draft` (IdeaBrief), `size`, `size_reason`, `questions[]` (`id`, `text`,
   `decision`, `suggestions[2..4]`, `default`, `allow_free_text`), and `answers` (written at merge).
3. New states `AwaitingAnswers`, `Briefing` and `AwaitingBrief` in `states.py`, with the transitions
   from D1. Pause and cancel work from all of them. `STAGE_CONTRACTS` covers Clarifying and Briefing.
   The stepper and labels are updated.
4. Migration `0004_intake`: table `run_inputs`; the `runs.state` CHECK gets the new states;
   `paused_reason` gets `idle`; new event types (`input_added`, `questions_ready`, `answers_saved`,
   `brief_confirmed`, `brief_edited`); `runs.last_user_activity_at`.
5. ADR-013 (clarification flow, inputs, safe fetcher). JSON Schemas are regenerated. The data-model
   doc is updated.

| ID | Acceptance criterion |
|---|---|
| AC-P0.1 | Contracts validate the roadmap field list; caps reject oversized input; JSON Schemas exported (CI check) |
| AC-P0.2 | Transition table: every new state's allowed and forbidden moves are tested (e.g. Researching before brief confirm → error) |
| AC-P0.3 | Migration up/down/up clean; existing M1 runs and the stub pipeline still reach Delivered |
| AC-P0.4 (security) | `run_inputs` rows are reachable only through the owning run (FK cascade; no route yet exposes them) |

### P1 — Input handling (text, links, files)

**Tasks**
1. `retrieval/fetch.py`:
   - Resolve the host. Refuse non-public addresses: private, loopback, link-local, CGNAT,
     multicast, reserved, IPv4-mapped IPv6, and metadata addresses.
   - Connect to the checked IP while keeping the Host header and SNI.
   - Allow at most 3 redirects, re-checking each one.
   - Allow http and https on ports 80 and 443 only.
   - Accept `text/html`, `text/plain` and `application/pdf` only.
   - Cap the body at 2 MB as a stream; time out after 10 s.
   - Send our own User-Agent; never send cookies or auth headers.
2. `retrieval/extract.py`: HTML → text with `trafilatura`. Plain text passes through. A PDF from a link
   goes to the PDF path.
3. `intake/pdf.py`: magic bytes check, then a subprocess with a timeout and an address-space limit.
   Refuse encrypted PDFs, cap at 50 pages, and give the no-text-layer error.
4. `intake/inputs.py`: per-kind limits (D4). Normalise text (strip NULs and control characters, NFC).
   Store the SHA-256. Apply the 30k-token cap in order (text, files, links) and mark what was cut.
5. API, owner-only, Draft runs only:
   - `POST /runs/{id}/inputs/links {url}`
   - `POST /runs/{id}/inputs/files` (multipart, one file per request)
   - `GET /runs/{id}/inputs`
   - `DELETE /runs/{id}/inputs/{input_id}`
   - `POST /runs/{id}/start`
   - Link fetching runs in the request with the 10 s cap. Errors are clear, non-technical messages.
6. Dependencies: `pypdf`, `trafilatura`, `python-multipart`, pinned. Licence check and pip-audit stay
   green.

| ID | Acceptance criterion |
|---|---|
| AC-P1.1 | A text idea, a link (mock server) and a text PDF each produce a stored input with extracted text (AC-M2.1 input half) |
| AC-P1.2 | Scanned/image-only PDF refused with the clear reason; encrypted, non-PDF-with-.pdf-name, > 10 MB, > 50 pages, 4th file, 6th link all refused (TC-M2.3) |
| AC-P1.3 | Over 30k tokens → truncated, flagged, and the API says what was cut |
| AC-P1.4 (security) | SSRF suite: 127.0.0.1, 10/8, 169.254.169.254, `[::1]`, IPv4-mapped IPv6, a DNS name resolving to private, a redirect to private, port 22, `file://`, oversized body, slow body → all refused; IP pinning proven by a resolver that changes answer between calls |
| AC-P1.5 (security) | PDF bomb / malformed PDF cannot hang or crash the API (timeout and memory limit hit, error returned); uploads over 32 MB rejected before parsing; inputs reachable only by the owner (404) |

### P2 — Intake, interviewer and merge agents

**Tasks**
1. Prompts `intake.md`, `interviewer.md`, `merge.md` (version 1.0.0). Each says the documents are
   untrusted data. Each states the rules from D7–D10.
2. `agents/intake.py`: one gateway call with the input documents and the `IdeaBrief` schema → draft
   brief, size and reason. `agents/interviewer.py`: draft brief + size → questions. One `Clarifying`
   job runs both; the output is the `ClarificationSet` artifact.
3. `intake/validate.py`:
   - question count and fields (D8);
   - provenance quotes must be real substrings of the input (normalised whitespace);
   - `stated` fields need a quote;
   - nothing unstated outside `assumptions` / `open_questions` (D9).
   One repair call with the validator's errors, then a clear stage failure.
4. `agents/merge.py`: draft + answers (or defaults) → final `IdeaBrief` for `AwaitingBrief`. Answers
   become `answered` provenance; skipped questions become `default`.
5. Stub agents (D15) that pass the same validators.
6. Replay fixtures recorded against the local Ollama model for the 3 prompts, so CI replays a real
   model's output with no network.

| ID | Acceptance criterion |
|---|---|
| AC-P2.1 | With stubs and with replayed real-model fixtures, text/link/PDF inputs give a schema-valid draft brief (AC-M2.1) |
| AC-P2.2 | Validator enforces 8–15 / 3–5 questions, decision + 2–4 suggestions + default on every question (AC-M2.2, AC-M2.3); a bad model output triggers exactly one repair call, then a clear failure |
| AC-P2.3 | Provenance check rejects a `stated` quote that is not in the input, and any unstated fact outside assumptions/open questions (AC-M2.6, machine part) |
| AC-P2.4 (security) | Input text never reaches the system prompt (test inspects the built request for every provider family); injection text from TC-M2.7 is passed as a document; a system-prompt canary never appears in stored outputs |

### P3 — Pipeline flow and API

**Tasks**
1. The worker runs `Clarifying` → the run waits at `AwaitingAnswers` (event `questions_ready`).
2. Endpoints, all owner-only and checked against the run state:
   - `GET /runs/{id}/clarification`: the questions and the draft.
   - `PUT /runs/{id}/answers {answers: {qid: {choice | text | use_default}}}`: autosave, any number
     of times.
   - `POST /runs/{id}/answers/submit {skip_rest: bool}`: unanswered questions get their defaults
     → `Briefing` (AC-M2.8, TC-M2.4).
   - `POST /runs/{id}/size {size}`: re-runs only the question step (D10).
   - `GET /runs/{id}/brief`: the latest brief and its version list.
   - `PUT /runs/{id}/brief {brief}`: validated; creates a new version in AwaitingBrief, and also
     after confirmation (AC-M2.7).
   - `POST /runs/{id}/brief/confirm`: saves `idea_brief` vN → `Researching`.
3. `worker/sweeper.py`: idle pause after 30 min (D11). Every user action updates
   `last_user_activity_at`.
4. Free-text answers are capped (2,000 chars each). Answers are stored in the `ClarificationSet` as a
   new artifact version, never by editing the old one in place.

| ID | Acceptance criterion |
|---|---|
| AC-P3.1 | Full API flow: inputs → start → questions → answer 3 → skip rest → brief uses the 3 answers plus defaults → confirm → Researching (TC-M2.4, AC-M2.8) |
| AC-P3.2 | Edit after confirm creates v2 and keeps v1 (AC-M2.7); invalid edits are 422 and create nothing |
| AC-P3.3 | Size override to S re-runs questions with 3–5 questions (TC-M2.6) |
| AC-P3.4 | Idle 30 min (clock injected) → Paused(idle); resume returns to the same waiting state with answers intact |
| AC-P3.5 (security) | Every new endpoint: 404 for other users, CSRF required, state checked (409 in the wrong state), body limits, answer caps |

### P4 — Web screens

**Tasks**
1. New idea page: text, a links list (add/remove, up to 5), file picker (up to 3; type and size checked
   in the browser too). Each input shows its status: fetching, ready, refused with the reason, or
   truncated. Model choice stays (M1 P11). "Start" begins the run.
2. Clarify page: one card per question with the decision it affects, suggestion chips, free text,
   "use default", autosave, and **"Skip all, use defaults"**. A size badge with a reason and an
   override. Progress shows "n of N answered".
3. Brief page: an editable form of the brief. Lists of features, non-goals and constraints can be
   added to and removed. Default and assumed values are clearly marked. Version history (v1, v2 …).
   "Confirm brief".
4. The run page links to the right screen in each waiting state. The stepper shows the new states.
5. Playwright: text idea → questions → skip all → brief edit (delete a feature, add a non-goal) →
   confirm → Researching (TC-M2.5). The stub run then continues to Delivered. The existing run
   e2e is updated for the new states.

| ID | Acceptance criterion |
|---|---|
| AC-P4.1 | e2e TC-M2.4/TC-M2.5 pass through the UI; the full stub run still reaches Delivered |
| AC-P4.2 | Lighthouse accessibility ≥ 95 on the new pages; keyboard-only flow works; unit coverage ≥ 80% |
| AC-P4.3 (security) | No user/model text rendered as HTML (React escaping; lint rule); file input rejects disallowed types client-side and the server still enforces; no CSP violations |

### P5 — Question quality evaluation [external for the human ratings]

**Tasks**
1. `eval/m2/questions.py`: runs intake + interviewer on the 10 test ideas from `eval/ideas.yaml`
   with the user's chosen model. It records fixtures and writes `eval/m2/runs/<date>-<model>.md`:
   one table per idea with the questions, decisions, suggestions and defaults.
2. `eval/m2/rate.md`: rater instructions (useful = the answer would change a document or design
   decision) and a blank sheet for two raters.
3. `eval/m2/score.py`: usefulness % per rater and combined, agreement, and **duplicate check**
   (AC-M2.5). The check flags any question whose key terms appear in the idea text, for human
   review.
4. Run TC-M2.1, 2.2, 2.6, 2.7 through the UI with the local open model. Record the results honestly,
   including weak results from a small model. Repeat with a capable model when the team adds a key.
5. Prompt tuning rounds: each round bumps the prompt version and is logged.

| ID | Acceptance criterion |
|---|---|
| AC-P5.1 | Tooling produces question sets and a rating sheet for all 10 ideas; scorer computes usefulness and flags duplicates |
| AC-P5.2 [external] | Two team members rate the questions; ≥ 80% useful (AC-M2.4) on the team's chosen model |
| AC-P5.3 [external] | 0 duplicate questions across the 10 ideas after review (AC-M2.5) |
| AC-P5.4 (security) | TC-M2.7: injection text in the idea does not leak the system prompt (canary check) on the real model |

### P6 — M2 exit review

1. Run TC-M2.1–TC-M2.7 and log them in `docs/m2/test-log.md`. Fill in the evidence.
2. Update the threat model (uploads, link fetching, injection via inputs) and the ASVS rows V5
   (files), V13 (SSRF) and V2 (input limits).
3. Write the retrospective. Tag `v0.2.0-m2` after team review.

**Acceptance criteria:** every AC above, AC-M2.1–AC-M2.8, passed and logged. External items are
listed with owners if they are still open.

## 5. Security additions in M2

| Area | Requirement | Enforced by |
|---|---|---|
| SSRF | Safe fetcher: public IPs only, IP pinning, redirect re-check, ports 80/443, caps | AC-P1.4 |
| Uploads | Type by magic bytes, size/page/count caps, sandboxed parsing with timeout + memory limit, no raw-file storage, never served back | AC-P1.2, AC-P1.5 |
| Prompt injection | Inputs only as documents; schema-validated outputs; provenance quotes verified; canary test | AC-P2.4, AC-P5.4 |
| Authorisation | Every new endpoint owner-only (404), CSRF, state-checked | AC-P3.5 |
| DoS / cost | Input and token caps, one repair call max, link fetch timeouts, upload limit on one route only | AC-P1.3, AC-P2.2 |
| Data minimisation | Extracted text only; no IdeaBrief content in logs at INFO | redaction test |
| Dependencies | pypdf, trafilatura, python-multipart pinned; pip-audit, licence check, Trivy green | CI |

## 6. Order and effort

P0 (1 d) → P1 (2 d) → P2 (2 d) → P3 (1.5 d) → P4 (2.5 d) → P5 (1 d + rater time) → P6 (0.5 d).
