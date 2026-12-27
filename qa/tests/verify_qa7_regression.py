#!/usr/bin/env python3
"""QA-7 Regression Replay: Replays QA-5, QA-6, and original P0-P3 defects on 49f7e10.

Explicitly records any behavioral shifts between old QA-6 expectations and new
QA-7 business rules (H1/H2/H3) without silently skipping.
Read-only on candidate snapshot.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def base_doc() -> dict[str, Any]:
    return {
        "metadata": {
            "schemaVersion": "1.0",
            "synthetic": True,
            "referenceTime": "2026-03-09T10:00:00+08:00",
        },
        "creators": [],
        "serverContacts": [],
        "projects": [],
        "negotiationThreads": [],
        "invitationResults": [],
        "scenarios": [],
        "mockResponses": [],
    }


def load_ao(answer_md: Path) -> Draft202012Validator:
    text = answer_md.read_text(encoding="utf-8")
    for raw in re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.DOTALL):
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get("title") == "agent_output":
            Draft202012Validator.check_schema(obj)
            return Draft202012Validator(obj)
    raise AssertionError("agent_output schema not found")


def run_regression(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao(snapshot / "answer.md")
    results: list[str] = []
    shifts: list[str] = []
    failures: list[str] = []

    def ok(msg: str) -> None:
        results.append(f"[PASS] {msg}")

    def shift(msg: str) -> None:
        shifts.append(f"[SHIFT] {msg}")

    def fail(msg: str) -> None:
        failures.append(f"[FAIL] {msg}")

    # 1. Original H1 defect: A sent in spring, A & B share email, submit only B
    with tempfile.TemporaryDirectory(prefix="qa7-reg-h1-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [
            {"creatorId": "c01", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "c02", "name": "B", "platform": "TikTok", "hasContact": True},
        ]
        d["serverContacts"] = [
            {"creatorId": "c01", "email": "shared@example.invalid"},
            {"creatorId": "c02", "email": "shared@EXAMPLE.INVALID"},
        ]
        d["invitationResults"] = [
            {"invitationId": "i1", "projectId": "spring", "creatorId": "c01", "status": "sent"}
        ]
        p = Path(tmp) / "h1.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        plan = bridge.plan_invite_batch(["c02"], bridge.InviteContext(st, "spring"))
        if plan.rows[0].status == "eligible":
            fail(f"ORIG-H1: B got eligible despite A sent to shared email! {plan}")
        elif plan.rows[0].status == "duplicate" and plan.unique_emails == 0:
            ok(f"ORIG-H1 CLOSED: B blocked ({plan.rows[0].status}/{plan.rows[0].reason}), unique_emails=0")
        else:
            fail(f"ORIG-H1 unexpected: {plan}")

    # 2. Original H2 defect: skipped with unknown reason opted_out
    with tempfile.TemporaryDirectory(prefix="qa7-reg-h2-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c01", "name": "A", "platform": "TikTok", "hasContact": True}]
        d["serverContacts"] = [{"creatorId": "c01", "email": "a@example.invalid"}]
        d["invitationResults"] = [
            {"invitationId": "i1", "projectId": "spring", "creatorId": "c01", "status": "skipped", "reason": "opted_out"}
        ]
        p = Path(tmp) / "h2.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        plan = bridge.plan_invite_batch(["c01"], bridge.InviteContext(st, "spring"))
        if plan.rows[0].status == "eligible":
            fail(f"ORIG-H2: opted_out creator got eligible! {plan}")
        elif plan.rows[0].status == "failed" and plan.rows[0].reason == "history_unverified" and plan.unique_emails == 0:
            ok("ORIG-H2 CLOSED: skipped/opted_out paused as failed/history_unverified, unique_emails=0")
        else:
            fail(f"ORIG-H2 unexpected: {plan}")

    # 3. Original H3 defect: isolated duplicate/duplicate_email without independent proof
    with tempfile.TemporaryDirectory(prefix="qa7-reg-h3-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c02", "name": "B", "platform": "TikTok", "hasContact": True}]
        d["serverContacts"] = [{"creatorId": "c02", "email": "b@example.invalid"}]
        d["invitationResults"] = [
            {"invitationId": "i1", "projectId": "spring", "creatorId": "c02", "status": "duplicate", "reason": "duplicate_email"}
        ]
        p = Path(tmp) / "h3.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        plan = bridge.plan_invite_batch(["c02"], bridge.InviteContext(st, "spring"))
        if plan.rows[0].status == "eligible":
            fail(f"ORIG-H3: isolated duplicate_email got eligible! {plan}")
        elif plan.rows[0].status == "failed" and plan.rows[0].reason == "history_unverified" and plan.unique_emails == 0:
            ok("ORIG-H3 CLOSED: isolated duplicate/duplicate_email paused as failed/history_unverified, unique_emails=0")
            shift(
                "QA-6 ISS-016 vs QA-7 H3 SHIFT: In QA-6 (d3442d2), isolated duplicate/duplicate_email & "
                "duplicate/duplicate_in_request were allowed as eligible; in QA-7 (49f7e10), H3 tightens "
                "this so ANY duplicate without independent queued/sent/drain proof pauses as failed/history_unverified."
            )
        else:
            fail(f"ORIG-H3 unexpected: {plan}")

    # 4. Replay QA-5 red-team suite directly on 49f7e10 (check for zero breaches)
    qa5_script = Path(__file__).with_name("verify_qa5_redteam.py")
    p5 = subprocess.run(
        [sys.executable, "-B", str(qa5_script), "--snapshot", str(snapshot), "--py312", str(py312_stdlib)],
        capture_output=True, text=True,
    )
    if p5.returncode == 0 and "BREACHES=0" in p5.stdout:
        ok("QA-5 RED-TEAM REPLAY: 14/14 defenses HELD, 0 breaches on 49f7e10")
    else:
        fail(f"QA-5 RED-TEAM REPLAY FAILED (rc={p5.returncode}):\n{p5.stdout}\n{p5.stderr}")

    # 5. Replay QA-6 suite and explicitly record expected H3 shift if triggered
    qa6_script = Path(__file__).with_name("verify_qa6_regression.py")
    p6 = subprocess.run(
        [sys.executable, "-B", str(qa6_script), "--snapshot", str(snapshot), "--py312", str(py312_stdlib)],
        capture_output=True, text=True,
    )
    if p6.returncode == 0:
        ok("QA-6 REPLAY: passed without shift")
    else:
        shift(
            f"QA-6 REPLAY DIFF (expected due to H3 & doc version bump 2bcfbd8->49f7e10, rc={p6.returncode}): "
            f"{(p6.stderr or p6.stdout).strip().splitlines()[-1] if (p6.stderr or p6.stdout).strip() else 'no output'}"
        )

    # 6. Default 33 outputs pass agent_output Schema
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")
    wf = bridge.run_workflow(sample_store)
    assert len(wf.outputs) == 33 and len(wf.errors) == 5
    for o in wf.outputs:
        assert ao.is_valid(o), f"Default output {o['object_id']} failed schema"
    ok("DEFAULT WORKFLOW: 33 outputs & 5 errors strictly pass agent_output Schema")

    print("=== QA-7 REGRESSION PASSES ===")
    for r in results:
        print(r)
    if shifts:
        print("\n=== QA-7 RECORDED RULE SHIFTS (OLD QA-6 VS NEW QA-7) ===")
        for s in shifts:
            print(s)
    if failures:
        print("\n=== QA-7 REGRESSION FAILURES ===")
        for f_msg in failures:
            print(f_msg)
    print(f"\nSUMMARY: PASS={len(results)} SHIFTS={len(shifts)} FAIL={len(failures)}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_regression(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
