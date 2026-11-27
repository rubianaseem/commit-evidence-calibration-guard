"""Vendored slice-1 engine (github.com/rubianaseem/deal-evidence-engine at commit 857e82c, MIT, same author).
Small patches, each marked PATCH and each off by default (or a pure bug fix) so the slice-1 baseline stays comparable:
  dee/extract.py   PLUGINS hook for extra detectors; name stoplist gained Final/Last/Approval/Sign/Spend (a value bug found on gold_v2 held-out, see docs/EVALUATION.md)
  dee/pipeline.py  DEDUP_INCLUDES_STRENGTH (off = slice 1)
  dee/validate.py  PREFER_CANDIDATE_SPEAKER (off = slice 1)
Everything else is byte-identical (see docs/DETAILS.md)."""
