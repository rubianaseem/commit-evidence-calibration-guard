"""End-to-end demo on the synthetic samples:
run (guard + detectors + calibration) -> refused execute -> refused agent approval -> refused approval without acknowledging the review items
-> named human approves the bundle hash -> execute against the LOCAL MOCK CRM -> edit after approval voids it."""
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

from dee.approval import ApprovalError
from dee.crm_mock import MockCRM
from dee.ingest import load_deals
from dee.util import read_json
from dec import review

OUT = Path("outputs/demo")
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
if OUT.exists():
    shutil.rmtree(OUT)  # only ever touches this script's own demo output folder
hist = {"deals": "sample_history_deals.csv", "notes": "sample_history_notes.csv", "outcomes": "sample_outcomes.csv", "as_of": date(2026, 9, 30)}
res = review.run_pipeline("sample_deals.csv", "sample_notes.csv", OUT, date(2026, 11, 27), history=hist)
c = res["bundle"]["counts"]
print(f"documents {c['docs']}: kept {c['kept']}, downgraded to rep-reported {c['downgraded']}, dropped {c['dropped']}, instruction-shaped sentences replaced {c['sentences_quarantined']}")
print("\ndeal     rep called -> slice 1 says -> slice 2 says")
for did, a in sorted(res["result"]["assessments"].items()):
    b = res["baseline"]["assessments"][did]
    print(f"{did}  {a['called_category']:<10} -> {b['allowed_category']:<12} -> {a['allowed_category']}")
print("\nguard decisions:")
for d in res["result"]["guard"]["docs"]:
    print(f"  {d['doc_id']:<5} {d['deal_id']}  {d['action']:<9} {d['reason']:<24} would have claimed: {', '.join(d.get('would_have_claimed', [])) or '-'}")
for s in res["result"]["guard"]["sentences"]:
    print(f"  {s['doc_id']:<5} sentence {s['sentence_sha256'][:8]} replaced ({', '.join(s['shapes'])})")
ev = res["calibration"]["systems"]
print("\ncalibration on 42 synthetic history deals (holdout arm, IPW):")
for name in ("rep_called", "evidence_supported"):
    g = ev[name]["groups"]["Commit"]
    print(f"  {name:<19} Commit: holdout {g['holdout']}, observed {g['observed']}, unobserved {g['unobserved']}, win rate IPW {g.get('win_rate_ipw', '-')}, stated {g['stated_probability']}, verdict {g['verdict']}")
    print(f"  {'':<19} Brier (lower is better) {ev[name]['brier_ipw']}")
sha, items = res["bundle_sha256"], [i["item_id"] for i in res["bundle"]["review_items"]]
print("\nbundle sha256:", sha[:16] + "...", "| review items:", len(items))
approvers = read_json("config/approvers.json")
crm = MockCRM(OUT / "crm_state.json", load_deals("sample_deals.csv"))
for label, fn in (("execute before approval", lambda: review.execute_approved(OUT, crm, NOW, "sample_deals.csv")),
                  ("approval by 'claude'", lambda: review.approve_bundle(OUT, sha, "claude", NOW, approvers, acknowledge=items)),
                  ("approval without reading the review items", lambda: review.approve_bundle(OUT, sha, "revops-lead", NOW, approvers, acknowledge=[]))):
    try:
        fn()
    except ApprovalError as e:
        print(f"refused: {label} -> {e}")
rec = review.approve_bundle(OUT, sha, "revops-lead", NOW, approvers, held_items=["D-9002:category_change"], acknowledge=items)
print("approved by", rec["approver_name"], "| items acknowledged:", rec["items_acknowledged"], "| held released:", rec["held_items_approved"])
print("execute (local mock CRM):", review.execute_approved(OUT, crm, NOW, "sample_deals.csv", sleep=lambda s: None))
print("duplicate CRM effects:", crm.duplicate_effects(), "| D-9002 category in mock CRM:", crm.get_deal("D-9002")["forecast_category"])
with open(OUT / "guard_report.json", "a") as fh:
    fh.write(" ")  # simulate someone editing the reviewed material after approval
try:
    review.execute_approved(OUT, crm, NOW, "sample_deals.csv")
except ApprovalError as e:
    print("edit after approval ->", e)
