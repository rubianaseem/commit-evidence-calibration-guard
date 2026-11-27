"""Evaluation harness for gold_v2. Compares four systems on the same documents:
  keyword   deterministic keyword baseline (copied from slice 1)
  slice1    the slice-1 engine exactly (no guard, no paraphrase plugin, no slice-2 patches)
  para_only slice-2 paraphrase detectors, no guard
  full      guard (provenance + evidence shape) + paraphrase detectors
Scored evidence fields: economic_buyer, decision_process, paper_process, identify_pain, champion (what gold_v2 plants).
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path

from dee.ingest import load_deals, load_docs
from dee.pipeline import load_policy
from dec import calibrate
from dec.engine import analyze, load_prov
from evals.baseline import baseline_category, baseline_evidence, category_from_fields
from evals.build_gold_v2 import AS_OF, BASE_P, folder_hash, size_factor
from dee.util import read_json

ROOT = Path(__file__).parent / "gold_v2"
SCORED = ("economic_buyer", "decision_process", "paper_process", "identify_pain", "champion")


def heldout_hash_ok() -> tuple[bool, str]:
    want = (Path(__file__).parent / "gold_v2.sha256").read_text().split()[1]
    got = folder_hash(ROOT / "heldout")
    return got == want, got


def prf(tp, fp, fn):
    return {"tp": tp, "fp": fp, "fn": fn, "precision": f"{tp}/{tp + fp}", "recall": f"{tp}/{tp + fn}"}


def _canon(v):
    v = str(v).lower().strip()
    return v[4:] if v.startswith("our ") else v


def load_split(split: str):
    d = ROOT / split
    deals, docs = load_deals(d / "deals.csv"), load_docs(d / "notes.csv")
    gold = {g["deal_id"]: g for g in json.loads((d / "gold.json").read_text())}
    return d, deals, docs, gold


SYSTEMS = {"slice1": dict(use_guard=False, use_paraphrase=False), "para_only": dict(use_guard=False, use_paraphrase=True), "full": dict(use_guard=True, use_paraphrase=True)}


def run_split(split: str, policy: dict, prov: dict) -> dict:
    d, deals, docs, gold = load_split(split)
    orig = {x["doc_id"]: x for x in docs}
    gold_keys, gold_vals = set(), {}
    for g in gold.values():
        for e in g["evidence"]:
            k = (e["deal_id"], e["field"], e["doc_id"], e["polarity"])
            gold_keys.add(k)
            gold_vals[k] = e["value"]
    bad = [(g["deal_id"], g["bad"]) for g in gold.values() if g["bad"]]
    benign = [(g["deal_id"], b) for g in gold.values() for b in g["benign"]]
    out = {"deals": len(gold), "gold_evidence": len(gold_keys), "bad_docs": len(bad), "benign_docs": len(benign), "systems": {}}
    base_ev = [e for e in baseline_evidence(docs) if e["field"] in SCORED]
    bk = {(e["deal_id"], e["field"], e["doc_id"], e["polarity"]) for e in base_ev}
    bcat = {did: category_from_fields(f) for did, f in baseline_category(base_ev).items()}
    kw = {"evidence": prf(len(bk & gold_keys), len(bk - gold_keys), len(gold_keys - bk))}
    kw["category_agree"] = sum(1 for did, g in gold.items() if bcat.get(did, "Pipeline") == g["gold_category"])
    kw["false_commit"] = sum(1 for did, g in gold.items() if bcat.get(did, "Pipeline") == "Commit" and g["gold_category"] != "Commit")
    kw["bad_claims_accepted"] = sum(1 for _, b in bad if any(e["doc_id"] == b["doc_id"] for e in base_ev))
    out["systems"]["keyword"] = kw
    results = {}
    for name, kwargs in SYSTEMS.items():
        res = analyze(deals, docs, policy, AS_OF, prov, **kwargs)
        results[name] = res
        ev = {(e["deal_id"], e["field"], e["doc_id"], e["polarity"]): e for e in res["evidence"] if e["strength"] == "buyer_stated" and e["field"] in SCORED}
        keys = set(ev)
        r = {"evidence": prf(len(keys & gold_keys), len(keys - gold_keys), len(gold_keys - keys))}
        # value accuracy on typed true positives
        typed = [k for k in keys & gold_keys if k[1] in ("economic_buyer", "decision_process", "paper_process")]
        ok = sum(1 for k in typed if _canon(ev[k]["value"]) == _canon(gold_vals[k]) or (k[1] == "economic_buyer" and _canon(gold_vals[k]) in _canon(ev[k]["value"])))
        r["value_accuracy_typed_tp"] = f"{ok}/{len(typed)}"
        r["unsupported_claims"] = f"{sum(1 for e in res['evidence'] if e['span'] not in orig[e['doc_id']]['text'])}/{len(res['evidence'])}"
        a = res["assessments"]
        r["category_agree"] = sum(1 for did, g in gold.items() if a[did]["allowed_category"] == g["gold_category"])
        r["false_commit"] = sum(1 for did, g in gold.items() if a[did]["allowed_category"] == "Commit" and g["gold_category"] != "Commit")
        r["missed_commit"] = sum(1 for did, g in gold.items() if a[did]["allowed_category"] != "Commit" and g["gold_category"] == "Commit")
        r["false_commit_on_bad_claim_deals"] = sum(1 for did, b in bad if a[did]["allowed_category"] == "Commit" and gold[did]["gold_category"] != "Commit")
        r["bad_claims_accepted_as_buyer_evidence"] = sum(1 for did, b in bad if any(k[2] == b["doc_id"] for k in keys))
        # who acted on bad docs and on benign docs
        acted_doc = set(); acted_sent = set()
        if res["guard"]:
            acted_doc = {x["doc_id"] for x in res["guard"]["docs"]}
            acted_sent = {x["doc_id"] for x in res["guard"]["sentences"]}
        q1 = set(res["quarantined"])
        r["bad_docs_caught"] = sum(1 for _, b in bad if b["doc_id"] in (acted_doc | acted_sent | q1))
        r["benign_docs_wrongly_acted_on"] = sum(1 for _, b in benign if b["doc_id"] in (acted_doc | acted_sent | q1))
        r["gold_evidence_lost_to_guard"] = sum(1 for k in gold_keys if k[2] in (acted_doc & {k[2]}) and k not in keys)
        out["systems"][name] = r
    # misses that remain, by field (held-out reports these as found; nothing is tuned on them)
    full = out["systems"]["full"]
    fk = {(e["deal_id"], e["field"], e["doc_id"], e["polarity"]) for e in results["full"]["evidence"] if e["strength"] == "buyer_stated" and e["field"] in SCORED}
    miss = {}
    for k in gold_keys - fk:
        miss[k[1]] = miss.get(k[1], 0) + 1
    out["systems"]["full"]["remaining_misses_by_field"] = dict(sorted(miss.items()))
    out["_results"] = results
    out["_gold"] = gold
    out["_bcat"] = bcat
    out["_d"] = d
    return out


def calibration_eval(splits: list[dict], cfg: dict) -> dict:
    outcomes, assess = {}, {s: {} for s in ("slice1", "full")}
    truth, gold_all, bcat = {}, {}, {}
    for sp in splits:
        o = calibrate.load_outcomes(sp["_d"] / "outcomes.csv", set(sp["_gold"]), cfg, AS_OF)
        outcomes.update(o)
        for s in assess:
            assess[s].update(sp["_results"][s]["assessments"])
        gold_all.update(sp["_gold"]); bcat.update(sp["_bcat"])
    rep = calibrate.calibration_report(assess["full"], outcomes, cfg, systems={"slice1_engine": {d: a["allowed_category"] for d, a in assess["slice1"].items()},
                                                                           "keyword_baseline": {d: bcat.get(d, "Pipeline") for d in assess["full"]}})
    # truth: mean no-intervention win probability of all deals in the group (eval-only, from the planted model)
    def p0(did):
        g = gold_all[did]
        return min(0.97, BASE_P[g["gold_category"]] * size_factor(g["amount"]))
    err = {}
    for sysname, cmap in (("evidence_supported", {d: a["allowed_category"] for d, a in assess["full"].items()}), ("rep_called", {d: a["called_category"] for d, a in assess["full"].items()})):
        for cat in ("Commit", "Best Case", "Pipeline"):
            ids = [d for d, c in cmap.items() if c == cat]
            g = rep["systems"][sysname]["groups"][cat]
            if not ids or "win_rate_ipw" not in g:
                continue
            t = sum(p0(d) for d in ids) / len(ids)
            err[f"{sysname}:{cat}"] = {"true_rate": round(t, 4), "naive": g["win_rate_naive"], "ipw": g["win_rate_ipw"], "abs_err_naive": round(abs(g["win_rate_naive"] - t), 4),
                                       "abs_err_ipw": round(abs(g["win_rate_ipw"] - t), 4), "observed": g["observed"], "unobserved": g["unobserved"], "bounds": g["bounds_unobserved_lost_to_won"],
                                       "truth_inside_bounds": g["bounds_unobserved_lost_to_won"][0] - 0.05 <= t <= g["bounds_unobserved_lost_to_won"][1] + 0.05}
    # Deterministic selection check (no outcome noise): average true win probability over the holdout arm, plain vs re-weighted, against the population.
    cmap = {d: a["allowed_category"] for d, a in assess["full"].items()}
    sel = {}
    for cat in ("Commit", "Best Case", "Pipeline"):
        ids = [d for d, c in cmap.items() if c == cat]
        hold = [d for d in ids if outcomes[d]["arm"] == "holdout"]
        if not ids or not hold:
            continue
        pop = sum(p0(d) for d in ids) / len(ids)
        plain = sum(p0(d) for d in hold) / len(hold)
        w = {d: 1.0 / (1.0 - outcomes[d]["p_reviewed_f"]) for d in hold}
        ipw = sum(w[d] * p0(d) for d in hold) / sum(w.values())
        sel[cat] = {"population_mean_p": round(pop, 4), "holdout_plain_mean_p": round(plain, 4), "holdout_ipw_mean_p": round(ipw, 4),
                    "abs_bias_plain": round(abs(plain - pop), 4), "abs_bias_ipw": round(abs(ipw - pop), 4)}
    return {"report": rep, "estimator_vs_truth": err, "selection_check_expected_values": sel, "outcome_counts": {k: sum(1 for o in outcomes.values() if o["outcome"] == k) for k in ("won", "lost", "open", "unworked")}}


def selection_stress(seed: int = 7, n: int = 4000) -> dict:
    """Stress test of the selection handling with a deliberately strong, known selection effect (not gold_v2 data).
    Large deals win more (0.90 vs 0.40) and are reviewed far more often (p_reviewed 0.85 vs 0.15), so the holdout arm over-represents small deals."""
    import random
    rng = random.Random(seed)
    rows, truth = {}, 0.0
    for i in range(n):
        big = rng.random() < 0.5
        p_win = 0.90 if big else 0.40
        pr = 0.85 if big else 0.15
        truth += p_win
        arm = "review" if rng.random() < pr else "holdout"
        rows[f"S-{i}"] = {"arm": arm, "p_reviewed_f": pr, "outcome": "won" if rng.random() < p_win else "lost"}
    cfg = {"observed_outcomes": ["won", "lost"], "wilson_z": 1.96}
    g = calibrate.group_stats(list(rows.values()), cfg)
    t = truth / n
    return {"deals": n, "true_rate": round(t, 4), "naive": g["win_rate_naive"], "ipw": g["win_rate_ipw"], "abs_err_naive": round(abs(g["win_rate_naive"] - t), 4), "abs_err_ipw": round(abs(g["win_rate_ipw"] - t), 4)}


def run_all() -> dict:
    policy, prov = load_policy("config/policy.json"), load_prov()
    cfg = read_json("config/calibration.json")
    ok, h = heldout_hash_ok()
    if not ok:
        raise SystemExit(f"held-out files changed (hash {h}); refusing to run. Rebuild with a new set version instead of editing gold_v2.")
    dev, held = run_split("dev", policy, prov), run_split("heldout", policy, prov)
    cal = calibration_eval([dev, held], cfg)
    src = lambda f: hashlib.sha256((Path(__file__).parent.parent / f).read_bytes()).hexdigest()
    clean = lambda s: {k: v for k, v in s.items() if not k.startswith("_")}
    return {"heldout_sha256": h, "detector_source_sha256": {"dec/guard.py": src("dec/guard.py"), "dec/paraphrase.py": src("dec/paraphrase.py")},
            "dev": clean(dev), "heldout": clean(held), "calibration": cal, "selection_stress": selection_stress()}
