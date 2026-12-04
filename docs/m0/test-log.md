# M0 manual test log

Format from the roadmap appendix A5. One row per execution; failed runs stay in the log.

| ID | Linked AC | Preconditions | Steps | Expected result | Actual result | Status | Evidence | Tester and date |
|---|---|---|---|---|---|---|---|---|
| TC-M0.1 | AC-M0.1 | Laptop that never ran FORGE; tools installed | Follow README from clone to running services; time it | All services up in ≤ 15 min; missing steps logged as bugs | | | | |
| TC-M0.2 | AC-M0.2 | Branch protection on (owner) | `git push origin main`; then a PR with a lint error | Push rejected; CI red; merge blocked | | | | |
| TC-M0.3 | AC-M0.3 | Keys in `.env` | `uv run scripts/check_keys.py`; remove one key; run again | OK lines; then a clear error naming the missing variable | Without a key: `FAIL ANTHROPIC_API_KEY: missing in .env`, exit 1 (search/extraction SKIP until M3) | Partial | terminal output | Claude, 2026-12-05 |
| TC-M0.4 | AC-M0.4 | Anthropic key | `uv run spikes/citation_spike.py` | ≥ 1 cited_text found word for word | | Blocked (key, Q10) | | |
| TC-M0.5 | AC-M0.5 | `eval-v1` tagged | A teammate who did not write the set labels each idea's difficulty blind | Disagreement on ≤ 3 ideas; tag exists | | | | |
| TC-M0.6 | AC-M0.6 / security | — | `git log -p --all \| grep -iE 'sk-ant\|AKIA'`; check `.gitignore` | Nothing found; `.env` ignored | 7 matches, all intentional fakes: redaction regex, 4 fake keys in redaction unit tests, gitleaks allow-list placeholder, roadmap text quoting this command. No real key. `.env` in .gitignore; gitleaks full history 0 leaks | Pass | terminal output | Claude, 2026-12-05 |
