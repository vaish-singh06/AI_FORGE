# Evaluation

| File | Purpose |
|---|---|
| `ideas.yaml` | The fixed idea set: 5 `dev`, 10 `held-out` (ADR-006). Frozen by tag `eval-v1`. |
| `scripts/validate_ideas.py` | Checks the set against the protocol; runs in CI. |
| `scripts/run_baseline.py` | Single-prompt baseline on dev ideas. **Local only**, costs money. |
| `baseline/<idea-id>/` | Baseline outputs: `output.md` + `meta.json`. |
| `baseline/NOTES.md` | Hand spot-check of the baseline outputs. |

## Rules

1. **Never tune prompts on held-out ideas.** Look only at `dev` ideas while developing.
2. Never edit an idea after `eval-v1`; add a new version file instead.
3. Baseline and evaluation runs use the **eval** Anthropic key, not the dev key (ADR-001).

## Running the baseline

```bash
uv run eval/scripts/run_baseline.py --dry-run     # cost estimate, no API call
uv run eval/scripts/run_baseline.py               # idea-01, idea-03, idea-05; cap US$2
```

Check current prices at <https://www.anthropic.com/pricing> first; pass
`--input-usd-per-mtok` / `--output-usd-per-mtok` if they differ from the defaults (5 / 25).
