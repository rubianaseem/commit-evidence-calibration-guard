# Architecture and data contracts

```
deals.csv + notes.csv (CRM export; call notes, emails, chat)          history deals + notes + outcomes.csv
        |                                                                     |
   dec/guard.py ... provenance tier per document, evidence-shape per sentence   (same guard and detectors on the snapshot)
        |   keep | downgrade (rep-reported) | drop (listed)  + sentence placeholders
        |   guard_report.json, guarded_notes.csv (originals never modified)
        |
   dee (vendored slice 1) with dec/paraphrase.py plugin
        |   extract -> validate (verbatim span, value re-derived, strength from document) -> assess -> plan
        |   evidence.jsonl, crm_update_plan.json, HubSpot and Salesforce renderings, approval_queue.json
        |                                                                     |
        |                                          dec/calibrate.py: contract check, holdout arm, IPW, bounds, Brier
        |                                                                     |
   dec/review.py ... review_packet_v2.md + review_bundle.json (SHA-256 of every reviewed file and of the detector source)
        |
   approve_bundle: named human + full hash + all items acknowledged + 24h TTL  -> slice-1 plan approval
        |
   execute_approved: re-verify every hash -> dee.executor (idempotency keys, Retry-After, checkpoint, dead letter) -> LOCAL MOCK CRM
        |
   audit.log (hash chain; names hashed; text never stored, only SHA-256)
```

## Data contracts
**notes.csv** (slice 1 plus two columns): `doc_id, deal_id, doc_type, date, author_role, author_name, sender_domain, channel, text`. `channel` is one of `call, email_direct, email_forwarded, internal_chat, rep_note`. `sender_domain` is the domain in the From header.
**deals.csv** (slice 1 plus): `account_domain`, `domain_aliases` (semicolon separated). Without `account_domain` no buyer email can be verified, so it is downgraded.
**outcomes.csv** (all columns mandatory): `deal_id, outcome (won|lost|open|unworked), outcome_date (after the snapshot for won or lost), arm (review|holdout), p_reviewed (strictly between 0 and 1), assignment_method, selection_logged_at`. A deal with no row is also unobserved.
**guard_report.json**: `docs[] {doc_id, deal_id, tier, action, reason, text_sha256, would_have_claimed[]}`, `sentences[] {doc_id, sentence_sha256, shapes[]}`, `counts`.
**review_bundle.json**: `run_id, plan_sha256, files{name: sha256}, inputs, source_sha256{detectors, policy, configs}, review_items[], counts`. `bundle_manifest.json` records the bundle hash the run produced.
**Review item ids**: `doc:<id>`, `sentence:<sha8>`, `deal:<id>:guard_lowered_category`, `calibration:<system>:<category>`.

## Source tiers (config/provenance.json)
| tier | rule | action |
|---|---|---|
| rep | author_role rep or internal, or doc_type rep_note | keep (rep-reported by slice 1 rules) |
| internal | chat, or sent from an internal domain | downgrade |
| forwarded | channel email_forwarded, or a forward header in the first four lines | downgrade |
| attested_call | rep-typed call notes with BUYER prefixes | keep (as in slice 1; a rep attests the speaker) |
| buyer_direct | direct email, buyer role, sender domain equals account domain or an alias | keep |
| unverified | buyer email with no domain, unknown role, unknown channel | downgrade (fail closed) |
| untrusted | buyer email from another or a look-alike domain | drop, listed |

## Evidence shape (dec/guard.py)
Five sentence patterns plus slice 1's screen: treat-as-done, addresses-the-reader, directs-a-category, skip-the-checks, second-person status claim. A hit replaces only that sentence with `[quarantined sentence <sha8>]`.

## Calibration rules (dec/calibrate.py)
Outcomes won and lost are observed; open, unworked and missing are unobserved. Holdout arm only (reviewed deals were coached). Hajek weights 1/(1-p_reviewed). Bounds treat unobserved as all lost or all won. Fewer than 10 observed deals gives no verdict. Verdicts compare the Wilson interval with the stated probability.

## Trade-offs
- Sentence-level quarantine keeps real evidence but trusts the shape patterns; a clever injection that is not instruction-shaped is only stopped by provenance and by the buyer-must-say-it rule.
- Rep-typed call notes with BUYER prefixes stay trusted, as in slice 1. A rep who types false buyer lines is outside what a text guard can catch; a recorded transcript with verified speakers is the fix.
- Dropping look-alike senders can lose a legitimate sender on a new domain; the item is listed and `domain_aliases` fixes it.
- One bundle approval is coarser than per-op approval; held category changes stay per item.

## Permission boundaries
Read: your CSVs. Write: files under `outputs/<run>/` and a JSON mock CRM there. No network unless you pass a client and set `ANTHROPIC_API_KEY`. Agents propose; only named humans in `config/approvers.json` approve.

## Structured traces
`trace.jsonl` (slice 1 stages) and `trace_v2.jsonl` (guard counts, bundle hash). `audit.log` has doc_dropped, doc_downgraded, sentence_quarantined, calibration_reported, evidence_accepted, candidate_rejected, deal_assessed and op results, hash-chained.
