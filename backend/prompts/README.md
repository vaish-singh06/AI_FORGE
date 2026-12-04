# Prompts

One file per agent: `<agent>.md` with YAML front matter.

| Key | Meaning |
|---|---|
| `version` | Semantic version. **Bump it on every change** — it is part of the replay hash and is logged in `llm_calls`. |
| `model` | Must be in `forge.gateway.pricing.ALLOWED_MODELS`. |
| `max_tokens` | Output limit; also used for the worst-case budget check before each call. |
| `effort` | `low` · `medium` · `high` · `xhigh` · `max` (sent as `output_config.effort`). |

Prompt changes need their evaluation effect noted in the PR (Definition of Done).
