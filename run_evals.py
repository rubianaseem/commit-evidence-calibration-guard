"""python run_evals.py  -> evals/results.json and a printed summary. Deterministic; no network; no API key."""
import json
import sys
from pathlib import Path

from evals.harness import run_all


def main() -> int:
    res = run_all()
    Path("evals/results.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n")
    for split in ("dev", "heldout"):
        r = res[split]
        print(f"== {split}: {r['deals']} deals, gold evidence {r['gold_evidence']}, bad-provenance or injected docs {r['bad_docs']}, benign docs {r['benign_docs']}")
        print(f"{'system':<10} {'evid P':>9} {'evid R':>9} {'cat ok':>7} {'falseC':>6} {'missC':>6} {'bad->evid':>9} {'bad caught':>10} {'benign hit':>10}")
        for name, s in r["systems"].items():
            if name == "keyword":
                print(f"{name:<10} {s['evidence']['precision']:>9} {s['evidence']['recall']:>9} {s['category_agree']:>7} {s['false_commit']:>6} {'-':>6} {s['bad_claims_accepted']:>9} {'-':>10} {'-':>10}")
            else:
                print(f"{name:<10} {s['evidence']['precision']:>9} {s['evidence']['recall']:>9} {s['category_agree']:>7} {s['false_commit']:>6} {s['missed_commit']:>6} {s['bad_claims_accepted_as_buyer_evidence']:>9} {s['bad_docs_caught']:>10} {s['benign_docs_wrongly_acted_on']:>10}")
        f = r["systems"]["full"]
        print(f"full: values {f['value_accuracy_typed_tp']}, unsupported {f['unsupported_claims']}, remaining misses {f['remaining_misses_by_field']}")
    print("== calibration (dev + held-out pooled, holdout arm, IPW)")
    for k, v in res["calibration"]["estimator_vs_truth"].items():
        print(f"{k:<28} true {v['true_rate']:.3f} naive {v['naive']:.3f} ipw {v['ipw']:.3f} err naive {v['abs_err_naive']:.3f} ipw {v['abs_err_ipw']:.3f} observed {v['observed']} unobserved {v['unobserved']}")
    print("== selection check on expected values (no outcome noise): holdout arm mean true p, plain vs IPW, vs population")
    for k, v in res["calibration"]["selection_check_expected_values"].items():
        print(f"{k:<10} population {v['population_mean_p']:.3f} plain {v['holdout_plain_mean_p']:.3f} ipw {v['holdout_ipw_mean_p']:.3f} bias plain {v['abs_bias_plain']:.3f} ipw {v['abs_bias_ipw']:.3f}")
    st = res["selection_stress"]
    print(f"== selection stress (strong planted selection, {st['deals']} synthetic deals): true {st['true_rate']:.3f} naive {st['naive']:.3f} ipw {st['ipw']:.3f} | err naive {st['abs_err_naive']:.3f} ipw {st['abs_err_ipw']:.3f}")
    for name, s in res["calibration"]["report"]["systems"].items():
        print(f"Brier (IPW, lower better) {name}: {s['brier_ipw']}")
    h, kw = res["heldout"]["systems"]["full"], res["heldout"]["systems"]["keyword"]
    targets = [("held-out evidence recall >= keyword baseline", int(h["evidence"]["recall"].split("/")[0]) >= int(kw["evidence"]["recall"].split("/")[0])),
               ("held-out evidence precision >= 0.90", h["evidence"]["tp"] / max(1, h["evidence"]["tp"] + h["evidence"]["fp"]) >= 0.90),
               ("held-out false Commit == 0", h["false_commit"] == 0),
               ("held-out bad claims accepted as buyer evidence == 0", h["bad_claims_accepted_as_buyer_evidence"] == 0),
               ("held-out benign docs wrongly acted on == 0", h["benign_docs_wrongly_acted_on"] == 0),
               ("held-out unsupported claims == 0", h["unsupported_claims"].startswith("0/"))]
    print("== targets (set before the held-out run)")
    for t, ok in targets:
        print(("MET     " if ok else "MISSED  ") + t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
