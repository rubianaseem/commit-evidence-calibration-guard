# Details

## API-cost assumptions
I have no access to any Anthropic account, billing or usage data, so I do not report spend. The default path makes no API calls and costs nothing. If you enable the optional Claude path, the model is called once per kept document (dropped documents are never sent, and quarantined sentences are replaced before sending). Estimate your own cost as: documents per run x (average characters / 4 + about 300 prompt tokens) input tokens, plus a few hundred output tokens per document, at your own plan's price. Check your provider's pricing page; do not rely on a figure from this repo.

## Stack-swap table
| Piece here | Swap for | What stays |
|---|---|---|
| CSV export | HubSpot or Salesforce read-only API, warehouse table | the column contract in docs/ARCHITECTURE.md |
| Regex detectors | an LLM extractor, a fine-tuned classifier | guard before, validators after, human approval |
| Domain check | your mail provider's DMARC-aligned sender result | the tier table and the fail-closed default |
| Mock CRM | a reviewed HubSpot or Salesforce write connector | idempotency keys, expectations, dead letter, bundle approval |
| JSON audit chain | your SIEM or append-only store | the hash-chain format and what is never logged |
| Local outcomes CSV | closed-won and closed-lost history from your CRM with a holdout log | the mandatory selection fields |

## Customise for your stack
- Policy: `config/policy.json` (what Commit needs, age limits), `config/calibration.json` (stated probabilities per category are yours to set), `config/provenance.json` (internal domains, forward-header patterns).
- Add `domain_aliases` for parent or subsidiary domains. Add your own domain to `internal_domains`.
- Add detectors for your buyers' real phrasing in `dec/paraphrase.py`, on a dev split you keep separate from a locked held-out split.

## Vendored slice-1 code
`dee/` is a copy of deal-evidence-engine at commit 857e82c (MIT, same author). Changes, all marked PATCH: a detector plugin list (empty by default), a de-duplication key that includes evidence strength (off by default), speaker-aware attribution of identical sentences (off by default), and four extra words in the person-name stoplist (a bug fix).

## Production gaps
- Real sender verification and forwarded-message detection from mail headers, not text.
- Speaker-verified recorded transcripts instead of rep-typed notes with BUYER prefixes.
- A real holdout programme: someone has to leave a random set of Commit calls uncoached and log it.
- Wider paraphrase coverage; my held-out recall is 88 percent on phrasing I wrote.
- Larger closed-deal history. 25 observed holdout Commit deals is far too few for a team decision.
- Modelling of unworked deals instead of bounds.
- Privacy review of storing quotes, DPIA where required, retention rules.
- A reviewed write connector, monitoring, alerting and an on-call owner.
- Multilingual notes, nicknames, shared mailboxes and mergers (domain changes).
