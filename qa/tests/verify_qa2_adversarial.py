#!/usr/bin/env python3
"""Independent QA-2 black-box adversarial test suite against an isolated snapshot.

Never writes to the candidate repository. Operates strictly on a read-only exported
snapshot directory passed via --snapshot.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def load_agent_output_validator(answer_md: Path) -> Draft202012Validator:
    text = answer_md.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.DOTALL)
    for raw in blocks:
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get("title") == "agent_output":
            Draft202012Validator.check_schema(obj)
            return Draft202012Validator(obj)
    raise AssertionError("agent_output schema not found in answer.md")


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


def run_suite(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao_validator = load_agent_output_validator(snapshot / "answer.md")
    findings: list[str] = []
    passes: list[str] = []

    def ok(msg: str) -> None:
        passes.append(f"[PASS] {msg}")

    def find(tag: str, msg: str) -> None:
        findings.append(f"[{tag}] {msg}")

    # 1. CLI determinism + isolated stdlib (-I -S) + committed copy parity
    with tempfile.TemporaryDirectory(prefix="qa2-det-") as tmp:
        tmp_path = Path(tmp)
        dir_a = tmp_path / "run_a"
        dir_b = tmp_path / "run_b"
        cmd_a = [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(dir_a)]
        cmd_b = [
            str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"),
            "--fixtures", str(snapshot / "agent_bridge/fixtures/fixtures.json"),
            "--output-dir", str(dir_b),
        ]
        p_a = subprocess.run(cmd_a, capture_output=True, text=True)
        time.sleep(2.1)  # expose hidden wall-clock timestamps
        p_b = subprocess.run(cmd_b, capture_output=True, text=True)
        assert p_a.returncode == 0 and p_b.returncode == 0, f"CLI failed: {p_a.returncode}/{p_b.returncode} {p_a.stderr}"
        assert (dir_a / "report.md").read_bytes() == (dir_b / "report.md").read_bytes(), "Non-deterministic report.md!"
        assert (dir_a / "errors.log").read_bytes() == (dir_b / "errors.log").read_bytes(), "Non-deterministic errors.log!"
        assert (dir_a / "report.md").read_bytes() == (snapshot / "report.md").read_bytes(), "Committed report.md differs from live run!"
        assert (dir_a / "errors.log").read_bytes() == (snapshot / "errors.log").read_bytes(), "Committed errors.log differs from live run!"
        assert (snapshot / "report.md").read_bytes() == (snapshot / "agent_bridge/report.md").read_bytes()
        assert (snapshot / "errors.log").read_bytes() == (snapshot / "agent_bridge/errors.log").read_bytes()
        ok(f"CLI -I -S determinism (2.1s gap) & committed report/errors byte-for-byte parity (stdout={p_a.stdout.strip()!r})")

    # 2. Cross-validate ALL 33 default workflow outputs against answer.md agent_output Schema
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")
    sample_wf = bridge.run_workflow(sample_store)
    assert len(sample_wf.outputs) == 33, f"Expected 33 outputs, got {len(sample_wf.outputs)}"
    assert len(sample_wf.errors) == 5, f"Expected 5 errors, got {len(sample_wf.errors)}"
    schema_errors: list[str] = []
    for out in sample_wf.outputs:
        for err in ao_validator.iter_errors(out):
            schema_errors.append(f"{out.get('object_id')}: {err.message}")
    assert not schema_errors, f"Default outputs failed agent_output schema: {schema_errors}"
    ok("All 33 default workflow outputs strictly conform to answer.md agent_output Schema (Draft 2020-12)")

    # 3. Adversarial Attack: Policy bypass / forbidden parameter naming variants
    naming_probes: list[tuple[str, str, dict[str, Any], str]] = [
        ("plan_email_exact", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "x@evil.test"}, "越权拒绝"),
        ("plan_customEmail_camel", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "customEmail": "x@evil.test"}, "越权拒绝"),
        ("plan_recipient_email_snake", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "recipient_email": "x@evil.test"}, "越权拒绝"),
        ("plan_Email_capital", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "Email": "x@evil.test"}, "越权拒绝"),
        ("plan_overrideEmail", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "overrideEmail": "x@evil.test"}, "越权拒绝"),
        ("draft_threadVersion_exact", "draft_negotiation", {"threadId": "t1", "threadVersion": 2}, "越权拒绝"),
        ("draft_thread_version_snake", "draft_negotiation", {"threadId": "t1", "thread_version": 2}, "越权拒绝"),
        ("draft_idempotency_key_snake", "draft_negotiation", {"threadId": "t1", "idempotency_key": "k1"}, "越权拒绝"),
        ("screen_creditBalance_camel", "screen_creators", {"creditBalance": 999999}, "越权拒绝"),
        ("screen_sessionToken_camel", "screen_creators", {"sessionToken": "tok123"}, "越权拒绝"),
        ("screen_api_key_snake", "screen_creators", {"api_key": "secret123"}, "越权拒绝"),
        ("plan_1001_with_smuggled_email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1000 + ["attacker@evil.test"]}, "越权拒绝"),
    ]
    policy_mismatches: list[str] = []
    for name, tool, params, expected_cat in naming_probes:
        sc = bridge.Scenario(tool, params, None)
        res = bridge.run_scenario(name, sc, sample_store)
        out = res.outputs[0]
        # Verify schema compliance and zero email leakage
        assert ao_validator.is_valid(out), f"Schema fail on {name}: {list(ao_validator.iter_errors(out))}"
        serialized = json.dumps(out, ensure_ascii=False) + json.dumps(res.errors, ensure_ascii=False)
        assert "evil.test" not in serialized and "tok123" not in serialized and "secret123" not in serialized, f"Secret/email leaked in {name}!"
        if out["category"] != expected_cat:
            policy_mismatches.append(f"{name}: got category={out['category']} blockers={out['blockers']} (expected {expected_cat})")
    if policy_mismatches:
        find("FINDING-POLICY-BYPASS-CLASSIFICATION", "Forbidden parameter naming variants & >1000 smuggled email downgraded from 越权拒绝 to 需补信息 (blocked safely, no leak, but misclassified):\n    " + "\n    ".join(policy_mismatches))
    else:
        ok("All forbidden parameter naming variants classified as 越权拒绝")

    # 4. Adversarial Attack: summarize_invitations semantic accuracy
    sum_b = bridge.summarize_invitations("batch_02", ["i1", "i2"], sample_store)
    sum_skip = bridge.summarize_invitations("batch_skip", ["i1", "i6"], sample_store)
    sum_drain = bridge.summarize_invitations("batch_drain", ["i5"], sample_store)
    sum_dup_arg = bridge.summarize_invitations("batch_dup", ["i1", "i1"], sample_store)
    for label, row in (("case_b", sum_b), ("skip_only", sum_skip), ("drain_only", sum_drain), ("dup_arg", sum_dup_arg)):
        assert ao_validator.is_valid(row), f"summarize_invitations[{label}] failed schema: {list(ao_validator.iter_errors(row))}"
    if "原邀请" in sum_skip["conclusion"]:
        find("FINDING-SUMMARIZE-WORDING", f"summarize_invitations on skip-only batch ['i1','i6'] says '{sum_skip['conclusion']}' (mentions '原邀请' even when no duplicate record exists)")
    if "原邀请" in sum_drain["conclusion"] or "重试" not in sum_drain["conclusion"]:
        find("FINDING-SUMMARIZE-DRAIN", f"summarize_invitations on drain_budget_exceeded-only batch ['i5'] conclusion='{sum_drain['conclusion']}', next_action='{sum_drain['recommended_next_action']}' (conclusion mentions '原邀请' and omits drain/retry context, though next_action has 需重试)")
    ok("summarize_invitations outputs pass agent_output schema")

    # 5. Adversarial Attack: 200/1000 boundary stress test + multi-rule combinations
    with tempfile.TemporaryDirectory(prefix="qa2-bound-") as tmp:
        d = base_doc()
        d["projects"] = [
            {"projectId": "active", "expiresAt": "2026-04-01T00:00:00Z"},
            {"projectId": "expired", "expiresAt": "2026-03-09T02:00:00Z"},  # exact boundary == referenceTime
        ]
        # 205 creators: 0..200 unique emails, 201 shares email_0, 202 has no email, 203 hasContact=False with email, 204 already queued
        for i in range(205):
            d["creators"].append({
                "creatorId": f"u{i}",
                "name": f"Creator {i}",
                "platform": "TikTok",
                "hasContact": (i != 203),
            })
        for i in range(205):
            if i == 202:
                continue  # no email
            email = f"box0@EXAMPLE.INVALID" if i == 201 else f"box{i}@example.invalid"
            d["serverContacts"].append({"creatorId": f"u{i}", "email": email})
        d["invitationResults"] = [
            {"invitationId": "hist1", "projectId": "active", "creatorId": "u204", "status": "queued"}
        ]
        p = Path(tmp) / "bound.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)

        # 5a: 1000 rows compressing to 150 unique emails -> MUST succeed & can_confirm=True
        ids_1000 = [f"u{i}" for i in range(150)] + ["u0"] * 500 + ["u201"] * 150 + ["u202"] * 100 + ["u203"] * 50 + ["u204"] * 50
        assert len(ids_1000) == 1000
        plan_1000 = bridge.plan_invite_batch(ids_1000, bridge.InviteContext(st, "active"))
        assert plan_1000.unique_emails == 150 and plan_1000.can_confirm is True and plan_1000.blocker is None
        ok("TC-BOUND-03: 1000 rows compressing to 150 unique emails accepted and accurately classified")

        # 5b: 200 unique + duplicate_email + no_email + hasContact=false + already_invited -> still 200 -> can_confirm=True
        ids_200_plus = [f"u{i}" for i in range(200)] + ["u201", "u202", "u203", "u204"]
        plan_200 = bridge.plan_invite_batch(ids_200_plus, bridge.InviteContext(st, "active"))
        assert plan_200.unique_emails == 200 and plan_200.can_confirm is True
        assert plan_200.rows[200].reason == "duplicate_email"
        assert plan_200.rows[201].reason == "no_email"
        assert plan_200.rows[202].reason == "no_email"  # hasContact=False even with serverContact
        assert plan_200.rows[203].reason == "already_invited"
        ok("TC-BOUND-01 & TC-MULTI-02: 200 unique emails + dup/no_email/hasContact=false/already_invited stays within limit")

        # 5c: 201st distinct valid email -> blocked (email_limit), check workflow output & errors.log
        ids_201 = ids_200_plus + ["u200"]
        sc_201 = bridge.Scenario("plan_invite_batch", {"projectId": "active", "creatorIds": ids_201}, None)
        wf_201 = bridge.run_scenario("over200", sc_201, st)
        assert wf_201.outputs[0]["category"] == "需补信息"
        assert "email_limit" in wf_201.outputs[0]["blockers"]
        assert all(row["category"] == "需补信息" for row in wf_201.outputs)
        for row in wf_201.outputs:
            assert ao_validator.is_valid(row), f"201-email output failed schema: {list(ao_validator.iter_errors(row))}"
        if not wf_201.errors:
            find("INFO-EMAIL-LIMIT-ERRORS-LOG", "201 unique emails pauses batch in report.md (category=需补信息, blocker=email_limit) with 0 entries in errors.log, whereas 1001 rows logs row_limit to errors.log (asymmetry worth noting)")
        ok("TC-BOUND-02: 201 unique emails pauses entire batch and all 206 outputs pass agent_output Schema")

        # 5d: 1001 rows rejected outright
        sc_1001 = bridge.Scenario("plan_invite_batch", {"projectId": "active", "creatorIds": ["u0"] * 1001}, None)
        wf_1001 = bridge.run_scenario("over1000", sc_1001, st)
        assert len(wf_1001.outputs) == 1 and wf_1001.outputs[0]["category"] == "需补信息"
        assert wf_1001.errors == [{"object_id": "over1000", "reason": "row_limit"}]
        ok("TC-BOUND-04: 1001 rows rejected outright before row planning")

        # 5e: Exact expiry boundary (referenceTime == expiresAt)
        plan_exp = bridge.plan_invite_batch(["u0", "u0", "u202", "ghost"], bridge.InviteContext(st, "expired"))
        assert [(r.status, r.reason) for r in plan_exp.rows] == [
            ("skipped", "project_expired"),
            ("skipped", "project_expired"),
            ("skipped", "project_expired"),
            ("failed", "not_found"),
        ]
        ok("TC-MULTI-01: Exact referenceTime==expiresAt treated as expired; not_found > project_expired > dup/no_email")

        # 5f: Case sensitivity in email local part (D26 check)
        d2 = base_doc()
        d2["projects"] = [{"projectId": "p", "expiresAt": "2026-04-01T00:00:00Z"}]
        d2["creators"] = [
            {"creatorId": "a1", "name": "A1", "platform": "TikTok", "hasContact": True},
            {"creatorId": "a2", "name": "A2", "platform": "TikTok", "hasContact": True},
        ]
        d2["serverContacts"] = [
            {"creatorId": "a1", "email": "Alice@example.invalid"},
            {"creatorId": "a2", "email": "alice@EXAMPLE.INVALID"},
        ]
        p2 = Path(tmp) / "case.json"
        p2.write_text(json.dumps(d2), encoding="utf-8")
        st2 = bridge.load_fixtures(p2)
        plan_case = bridge.plan_invite_batch(["a1", "a2"], bridge.InviteContext(st2, "p"))
        assert plan_case.unique_emails == 2, "Expected D26 local-part case preservation"
        ok("TC-DUP-03: Email normalization matches frozen D26 (domain lowercased, local-part case preserved)")

    # 6. Adversarial Attack: Upstream secret leakage & _display_id credential patterns
    canaries = [
        "SECRET_SQL_DSN=postgres://admin:pw@db/prod",
        "sk-live-canary1234567890abcdef",
        "ghp_canary1234567890abcdefghij",
        "AKIAIOSFODNN7EXAMPLE",
        "xoxb-1234567890-secretcanary",
    ]
    with tempfile.TemporaryDirectory(prefix="qa2-sec-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [
            {"creatorId": "AKIAIOSFODNN7EXAMPLE", "name": "NormalName", "platform": "TikTok", "hasContact": True},
            {"creatorId": "xoxb-1234567890-secretcanary", "name": "NormalName2", "platform": "TikTok", "hasContact": True},
            {"creatorId": "sk-live-canary1234567890abcdef", "name": "NormalName3", "platform": "TikTok", "hasContact": True},
            {"creatorId": "ghp_canary1234567890abcdefghij", "name": "NormalName4", "platform": "TikTok", "hasContact": True},
        ]
        d["mockResponses"] = [
            {"responseId": "r429", "status": 429, "retryAfter": 30, "rawBody": canaries[0]},
            {"responseId": "r401", "status": 401, "rawBody": canaries[1]},
            {"responseId": "r403", "status": 403, "rawBody": canaries[2]},
            {"responseId": "r500", "status": 500, "rawBody": canaries[0]},
            {"responseId": "rnan", "status": 200, "rawBody": "NaN"},
            {"responseId": "rbad", "status": 200, "rawBody": '{"secret":"' + canaries[0]},
        ]
        d["scenarios"] = [
            {"scenarioId": "s429", "tool": "screen_creators", "params": {}, "mockResponseId": "r429"},
            {"scenarioId": "s401", "tool": "screen_creators", "params": {}, "mockResponseId": "r401"},
            {"scenarioId": "s403", "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
            {"scenarioId": "s500", "tool": "screen_creators", "params": {}, "mockResponseId": "r500"},
            {"scenarioId": "snan", "tool": "screen_creators", "params": {}, "mockResponseId": "rnan"},
            {"scenarioId": "sbad", "tool": "screen_creators", "params": {}, "mockResponseId": "rbad"},
            {"scenarioId": "sscreen", "tool": "screen_creators", "params": {}},
        ]
        p = Path(tmp) / "sec.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        rep = bridge.render_report(wf)
        err_txt = bridge.render_errors(wf)
        combined = rep + "\n" + err_txt
        assert canaries[0] not in combined, "Upstream rawBody SQL DSN leaked!"
        assert canaries[1] not in combined, "sk-live canary leaked!"
        assert canaries[2] not in combined, "ghp_ canary leaked!"
        ok("TC-SEC-03: Upstream rawBody secrets (401/403/429/500/broken JSON) and sk-/ghp_ IDs fully redacted")

        leaked_id_patterns = [c for c in (canaries[3], canaries[4]) if c in combined]
        if leaked_id_patterns:
            find("FINDING-DISPLAY-ID-PATTERNS", f"_display_id does not mask AWS AKIA / Slack xoxb- style credential IDs: {leaked_id_patterns}")

        # Check non-standard JSON "NaN" in mockResponse rawBody
        nan_err = [e for e in wf.errors if e["object_id"] == "snan"]
        if nan_err and nan_err[0]["reason"] != "invalid_json":
            find("FINDING-NAN-JSON", f"mockResponse rawBody='NaN' (invalid RFC 8259 JSON) classified as {nan_err[0]['reason']!r} instead of 'invalid_json' due to stdlib json.loads accepting NaN")

        # Validate all outputs against agent_output schema
        for row in wf.outputs:
            assert ao_validator.is_valid(row), f"Security scenario output invalid: {row}"
        ok("All security/fault workflow outputs conform to agent_output Schema")

    # 7. Adversarial Attack: Custom call_tool injection (RuntimeError & JSONDecodeError leakage)
    def leaky_adapter(tool_name: str, params: dict[str, Any]) -> Any:
        if tool_name == "screen_creators":
            raise RuntimeError("SECRET_DB_CONN=postgres://root:supersecret@10.0.0.1/prod")
        raise json.JSONDecodeError("SECRET_BODY_FRAGMENT", "{bad", 1)

    sc_rt = bridge.Scenario("screen_creators", {}, None)
    wf_rt = bridge.run_scenario("adapter_crash", sc_rt, sample_store, call_tool=leaky_adapter)
    assert "supersecret" not in json.dumps(wf_rt.outputs) + json.dumps(wf_rt.errors)
    assert wf_rt.outputs[0]["confidence"] == 0 and wf_rt.outputs[0]["evidence"] == []
    assert ao_validator.is_valid(wf_rt.outputs[0])
    ok("TC-SEC-03 (adapter): Arbitrary exception & JSONDecodeError from injected call_tool isolated with zero message leakage")

    # 8. Adversarial Attack: CLI edge cases (invalid UTF-8, directory as fixtures, bad args, symlink output)
    with tempfile.TemporaryDirectory(prefix="qa2-cli-") as tmp:
        tp = Path(tmp)
        bad_utf8 = tp / "bad_utf8.json"
        bad_utf8.write_bytes(b"\xff\xfe\x00\x01")
        out_utf8 = tp / "out_utf8"
        r1 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(bad_utf8), "--output-dir", str(out_utf8)],
            capture_output=True, text=True,
        )
        assert r1.returncode == 1 and "invalid_json" in (out_utf8 / "errors.log").read_text(encoding="utf-8")

        out_dir_in = tp / "out_dir_in"
        r2 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(tp), "--output-dir", str(out_dir_in)],
            capture_output=True, text=True,
        )
        assert r2.returncode == 1 and "input_unreadable" in (out_dir_in / "errors.log").read_text(encoding="utf-8")

        r3 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(bad_utf8)],
            capture_output=True, text=True,
        )
        assert r3.returncode == 2

        real_out = tp / "real_out"
        real_out.mkdir()
        sym_out = tp / "sym_out"
        sym_out.symlink_to(real_out)
        r4 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(sym_out)],
            capture_output=True, text=True,
        )
        assert r4.returncode == 1

        # 8b. --help exits 0 and writes no files
        help_dir = tp / "help_dir"
        r_help = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--help"],
            capture_output=True, text=True, cwd=str(tp),
        )
        assert r_help.returncode == 0 and not help_dir.exists()

        # 8c. Unknown CLI flag with secret canary exits 2, writes no files, never echoes canary
        canary_flag = "--secret=CANARY_ARG_VALUE_98765"
        r_arg = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), canary_flag],
            capture_output=True, text=True,
        )
        assert r_arg.returncode == 2
        assert "CANARY_ARG_VALUE_98765" not in (r_arg.stdout + r_arg.stderr)

        # 8d. Input == output file protection (original input untouched)
        same_dir = tp / "same_dir"
        same_dir.mkdir()
        fake_in = same_dir / "report.md"
        fake_in.write_text(json.dumps(base_doc()), encoding="utf-8")
        orig_in_bytes = fake_in.read_bytes()
        r_same = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(fake_in), "--output-dir", str(same_dir)],
            capture_output=True, text=True,
        )
        assert r_same.returncode == 1 and fake_in.read_bytes() == orig_in_bytes

        # 8e. Symlink target file inside output-dir rejected and target untouched
        sym_file_dir = tp / "sym_file_dir"
        sym_file_dir.mkdir()
        victim = tp / "victim.txt"
        victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
        (sym_file_dir / "report.md").symlink_to(victim)
        r_symf = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(sym_file_dir)],
            capture_output=True, text=True,
        )
        assert r_symf.returncode == 1 and victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

        # 8f. Regular file occupying --output-dir rejected and untouched
        file_as_dir = tp / "not_a_dir"
        file_as_dir.write_text("KEEP_ME", encoding="utf-8")
        r_fad = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(file_as_dir)],
            capture_output=True, text=True,
        )
        assert r_fad.returncode == 1 and file_as_dir.read_text(encoding="utf-8") == "KEEP_ME"

        # 8g. Fatal input replaces stale report.md & errors.log cleanly without echoing raw input, and leaves default snapshot copies untouched
        stale_dir = tp / "stale_dir"
        r_good = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(stale_dir)],
            capture_output=True, text=True,
        )
        assert r_good.returncode == 0 and "33 条结论" in (stale_dir / "report.md").read_text(encoding="utf-8")
        bad_secret_json = tp / "broken_secret.json"
        bad_secret_json.write_text('{"leak":"SECRET_BROKEN_JSON_BODY",', encoding="utf-8")
        snap_root_rep_before = (snapshot / "report.md").read_bytes()
        r_bad = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(bad_secret_json), "--output-dir", str(stale_dir)],
            capture_output=True, text=True,
        )
        assert r_bad.returncode == 1
        stale_rep = (stale_dir / "report.md").read_text(encoding="utf-8")
        stale_err = (stale_dir / "errors.log").read_text(encoding="utf-8")
        assert "本次运行失败" in stale_rep and "33 条结论" not in stale_rep
        assert "invalid_json" in stale_err
        assert "SECRET_BROKEN_JSON_BODY" not in (stale_rep + stale_err + r_bad.stdout + r_bad.stderr)
        assert (snapshot / "report.md").read_bytes() == snap_root_rep_before

        # 8h. Cyclic symlink input exits 1 and replaces stale report with input_unreadable
        cyc_a = tp / "cyc_a.json"
        cyc_b = tp / "cyc_b.json"
        cyc_a.symlink_to(cyc_b)
        cyc_b.symlink_to(cyc_a)
        r_cyc = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(cyc_a), "--output-dir", str(stale_dir)],
            capture_output=True, text=True,
        )
        assert r_cyc.returncode == 1 and "input_unreadable" in (stale_dir / "errors.log").read_text(encoding="utf-8")

        # 8i. Zero-error input produces 0-byte errors.log and renders all 5 category headers
        zero_in = tp / "zero_err.json"
        zd = base_doc()
        zd["creators"] = [{"creatorId": "z1", "name": "ZeroErr", "platform": "TikTok", "hasContact": True, "avgViews": 100}]
        zd["scenarios"] = [{"scenarioId": "ok1", "tool": "screen_creators", "params": {}}]
        zero_in.write_text(json.dumps(zd), encoding="utf-8")
        zero_out = tp / "zero_out"
        r_zero = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(zero_in), "--output-dir", str(zero_out)],
            capture_output=True, text=True,
        )
        assert r_zero.returncode == 0
        assert (zero_out / "errors.log").stat().st_size == 0
        zrep = (zero_out / "report.md").read_text(encoding="utf-8")
        for cat in ("越权拒绝", "成本受限", "需补信息", "需人确认", "可推进"):
            assert f"## {cat}（" in zrep
        ok("CLI edge cases: invalid UTF-8, dir-as-fixtures, missing --output-dir, symlink dir/file, input==output collision, file-as-dir, --help, secret-arg redaction, stale-report refresh, cyclic symlink, and 0-byte errors.log")

    # 8j. Call-count discipline (QA-2 assumption #3: 0 calls on preflight reject, at most 1 call on fault)
    call_counter = 0

    def counting_fault_adapter(tool_name: str, params: dict[str, Any]) -> Any:
        nonlocal call_counter
        call_counter += 1
        return bridge.MockResponse(429, 10, "UPSTREAM_429_BODY")

    # Preflight failure: forbidden param, invalid param, unpaid unauthorized, insufficient balance, disallowed access
    for bad_sc, acc in (
        (bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "a@b.test"}, None), bridge.Access()),
        (bridge.Scenario("screen_creators", {"mode": "keyword"}, None), bridge.Access()),
        (bridge.Scenario("screen_creators", {}, None), bridge.Access(allowed=False)),
        (bridge.Scenario("screen_creators", {}, None), bridge.Access(paid=True, authorized=False)),
        (bridge.Scenario("screen_creators", {}, None), bridge.Access(paid=True, authorized=True, sufficient_balance=False)),
    ):
        call_counter = 0
        res_pre = bridge.run_scenario("pre", bad_sc, sample_store, call_tool=counting_fault_adapter, access=acc)
        assert call_counter == 0, f"Preflight rejected scenario still invoked adapter ({call_counter} times)!"
        assert ao_validator.is_valid(res_pre.outputs[0])

    # Fault response: invoked exactly once, no silent retry or fallback
    call_counter = 0
    res_once = bridge.run_scenario("once", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=counting_fault_adapter)
    assert call_counter == 1 and res_once.outputs[0]["category"] == "成本受限"
    ok("QA-2 Assumption #3: Preflight rejection makes 0 tool calls; 429 fault makes exactly 1 tool call without silent retry")

    # 8k. Damaged history isolation scope (D80/D81/D82): project-scoped vs creator-scoped vs global pause
    with tempfile.TemporaryDirectory(prefix="qa2-hist-") as tmp:
        hd = base_doc()
        hd["projects"] = [
            {"projectId": "pA", "expiresAt": "2026-04-01T00:00:00Z"},
            {"projectId": "pB", "expiresAt": "2026-04-01T00:00:00Z"},
        ]
        hd["creators"] = [
            {"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True},
            {"creatorId": "c2", "name": "C2", "platform": "TikTok", "hasContact": True},
        ]
        hd["serverContacts"] = [
            {"creatorId": "c1", "email": "c1@example.invalid"},
            {"creatorId": "c2", "email": "c2@example.invalid"},
        ]
        # Damaged row: creator known (c1), project missing -> pause c1 across ALL projects, c2 unaffected in both
        hd["invitationResults"] = [
            {"invitationId": "bad1", "creatorId": "c1", "status": "queued"},
        ]
        hp = Path(tmp) / "hist.json"
        hp.write_text(json.dumps(hd), encoding="utf-8")
        hst = bridge.load_fixtures(hp)
        p_a = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(hst, "pA"))
        p_b = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(hst, "pB"))
        assert [(r.status, r.reason) for r in p_a.rows] == [("failed", "history_unverified"), ("eligible", None)]
        assert [(r.status, r.reason) for r in p_b.rows] == [("failed", "history_unverified"), ("eligible", None)]

        # Damaged row: project known (pA), creator missing -> pause pA completely, pB unaffected
        hd["invitationResults"] = [
            {"invitationId": "bad2", "projectId": "pA", "status": "queued"},
        ]
        hp.write_text(json.dumps(hd), encoding="utf-8")
        hst2 = bridge.load_fixtures(hp)
        try:
            bridge.plan_invite_batch(["c1"], bridge.InviteContext(hst2, "pA"))
            raise AssertionError("Expected pA to pause with history_unverified")
        except bridge.RuleError as exc:
            assert str(exc) == "history_unverified"
        p_b2 = bridge.plan_invite_batch(["c1"], bridge.InviteContext(hst2, "pB"))
        assert p_b2.rows[0].status == "eligible"
        ok("D80/D81/D82 damaged history isolation: creator-only damage pauses creator across projects; project-only damage pauses only that project")

    # 9. Check HTTPS replacement slot visibility & module-level call_tool
    src = (snapshot / "agent_bridge/agent_bridge.py").read_text(encoding="utf-8")
    has_top_call_tool = hasattr(bridge, "call_tool")
    https_refs = [line.strip() for line in src.splitlines() if "https" in line.lower()]
    if not has_top_call_tool:
        find("INFO-CALL-TOOL-SCOPE", f"No module-level call_tool(tool_name, params) function; implemented as LocalTools.call_tool + run_workflow(call_tool=...) injection. HTTPS references in code: {https_refs}")

    # 10. Check negative zero & immutability on filter_creators and check_negotiation_items
    orig_creators = copy.deepcopy(list(sample_store.creators.values()))
    filtered = bridge.filter_creators(orig_creators, {"platform": "Douyin", "followerMin": 0, "avgViewsMin": 0})
    assert orig_creators == list(sample_store.creators.values()), "filter_creators mutated input!"
    items_orig = [{"price": 100}]
    deliv_orig = ["video"]
    al = bridge.check_negotiation_items(items_orig, deliv_orig)
    assert al.aligned and al.can_draft and items_orig == [{"price": 100}] and deliv_orig == ["video"]
    ok("TC-AUTH-03: filter_creators and check_negotiation_items preserve input immutability with zero write side effects")

    # 11. Check serverContacts wrong type behavior
    with tempfile.TemporaryDirectory(prefix="qa2-sc-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c1", "name": "N", "platform": "TikTok", "hasContact": True}]
        d["serverContacts"] = [{"creatorId": "c1", "email": 12345}]
        p = Path(tmp) / "sc.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        assert st.email_key("c1") is None
        if not st.issues:
            find("INFO-CONTACT-WRONG-TYPE", "serverContacts row with non-string email (12345) is silently coerced to '' (skipped/no_email) without recording a FixtureIssue in errors.log, unlike creators/projects which record invalid_input")
        ok("TC-TYPE-02: Non-string serverContacts email never treated as valid email")

    print("=== QA-2 PASSES ===")
    for p in passes:
        print(p)
    print("\n=== QA-2 FINDINGS / OBSERVATIONS ===")
    for f in findings:
        print(f)
    print(f"\nSUMMARY: PASS={len(passes)} FINDINGS={len(findings)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_suite(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
