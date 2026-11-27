"""CLI: run -> show -> approve -> execute (local mock CRM only) -> verify. All data is synthetic. No external writes."""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from dee.approval import ApprovalError
from dee.audit import verify
from dee.crm_mock import MockCRM
from dee.ingest import load_deals
from dee.util import read_json
from dec import review
from dec.calibrate import OutcomeDataError


def _now(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else datetime.now(timezone.utc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agent.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--deals", default="sample_deals.csv"); r.add_argument("--notes", default="sample_notes.csv")
    r.add_argument("--out", default="outputs/run"); r.add_argument("--as-of", default="2026-11-27")
    r.add_argument("--history-deals"); r.add_argument("--history-notes"); r.add_argument("--history-outcomes"); r.add_argument("--history-as-of", default="2026-09-30")
    r.add_argument("--approvers", default="config/approvers.json")
    for name in ("show", "verify"):
        s = sub.add_parser(name); s.add_argument("--out", default="outputs/run")
    a_ = sub.add_parser("approve")
    a_.add_argument("--out", default="outputs/run"); a_.add_argument("--sha256", required=True); a_.add_argument("--approver", required=True)
    a_.add_argument("--ack", nargs="*", default=[], help="review item ids you have read")
    a_.add_argument("--ack-all", action="store_true", help="you have read every item in review_packet_v2.md (a human statement, logged)")
    a_.add_argument("--hold", nargs="*", default=[], help="held item ids to release, e.g. D-1:category_change")
    a_.add_argument("--approvers", default="config/approvers.json"); a_.add_argument("--now")
    e = sub.add_parser("execute")
    e.add_argument("--out", default="outputs/run"); e.add_argument("--deals", default="sample_deals.csv"); e.add_argument("--now"); e.add_argument("--no-sleep", action="store_true")
    args = ap.parse_args(argv)
    out = Path(args.out)
    try:
        if args.cmd == "run":
            hist = None
            if args.history_deals:
                hist = {"deals": args.history_deals, "notes": args.history_notes, "outcomes": args.history_outcomes, "as_of": date.fromisoformat(args.history_as_of)}
            res = review.run_pipeline(args.deals, args.notes, out, date.fromisoformat(args.as_of), history=hist, approvers_path=args.approvers)
            c = res["bundle"]["counts"]
            print(f"run {res['bundle']['run_id']}: {c['docs']} docs, {c['downgraded']} downgraded, {c['dropped']} dropped, {c['sentences_quarantined']} sentences quarantined, "
                  f"{c['deals_lowered_by_guard']} deals lowered by the guard, {c['deals_changed_vs_slice1']} differ from slice 1; {len(res['bundle']['review_items'])} review items")
            print("bundle sha256:", res["bundle_sha256"])
            print("next: python agent.py show --out", out)
        elif args.cmd == "show":
            b = read_json(out / "review_bundle.json")
            print((out / "review_packet_v2.md").read_text())
            print("bundle sha256:", read_json(out / "bundle_manifest.json")["bundle_sha256"])
            print("review items:", ", ".join(i["item_id"] for i in b["review_items"]) or "none")
        elif args.cmd == "approve":
            b = read_json(out / "review_bundle.json")
            ack = [i["item_id"] for i in b["review_items"]] if args.ack_all else args.ack
            rec = review.approve_bundle(out, args.sha256, args.approver, _now(args.now), read_json(args.approvers), held_items=args.hold, acknowledge=ack)
            print(f"approved by {rec['approver_name']} until {rec['expires_at']}")
        elif args.cmd == "execute":
            now = _now(args.now)
            crm = MockCRM(out / "crm_state.json", load_deals(args.deals))
            kw = {"sleep": (lambda s: None)} if args.no_sleep else {}
            print(review.execute_approved(out, crm, now, args.deals, **kw))
        elif args.cmd == "verify":
            for f in ("audit.log", "approvals.jsonl", "bundle_approvals.jsonl"):
                if (out / f).exists():
                    print(f, *verify(out / f))
    except (ApprovalError, OutcomeDataError) as ex:
        print("refused:", ex, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
