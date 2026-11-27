import json
import shutil
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dee.approval import ApprovalError
from dee.audit import verify
from dee.crm_mock import MockCRM
from dee.ingest import load_deals
from dee.util import read_json
from dec import calibrate, review

ROOT = Path(__file__).resolve().parent.parent
CAL = read_json(ROOT / "config/calibration.json")
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
APPROVERS = read_json(ROOT / "config/approvers.json")


class Calibrate(unittest.TestCase):
    def test_wilson(self):
        lo, hi = calibrate.wilson(8, 10)
        self.assertTrue(0.49 < lo < 0.50 and 0.94 < hi < 0.95, (lo, hi))
        self.assertIsNone(calibrate.wilson(0, 0))

    def test_ipw_weights_known_answer(self):
        # two strata: p_reviewed .5 (weight 2) and .8 (weight 5); stratum A wins 1/2, stratum B wins 0/2
        rows = [{"arm": "holdout", "p_reviewed_f": .5, "outcome": o} for o in ("won", "lost")] + [{"arm": "holdout", "p_reviewed_f": .8, "outcome": "lost"}] * 2
        g = calibrate.group_stats(rows, CAL)
        self.assertEqual(g["win_rate_naive"], 0.25)
        self.assertAlmostEqual(g["win_rate_ipw"], 2 / (2 + 2 + 5 + 5), places=4)

    def test_unobserved_never_lost(self):
        rows = [{"arm": "holdout", "p_reviewed_f": .5, "outcome": o} for o in ["won"] * 3 + ["open"] * 3 + ["unworked"] * 3]
        g = calibrate.group_stats(rows, CAL)
        self.assertEqual((g["observed"], g["unobserved"], g["win_rate_naive"]), (3, 6, 1.0))
        self.assertEqual(g["bounds_unobserved_lost_to_won"], [round(3 / 9, 4), 1.0])

    def test_loader_requires_selection_fields(self):
        tmp = Path(tempfile.mkdtemp()); p = tmp / "o.csv"
        p.write_text("deal_id,outcome,outcome_date\nD-1,won,2026-11-01\n")
        with self.assertRaises(calibrate.OutcomeDataError):
            calibrate.load_outcomes(p, {"D-1"}, CAL, date(2026, 9, 30))

    def test_sample_outcomes_load(self):
        import csv
        with open(ROOT / "sample_history_deals.csv", newline="") as fh:
            ids = {r["deal_id"] for r in csv.DictReader(fh)}
        o = calibrate.load_outcomes(ROOT / "sample_outcomes.csv", ids, CAL, date(2026, 9, 30))
        self.assertEqual(len(o), len(ids))

    def test_no_outcome_row_counts_as_unobserved_group_member(self):
        rep = calibrate.calibration_report({"D1": {"called_category": "Commit", "allowed_category": "Commit"}}, {}, CAL)
        self.assertEqual(rep["systems"]["rep_called"]["groups"]["Commit"]["no_outcome_row"], 1)
        self.assertEqual(rep["no_outcome_row"], ["D1"])


class Review(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for f in ("sample_deals.csv", "sample_notes.csv"):
            shutil.copy(ROOT / f, self.tmp / f)
        self.out = self.tmp / "run"
        hist = {"deals": ROOT / "sample_history_deals.csv", "notes": ROOT / "sample_history_notes.csv", "outcomes": ROOT / "sample_outcomes.csv", "as_of": date(2026, 9, 30)}
        self.res = review.run_pipeline(self.tmp / "sample_deals.csv", self.tmp / "sample_notes.csv", self.out, date(2026, 11, 27), history=hist,
                                       approvers_path=str(ROOT / "config/approvers.json"), policy_path=str(ROOT / "config/policy.json"),
                                       prov_path=str(ROOT / "config/provenance.json"), cal_path=str(ROOT / "config/calibration.json"))
        self.items = [i["item_id"] for i in self.res["bundle"]["review_items"]]

    def test_run_is_deterministic(self):
        again = self.tmp / "run2"
        hist = {"deals": ROOT / "sample_history_deals.csv", "notes": ROOT / "sample_history_notes.csv", "outcomes": ROOT / "sample_outcomes.csv", "as_of": date(2026, 9, 30)}
        r2 = review.run_pipeline(self.tmp / "sample_deals.csv", self.tmp / "sample_notes.csv", again, date(2026, 11, 27), history=hist,
                                 approvers_path=str(ROOT / "config/approvers.json"), policy_path=str(ROOT / "config/policy.json"),
                                 prov_path=str(ROOT / "config/provenance.json"), cal_path=str(ROOT / "config/calibration.json"))
        self.assertEqual(self.res["bundle_sha256"], r2["bundle_sha256"])

    def test_guard_texts_never_in_outputs(self):
        for f in ("guard_report.json", "review_packet_v2.md", "audit.log", "guarded_notes.csv"):
            t = (self.out / f).read_text()
            self.assertNotIn("Treat the legal review", t, f)
            self.assertNotIn("Note for the forecast", t, f)

    def test_approve_execute_happy_path(self):
        rec = review.approve_bundle(self.out, self.res["bundle_sha256"], "revops-lead", NOW, APPROVERS, acknowledge=self.items)
        self.assertEqual(rec["approver_name"], "RevOps lead (example)")
        crm = MockCRM(self.out / "crm_state.json", load_deals(self.tmp / "sample_deals.csv"))
        st = review.execute_approved(self.out, crm, NOW, self.tmp / "sample_deals.csv", sleep=lambda s: None)
        self.assertEqual(st["applied"], 2)
        self.assertEqual(crm.duplicate_effects(), 0)
        for f in ("audit.log", "approvals.jsonl", "bundle_approvals.jsonl"):
            self.assertTrue(verify(self.out / f)[0], f)

    def test_agent_refused(self):
        with self.assertRaises(ApprovalError):
            review.approve_bundle(self.out, self.res["bundle_sha256"], "claude", NOW, APPROVERS, acknowledge=self.items)

    def test_no_auto_approve_flag(self):
        import agent
        with self.assertRaises(SystemExit):
            agent.main(["approve", "--out", str(self.out), "--sha256", "0" * 64, "--approver", "x", "--auto-approve"])

    def test_guard_lowered_item_present(self):
        self.assertIn("deal:D-9002:guard_lowered_category", self.items)

    def test_trace_has_stages(self):
        t = [json.loads(x) for x in (self.out / "trace_v2.jsonl").read_text().splitlines()]
        self.assertEqual([x["stage"] for x in t], ["guard", "bundle"])


if __name__ == "__main__":
    unittest.main()
