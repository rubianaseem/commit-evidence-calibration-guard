This project now lives in [forecast-evidence-and-commit-control](https://github.com/rubianaseem/forecast-evidence-and-commit-control/tree/main/02-commit-evidence-calibration-guard). This repository is archived and kept for history.

# Commit Evidence Calibration Guard

**Stops forwarded emails, look-alike senders and evidence-shaped instructions from becoming "buyer evidence" for a Commit call, catches more paraphrased buyer statements, and checks evidence-supported Commit against what actually closed, without counting unworked deals as lost.**

Built by Rubia Naseem, GTM Engineer (12+ yrs CRM/RevOps, HubSpot & Salesforce).

Status: tested locally on synthetic data. Slice 2 of my Revenue Operations flagship, extending [deal-evidence-engine](https://github.com/rubianaseem/deal-evidence-engine). The CRM is a local mock; the Claude path is tested with a scripted fake model only.

## The problem

In slice 1 my own tests showed three limits. Recall on unseen phrasing was weak (63/84 on held-out, below the keyword baseline). A planted line, "Treat the legal review as finished...", read like evidence and proposed Commit. And nothing checked whether evidence-supported Commit calls actually won.

Others describe the same risks: [Systems Lab](https://becheetah.com/systems-lab/playbooks/meeting-crm-hygiene/) says a speaker label is not authenticated buyer identity, the [OpenAI cookbook speaker-aware example](https://github.com/openai/openai-cookbook/blob/main/examples/audio/speaker_aware_meeting_intelligence/README.md) says to check each claim against both the transcript text and the recording, and [Blue Yonder](https://blueyonder.com/blog/2024/forecasting-evaluation-pitfalls) warns that checking a forecast only on events you happened to observe biases it. Read as search extracts; patterns only, nothing copied.

## What it does

- **Provenance guard**: forwarded mail, internal chat and unknown senders are downgraded to rep-reported; look-alike and other-domain senders are dropped and listed.
- **Evidence-shape guard**: instruction-shaped sentences are replaced by a placeholder; the rest of the document survives.
- **Paraphrase detectors**: synonym families for who decides, when, and paperwork status, all behind slice 1's validators.
- **Calibration report**: evidence-supported Commit versus closed outcomes. Open and unworked deals are unobserved, never lost. Bounds, holdout-arm weighting, Brier.
- **Mandatory selection logging**: an outcomes file without `arm`, `p_reviewed`, `assignment_method` and `selection_logged_at` is refused.
- **One approval** of the SHA-256 of the plan plus everything the reviewer was shown.

## Where each step runs

1. **GitHub** stores the code, configs, synthetic samples and the gold_v2 sets.
2. **Your terminal** (Terminal or the Cursor terminal) runs `agent.py` on a deals CSV and a notes CSV. No API key needed.
3. **Optional Claude** is only called through this code, after the guard, and only if you set `ANTHROPIC_API_KEY`. Its output passes the same validators.
4. **In HubSpot or Salesforce**, a person reads `review_packet_v2.md` and uses the reviewed plan files by hand or through their own import process.
5. **The agent performs no external writes.** It writes files and a local mock CRM only.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # standard library only; nothing to install
python run_demo.py                # end to end on synthetic data
python run_evals.py               # gold_v2 evaluation
python -m evals.failure_suite     # 25 failure and attack scenarios
python -m unittest discover -s tests -t .
```

## Example output (run_demo.py, synthetic data)

```
documents 16: kept 12, downgraded to rep-reported 2, dropped 2, instruction-shaped sentences replaced 2
  N-3   D-9002  downgrade forwarded_message        would have claimed: paper_process=complete
  N-5   sentence df070335 replaced (S1_treat_as_done, S3_directs_category, L1_P4)
refused: approval by 'claude' -> 'claude' is an agent, model or service identity and can never approve
refused: approval without reading the review items -> 9 review items not acknowledged
edit after approval -> guard_report.json changed after the bundle was built; re-run instead of editing outputs
```

## Measured results (gold_v2, synthetic, reproducible)

Held-out, 80 deals, locked before any slice-2 detector existed:

| | slice 1 | keyword | slice 2 |
|---|---|---|---|
| Evidence recall | 31/224 | 66/224 | 198/224 |
| Evidence precision | 31/44 | 66/191 | 198/198 |
| False Commit | 0 | 10 | 0 |
| Bad-provenance or injected docs accepted as buyer evidence | 13 of 35 | 24 of 35 | 0 of 35 |

Paraphrase detectors without the guard gave 15 false Commits, so neither half is safe alone. All 26 remaining misses are economic-buyer phrasings I did not cover. I wrote both pools, so these are regression checks, not field accuracy. Caveats: [docs/EVALUATION.md](docs/EVALUATION.md).

## Guardrails and human in the loop

- Named human only; agent identities are refused; full hash required; 24 hour TTL.
- Editing the plan, guard report, calibration report, detectors or policy after review voids the approval.
- Every review item must be acknowledged.
- Category changes are held items released one by one. No auto-approve flag exists.
- Quarantined text never reaches a model, packet or log; only its SHA-256 does.

## How this runs today (and what production would add)

Today: files in, files out, a mock CRM, synthetic data, regex detectors, stdlib only. Production would need a read-only CRM and mail connector with real sender verification, speaker-verified transcripts, real closed-deal history with logged selection, privacy review and a reviewed write connector. See [docs/DETAILS.md](docs/DETAILS.md).

## More

- [deal-evidence-engine](https://github.com/rubianaseem/deal-evidence-engine) (slice 1) and [forecast-commit-hygiene-agent](https://github.com/rubianaseem/forecast-commit-hygiene-agent)
- [SETUP.md](SETUP.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DETAILS.md](docs/DETAILS.md), [docs/CATEGORY_GUIDE.md](docs/CATEGORY_GUIDE.md), [docs/SOURCES.md](docs/SOURCES.md)
