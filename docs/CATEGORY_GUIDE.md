# Revenue Operations category guide

This repo is slice 2 of my Revenue Operations flagship on deal evidence.

| RevOps layer | Question | Where I cover it |
|---|---|---|
| Data foundations | Are accounts, owners and lifecycle stages trustworthy? | [account-hierarchy-agent](https://github.com/rubianaseem/account-hierarchy-agent), [lifecycle-stage-audit-agent](https://github.com/rubianaseem/lifecycle-stage-audit-agent) |
| Change control | Can a CRM change be reviewed and rolled back? | [crm-change-control-plane](https://github.com/rubianaseem/crm-change-control-plane) |
| Pipeline hygiene | Are close dates, stages and amounts sane? | [forecast-commit-hygiene-agent](https://github.com/rubianaseem/forecast-commit-hygiene-agent) |
| Deal evidence, slice 1 | Does buyer evidence support the MEDDPICC fields and Commit? | [deal-evidence-engine](https://github.com/rubianaseem/deal-evidence-engine) |
| **Deal evidence, slice 2** | **Who is allowed to speak as the buyer, how much phrasing is covered, and do evidence-supported Commits win?** | **this repo** |
| Signals and outcomes | Which signals lead to outcomes, with selection handled? | [revenue-signal-router](https://github.com/rubianaseem/revenue-signal-router), [signal-outcome-feedback-loop](https://github.com/rubianaseem/signal-outcome-feedback-loop) |
| Win/loss learning | Why do deals close lost? | [closed-lost-reason-agent](https://github.com/rubianaseem/closed-lost-reason-agent) |
| Reporting | Can the numbers be queried and tested? | [gtm-sql-revops-queries](https://github.com/rubianaseem/gtm-sql-revops-queries), [gtm-dbt-revenue-models](https://github.com/rubianaseem/gtm-dbt-revenue-models) |
| Evaluation | How do I measure an agent honestly? | [gtm-agent-eval-harness](https://github.com/rubianaseem/gtm-agent-eval-harness) |

Operator workflow: a RevOps lead runs the guard and detectors on the weekly Commit export, reads the review packet (dropped senders, replaced sentences, deals the guard lowered, calibration verdicts), acknowledges each item, releases category changes one by one, and uses the reviewed plan files in HubSpot or Salesforce by hand. Once a quarter, the same lead reads the calibration report to decide whether the team's stated Commit probability still holds.
