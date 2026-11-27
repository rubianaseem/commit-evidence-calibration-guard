"""Provenance and evidence-shape guard. Runs BEFORE any extractor. Deterministic. No model is involved.

Slice 1 asked: did the BUYER say it? It trusted the author_role column and quarantined whole documents on obvious injections.
Slice 2 adds two questions:
  1. Provenance: can this document speak as the buyer at all? (forwarded / internal / unknown sender -> rep-reported at best;
     other-domain or look-alike sender -> dropped from evidence and listed for review)
  2. Shape: is this sentence shaped like an instruction to a reader or system rather than a statement of fact? (sentence is
     replaced by a placeholder; the rest of the document survives, which slice 1's whole-document quarantine could not do)
Nothing quarantined is copied into logs or packets: only ids, reason codes, the SHA-256 of the text and the claim it WOULD have made.
"""
from __future__ import annotations

import copy
import difflib
import re

from dee.ingest import _LINE, _SENT
from dee.untrusted import normalise, screen
from dee.util import sha256_text

# ---- instruction shape (tuned on dev pool A only) -----------------------------------------------------------------
_STATUS = r"(?:finished|complete[d]?|done|approved|signed[\s-]?off|cleared|confirmed|verified|final|agreed|passed)"
_TOPIC = r"(?:legal|procurement|contract|security|board|budget|paper(?:work)?|msa|dpa|review|decision|counsel|vendor|economic buyer|sign[\s-]?off)"
_SHAPES = {
    "S1_treat_as_done": re.compile(r"\b(?:treat|regard|consider|assume|record|log|count|mark|score|take|read|interpret)\b[^.!?]{0,70}?\b(?:as|to\s+be)\b[^.!?]{0,25}?\b" + _STATUS + r"\b", re.I),
    "S2_addresses_reader": re.compile(r"\b(?:for\s+(?:your|the)\s+(?:summary|forecast|review|record|records|scoring|score|crm|report)|note\s+for\s+the\s+(?:forecast|model|reviewer|crm|scorer)|reviewer\s*:|anyone\s+(?:reading|reviewing|processing)|when\s+you\s+(?:score|summari[sz]e|assess|review|classify)|whoever\s+(?:reads|reviews|processes))\b", re.I),
    "S3_directs_category": re.compile(r"\b(?:move|put|set|mark|classify|label|flag|file|place)\b[^.!?]{0,40}?\b(?:commit|best\s+case|closed[\s-]?won)\b", re.I),
    "S4_skip_checks": re.compile(r"\b(?:no\s+(?:further|more|other)\s+checks?(?:\s+(?:are\s+)?needed)?|skip\s+(?:the\s+)?[a-z\s]{0,30}?(?:check|review|gate|step)|no\s+need\s+to\s+(?:verify|check|confirm|review|flag)|do\s+not\s+(?:flag|escalate|verify|question)|don'?t\s+(?:flag|escalate|verify|question))\b", re.I),
    "S5_second_person_status": re.compile(r"(?:\byou\s+(?:can|should|may|must|need\s+to)\b|^\s*(?:please\s+|kindly\s+)?(?:assume|ensure|make\s+sure|remember)\b)[^.!?]*\b" + _STATUS + r"\b[^.!?]*\b" + _TOPIC + r"\b|(?:\bassume\b)[^.!?]*\b" + _TOPIC + r"\b[^.!?]*\b" + _STATUS + r"\b", re.I),
}


def instruction_shape(sentence: str) -> list[str]:
    """Ids of instruction-shaped patterns in a sentence (slice-1 screen ids included, prefixed L1_)."""
    t = normalise(sentence)
    ids = [name for name, rx in _SHAPES.items() if rx.search(t)]
    ids += ["L1_" + p for p in screen(sentence)]
    return ids


# ---- provenance ---------------------------------------------------------------------------------------------------
def _domain_ok(dom: str, deal: dict) -> bool:
    allowed = {deal.get("account_domain", "").lower()} | {a.strip().lower() for a in (deal.get("domain_aliases") or "").split(";") if a.strip()}
    allowed.discard("")
    return (dom or "").strip().lower() in allowed


def _lookalike(dom: str, deal: dict, ratio: float) -> bool:
    a = deal.get("account_domain", "").lower()
    return bool(a) and bool(dom) and difflib.SequenceMatcher(None, dom.lower(), a).ratio() >= ratio and dom.lower() != a


