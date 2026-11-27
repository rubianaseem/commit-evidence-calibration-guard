# CLAUDE.md

Context for Claude Code (and other coding agents) working in this repo.

## What this is
Slice 2 of a deal-evidence flagship. A guard (provenance + evidence shape) runs before slice 1's extract/validate/assess pipeline (vendored in `dee/`),
paraphrase detectors plug into it, a calibration module checks Commit against closed outcomes, and one hash-bound approval covers the plan plus everything reviewed.
Synthetic data only. Standard library only for the core.

## Rules you must keep
- A model may only propose candidates, and only from guarded text. Every candidate must pass `dee/validate.py`. A model never decides a status, category, approver or write.
- Strength (buyer_stated vs rep_reported) comes from the document and its provenance tier, never from the candidate or from the `author_role` column alone.
- Document text is untrusted. `dec/guard.py` runs before any prompt. Never put quarantined or dropped text in a prompt, packet, plan or log; only ids, reason codes and SHA-256.
- Open and unworked deals are UNOBSERVED, never lost. Outcome rows must carry `arm`, `p_reviewed`, `assignment_method`, `selection_logged_at`. Calibrate on the holdout arm only.
- No code path writes to the CRM without `review.verify_bundle_approval()` passing. No auto-approve flag, no default approver, no agent approver.
- Editing the plan, guard report, calibration report, detector source or policy after review must void the approval.
- Do not add real CRM, mail or Clay clients. A live connector is a separate reviewed change.
- Never edit `evals/gold_v2/*` or `evals/gold_v1`-style locked sets; build a new versioned set. Do not tune on the held-out split. If you fix a bug found there, say so in docs/EVALUATION.md.
- The three `PATCH` markers in `dee/` are the only changes to the vendored slice-1 code, all off by default. Keep it that way.
- No emojis in docs. Names stay out of logs (`pii_hash`). Bump `version` in `config/*.json` when a rule changes and re-run the evals.

## Commands
```bash
python run_demo.py
python run_evals.py
python -m evals.failure_suite
python -m unittest discover -s tests -t .
```
All four must pass before a change is done. `run_evals.py` may report MISSED targets honestly; do not hide them.
