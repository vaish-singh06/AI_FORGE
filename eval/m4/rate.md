# Rating sheet instructions (G2, M4)

You get a CSV with one row per claim: the claim, a **quote** copied from a web page, and the page
address. Fill the `supported` column with one of:

- `yes` – the quote, read on its own, supports the claim as written (names, numbers, meaning);
- `partly` – it supports part of the claim, or a looser version of it;
- `no` – it does not support the claim, contradicts it, or the numbers differ.

Rules: judge from the quote only (open the page only if the quote is unclear); do not look at the
other rater's file or discuss rows until both files are saved; do not use your own knowledge of
whether the claim is true – only whether *this quote* supports it. Save as CSV, same columns.
Score with `uv run --project backend python eval/m4/claims_sample.py score rater1.csv rater2.csv`.
G2 passes when both raters mark at least 90% `yes`.
