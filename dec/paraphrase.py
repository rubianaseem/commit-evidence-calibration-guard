"""Paraphrase-robust detectors for MEDDPICC evidence, as a plugin for dee.extract (slice-1 detectors run first; these only add).

Approach: small synonym families per concept instead of fixed phrases. Subject (who), cue (decide/sign/own), and object (spend/contract)
are matched separately. Every candidate still passes the slice-1 validators (verbatim span, value re-derived from the span, buyer speaker).
Written from the dev split (gold_v2/dev) and general vocabulary. I wrote the held-out split earlier in the same session, so overlap between my
vocabulary and its wording is not independent; see docs/EVALUATION.md.
"""
from __future__ import annotations

import contextlib
import re

import dee.extract as _x
from dee.extract import _NAME as _NAME_RAW, parse_dates, paper_status

I = re.I
_NAME = "(?-i:" + _NAME_RAW + ")"  # names are case-sensitive even though the surrounding patterns are not ('our VP' must not parse as a name)
# ---- economic buyer ---------------------------------------------------------------------------------------------------
_OWN = r"(?:decision|call|budget|signature|sign[- ]?off|approval|say[- ]?so|money|spend)"
_EB_FIRST2 = re.compile(
    r"\b(?:final|last)\s+(?:approval|say|call|word|sign[- ]?off|decision)\s+(?:is|rests|sits|lies|belongs)\s+(?:with\s+)?(?:me|mine)\b"
    r"|\b(?:is|it's|it\s+is|that's)\s+my\s+" + _OWN + r"\b"
    r"|\bmy\s+" + _OWN + r"\b[^.!?]*\b(?:needed|required|decides?|counts|is\s+what)\b"
    r"|\bwithout\s+my\s+" + _OWN + r"\b"
    r"|\bI\s+(?:decide|release|allocate|authori[sz]e|commit|control)\s+(?:the\s+|this\s+)?(?:spend|funds?|money|budget)\b"
    r"|\bI\s+(?:decide|make\s+the\s+call|have\s+the\s+last\s+word)\b", I)
_EB_THIRD2 = re.compile(
    r"\b(" + _NAME + r")\s+(?:makes|takes|has|holds|owns|gets)\s+(?:the\s+)?(?:final|last)\s+(?:call|say|decision|word|sign[- ]?off)\b"
    r"|\b(?:decision|call|sign[- ]?off|approval)\s+(?:to\s+\w+\s*\w*\s+)?(?:rests|sits|lies|belongs|goes)\s+(?:with|to)\s+(" + _NAME + r")"
    r"|\b(?:final\s+)?(?:sign[- ]?off|approval|decision)\s+(?:belongs|goes)\s+to\s+(" + _NAME + r")"
    r"|\b(" + _NAME + r")\s+is\s+(?:the\s+(?:one|person)\s+who|who)\s+(?:signs|approves|decides|authori[sz]es)\b", I)
_EB_NEG2 = re.compile(
    r"\b(?:isn't|is\s+not|not)\s+(?:my|mine)\s*(?:" + _OWN + r"|to\s+(?:give|make|decide))?\b(?<!\bnot\s)(?=[^.!?]*)"
    r"|\bnot\s+mine\s+to\b|\b(?:sits|lies|rests)\s+(?:above|over|higher\s+than)\s+me\b"
    r"|\b(?:can(?:'t|not)|unable\s+to|am\s+not\s+able\s+to)\s+(?:commit|approve|sign|authori[sz]e|release)\b"
    r"|\bnot\s+(?:in\s+)?my\s+(?:authority|remit)\b|\bI\s+only\s+(?:manage|run|evaluate|coordinate)\b", I)
_NEG_STRICT = re.compile(r"\b(?:isn't|is\s+not)\s+my\s+(?:" + _OWN + r")\b|\bnot\s+mine\s+to\b|\b(?:sits|lies|rests)\s+(?:above|over|higher\s+than)\s+me\b|\b(?:can(?:'t|not)|unable\s+to)\s+(?:commit|approve|sign|authori[sz]e|release)\b|\bnot\s+(?:in\s+)?my\s+(?:authority|remit)\b|\bI\s+only\s+(?:manage|run|evaluate|coordinate)\b", I)


