# Rating FORGE's clarifying questions (M2, AC-M2.4 and AC-M2.5)

Two team members rate every question **independently** (do not discuss until both are done).

## What you get

`eval/m2/runs/<date>-<model>.md` shows each idea and the questions FORGE asked. The matching
`<date>-<model>-ratings.csv` is your rating sheet.

## How to rate

For each question, write in your column (`rater_1` or `rater_2`):

- **`y` (useful)**: the answer would change a document or a design decision for *this* idea.
  Example: "Do students pay through the app, or only record payments?" changes whether a
  payment integration is needed.
- **`n` (not useful)**: any of these:
  - the idea text already answers it (a duplicate, AC-M2.5): note `dup` in `notes`;
  - the answer would not change anything FORGE produces;
  - it is vague, leading, or two questions in one;
  - it asks about something unrelated to the idea.

Rate the question as written. Do not reward good suggestions under a weak question.

## When you are done

```bash
uv run --project backend python eval/m2/score.py eval/m2/runs/<date>-<model>
```

prints usefulness per rater and combined (useful only if **both** say `y`), agreement and
Cohen's kappa, and flags questions that may repeat the idea text. Review every flag: if the idea
text really answers it, it counts as a duplicate.

Targets: **≥ 80 % useful combined** (AC-M2.4) and **0 duplicates** across the 10 ideas
(AC-M2.5), on the model the team chooses. Record the result, the model and both raters' names in
`docs/m2/evidence.md`, including weak results.

## Blank sheet layout

| idea | question_id | question | rater_1 | rater_2 | notes |
|---|---|---|---|---|---|
| idea-01 | Q-1 | … | y / n | y / n | dup? why not useful? |
