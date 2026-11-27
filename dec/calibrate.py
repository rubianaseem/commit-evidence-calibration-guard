"""Commit calibration against closed outcomes, with selection handled explicitly. Deterministic, stdlib only.

Rules (each is a unit test):
  * Outcomes won / lost are OBSERVED. open and unworked deals, and deals with no outcome row, are UNOBSERVED. They are never counted as lost.
  * Every outcome row must carry the selection log: arm (review | holdout), p_reviewed in (0,1), assignment_method, selection_logged_at.
    Missing or out-of-range selection fields make the whole file fail validation, because without them the sample cannot be corrected or even described.
  * Calibration uses the holdout arm only (reviewed deals were coached, so their outcomes are contaminated). Holdout deals are re-weighted by
    1 / (1 - p_reviewed), the probability of being in holdout (Hajek estimator).
  * Win-rate bounds treat every unobserved holdout deal as lost (lower) or won (upper). Wide bounds mean the verdict is not safe to read.
  * Groups with fewer than min_observed_per_group observed deals get no verdict.
"""
from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

from dee.util import read_json


class OutcomeDataError(Exception):
    pass


def load_outcomes(path, deal_ids: set[str], cfg: dict, snapshot: date) -> dict[str, dict]:
    rows, errors = {}, []
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        missing_cols = [c for c in cfg["required_outcome_columns"] if c not in (rd.fieldnames or [])]
        if missing_cols:
            raise OutcomeDataError(f"outcomes file lacks required columns: {', '.join(missing_cols)} (selection logging is mandatory)")
        allowed = set(cfg["observed_outcomes"]) | set(cfg["unobserved_outcomes"])
        for n, r in enumerate(rd, 2):
            r = {k: (v or "").strip() for k, v in r.items()}
            did = r["deal_id"]
            if did in rows:
                errors.append(f"line {n}: duplicate deal {did}")
                continue
            if did not in deal_ids:
                errors.append(f"line {n}: unknown deal {did}")
            if r["outcome"] not in allowed:
                errors.append(f"line {n}: outcome '{r['outcome']}' not one of {sorted(allowed)}")
            if r["arm"] not in ("review", "holdout"):
                errors.append(f"line {n}: arm must be review or holdout")
            try:
                p = float(r["p_reviewed"])
                if not 0.0 < p < 1.0:
                    raise ValueError
                r["p_reviewed_f"] = p
            except ValueError:
                errors.append(f"line {n}: p_reviewed must be a number strictly between 0 and 1 (got '{r['p_reviewed']}')")
            if not r["assignment_method"]:
                errors.append(f"line {n}: assignment_method is empty")
            try:
                date.fromisoformat(r["selection_logged_at"])
            except ValueError:
                errors.append(f"line {n}: selection_logged_at must be an ISO date")
            if r["outcome"] in cfg["observed_outcomes"]:
                try:
                    if date.fromisoformat(r["outcome_date"]) <= snapshot:
                        errors.append(f"line {n}: outcome_date is not after the forecast snapshot {snapshot} (look-ahead)")
                except ValueError:
                    errors.append(f"line {n}: closed outcome needs an ISO outcome_date")
            rows[did] = r
    if errors:
        raise OutcomeDataError("outcomes file failed validation:\n  " + "\n  ".join(errors[:25]) + (f"\n  ... {len(errors) - 25} more" if len(errors) > 25 else ""))
    return rows


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def group_stats(members: list[dict], cfg: dict) -> dict:
    hold = [m for m in members if m["arm"] == "holdout"]
    obs = [m for m in hold if m["outcome"] in cfg["observed_outcomes"]]
    won = [m for m in obs if m["outcome"] == "won"]
    unobs = len(hold) - len(obs)
    out = {"deals": len(members), "review_arm_excluded": len(members) - len(hold), "holdout": len(hold), "observed": len(obs), "won": len(won), "unobserved": unobs,
           "unobserved_share": round(unobs / len(hold), 3) if hold else None}
    if obs:
        out["win_rate_naive"] = round(len(won) / len(obs), 4)
        w = [1.0 / (1.0 - m["p_reviewed_f"]) for m in obs]
        out["win_rate_ipw"] = round(sum(wi for wi, m in zip(w, obs) if m["outcome"] == "won") / sum(w), 4)
        ci = wilson(len(won), len(obs), cfg["wilson_z"])
        out["wilson_95"] = [round(ci[0], 4), round(ci[1], 4)]
        out["bounds_unobserved_lost_to_won"] = [round(len(won) / len(hold), 4), round((len(won) + unobs) / len(hold), 4)]
    return out