def _eb(span, speaker):
    if _NEG_STRICT.search(span):
        return (speaker or "unknown", "neg")
    m = _EB_THIRD2.search(span)
    if m:
        name = next(g for g in m.groups() if g)
        return (name, "pos")
    if _EB_FIRST2.search(span):
        return (speaker or "unknown", "pos")
    return None


# ---- decision process -------------------------------------------------------------------------------------------------
_DP_CUE = re.compile(r"\b(?:decid\w+|decision|verdict|answer|go[- ]ahead|sign[- ]?off|select\w*|recommendation|vote|conclu\w+|choos\w+|pick\w*|award\w*|reconven\w+)\b", I)
_DP_TIME = re.compile(r"\b(?:by|on|at|before|until|lands|is|are|will\s+be|expected|aiming|booked|scheduled|set\s+for)\b", I)
_DP_NEGATE = re.compile(r"\b(?:not|never|hasn't|haven't|no\s+date|unknown|tbd|don't\s+know)\b", I)


def _dp(span, ref):
    if not _DP_CUE.search(span) or _DP_NEGATE.search(span):
        return None
    ds = parse_dates(span, ref)
    if ds and _DP_TIME.search(span):
        return (ds[0].isoformat(), "pos")
    return None


# ---- paper process ----------------------------------------------------------------------------------------------------
_PP_TOPIC = re.compile(r"\b(?:legal|counsel|lawyers?|attorneys?|contracts?(?:\s+team)?|procurement|purchasing|infosec|security(?:\s+(?:review|team|questionnaire))?|vendor\s+(?:onboarding|registration|form)|paperwork|agreement|msa|dpa|redlines?|draft)\b", I)
_PP_NOT = re.compile(r"\b(?:haven't|have\s+not|hasn't|has\s+not|hadn't|not\s+yet|yet\s+to|never|nobody|no\s+one|none\s+of\s+(?:them|us)|won't|not\s+(?:started|begun|opened|seen|looked|gone|sent))\b", I)
_PP_DONE = re.compile(r"\b(?:wrapped\s+up|wrapped|final(?:ised|ized)?|agreed|approved|cleared|signed(?:\s+off)?|complete[d]?|finished|done|came\s+through|passed|no\s+(?:more|further)\s+(?:changes|comments|redlines)|nothing\s+left)\b", I)
_PP_PROG = re.compile(r"\b(?:going\s+through|working\s+(?:on|through)|reading|reviewing|comments|picked\s+up|in\s+progress|progress(?:ing)?|underway|sent\s+back|have\s+the\s+draft|looking\s+(?:at|over)|submitted|started|kicked\s+off)\b", I)


def _pp(span):
    if not _PP_TOPIC.search(span):
        return None
    if _PP_NOT.search(span):
        return ("not_started", "pos")
    if _PP_DONE.search(span):
        return ("complete", "pos")
    if _PP_PROG.search(span):
        return ("in_progress", "pos")
    return None


# ---- pain and champion ------------------------------------------------------------------------------------------------
_PAIN2 = re.compile(r"\b(?:doesn't\s+scale|does\s+not\s+scale|re-?keying|by\s+hand|weeks\s+late|complain\w*|overwhelm\w*|drowning|firefight\w*|burning\s+(?:us|out)|can't\s+keep\s+up|too\s+(?:many|much)\s+\w+\s+to\s+\w+)\b", I)
_CHAMP2 = re.compile(r"\bI(?:'ve|\s+have)?(?:\s+already)?\s*(?:'m|\s+am|'ll|\s+will)?\s*(?:looped|looping|loop|pushing|pushed|advocat\w+|champion\w*|rallying|escalat\w+|sponsor\w+|socialis\w+|socializ\w+|walk(?:ed|ing)?\s+(?:our\s+)?\w+\s+through|taking\s+this\s+to|talking\s+this\s+through\s+with)\b", I)


def plugin(field, span, speaker, title, ref, competitors):
    if field == "economic_buyer":
        return _eb(span, speaker)
    if field == "decision_process":
        return _dp(span, ref)
    if field == "paper_process":
        return _pp(span)
    if field == "identify_pain":
        return ("pain", "pos") if _PAIN2.search(span) else None
    if field == "champion":
        return (speaker or "unknown", "pos") if _CHAMP2.search(span) else None
    return None


@contextlib.contextmanager
def enabled(on: bool = True):
    saved = list(_x.PLUGINS)
    _x.PLUGINS[:] = [plugin] if on else []
    try:
        yield
    finally:
        _x.PLUGINS[:] = saved
