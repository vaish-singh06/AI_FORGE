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

## M3: extraction quality (AC-P6.2)

The 30 fixture pages live in `backend/tests/fixtures/pages/` (rebuild with
`python eval/m3/build_pages.py`; synthetic pages modelled on real page types, see its docstring).
The automatic checks run in the backend suite (`tests/unit/test_extraction_fixtures.py`). For the
human judgement:

1. `uv run --project backend python eval/m3/extraction.py sheet` writes
   `eval/m3/runs/<date>-extraction.html` (page as a reader sees it | text FORGE extracted) and an
   empty `<date>-extraction-ratings.csv`.
2. Two people, independently, write `y`/`n` per page in their column (rule in the script's
   docstring).
3. `uv run --project backend python eval/m3/extraction.py score eval/m3/runs/<date>-extraction-ratings.csv`
   prints the share both call clean (target ≥ 90%) and their agreement.

## M4 (research agents)

`eval/m4/research.py` measures the research stage on the five dev ideas (needs a capable model
key and a search key; spends real money within the run cap). `eval/m4/claims_sample.py` draws the
G2 sample and scores two raters (`eval/m4/rate.md`). Results go to `eval/m4/runs/`.
