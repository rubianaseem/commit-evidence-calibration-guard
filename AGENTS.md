# AGENTS.md

Instructions for Codex CLI, Cursor, Grok and other coding agents.

- Read `CLAUDE.md` first; the rules there apply to every agent.
- Layout: `dec/` slice-2 code (guard, paraphrase, calibrate, review, engine), `dee/` vendored slice 1, `evals/` gold sets and harness, `config/` policy, provenance, calibration and approvers, `tests/`.
- Setup: `python3 -m venv .venv && source .venv/bin/activate`. The core needs no packages. `requirements-optional.txt` is only for the Claude path.
- Verify with the four commands in `CLAUDE.md` before you report a change as done.
- You may add detectors in `dec/paraphrase.py` using the dev split only. Report held-out numbers after, never before, and never widen a rule from a held-out miss.
- You may not approve plans. The approver is a named human in `config/approvers.json`; agent-like ids are refused in code.
- Do not touch `evals/gold_v2/heldout`. The hash in `evals/gold_v2.sha256` will refuse the run.
- Do not call real CRMs, mail systems or paid APIs from tests. Use the scripted fake model.