def calibration_report(assessments: dict[str, dict], outcomes: dict[str, dict], cfg: dict, systems: dict[str, dict[str, str]] | None = None) -> dict:
    """assessments: deal_id -> {called_category, allowed_category}. systems: extra named category maps (e.g. keyword baseline)."""
    cat_maps = {"rep_called": {d: a["called_category"] for d, a in assessments.items()}, "evidence_supported": {d: a["allowed_category"] for d, a in assessments.items()}}
    cat_maps.update(systems or {})
    stated = cfg["stated_probability"]
    rep = {"version": cfg["version"], "deals_scored": len(assessments), "no_outcome_row": sorted(d for d in assessments if d not in outcomes), "systems": {}}
    for name, cmap in cat_maps.items():
        groups = {}
        for cat in stated:
            members = [{**outcomes[d]} for d, c in cmap.items() if c == cat and d in outcomes]
            absent = sum(1 for d, c in cmap.items() if c == cat and d not in outcomes)
            gs = group_stats(members, cfg)
            gs["no_outcome_row"] = absent
            gs["stated_probability"] = stated[cat]
            if gs["observed"] >= cfg["min_observed_per_group"]:
                gs["gap_ipw"] = round(gs["win_rate_ipw"] - stated[cat], 4)
                lo, hi = gs["wilson_95"]
                gs["verdict"] = ("overstated" if hi < stated[cat] else "understated" if lo > stated[cat] else "consistent_with_stated") + \
                                ("_gap_over_flag" if abs(gs["gap_ipw"]) > cfg["gap_flag"] else "")
            else:
                gs["verdict"] = "insufficient_observed_deals"
            groups[cat] = gs
        # Brier score on observed holdout deals, IPW weighted
        num = den = 0.0
        for d, cat in cmap.items():
            o = outcomes.get(d)
            if not o or o["arm"] != "holdout" or o["outcome"] not in cfg["observed_outcomes"] or cat not in stated:
                continue
            w = 1.0 / (1.0 - o["p_reviewed_f"])
            y = 1.0 if o["outcome"] == "won" else 0.0
            num += w * (stated[cat] - y) ** 2
            den += w
        rep["systems"][name] = {"groups": groups, "brier_ipw": round(num / den, 4) if den else None}
    return rep


def render_markdown(rep: dict) -> str:
    lines = ["# Commit calibration report", "", "Holdout arm only. IPW = re-weighted by 1/(1-p_reviewed). Unobserved (open, unworked, no row) is never counted as lost; bounds show both extremes.", ""]
    for name, s in rep["systems"].items():
        lines += [f"## Category by: {name}  (Brier, IPW, lower is better: {s['brier_ipw']})", "",
                  "| category | holdout | observed | unobserved | stated | win rate naive | win rate IPW | Wilson 95% | bounds | verdict |", "|---|---|---|---|---|---|---|---|---|---|"]
        for cat, g in s["groups"].items():
            lines.append(f"| {cat} | {g['holdout']} | {g['observed']} | {g['unobserved']} | {g['stated_probability']} | {g.get('win_rate_naive', '-')} | {g.get('win_rate_ipw', '-')} | "
                         f"{g.get('wilson_95', '-')} | {g.get('bounds_unobserved_lost_to_won', '-')} | {g['verdict']} |")
        lines.append("")
    return "\n".join(lines) + "\n"
