"""Vendored slice-1 engine (github.com/rubianaseem/deal-evidence-engine at commit 857e82c, MIT, same author).
Three small patches, each marked PATCH and each off by default so the slice-1 baseline stays exact:
  dee/extract.py   PLUGINS hook for extra detectors
  dee/pipeline.py  DEDUP_INCLUDES_STRENGTH
  dee/validate.py  PREFER_CANDIDATE_SPEAKER
Everything else is byte-identical (see docs/DETAILS.md)."""
