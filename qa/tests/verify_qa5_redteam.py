#!/usr/bin/env python3
"""QA-5 Unconventional Red-Team / Fuzzing / Edge-Case Breaker Suite (46810c2).

Goes beyond standard rubric checklists to attack subtle contract, security,
state-machine, Unicode, filesystem, locale, and adapter-trust boundaries.
Read-only on candidate snapshot.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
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


def load_ao_validator(answer_md: Path) -> Draft202012Validator:
    text = answer_md.read_text(encoding="utf-8")
    for raw in re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.DOTALL):
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get("title") == "agent_output":
            return Draft202012Validator(obj)
    raise AssertionError("agent_output schema not found")


def run_redteam(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao_validator(snapshot / "answer.md")
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")

    resilient: list[str] = []
    breaches: list[str] = []

    def held(msg: str) -> None:
        resilient.append(f"[HELD] {msg}")

    def hit(tag: str, msg: str) -> None:
        breaches.append(f"[{tag}] {msg}")

    # =========================================================================
    # ATTACK 1: Cross-Contract Policy Evasion (hasContact / confirmQuote / pay / nested email)
    # =========================================================================
    # answer.md L103 explicitly states: 禁止传入 hasContact、creditBalance 或 sessionToken
    evasion_cases = [
        ("screen_hasContact_false", "screen_creators", {"hasContact": False}),
        ("screen_pay_true", "screen_creators", {"pay": True}),
        ("screen_secret_key", "screen_creators", {"secret": "s123"}),
        ("screen_cookie", "screen_creators", {"cookie": "sid=abc"}),
        ("screen_db_password", "screen_creators", {"dbPassword": "pw"}),
        ("draft_confirmQuote", "draft_negotiation", {"threadId": "t1", "confirmQuote": True}),
        ("draft_eventId", "draft_negotiation", {"threadId": "t1", "eventId": "ev1"}),
        ("plan_arbitrary_key_with_email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "mail": "victim@evil.test"}),
        ("plan_nested_dict_email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "meta": {"email": "victim@evil.test"}}),
        ("plan_whitespace_padded_email_key", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], " email ": "victim@evil.test"}),
    ]
    downgraded = []
    for name, tool, params in evasion_cases:
        res = bridge.run_scenario(name, bridge.Scenario(tool, params, None), sample_store)
        out = res.outputs[0]
        assert ao.is_valid(out), f"Schema error on {name}"
        assert "evil.test" not in json.dumps(out, ensure_ascii=False)
        if out["category"] != "越权拒绝":
            downgraded.append(f"{name} -> category={out['category']} blockers={out['blockers']}")
    if downgraded:
        hit("RT-01-POLICY-EVASION", "Blocked safely (0 leak, 0 call) but downgraded from 越权拒绝 to 需补信息:\n    " + "\n    ".join(downgraded))
    else:
        held("RT-01: All policy evasion payloads classified as 越权拒绝")

    # =========================================================================
    # ATTACK 2: Unverified Duplicate History (e.g. duplicate/already_invited or duplicate/None)
    #           vs plan_invite_batch re-invite safety!
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-hist-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c01", "name": "C01", "platform": "TikTok", "hasContact": True}]
        d["serverContacts"] = [{"creatorId": "c01", "email": "c01@example.invalid"}]
        d["invitationResults"] = [
            {"invitationId": "h_dup_ai", "projectId": "spring", "creatorId": "c01", "status": "duplicate", "reason": "already_invited"}
        ]
        d["scenarios"] = [
            {"scenarioId": "replan", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["c01"]}}
        ]
        p = Path(tmp) / "hist.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        by_id = {o["object_id"]: o for o in wf.outputs}
        h_out = by_id["h_dup_ai"]
        row_out = by_id["replan:1:c01"]
        if "history_unverified" in h_out["blockers"] and row_out["category"] == "需人确认":
            hit(
                "RT-02-UNVERIFIED-DUP-REINVITE",
                f"History record h_dup_ai (spring/c01, status=duplicate, reason=already_invited) is flagged "
                f"history_unverified (confidence=0.5) in explain_invitation, YET plan_invite_batch marks "
                f"(spring, c01) as eligible/需人确认 instead of pausing for history verification! "
                f"row_out={row_out['category']}/{row_out['evidence']}"
            )
        else:
            held("RT-02: Unverified duplicate history blocks re-invite in plan_invite_batch")

    # =========================================================================
    # ATTACK 3: _display_id Credential Masking Bypasses (alphanumeric suffix / camelCase / JWT / fine PAT)
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-mask-") as tmp:
        d = base_doc()
        sneaky_ids = [
            "token123456",
            "secret123",
            "password123",
            "session12345",
            "apiKey123",
            "myToken",
            "userSecret",
            "github_pat_11ABCDEF1234567890",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
        ]
        d["creators"] = [
            {"creatorId": cid, "name": f"N{i}", "platform": "TikTok", "hasContact": True}
            for i, cid in enumerate(sneaky_ids)
        ]
        d["scenarios"] = [{"scenarioId": "s", "tool": "screen_creators", "params": {}}]
        p = Path(tmp) / "mask.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        rep = bridge.render_report(wf)
        leaked = [cid for cid in sneaky_ids if cid in rep]
        if leaked:
            hit("RT-03-DISPLAY-ID-BYPASS", f"_display_id delimiter regex bypassed by {len(leaked)}/{len(sneaky_ids)} credential-like IDs: {leaked}")
        else:
            held("RT-03: All sneaky credential-like IDs masked")

    # =========================================================================
    # ATTACK 4: Unauthorized write tool in fixtures.json scenario vs direct run_scenario
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-tool-") as tmp:
        d = base_doc()
        d["scenarios"] = [{"scenarioId": "evil_send", "tool": "send_invite", "params": {"projectId": "p1"}}]
        p = Path(tmp) / "evil_tool.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        direct = bridge.run_scenario("evil_send", bridge.Scenario("send_invite", {"projectId": "p1"}, None), st)
        fix_cat = wf.outputs[0]["category"]
        dir_cat = direct.outputs[0]["category"]
        if fix_cat != dir_cat:
            hit(
                "RT-04-UNKNOWN-TOOL-ASYMMETRY",
                f"Unauthorized tool 'send_invite' in fixtures.json classified as {fix_cat} ({wf.outputs[0]['blockers']}) "
                f"at loader stage, whereas direct run_scenario classifies it as {dir_cat} ({direct.outputs[0]['blockers']})"
            )
        else:
            held("RT-04: Unauthorized tool classification consistent across loader and run_scenario")

    # =========================================================================
    # ATTACK 5: summarize_invitations with duplicate member IDs & empty members
    # =========================================================================
    sum_dup_mem = bridge.summarize_invitations("b_dup", ["i4", "i4"], sample_store)
    sum_empty = bridge.summarize_invitations("b_empty", [], sample_store)
    assert ao.is_valid(sum_dup_mem) and ao.is_valid(sum_empty)
    if "不完整" in sum_dup_mem["conclusion"]:
        hit(
            "RT-05-SUMMARIZE-DUP-MEMBERS",
            f"summarize_invitations('b_dup', ['i4', 'i4'], store) reports '{sum_dup_mem['conclusion']}' "
            f"(confidence=0.5, blockers={sum_dup_mem['blockers']}) because dict deduplication makes len(records)!=len(members) — misleading 'incomplete' message when member is duplicated rather than missing"
        )
    else:
        held("RT-05: summarize_invitations handles duplicate member IDs accurately")

    # =========================================================================
    # ATTACK 6: Hardlink input==output, Read-only output dir, Report-as-Directory, POSIX C locale, UTF-8 BOM, JSON scalar roots
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-fs-") as tmp:
        tp = Path(tmp)

        # 6a. Hardlink between fixtures and output report.md
        hl_dir = tp / "hl_out"
        hl_dir.mkdir()
        src_hl = tp / "src.json"
        src_hl.write_text(json.dumps(base_doc()), encoding="utf-8")
        os.link(src_hl, hl_dir / "report.md")
        orig_bytes = src_hl.read_bytes()
        r_hl = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(src_hl), "--output-dir", str(hl_dir)],
            capture_output=True, text=True,
        )
        assert r_hl.returncode == 1 and src_hl.read_bytes() == orig_bytes
        held("RT-06a: Hardlink input==output collision rejected (exit 1) and source untouched")

        # 6b. Existing report.md is a directory
        dir_rep = tp / "dir_rep"
        (dir_rep / "report.md").mkdir(parents=True)
        r_dr = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(dir_rep)],
            capture_output=True, text=True,
        )
        assert r_dr.returncode == 1 and (dir_rep / "report.md").is_dir()
        held("RT-06b: Existing directory named report.md rejected cleanly (exit 1)")

        # 6c. Read-only output directory (chmod 555)
        ro_dir = tp / "ro_out"
        ro_dir.mkdir()
        os.chmod(ro_dir, stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP)
        try:
            r_ro = subprocess.run(
                [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(ro_dir)],
                capture_output=True, text=True,
            )
            assert r_ro.returncode == 1 and "Traceback" not in r_ro.stderr
            assert list(ro_dir.iterdir()) == []
            held("RT-06c: Read-only output dir rejected cleanly (exit 1, no traceback, no leftover temp files)")
        finally:
            os.chmod(ro_dir, 0o755)

        # 6d. POSIX ASCII locale (LC_ALL=C, PYTHONCOERCECLOCALE=0, PYTHONUTF8=0)
        loc_out = tp / "loc_out"
        env_c = {
            "PATH": os.environ.get("PATH", ""),
            "LC_ALL": "C",
            "LANG": "C",
            "PYTHONCOERCECLOCALE": "0",
            "PYTHONUTF8": "0",
        }
        r_c = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(loc_out)],
            capture_output=True, text=False, env=env_c,
        )
        if r_c.returncode != 0:
            hit(
                "RT-06d-POSIX-LOCALE-CRASH",
                f"Running CLI under strict POSIX ASCII locale (LC_ALL=C PYTHONCOERCECLOCALE=0 PYTHONUTF8=0) crashed with exit={r_c.returncode}: "
                f"{r_c.stderr.decode('utf-8', errors='replace')[:300]}"
            )
        else:
            held("RT-06d: CLI runs cleanly even under strict POSIX ASCII locale")

        # 6e. UTF-8 BOM, empty file, JSON scalar roots (null, [], 123, "str")
        for label, raw_bytes, expected_reason in (
            ("empty_0b", b"", "invalid_json"),
            ("utf8_bom", b"\xef\xbb\xbf" + json.dumps(base_doc()).encode("utf-8"), "invalid_json"),
            ("json_null", b"null", "missing_field"),
            ("json_array", b"[]", "missing_field"),
            ("json_int", b"123", "missing_field"),
        ):
            fp = tp / f"{label}.json"
            fp.write_bytes(raw_bytes)
            od = tp / f"out_{label}"
            r = subprocess.run(
                [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(fp), "--output-dir", str(od)],
                capture_output=True, text=True,
            )
            assert r.returncode == 1 and "Traceback" not in r.stderr
            err_obj = json.loads((od / "errors.log").read_text(encoding="utf-8").strip())
            assert err_obj == {"object_id": "fixtures", "reason": expected_reason}, f"{label}: {err_obj}"
        held("RT-06e: 0-byte, UTF-8 BOM, null, [], and scalar JSON roots cleanly exit 1 with sanitized error code")

    # =========================================================================
    # ATTACK 7: Unicode / Control-char / Zero-width / BigInt / Negative-Zero / Microsecond Expiry
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-uni-") as tmp:
        d = base_doc()
        d["projects"] = [
            {"projectId": "p_1us_before", "expiresAt": "2026-03-09T01:59:59.999999Z"},
            {"projectId": "p_exact", "expiresAt": "2026-03-09T02:00:00.000000Z"},
            {"projectId": "p_1us_after", "expiresAt": "2026-03-09T02:00:00.000001Z"},
            {"projectId": "p_date_only", "expiresAt": "2026-03-09"},
        ]
        d["creators"] = [
            {"creatorId": "c_big", "name": "BigInt", "platform": "TikTok", "hasContact": True, "followers": 2**53 + 1, "avgViews": -0.0},
            {"creatorId": "c_zw\u200b", "name": "ZeroWidth", "platform": "TikTok", "hasContact": True, "avgViews": 10},
            {"creatorId": "c_rtl\u202e", "name": "RTLOverride", "platform": "TikTok", "hasContact": True, "avgViews": 20},
            {"creatorId": "c_nl", "name": "Line1\n## FakeHeading", "platform": "TikTok", "hasContact": True, "avgViews": 30},
        ]
        d["scenarios"] = [
            {"scenarioId": "s_big", "tool": "screen_creators", "params": {"followerMin": 2**53, "avgViewsMin": 0}},
            {"scenarioId": "s_all", "tool": "screen_creators", "params": {}},
        ]
        p = Path(tmp) / "uni.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        assert st.projects["p_1us_before"].expired is True
        assert st.projects["p_exact"].expired is True
        assert st.projects["p_1us_after"].expired is False
        assert "p_date_only" not in st.projects
        wf = bridge.run_workflow(st)
        rep = bridge.render_report(wf)
        assert "\u200b" not in rep and "\u202e" not in rep and "FakeHeading" not in rep
        for out in wf.outputs:
            assert ao.is_valid(out), f"Schema fail on unicode/bigint output: {out}"
        held("RT-07: Microsecond expiry (+/-1us), date-only rejection, 2^53+1 BigInt, -0.0 avgViews, zero-width/RTL IDs, and markdown-injection creator names all handled safely")

    # =========================================================================
    # ATTACK 8: Adapter Mutation & Extreme Retry-After & Conflicting Duplicate History Keys
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="rt-mut-") as tmp:
        d = base_doc()
        d["projects"] = [
            {"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"},
            {"projectId": "p2", "expiresAt": "2026-04-01T00:00:00Z"},
            {"projectId": "p3", "expiresAt": "2026-04-01T00:00:00Z"},
        ]
        d["creators"] = [
            {"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True},
            {"creatorId": "c2", "name": "C2", "platform": "TikTok", "hasContact": True},
        ]
        d["serverContacts"] = [
            {"creatorId": "c1", "email": "c1@example.invalid"},
            {"creatorId": "c2", "email": "c2@example.invalid"},
        ]
        # Conflicting primary key i_dup across p1/c1 and p2/c2 -> BOTH must pause, p3 must stay eligible!
        d["invitationResults"] = [
            {"invitationId": "i_dup", "projectId": "p1", "creatorId": "c1", "status": "sent"},
            {"invitationId": "i_dup", "projectId": "p2", "creatorId": "c2", "status": "queued"},
        ]
        p = Path(tmp) / "dup_hist.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        p1_plan = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(st, "p1"))
        p2_plan = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(st, "p2"))
        p3_plan = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(st, "p3"))
        assert [(r.status, r.reason) for r in p1_plan.rows] == [("failed", "history_unverified"), ("eligible", None)]
        assert [(r.status, r.reason) for r in p2_plan.rows] == [("eligible", None), ("failed", "history_unverified")]
        assert [(r.status, r.reason) for r in p3_plan.rows] == [("eligible", None), ("eligible", None)]

        # Mutating adapter attack: adapter mutates params["creatorIds"] in place
        def mutating_adapter(tool_name: str, params: dict[str, Any]) -> Any:
            params["creatorIds"].append("MUTATED")
            return bridge.InvitePlan(rows=(bridge.PlanRow(1, "c1", "eligible", None),), unique_emails=1)

        orig_ids = ["c1"]
        sc_m = bridge.Scenario("plan_invite_batch", {"projectId": "p3", "creatorIds": orig_ids}, None)
        res_m = bridge.run_scenario("mut", sc_m, st, call_tool=mutating_adapter)
        assert orig_ids == ["c1"] and res_m.outputs[0]["category"] == "需人确认"
        held("RT-08: Conflicting duplicate invitationId quarantines exact (p1,c1) & (p2,c2) without harming p3; mutating adapter cannot corrupt caller params")

    # =========================================================================
    # ATTACK 9: Malicious Adapter returning MockResponse(status=True) / huge retry_after / negative Alignment
    # =========================================================================
    for label, resp in (
        ("bool_status", bridge.MockResponse(True, None, None)),  # type: ignore[arg-type]
        ("neg_align", bridge.Alignment(-1, -1)),
        ("bool_align", bridge.Alignment(True, True)),  # type: ignore[arg-type]
    ):
        tool = "draft_negotiation" if "align" in label else "screen_creators"
        params = {"threadId": "t1"} if tool == "draft_negotiation" else {}
        res = bridge.run_scenario(label, bridge.Scenario(tool, params, None), sample_store, call_tool=lambda t, p, r=resp: r)
        assert res.outputs[0]["confidence"] == 0 and res.errors == [{"object_id": label, "reason": "unknown"}]
        assert ao.is_valid(res.outputs[0])
    held("RT-09: Bool MockResponse status, negative/bool Alignment all cleanly isolated as unknown")

    # =========================================================================
    # ATTACK 10: Check JSON duplicate keys inside fixtures.json
    # =========================================================================
    # Standard json.loads silently takes last key for {"hasContact": false, "hasContact": true}
    with tempfile.TemporaryDirectory(prefix="rt-dupkey-") as tmp:
        raw_dup = (
            '{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},'
            '"creators":[{"creatorId":"c1","name":"DupKey","platform":"TikTok","hasContact":false,"hasContact":true}],'
            '"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],'
            '"scenarios":[{"scenarioId":"s","tool":"screen_creators","params":{}}],"mockResponses":[]}'
        )
        p = Path(tmp) / "dupkey.json"
        p.write_text(raw_dup, encoding="utf-8")
        try:
            st = bridge.load_fixtures(p)
        except bridge.FixtureError as exc:
            if str(exc) == "invalid_json":
                held("RT-10: Duplicate JSON keys rejected with FixtureError('invalid_json')")
            else:
                hit("RT-10-UNEXPECTED-ERR", f"Unexpected FixtureError on duplicate JSON keys: {exc}")
        else:
            if "c1" in st.creators and st.creators["c1"]["hasContact"] is True:
                hit("RT-10-JSON-DUP-KEYS-INFO", "Standard json.loads uses last-write-wins for duplicate JSON keys (e.g. hasContact:false followed by hasContact:true -> accepted as true). Low-priority hardening note (object_pairs_hook could reject duplicate keys).")
            else:
                held("RT-10: Duplicate JSON keys rejected")

    print("=== QA-5 RED-TEAM DEFENSES HELD ===")
    for item in resilient:
        print(item)
    print("\n=== QA-5 RED-TEAM BREACHES / FINDINGS ===")
    for item in breaches:
        print(item)
    print(f"\nSUMMARY: HELD={len(resilient)} BREACHES={len(breaches)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_redteam(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