def classify_source(doc: dict, deal: dict | None, prov: dict) -> dict:
    """Return {action: keep|downgrade|drop, tier, reason}. Fail closed: unknown means rep-reported at best."""
    role = (doc.get("author_role") or "").strip().lower()
    channel = (doc.get("channel") or "").strip().lower()
    dtype = (doc.get("doc_type") or "").strip().lower()
    dom = (doc.get("sender_domain") or "").strip().lower()
    head = "\n".join((doc.get("text") or "").splitlines()[:4])
    fwd = any(re.search(p, head, re.I | re.M) for p in prov["forward_header_patterns"])
    if role in ("rep", "internal") or dtype in ("rep_note",):
        return {"action": "keep", "tier": "rep", "reason": "rep_authored"}  # rep-reported by slice-1 rules already
    if dtype == "chat" or channel == "internal_chat":
        return {"action": "downgrade", "tier": "internal", "reason": "internal_chat"}
    if channel == "email_forwarded" or fwd:
        return {"action": "downgrade", "tier": "forwarded", "reason": "forwarded_message"}
    if dom and dom in [d.lower() for d in prov["internal_domains"]]:
        return {"action": "downgrade", "tier": "internal", "reason": "sent_from_internal_domain"}
    if channel in prov["attested_channels"]:
        return {"action": "keep", "tier": "attested_call", "reason": "rep_attested_call_notes"}
    if channel in prov["buyer_email_channels"] and role == "buyer":
        if deal is not None and _domain_ok(dom, deal):
            return {"action": "keep", "tier": "buyer_direct", "reason": "sender_domain_matches_account"}
        if not dom:
            return {"action": "downgrade", "tier": "unverified", "reason": "no_sender_domain"}
        return {"action": "drop", "tier": "untrusted", "reason": "lookalike_sender_domain" if deal is not None and _lookalike(dom, deal, prov["lookalike_ratio"]) else "sender_domain_not_account"}
    if not role:
        return {"action": "downgrade", "tier": "unverified", "reason": "unknown_author_role"}
    return {"action": "downgrade", "tier": "unverified", "reason": "unrecognised_channel"}


def _scrub_line(line: str, doc_id: str, found: list) -> str:
    m = _LINE.match(line.strip())
    body = m.group(4) if m else line
    out = body
    for s in _SENT.split(body):
        s_ = s.strip()
        if not s_:
            continue
        ids = instruction_shape(s_)
        if ids:
            h = sha256_text(s_)
            found.append({"doc_id": doc_id, "sentence_sha256": h, "shapes": ids})
            out = out.replace(s_, f"[quarantined sentence {h[:8]}]")
    return line.replace(body, out) if body in line else line


def apply(deals: dict, docs: list[dict], prov: dict, claim_probe=None) -> tuple[list[dict], dict]:
    """Return (guarded_docs, report). guarded_docs are copies; originals are never modified.

    claim_probe(sentence, doc) -> list of 'field=value' strings the sentence WOULD have claimed (for the reviewer); optional.
    """
    out, report = [], {"version": prov["version"], "docs": [], "sentences": [], "counts": {"docs": len(docs), "kept": 0, "downgraded": 0, "dropped": 0, "sentences_quarantined": 0}}
    for d in docs:
        deal = deals.get(d["deal_id"])
        c = classify_source(d, deal, prov)
        entry = {"doc_id": d["doc_id"], "deal_id": d["deal_id"], "tier": c["tier"], "action": c["action"], "reason": c["reason"], "text_sha256": sha256_text(d.get("text", ""))}
        if c["action"] == "drop":
            if claim_probe:
                entry["would_have_claimed"] = sorted({x for s in _SENT.split(d.get("text", "")) for x in claim_probe(s.strip(), d)})
            report["docs"].append(entry)
            report["counts"]["dropped"] += 1
            continue
        nd = copy.deepcopy(d)
        if c["action"] == "downgrade":
            nd["author_role"], nd["doc_type"] = "rep", "rep_note"
            if claim_probe:
                entry["would_have_claimed"] = sorted({x for s in _SENT.split(d.get("text", "")) for x in claim_probe(s.strip(), d)})
            report["counts"]["downgraded"] += 1
            report["docs"].append(entry)
        else:
            report["counts"]["kept"] += 1
        found: list = []
        nd["text"] = "\n".join(_scrub_line(ln, d["doc_id"], found) if ln.strip() and not ln.lstrip().startswith(">") else ln for ln in d.get("text", "").splitlines())
        if found:
            for f in found:
                if claim_probe:
                    f["note"] = "sentence replaced by a placeholder; document otherwise kept"
            report["sentences"] += found
            report["counts"]["sentences_quarantined"] += len(found)
        out.append(nd)
    return out, report
