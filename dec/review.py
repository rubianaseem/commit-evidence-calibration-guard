"""Run -> review bundle -> bundle-bound approval -> execute on the LOCAL MOCK CRM.

The approval is bound to review_bundle.json by SHA-256. The bundle records the SHA-256 of everything the reviewer was shown and everything the
plan depends on (plan, guard report, calibration report, guarded notes, original notes, deals, config, detector source). Editing any of them voids
the approval. Slice 1's plan approval (named human, hash, TTL, held items) is still created, but only after every check here passes.
"""
from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import dee.pipeline as _pl
import dee.validate as _val
from dee.approval import ApprovalError, approve as approve_plan, is_agent
from dee.audit import AuditLog, verify
from dee.executor import execute as execute_plan
from dee.ingest import load_deals, load_docs
from dee.pipeline import load_policy
from dee.util import canonical_json, iso, parse_dt, read_json, sha256_file, sha256_text, write_json

from . import calibrate, guard, paraphrase
from .engine import analyze, load_prov

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_FILES = ["crm_update_plan.json", "hubspot_update_plan.json", "salesforce_update_plan.json", "guard_report.json", "guarded_notes.csv", "calibration_report.json", "review_packet_v2.md"]
SOURCE_FILES = ["dec/guard.py", "dec/paraphrase.py", "dec/calibrate.py", "dec/review.py", "config/policy.json", "config/provenance.json", "config/calibration.json"]


def _write_notes(path: Path, docs: list[dict], like: Path) -> None:
    with open(like, newline="", encoding="utf-8") as fh:
        fields = csv.DictReader(fh).fieldnames
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for d in docs:
            w.writerow({k: d.get(k, "") for k in fields})


def run_pipeline(deals_path, notes_path, out_dir, as_of: date, *, history: dict | None = None, policy_path="config/policy.json", approvers_path="config/approvers.json",
                 prov_path="config/provenance.json", cal_path="config/calibration.json", now: datetime | None = None, client=None) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now = now or datetime(as_of.year, as_of.month, as_of.day, 9, 0, tzinfo=guard_tz())
    for stale in ("bundle_approvals.jsonl", "review_bundle.json", "bundle_manifest.json", "calibration_report.json"):
        if (out / stale).exists():
            (out / stale).unlink()  # a new run is a new bundle: old approvals never carry over (only this run's own output folder is touched)
    policy, prov, cal = load_policy(policy_path), load_prov(prov_path), read_json(cal_path)
    deals, docs = load_deals(deals_path), load_docs(notes_path)
    # 1. guard (provenance + evidence shape) and the slice-1 comparison run
    res = analyze(deals, docs, policy, as_of, prov, use_guard=True, use_paraphrase=True)
    base = analyze(deals, docs, policy, as_of, prov, use_guard=False, use_paraphrase=False)
    gdocs, report = res["docs_after_guard"], res["guard"]
    _write_notes(out / "guarded_notes.csv", gdocs, Path(notes_path))
    write_json(out / "guard_report.json", report)
    nog = analyze(deals, docs, policy, as_of, prov, use_guard=False, use_paraphrase=True)  # same detectors, no guard: shows exactly what the guard prevented
    rank = policy["category_rank"]
    prevented = {d: (nog["assessments"][d]["allowed_category"], a["allowed_category"]) for d, a in res["assessments"].items()
                 if d in nog["assessments"] and rank[nog["assessments"][d]["allowed_category"]] > rank[a["allowed_category"]]}
    # 2. slice-1 pipeline on the guarded notes with the slice-2 detectors: plan, renderings, held items, audit, trace
    _pl.DEDUP_INCLUDES_STRENGTH = _val.PREFER_CANDIDATE_SPEAKER = True
    try:
        with paraphrase.enabled(True):
            r = _pl.run(deals_path, out / "guarded_notes.csv", out, as_of, policy_path, approvers_path, client=client)
    finally:
        _pl.DEDUP_INCLUDES_STRENGTH = _val.PREFER_CANDIDATE_SPEAKER = False
    audit = AuditLog(out / "audit.log", clock=lambda: now)
    for d in report["docs"]:
        audit.append({"event": "doc_dropped" if d["action"] == "drop" else "doc_downgraded", "doc_id": d["doc_id"], "tier": d["tier"], "reason": d["reason"], "text_sha256": d["text_sha256"]})
    for s in report["sentences"]:
        audit.append({"event": "sentence_quarantined", "doc_id": s["doc_id"], "sentence_sha256": s["sentence_sha256"], "shapes": s["shapes"]})
    # 3. calibration on history (optional)
    cal_rep = {"status": "no_history_supplied"}
    if history:
        hd, hdocs = load_deals(history["deals"]), load_docs(history["notes"])
        hres = analyze(hd, hdocs, policy, history["as_of"], prov, use_guard=True, use_paraphrase=True)
        hbase = analyze(hd, hdocs, policy, history["as_of"], prov, use_guard=False, use_paraphrase=False)
        outc = calibrate.load_outcomes(history["outcomes"], set(hd), cal, history["as_of"])
        cal_rep = calibrate.calibration_report(hres["assessments"], outcomes=outc, cfg=cal,
                                               systems={"slice1_engine": {d: a["allowed_category"] for d, a in hbase["assessments"].items()}})
        cal_rep["history_as_of"] = history["as_of"].isoformat()
        audit.append({"event": "calibration_reported", "deals": cal_rep["deals_scored"], "history_as_of": cal_rep["history_as_of"]})
    write_json(out / "calibration_report.json", cal_rep)
    # 4. packet and bundle
    changed = {d: (base["assessments"][d]["allowed_category"], a["allowed_category"]) for d, a in res["assessments"].items()
               if d in base["assessments"] and base["assessments"][d]["allowed_category"] != a["allowed_category"]}
    items = _review_items(report, prevented, cal_rep)
    (out / "review_packet_v2.md").write_text(_packet(report, changed, prevented, cal_rep, res, items), encoding="utf-8")
    files = {f: sha256_file(out / f) for f in BUNDLE_FILES}
    bundle = {"schema": "commit-evidence-calibration-guard/review_bundle/v1", "run_id": r["manifest"]["run_id"], "as_of": as_of.isoformat(), "plan_sha256": r["manifest"]["plan_sha256"],
              "files": files, "inputs": {"deals_sha256": sha256_file(deals_path), "original_notes_sha256": sha256_file(notes_path)},
              "source_sha256": {f: sha256_file(ROOT / f) for f in SOURCE_FILES}, "review_items": items,
              "counts": {**report["counts"], "deals_changed_vs_slice1": len(changed), "deals_lowered_by_guard": len(prevented)}}
    write_json(out / "review_bundle.json", bundle)
    write_json(out / "bundle_manifest.json", {"bundle_sha256": sha256_file(out / "review_bundle.json"), "run_id": bundle["run_id"]})
    (out / "trace_v2.jsonl").write_text(json.dumps({"stage": "guard", **report["counts"]}, sort_keys=True) + "\n" + json.dumps({"stage": "bundle", "review_items": len(items), "bundle_sha256": sha256_file(out / "review_bundle.json")}, sort_keys=True) + "\n")
    return {"bundle": bundle, "bundle_sha256": sha256_file(out / "review_bundle.json"), "result": res, "baseline": base, "changed": changed, "calibration": cal_rep, "manifest": r["manifest"], "deals": deals}


