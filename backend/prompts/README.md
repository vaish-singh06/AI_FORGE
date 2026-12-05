# Prompts

One file per agent: `<agent>.md` with YAML front matter.

| Key | Meaning |
|---|---|
| `version` | Semantic version. **Bump it on every change** — it is part of the replay hash and is logged in `llm_calls`. |
| `max_tokens` | Output limit; also used for the worst-case budget check before each call. |
| `effort` | `low` · `medium` · `high` · `xhigh` · `max`. A hint: adapters send it where the provider supports it (Anthropic `output_config.effort`). |

Prompts never name a model. The model is the user's choice for each run (ADR-012), so write prompts that work on any capable model.

Prompt changes need their evaluation effect noted in the PR (Definition of Done).

## M4 research prompts (ADR-015)

| File | Agent | Output |
|---|---|---|
| `research_planner.md` | planner | `ResearchPlan`: per mission 3–6 queries, 2–5 questions |
| `scout.md` | every scout | `ExtractedClaims`: claims with source key, paragraphs, verbatim quote |
| `dedup_judge.md` | deduplication (borderline pairs) | `DedupVerdicts` |
| `contradictions.md` | contradiction pass per mission | `ConflictList` |
| `missions/A.md` … `missions/F.md` | — | FORGE's own mission text, sent after the documents in the scout's message (not system prompts, so the system prompt and brief stay a shared cacheable prefix, D14) |
