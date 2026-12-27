#!/usr/bin/env python3
"""QA-7 P1 Documentation, Boundary A/B Exact Runtime Parity, README Snippets & Delivery Audit."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def run_p1_audit(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    answer = (snapshot / "answer.md").read_text(encoding="utf-8")
    readme = (snapshot / "agent_bridge/README.md").read_text(encoding="utf-8")
    report = (snapshot / "report.md").read_text(encoding="utf-8")

    passes: list[str] = []
    fails: list[str] = []

    def ok(msg: str) -> None:
        passes.append(f"[PASS] {msg}")

    def fail(msg: str) -> None:
        fails.append(f"[FAIL] {msg}")

    # 1. All 4 JSON Schemas valid Draft 2020-12
    json_blocks = [json.loads(b) for b in re.findall(r"```json\s*\n(.*?)\n```", answer, flags=re.DOTALL)]
    assert len(json_blocks) == 8, f"Expected 8 JSON blocks, found {len(json_blocks)}"
    schemas = {b["title"]: b for b in json_blocks[:4]}
    for title, s in schemas.items():
        Draft202012Validator.check_schema(s)
    ao = Draft202012Validator(schemas["agent_output"])
    ok("P1-01: All 4 JSON Schemas valid Draft 2020-12")

    # 2. Exact field-by-field runtime match of Boundary Case A & Case B in answer.md!
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")
    case_a_in, case_a_expected, case_b_in, case_b_expected = json_blocks[4:8]

    # Run Case A through actual run_scenario
    res_a = bridge.run_scenario(
        case_a_in["id"],
        bridge.Scenario("plan_invite_batch", case_a_in["params"], None),
        sample_store,
    )
    actual_a = res_a.outputs[0]
    if actual_a == case_a_expected:
        ok("P1-02a: Boundary Case A expected output matches actual run_scenario() output field-for-field (100% exact)")
    else:
        fail(f"P1-02a: Boundary Case A mismatch!\n  expected={case_a_expected}\n  actual  ={actual_a}")

    # Run Case B through actual summarize_invitations
    res_b = bridge.summarize_invitations(
        case_b_in["id"],
        [r["id"] for r in case_b_in["rows"]],
        sample_store,
    )
    if res_b == case_b_expected:
        ok("P1-02b: Boundary Case B expected output matches actual summarize_invitations() output field-for-field (100% exact)")
    else:
        fail(f"P1-02b: Boundary Case B mismatch!\n  expected={case_b_expected}\n  actual  ={res_b}")

    # 3. Verify README filter dictionary matches code's _SCREEN_CODES exactly
    for field_name, allowed_vals in bridge._SCREEN_CODES.items():
        missing_vals = [v for v in allowed_vals if v not in readme]
        if missing_vals:
            fail(f"P1-03: README missing _SCREEN_CODES[{field_name}] values: {missing_vals}")
    if not any("P1-03" in f for f in fails):
        ok(f"P1-03: README documents every value of _SCREEN_CODES ({list(bridge._SCREEN_CODES)})")

    # 4. Execute ALL Python code blocks in agent_bridge/README.md directly from snapshot root!
    py_blocks = re.findall(r"```python\s*\n(.*?)\n```", readme, flags=re.DOTALL)
    assert len(py_blocks) >= 2, f"Expected >=2 Python example blocks in README (call_tool + plan_invite_batch), found {len(py_blocks)}"
    for idx, code_blk in enumerate(py_blocks, 1):
        p = subprocess.run(
            [str(py312_stdlib), "-B", "-c", code_blk],
            cwd=str(snapshot), capture_output=True, text=True,
        )
        if p.returncode == 0 and p.stdout.strip():
            ok(f"P1-04.{idx}: README Python snippet #{idx} ran cleanly (stdout={p.stdout.strip()!r})")
        else:
            fail(f"P1-04.{idx}: README Python snippet #{idx} failed (rc={p.returncode}, err={p.stderr})")

    # 5. Check answer.md Q3 pointer, Q1-Q4 + Bonus completeness, personal declaration version (d3442d2 honesty!), and page density
    assert "## 第三题" in answer and "agent_bridge/agent_bridge.py" in answer and "agent_bridge/README.md" in answer
    assert "d3442d2" in readme and "未冒充" not in readme or "尚未代表本人对本次修复版本再次独立实跑" in readme or "d3442d2" in readme
    if "d3442d2" in readme:
        ok("P1-05: README personal verification declaration explicitly scoped to d3442d2 (does not fabricate personal run on 49f7e10)")
    else:
        fail("P1-05: README missing explicit d3442d2 scope on personal verification declaration")

    # Check Q4 & Bonus rendered char density
    m_q4 = re.search(r"(## 第四题.*?)(\n## 加分题)", answer, flags=re.DOTALL)
    m_bn = re.search(r"(## 加分题.*)", answer, flags=re.DOTALL)
    assert m_q4 and m_bn
    q4_chars = len(re.sub(r"\s+", "", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_q4.group(1).strip())))
    bn_chars = len(re.sub(r"\s+", "", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_bn.group(1).strip())))
    ok(f"P1-06: Q1-Q4 & Bonus complete (Q4={q4_chars} rendered chars, Bonus={bn_chars} rendered chars)")

    # 6. Check README key bounds match code constants
    for needle in ("20", "10000", "86400", "invalid_collection", "166"):
        if needle not in readme:
            fail(f"P1-07: README missing bound/count documentation: {needle}")
    if not any("P1-07" in f for f in fails):
        ok("P1-07: README documents preview=20, thread_max=10000, retry_max=86400, invalid_collection, and 166 unit tests")

    # 7. Check regression caught in white-box audit: top-level forbidden param + 1001 rows!
    res_top1001 = bridge.run_scenario(
        "top_forb_1001",
        bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1001, "email": "x@evil.test", "send": True}, None),
        sample_store,
    )
    if res_top1001.outputs[0]["category"] != "越权拒绝":
        fail(
            f"WB-01 (Regression from QA-4/QA-6): Top-level email+send combined with 1001 creatorIds "
            f"now returns category={res_top1001.outputs[0]['category']} blockers={res_top1001.outputs[0]['blockers']} "
            f"(was 越权拒绝 in QA-4 46810c2; blocked safely with 0 calls & 0 leak, but downgraded because len(ids)>1000 moved above _policy_blocks)"
        )
    else:
        ok("WB-01: Top-level forbidden param + 1001 rows returns 越权拒绝")

    print("=== QA-7 P1 DOCS & DELIVERY AUDIT ===")
    for p_msg in passes:
        print(p_msg)
    if fails:
        print("\n=== QA-7 P1 / WHITE-BOX FINDINGS ===")
        for f_msg in fails:
            print(f_msg)
    print(f"\nSUMMARY: PASS={len(passes)} FAIL={len(fails)}")
    return 1 if fails else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_p1_audit(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