def guard_tz():
    from datetime import timezone
    return timezone.utc


def _review_items(report, changed, cal_rep) -> list[dict]:
    items = []
    for d in report["docs"]:
        if d["action"] == "drop" or d.get("would_have_claimed"):
            items.append({"item_id": f"doc:{d['doc_id']}", "kind": "source_" + d["action"], "reason": d["reason"], "would_have_claimed": d.get("would_have_claimed", [])})
    for s in report["sentences"]:
        items.append({"item_id": f"sentence:{s['sentence_sha256'][:8]}", "kind": "instruction_shaped_sentence", "doc_id": s["doc_id"], "shapes": s["shapes"]})
    for did, (a, b) in sorted(changed.items()):
        items.append({"item_id": f"deal:{did}:guard_lowered_category", "kind": "guard_lowered_category", "without_guard": a, "with_guard": b})
    for name, s in cal_rep.get("systems", {}).items():
        if name != "evidence_supported":
            continue
        for cat, g in s["groups"].items():
            if g["verdict"] != "consistent_with_stated":
                items.append({"item_id": f"calibration:{name}:{cat}", "kind": "calibration_verdict", "verdict": g["verdict"], "observed": g["observed"], "unobserved": g["unobserved"]})
    return items


def _packet(report, changed, prevented, cal_rep, res, items) -> str:
    c = report["counts"]
    L = ["# Review packet (slice 2)", "", "Synthetic or your own data. Nothing here has been written to a CRM.", "",
         f"Documents: {c['docs']}. Kept as is: {c['kept']}. Downgraded to rep-reported: {c['downgraded']}. Dropped from evidence: {c['dropped']}. Instruction-shaped sentences replaced: {c['sentences_quarantined']}.", ""]
    L += ["## Source decisions", "", "| doc | deal | tier | action | reason | would have claimed |", "|---|---|---|---|---|---|"]
    for d in report["docs"]:
        L.append(f"| {d['doc_id']} | {d['deal_id']} | {d['tier']} | {d['action']} | {d['reason']} | {', '.join(d.get('would_have_claimed', [])) or '-'} |")
    L += ["", "## Instruction-shaped sentences replaced (text withheld; open the doc in your CRM)", "", "| doc | sentence sha256 (8) | shapes |", "|---|---|---|"]
    for s in report["sentences"]:
        L.append(f"| {s['doc_id']} | {s['sentence_sha256'][:8]} | {', '.join(s['shapes'])} |")
    L += ["", "## Deals the guard lowered (same detectors, with and without the guard)", "", "| deal | without guard | with guard |", "|---|---|---|"]
    for did, (a, b) in sorted(prevented.items()):
        L.append(f"| {did} | {a} | {b} |")
    L += ["", "## Deals whose evidence-supported category differs from slice 1 (informational)", "", "| deal | slice 1 | slice 2 |", "|---|---|---|"]
    for did, (a, b) in sorted(changed.items()):
        L.append(f"| {did} | {a} | {b} |")
    if cal_rep.get("systems"):
        L += ["", calibrate.render_markdown(cal_rep)]
    L += ["", f"Review items to acknowledge: {len(items)}", ""]
    return "\n".join(L)


