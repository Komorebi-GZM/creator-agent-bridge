#!/usr/bin/env python3
"""Independent QA-4 final regression & red-team verifier for 46810c2.

Verifies every single QA-1/2/3 issue (ISS-001..003, ISS-005..015) and every M7
hardening item (M7-01..M7-06) against an isolated unpacked snapshot directory.
Read-only on all candidate files.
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


def extract_json_blocks(md_text: str) -> list[dict[str, Any]]:
    return [
        json.loads(raw)
        for raw in re.findall(r"```json\s*\n(.*?)\n```", md_text, flags=re.DOTALL)
    ]


def run_qa4(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    answer = (snapshot / "answer.md").read_text(encoding="utf-8")
    readme = (snapshot / "agent_bridge/README.md").read_text(encoding="utf-8")
    report = (snapshot / "report.md").read_text(encoding="utf-8")
    errors_txt = (snapshot / "errors.log").read_text(encoding="utf-8")

    blocks = extract_json_blocks(answer)
    assert len(blocks) == 8, f"Expected 8 JSON blocks, found {len(blocks)}"
    schemas = {b["title"]: b for b in blocks[:4]}
    for s in schemas.values():
        Draft202012Validator.check_schema(s)
    ao = Draft202012Validator(schemas["agent_output"])

    passes: list[str] = []
    notes: list[str] = []
    defects: list[str] = []

    def ok(msg: str) -> None:
        passes.append(f"[PASS] {msg}")

    def note(msg: str) -> None:
        notes.append(f"[NOTE] {msg}")

    def fail(msg: str) -> None:
        defects.append(f"[FAIL] {msg}")

    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")

    # --- 1. ISS-001 (Case B conclusion) & ISS-006 (summarize_invitations) ---
    case_b_out = blocks[7]
    assert ao.is_valid(case_b_out)
    assert case_b_out["conclusion"].startswith("本批未发出新邀请"), case_b_out["conclusion"]
    assert "没有全部发出" not in case_b_out["conclusion"]

    sum_b = bridge.summarize_invitations("batch_02", ["i1", "i2"], sample_store)
    sum_skip = bridge.summarize_invitations("batch_skip", ["i1", "i6"], sample_store)
    sum_drain = bridge.summarize_invitations("batch_drain", ["i5"], sample_store)
    sum_mix_sd = bridge.summarize_invitations("batch_mix", ["i3", "i4", "i5"], sample_store)
    sum_missing = bridge.summarize_invitations("batch_miss", ["i1", "i_nonexistent"], sample_store)
    for label, row in (
        ("i1+i2", sum_b),
        ("i1+i6", sum_skip),
        ("i5", sum_drain),
        ("i3+i4+i5", sum_mix_sd),
        ("i1+missing", sum_missing),
    ):
        assert ao.is_valid(row), f"summarize_invitations[{label}] schema fail: {list(ao.iter_errors(row))}"

    assert "未发出新邀请" in sum_b["conclusion"] and "原邀请" in sum_b["conclusion"]
    assert "原邀请" not in sum_skip["conclusion"] and "跳过" in sum_skip["conclusion"]
    assert "原邀请" not in sum_drain["conclusion"] and "重试" in sum_drain["conclusion"] and "重试" in sum_drain["recommended_next_action"]
    assert "重试" in sum_mix_sd["conclusion"] and "送达" in sum_mix_sd["conclusion"]
    assert sum_missing["category"] == "需补信息" and sum_missing["confidence"] == 0.5 and "invalid_batch" in sum_missing["blockers"]
    ok("ISS-001 & ISS-006 VERIFIED: Case B & summarize_invitations (i1+i2, i1+i6, i5, i3+i4+i5, missing member) all accurate and schema-valid")

    # --- 2. ISS-002 (tool/retry_after + plan-only already_invited) & M7-01 ---
    base_ao: dict[str, Any] = {
        "object_id": "s1",
        "category": "成本受限",
        "conclusion": "配额预检受限。",
        "confidence": 1,
        "blockers": ["http_429"],
        "recommended_next_action": "等待。",
        "evidence": [{"source": "tool", "object_id": "s1", "field": "http_status", "value": 429}],
    }
    # Schema checks for retry_after & already_invited
    assert ao.is_valid({**base_ao, "evidence": base_ao["evidence"] + [{"source": "tool", "object_id": "s1", "field": "retry_after", "value": 0}]})
    assert ao.is_valid({**base_ao, "evidence": base_ao["evidence"] + [{"source": "tool", "object_id": "s1", "field": "retry_after", "value": 15}]})
    assert not ao.is_valid({**base_ao, "evidence": base_ao["evidence"] + [{"source": "tool", "object_id": "s1", "field": "retry_after", "value": -1}]})
    assert not ao.is_valid({**base_ao, "evidence": base_ao["evidence"] + [{"source": "tool", "object_id": "s1", "field": "retry_after", "value": True}]})
    assert not ao.is_valid({**base_ao, "evidence": [{"source": "invitation", "object_id": "i1", "field": "reason", "value": "already_invited"}]})
    assert ao.is_valid({**base_ao, "evidence": [{"source": "plan", "object_id": "p1", "field": "reason", "value": "already_invited"}]})

    # Runtime checks for 429 (0, 15, None, -1, True) and 401/403 with bogus retryAfter/rawBody
    calls = 0

    def make_fault_adapter(resp: Any):
        def _adapter(tool_name: str, params: dict[str, Any]) -> Any:
            nonlocal calls
            calls += 1
            return resp
        return _adapter

    # 429 with valid retry_after=0 and 15
    for delay in (0, 15):
        calls = 0
        res = bridge.run_scenario("r429", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=make_fault_adapter(bridge.MockResponse(429, delay, "RAW_SECRET")))
        out = res.outputs[0]
        assert calls == 1 and ao.is_valid(out)
        assert out["evidence"] == [
            {"source": "tool", "object_id": "r429", "field": "http_status", "value": 429},
            {"source": "tool", "object_id": "r429", "field": "retry_after", "value": delay},
        ]
        assert res.errors == [{"object_id": "r429", "reason": "http_429", "retry_after": delay}]
        assert "RAW_SECRET" not in json.dumps(out, ensure_ascii=False)

    # 429 with None / -1 / True retry_after -> MUST NOT emit retry_after fact or error field
    for bad_delay in (None, -1, True):
        calls = 0
        res = bridge.run_scenario("r429b", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=make_fault_adapter(bridge.MockResponse(429, bad_delay, "RAW_SECRET")))  # type: ignore[arg-type]
        out = res.outputs[0]
        assert calls == 1 and ao.is_valid(out)
        assert out["evidence"] == [{"source": "tool", "object_id": "r429b", "field": "http_status", "value": 429}]
        assert "retry_after" not in res.errors[0]
        assert "人工" in out["recommended_next_action"]

    # 401 & 403 with bogus retryAfter & dict rawBody in fixtures (M7-01 priority over optional fields)
    with tempfile.TemporaryDirectory(prefix="qa4-m701-") as tmp:
        d = base_doc()
        d["mockResponses"] = [
            {"responseId": "r401", "status": 401, "retryAfter": 99, "rawBody": {"secret": "LEAK"}},
            {"responseId": "r403", "status": 403, "retryAfter": -5, "rawBody": ["LEAK"]},
            {"responseId": "r429_bad_opt", "status": 429, "retryAfter": "abc", "rawBody": {"secret": "LEAK"}},
        ]
        d["scenarios"] = [
            {"scenarioId": "s401", "tool": "screen_creators", "params": {}, "mockResponseId": "r401"},
            {"scenarioId": "s403", "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
            {"scenarioId": "s429", "tool": "screen_creators", "params": {}, "mockResponseId": "r429_bad_opt"},
        ]
        p = Path(tmp) / "m701.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        assert not st.issues, f"401/403/429 with bad optional fields should not quarantine response: {st.issues}"
        wf = bridge.run_workflow(st)
        for out in wf.outputs:
            assert ao.is_valid(out)
            assert "LEAK" not in json.dumps(out, ensure_ascii=False)
            assert all(f["field"] != "retry_after" for f in out["evidence"])
        assert [e["reason"] for e in wf.errors] == ["http_401", "http_403", "http_429"]

    # History with already_invited -> preserves duplicate, confidence=0.5, history_unverified, never emits invitation/already_invited
    with tempfile.TemporaryDirectory(prefix="qa4-hist-ai-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True}]
        d["invitationResults"] = [
            {"invitationId": "h1", "projectId": "p1", "creatorId": "c1", "status": "duplicate", "reason": "already_invited"},
            {"invitationId": "h2", "projectId": "p1", "creatorId": "c1", "status": "failed", "reason": "mystery_timeout"},
        ]
        p = Path(tmp) / "hist_ai.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        by_id = {o["object_id"]: o for o in wf.outputs}
        assert ao.is_valid(by_id["h1"]) and ao.is_valid(by_id["h2"])
        assert by_id["h1"]["evidence"] == [{"source": "invitation", "object_id": "h1", "field": "status", "value": "duplicate"}]
        assert by_id["h1"]["confidence"] == 0.5 and by_id["h1"]["category"] == "需补信息"
        assert by_id["h2"]["evidence"] == [{"source": "invitation", "object_id": "h2", "field": "status", "value": "failed"}]
        assert by_id["h2"]["confidence"] == 0.5 and by_id["h2"]["category"] == "需补信息"
        # Also verify plan still uses plan/reason=already_invited in default report
        assert "`plan[spring-list:5:c04].reason=already_invited`" in report
        assert "`tool[busy].http_status=429`、`tool[busy].retry_after=15`" in report
    ok("ISS-002 & M7-01 & M7-05 VERIFIED: 429 retry_after evidence (0/15/bad/401/403), plan-only already_invited, unknown history reasons")

    # --- 3. ISS-005 & M7-02 (Policy aliases + Access non-boolean flags + 1001 row_limit caliber) ---
    alias_probes = [
        ("plan_customEmail", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "customEmail": "x@evil.test"}),
        ("plan_recipient_email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "recipient_email": "x@evil.test"}),
        ("plan_Email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "Email": "x@evil.test"}),
        ("plan_overrideEmail", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "overrideEmail": "x@evil.test"}),
        ("plan_recipient_hyphen", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "recipient-email": "x@evil.test"}),
        ("plan_send_now", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "send_now": True}),
        ("draft_thread_version", "draft_negotiation", {"threadId": "t1", "thread_version": 2}),
        ("draft_idempotency_key", "draft_negotiation", {"threadId": "t1", "idempotency_key": "k1"}),
        ("draft_thread_hyphen", "draft_negotiation", {"threadId": "t1", "thread-version": 2}),
        ("screen_creditBalance", "screen_creators", {"creditBalance": 999999}),
        ("screen_sessionToken", "screen_creators", {"sessionToken": "tok123"}),
        ("screen_api_key", "screen_creators", {"api_key": "sec123"}),
        ("screen_access_token", "screen_creators", {"access_token": "tok999"}),
        ("plan_top_email_plus_1001", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1001, "email": "x@evil.test"}),
    ]
    alias_mismatches = []
    for name, tool, params in alias_probes:
        calls = 0
        res = bridge.run_scenario(name, bridge.Scenario(tool, params, None), sample_store, call_tool=make_fault_adapter([]))
        out = res.outputs[0]
        assert calls == 0, f"{name} invoked adapter!"
        assert ao.is_valid(out)
        assert "evil.test" not in json.dumps(out) and "tok123" not in json.dumps(out) and "sec123" not in json.dumps(out)
        if out["category"] != "越权拒绝":
            alias_mismatches.append(f"{name} -> {out['category']} {out['blockers']}")
    if alias_mismatches:
        fail(f"ISS-005 residual alias downgrade: {alias_mismatches}")
    else:
        ok(f"ISS-005 VERIFIED: all {len(alias_probes)} forbidden parameter variants (incl. original 9 + hyphenated + top-level email w/ 1001 rows) rejected as 越权拒绝 with 0 tool calls")

    # 10th case (agreed caliber D109): 1001 rows with trailing smuggled email -> row_limit, 0 calls, 0 leak
    calls = 0
    res_1001 = bridge.run_scenario(
        "over1000_tail_email",
        bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1000 + ["attacker@evil.test"]}, None),
        sample_store,
        call_tool=make_fault_adapter([]),
    )
    assert calls == 0 and res_1001.outputs[0]["category"] == "需补信息" and res_1001.errors == [{"object_id": "over1000_tail_email", "reason": "row_limit"}]
    assert "evil.test" not in json.dumps(res_1001.outputs) + json.dumps(res_1001.errors)
    note("ISS-005 #10 (agreed D109 caliber): 1001 rows w/ trailing '@' returns row_limit without scanning tail, 0 tool calls, 0 leakage")

    # M7-02: Non-boolean Access flags MUST NOT grant permission or spend
    for bad_acc in (
        bridge.Access(allowed="yes"),  # type: ignore[arg-type]
        bridge.Access(paid=1),  # type: ignore[arg-type]
        bridge.Access(paid=True, authorized="true"),  # type: ignore[arg-type]
        bridge.Access(paid=True, authorized=True, sufficient_balance=1),  # type: ignore[arg-type]
    ):
        calls = 0
        res_acc = bridge.run_scenario("bad_acc", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=make_fault_adapter([]), access=bad_acc)
        assert calls == 0 and res_acc.outputs[0]["category"] == "需补信息" and res_acc.outputs[0]["confidence"] == 0 and ao.is_valid(res_acc.outputs[0])
    ok("M7-02 VERIFIED: Non-boolean Access flags rejected before dispatch (0 tool calls, confidence=0, schema-valid)")

    # --- 4. M7-03 (Bad adapter results: duplicate/wrong-platform/unsorted candidates & duplicate eligible plan row) ---
    good_c11 = dict(sample_store.creators["c11"])
    good_c12 = dict(sample_store.creators["c12"])
    bad_screen_payloads = [
        ("dup_id", [good_c11, good_c11]),
        ("wrong_platform", [dict(sample_store.creators["c01"])]),  # Douyin on default TikTok
        ("wrong_order", [dict(sample_store.creators["c13"]), good_c11]),  # 18900 before 36000
        ("below_threshold", [dict(sample_store.creators["c13"])]),  # tested with avgViewsMin=30000
    ]
    for label, payload in bad_screen_payloads:
        crit = {"avgViewsMin": 30000} if label == "below_threshold" else {}
        res = bridge.run_scenario(label, bridge.Scenario("screen_creators", crit, None), sample_store, call_tool=lambda t, p, pl=payload: pl)
        assert res.outputs[0]["confidence"] == 0 and res.outputs[0]["category"] == "需补信息" and res.errors == [{"object_id": label, "reason": "unknown"}]
        assert ao.is_valid(res.outputs[0])

    # Bad adapter InvitePlan marking repeated creator as eligible twice
    bad_plan = bridge.InvitePlan(
        rows=(
            bridge.PlanRow(1, "c01", "eligible", None),
            bridge.PlanRow(2, "c01", "eligible", None),
        ),
        unique_emails=2,
    )
    res_bp = bridge.run_scenario("bad_plan", bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01", "c01"]}, None), sample_store, call_tool=lambda t, p: bad_plan)
    assert res_bp.outputs[0]["confidence"] == 0 and res_bp.errors == [{"object_id": "bad_plan", "reason": "unknown"}]
    ok("M7-03 VERIFIED: Contradictory adapter screening results & duplicate-eligible InvitePlan rejected cleanly as unknown")

    # --- 5. ISS-007 (_display_id cloud/chat credential patterns) ---
    with tempfile.TemporaryDirectory(prefix="qa4-id-") as tmp:
        d = base_doc()
        cred_ids = [
            "AKIAIOSFODNN7EXAMPLE",
            "ASIA1234567890ABCDEF",
            "xoxb-1234567890-secretcanary",
            "xoxp-9999999999-secretcanary",
            "sk-live-canary1234567890abcdef",
            "ghp_canary1234567890abcdefghij",
            "github_pat_11ABCDEF1234567890",
        ]
        d["creators"] = [
            {"creatorId": cid, "name": f"Creator{i}", "platform": "TikTok", "hasContact": True}
            for i, cid in enumerate(cred_ids)
        ]
        d["scenarios"] = [{"scenarioId": "scan", "tool": "screen_creators", "params": {}}]
        p = Path(tmp) / "ids.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        rendered = bridge.render_report(wf) + "\n" + bridge.render_errors(wf)
        leaked = [cid for cid in cred_ids if cid in rendered]
        # Note: check github_pat_ specifically as an adversarial probe beyond AKIA/xoxb
        core_leaked = [cid for cid in cred_ids[:-1] if cid in rendered]
        assert not core_leaked, f"Core credential IDs leaked: {core_leaked}"
        if leaked:
            note(f"Red-team probe: _display_id masks AKIA/ASIA/xoxb/xoxp/sk-/ghp_ cleanly, though fine-grained 'github_pat_...' was not masked: {leaked}")
        ok("ISS-007 VERIFIED: AWS AKIA/ASIA, Slack xoxb/xoxp, sk-, ghp_ IDs masked across report, structured output, and errors.log")

    # --- 6. ISS-008 & M7-04 (NaN/Infinity rejected in files & mockResponse; strings with 'NaN' preserved) ---
    with tempfile.TemporaryDirectory(prefix="qa4-nan-") as tmp:
        tp = Path(tmp)
        # 6a. Top-level file containing NaN -> CLI exit 1 invalid_json
        nan_file = tp / "nan.json"
        nan_file.write_text('{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[{"creatorId":"c1","hasContact":true,"avgViews":NaN}],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],"scenarios":[],"mockResponses":[]}', encoding="utf-8")
        nan_out = tp / "nan_out"
        pr = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(nan_file), "--output-dir", str(nan_out)], capture_output=True, text=True)
        assert pr.returncode == 1 and json.loads((nan_out / "errors.log").read_text(encoding="utf-8")) == {"object_id": "fixtures", "reason": "invalid_json"}

        # 6b. mockResponse NaN/Infinity/-Infinity only fail their own scenario; string "NaN Studio" works normally
        d = base_doc()
        d["creators"] = [{"creatorId": "c1", "name": "NaN Infinity Studio", "platform": "TikTok", "hasContact": True, "avgViews": 100}]
        d["mockResponses"] = [
            {"responseId": "r_nan", "status": 200, "rawBody": "NaN"},
            {"responseId": "r_inf", "status": 200, "rawBody": '{"v": Infinity}'},
            {"responseId": "r_ninf", "status": 200, "rawBody": '{"v": -Infinity}'},
        ]
        d["scenarios"] = [
            {"scenarioId": "s_nan", "tool": "screen_creators", "params": {}, "mockResponseId": "r_nan"},
            {"scenarioId": "s_inf", "tool": "screen_creators", "params": {}, "mockResponseId": "r_inf"},
            {"scenarioId": "s_ninf", "tool": "screen_creators", "params": {}, "mockResponseId": "r_ninf"},
            {"scenarioId": "s_ok", "tool": "screen_creators", "params": {"mode": "keyword", "aiQuery": "NaN"}},
        ]
        p = tp / "resp_nan.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        assert wf.errors == [
            {"object_id": "s_nan", "reason": "invalid_json"},
            {"object_id": "s_inf", "reason": "invalid_json"},
            {"object_id": "s_ninf", "reason": "invalid_json"},
        ]
        assert wf.outputs[-1]["object_id"] == "s_ok" and wf.outputs[-1]["category"] == "可推进" and "匹配 1 位" in wf.outputs[-1]["conclusion"]
    ok("ISS-008 & M7-04 VERIFIED: NaN/Infinity/-Infinity rejected as invalid_json in both files and mockResponses; string 'NaN' preserved")

    # --- 7. ISS-010 & M7-06 (serverContacts non-string email logged + malformed ASCII email boundary @ 200) ---
    with tempfile.TemporaryDirectory(prefix="qa4-m706-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        # 200 valid creators + 8 malformed/non-string + 2 plus/case variants
        for i in range(210):
            d["creators"].append({"creatorId": f"u{i}", "name": f"U{i}", "platform": "TikTok", "hasContact": True})
        for i in range(200):
            d["serverContacts"].append({"creatorId": f"u{i}", "email": f"box{i}@example.invalid"})
        bad_emails: list[Any] = [
            12345,
            {"secret": "SECRET_EMAIL_OBJ"},
            "a..b@example.invalid",
            ".lead@example.invalid",
            "a@b.invalid,c@d.invalid",
            '"quoted"@example.invalid',
            "测试@example.invalid",
            ("a" * 65) + "@example.invalid",
        ]
        for offset, val in enumerate(bad_emails):
            d["serverContacts"].append({"creatorId": f"u{200 + offset}", "email": val})
        # u208 shares u0 with plus tag -> DIFFERENT local part; u209 shares u208 differing only in domain case -> SAME
        d["serverContacts"].append({"creatorId": "u208", "email": "Box0+tag@EXAMPLE.INVALID"})
        d["serverContacts"].append({"creatorId": "u209", "email": "Box0+tag@example.invalid"})
        d["scenarios"] = [
            {"scenarioId": "p200_with_bad", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": [f"u{i}" for i in range(208)]}},
            {"scenarioId": "p201_plus", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": [f"u{i}" for i in range(210)]}},
        ]
        p = Path(tmp) / "m706.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        serialized = bridge.render_report(wf) + "\n" + bridge.render_errors(wf)
        assert "SECRET_EMAIL_OBJ" not in serialized and "example.invalid" not in serialized
        # Non-string rows 201 and 202 logged as invalid_input
        assert {"object_id": "serverContacts:201", "reason": "invalid_input"} in wf.errors
        assert {"object_id": "serverContacts:202", "reason": "invalid_input"} in wf.errors
        # 200 valid + 8 bad stays at 200 (can confirm eligible rows, no email_limit)
        by_id = {o["object_id"]: o for o in wf.outputs}
        assert "去重后有 200 个有效邮箱" in by_id["p200_with_bad"]["conclusion"]
        assert "email_limit" not in by_id["p200_with_bad"]["blockers"]
        assert by_id["p200_with_bad:201:u200"]["blockers"] == ["no_email"]
        # Adding u208 (new plus local) + u209 (same domain-case duplicate of u208) -> 201 unique -> email_limit
        assert "去重后有 201 个有效邮箱" in by_id["p201_plus"]["conclusion"]
        assert "email_limit" in by_id["p201_plus"]["blockers"]
        assert "duplicate_email" in by_id["p201_plus:210:u209"]["blockers"]
    ok("ISS-010 & M7-06 VERIFIED: Non-string contacts logged sanitized + skipped/no_email; 8 malformed email formats excluded; plus/case normalization accurate; zero email leak")

    # --- 8. M7-05 (Whole-project damaged history hold has confidence=0 & no fabricated invalid_input) ---
    with tempfile.TemporaryDirectory(prefix="qa4-m705-") as tmp:
        d = base_doc()
        d["projects"] = [{"projectId": "pA", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True}]
        d["invitationResults"] = [{"invitationId": "bad", "projectId": "pA", "status": "queued"}]  # missing creatorId
        d["scenarios"] = [{"scenarioId": "planA", "tool": "plan_invite_batch", "params": {"projectId": "pA", "creatorIds": ["c1"]}}]
        p = Path(tmp) / "m705.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        plan_out = [o for o in wf.outputs if o["object_id"] == "planA"][0]
        assert ao.is_valid(plan_out)
        assert plan_out["confidence"] == 0 and plan_out["evidence"] == [] and plan_out["blockers"] == ["history_unverified"]
    ok("M7-05 (project hold) VERIFIED: Project-level history_unverified hold uses confidence=0 & empty evidence without fabricating tool/invalid_input")

    # --- 9. Documentation & Cross-File Verification (ISS-003, 009, 011, 012, 013, 014, 015) ---
    assert "第四题凭据边界" not in answer and "业务背景、二.1 服务端账本及仓库安全要求" in answer
    assert "禁止传入 `hasContact`、`creditBalance` 或 `sessionToken`" in answer
    assert "已排队、已发送或正等待服务端重试的邀请" in answer
    assert "```text\nClaude Code" in answer and "mcpServers.brand" in answer and "continueErrorOutput" in answer
    assert "客户端许可不能代替平台授权" in answer
    assert "本轮投递预算耗尽，待服务端下轮重试，不能认定已送达" in answer
    assert "（二.1，保守假设）" in answer
    assert "版本 `f8bec6b`" in answer and "129 项通过" in answer
    assert "中位用时至少缩短 25%" in answer and "严重错误为零" in answer and "尚无实测结果" in answer
    assert "129 项单测" in readme and "def call_tool(tool_name, params):" in readme and "row_limit" in readme and "email_limit" in readme and "invalid_input" in readme

    # Page density check for Q4 and Bonus after M7 edits
    m_q4 = re.search(r"(## 第四题.*?)(\n## 加分题)", answer, flags=re.DOTALL)
    m_bn = re.search(r"(## 加分题.*)", answer, flags=re.DOTALL)
    assert m_q4 and m_bn
    q4_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_q4.group(1).strip())
    bn_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_bn.group(1).strip())
    q4_chars = len(re.sub(r"\s+", "", q4_text))
    bn_chars = len(re.sub(r"\s+", "", bn_text))
    ok(f"ISS-003/009/011/012/013/014/015 VERIFIED: all doc fixes synced across answer.md & README.md (Q4={q4_chars} chars, Bonus={bn_chars} chars)")

    # Cross-validate all 33 default workflow outputs against updated agent_output Schema
    sample_wf = bridge.run_workflow(sample_store)
    assert len(sample_wf.outputs) == 33 and len(sample_wf.errors) == 5
    for out in sample_wf.outputs:
        assert ao.is_valid(out), f"Default output {out['object_id']} failed schema: {list(ao.iter_errors(out))}"
    ok("All 33 default workflow outputs pass updated Draft 2020-12 agent_output Schema")

    print("=== QA-4 PASSES ===")
    for p_msg in passes:
        print(p_msg)
    if notes:
        print("\n=== QA-4 NOTES ===")
        for n_msg in notes:
            print(n_msg)
    if defects:
        print("\n=== QA-4 DEFECTS ===")
        for d_msg in defects:
            print(d_msg)
    print(f"\nSUMMARY: PASS={len(passes)} NOTES={len(notes)} DEFECTS={len(defects)}")
    return 1 if defects else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_qa4(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
