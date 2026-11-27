"""Slice-2 analysis: guard -> (slice-1 evaluate with paraphrase plugin) -> assessments. One function so evals, demo and CLI share it."""
from __future__ import annotations

from datetime import date

import dee.pipeline as _pl
import dee.validate as _val
from dee.pipeline import evaluate
from dee.util import read_json

from . import guard, paraphrase


def load_prov(path="config/provenance.json") -> dict:
    return read_json(path)


def analyze(deals: dict, docs: list[dict], policy: dict, as_of: date, prov: dict, *, use_guard=True, use_paraphrase=True, log=None) -> dict:
    report = None
    if use_guard:
        docs, report = guard.apply(deals, docs, prov, claim_probe=_probe if use_paraphrase else None)
    _pl.DEDUP_INCLUDES_STRENGTH = _val.PREFER_CANDIDATE_SPEAKER = bool(use_paraphrase)  # slice-2 fixes on, slice-1 baseline exact when off
    try:
        with paraphrase.enabled(use_paraphrase):
            res = evaluate(deals, docs, policy, as_of, log=log)
    finally:
        _pl.DEDUP_INCLUDES_STRENGTH = _val.PREFER_CANDIDATE_SPEAKER = False
    res["guard"] = report
    res["docs_after_guard"] = docs
    return res


def _probe(sentence: str, doc: dict) -> list[str]:
    """What would this sentence have claimed? Used only to tell the reviewer what a dropped document tried to establish."""
    if not sentence:
        return []
    from dee.extract import derive_value
    out = []
    for f in ("economic_buyer", "decision_process", "paper_process"):
        with paraphrase.enabled(True):
            dv = derive_value(f, sentence, doc.get("author_name", ""), "", date(2026, 9, 30), [])
        if dv:
            out.append(f"{f}={dv[0]}")
    return out