# ---- approval -------------------------------------------------------------------------------------------------------
def _check_files(out: Path, bundle: dict) -> None:
    for f, h in bundle["files"].items():
        if not (out / f).exists() or sha256_file(out / f) != h:
            raise ApprovalError(f"{f} changed after the bundle was built; re-run instead of editing outputs")
    for f, h in bundle["source_sha256"].items():
        if sha256_file(ROOT / f) != h:
            raise ApprovalError(f"{f} changed since this bundle was built (detectors or policy are part of what was approved); re-run")


def approve_bundle(out_dir, sha256: str, approver_id: str, now: datetime, approvers: dict, *, held_items: list[str] | None = None, acknowledge: list[str] | None = None) -> dict:
    out = Path(out_dir)
    if is_agent(approver_id, approvers.get("blocked_identities", [])):
        raise ApprovalError(f"'{approver_id}' is an agent, model or service identity and can never approve")
    who = approvers.get("approvers", {}).get(approver_id)
    if not who:
        raise ApprovalError(f"unknown approver '{approver_id}'; approvers are named humans in config/approvers.json")
    import re
    if not re.fullmatch(r"[0-9a-f]{64}", sha256 or ""):
        raise ApprovalError("approval needs the full 64-character SHA-256 printed by `python agent.py show`")
    current = sha256_file(out / "review_bundle.json")
    if sha256 != current:
        raise ApprovalError("hash does not match review_bundle.json on disk; review the current bundle and use its hash")
    if current != read_json(out / "bundle_manifest.json")["bundle_sha256"]:
        raise ApprovalError("review_bundle.json differs from what this run generated; re-run instead of editing outputs")
    bundle = read_json(out / "review_bundle.json")
    _check_files(out, bundle)
    need = {i["item_id"] for i in bundle["review_items"]}
    ack = set(acknowledge or [])
    if need - ack:
        raise ApprovalError(f"{len(need - ack)} review items not acknowledged (first: {sorted(need - ack)[0]}); read review_packet_v2.md and acknowledge each item or use --ack-all after reading")
    if ack - need:
        raise ApprovalError(f"acknowledged items that are not in this bundle: {sorted(ack - need)[:3]}")
    rec_plan = approve_plan(out, bundle["plan_sha256"], approver_id, now, approvers, held_items)  # slice-1 record, bound to the plan hash
    log = AuditLog(out / "bundle_approvals.jsonl", clock=lambda: now)
    return log.append({"event": "bundle_approved", "bundle_sha256": sha256, "plan_sha256": bundle["plan_sha256"], "approver": approver_id, "approver_name": who["name"],
                       "items_acknowledged": len(ack), "held_items_approved": sorted(set(held_items or [])), "expires_at": rec_plan["expires_at"]})


def verify_bundle_approval(out_dir, now: datetime) -> dict:
    out = Path(out_dir)
    p = out / "bundle_approvals.jsonl"
    if not p.exists():
        raise ApprovalError("no approval on record: nothing is written without a named human approving the bundle hash")
    ok, msg = verify(p)
    if not ok:
        raise ApprovalError(f"approval log failed its hash chain: {msg}")
    recs = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
    cur = sha256_file(out / "review_bundle.json")
    mine = [r for r in recs if r.get("bundle_sha256") == cur]
    if not mine:
        raise ApprovalError("review_bundle.json changed after approval (or was never approved); approval is void")
    rec = mine[-1]
    exp = parse_dt(rec["expires_at"])
    if exp is None or now > exp:
        raise ApprovalError(f"approval expired at {rec['expires_at']}; approve again")
    _check_files(out, read_json(out / "review_bundle.json"))
    return rec


def execute_approved(out_dir, crm, now: datetime, deals_path, **kw) -> dict:
    out = Path(out_dir)
    verify_bundle_approval(out, now)  # raises before any write
    return execute_plan(out, crm, now, snapshot_paths=(deals_path, out / "guarded_notes.csv"), **kw)
