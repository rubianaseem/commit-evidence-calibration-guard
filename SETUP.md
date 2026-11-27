# Setup

## 1. Environment
```bash
git clone https://github.com/rubianaseem/commit-evidence-calibration-guard.git
cd commit-evidence-calibration-guard
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt     # no packages needed; Python 3.10 or newer
```

## 2. Sample run
```bash
python run_demo.py
python agent.py run --history-deals sample_history_deals.csv --history-notes sample_history_notes.csv --history-outcomes sample_outcomes.csv
python agent.py show
python agent.py approve --sha256 <hash printed by show> --approver revops-lead --ack-all --hold D-9002:category_change
python agent.py execute --no-sleep
python agent.py verify
```
`--ack-all` is a statement that you read every item in `review_packet_v2.md`; it is logged with the approval. Approvers are named humans in `config/approvers.json` (examples; replace them).
Outputs go to `outputs/run/`, which is git-ignored because it can hold quotes.

## 3. Optional API key
```bash
pip install -r requirements-optional.txt
export ANTHROPIC_API_KEY=...        # never commit it
```
The Claude path is only reachable by passing a client to `review.run_pipeline`; it sees guarded text only and its output goes through the same validators. It is tested here with a scripted fake model only, never against the real API.

## 4. Real data sources
- Deals: export open opportunities to a CSV with the slice-1 columns plus `account_domain` (the buyer's mail domain) and optional `domain_aliases`.
- Notes: export call notes, emails and chat to `doc_id, deal_id, doc_type, date, author_role, author_name, sender_domain, channel, text`. `sender_domain` must come from the real From header and `channel` must say whether a message was forwarded. If your tool cannot tell you, the guard will downgrade those documents, which is the safe direction.
- Outcomes: closed history with the selection log. If you never logged `arm` and `p_reviewed`, you cannot calibrate honestly yet; start logging first (a random holdout of deals that no one coaches).
- HubSpot: use a read-only private app token and export. Salesforce: a read-only report. This repo never writes to either.
- Keep real exports out of git. Set `DEE_PII_SALT`. Check your privacy and call-recording rules first.

## 5. Extending with a coding agent
Cursor, Claude Code, Codex CLI or Grok can all work from `CLAUDE.md` and `AGENTS.md`. Good first tasks: add detectors to `dec/paraphrase.py` for phrasing in your own dev notes, add a source tier to `config/provenance.json`, or add a calibration group. After each change run the four commands. Build a new gold set version rather than editing `gold_v2`.

## 6. Troubleshooting
- `held-out files changed ... refusing to run`: someone edited `evals/gold_v2/heldout`. Restore it with git.
- `outcomes file failed validation`: read the line list; the usual cause is a missing `p_reviewed` or an outcome date before the snapshot.
- `<file> changed since this bundle was built`: you edited a reviewed file or a detector after the run. Re-run.
- `review items not acknowledged`: read the packet, then pass `--ack` ids or `--ack-all`.
- A legitimate buyer email was dropped: add the sender's domain to the deal's `domain_aliases`.
- Everything downgraded: your export has no `sender_domain` or `channel`.
