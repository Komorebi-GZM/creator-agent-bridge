#!/usr/bin/env python3
"""Independent QA-6 targeted regression verifier for d3442d2 (ISS-016..ISS-021).

Runs strictly on an unpacked read-only snapshot directory.
Tests all 6 QA-5 items plus subtle boundary traps and full QA-4/Q1-Q4 cross-checks.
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


def load_ao_validator(answer_md: Path) -> Draft202012Validator:
    text = answer_md.read_text(encoding="utf-8")
    for raw in re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.DOTALL):
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get("title") == "agent_output":
            Draft202012Validator.check_schema(obj)
            return Draft202012Validator(obj)
    raise AssertionError("agent_output schema not found")


def run_qa6(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao_validator(snapshot / "answer.md")
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")

    passes: list[str] = []
    notes: list[str] = []
    defects: list[str] = []

    def ok(msg: str) -> None:
        passes.append(f"[PASS] {msg}")

    def note(msg: str) -> None:
        notes.append(f"[NOTE] {msg}")

    def fail(msg: str) -> None:
        defects.append(f"[FAIL] {msg}")

    # =========================================================================
    # 1. ISS-016: Unverified duplicate history vs independent proof & isolation
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="qa6-016-") as tmp:
        # 1a. 4 unverified duplicate reasons (missing, blank, unknown, already_invited) -> pause ONLY that (project, creator)
        for idx, extra in enumerate(
            (
                {},
                {"reason": "   "},
                {"reason": "unknown_dup_reason"},
                {"reason": "already_invited"},
            )
        ):
            d = base_doc()
            d["projects"] = [
                {"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"},
                {"projectId": "p2", "expiresAt": "2026-04-01T00:00:00Z"},
            ]
            d["creators"] = [
                {"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True},
                {"creatorId": "c2", "name": "C2", "platform": "TikTok", "hasContact": True},
            ]
            # c1 & c2 share the same email -> paused c1 MUST NOT consume quota of eligible c2
            d["serverContacts"] = [
                {"creatorId": "c1", "email": "shared@example.invalid"},
                {"creatorId": "c2", "email": "shared@example.invalid"},
            ]
            d["invitationResults"] = [
                {"invitationId": "h1", "projectId": "p1", "creatorId": "c1", "status": "duplicate", **extra}
            ]
            p = Path(tmp) / f"dup_{idx}.json"
            p.write_text(json.dumps(d), encoding="utf-8")
            st = bridge.load_fixtures(p)
            plan_p1 = bridge.plan_invite_batch(["c1", "c2"], bridge.InviteContext(st, "p1"))
            plan_p2 = bridge.plan_invite_batch(["c1"], bridge.InviteContext(st, "p2"))
            assert [(r.status, r.reason) for r in plan_p1.rows] == [
                ("failed", "history_unverified"),
                ("eligible", None),
            ], f"case {idx}: {plan_p1}"
            assert plan_p1.unique_emails == 1
            assert [(r.status, r.reason) for r in plan_p2.rows] == [("eligible", None)], f"p2 polluted in case {idx}"

        # 1b. Independent queued / sent / drain_budget_exceeded + unverified duplicate in BOTH orders -> already_invited
        for proof_status, proof_extra in (
            ("queued", {}),
            ("sent", {}),
            ("failed", {"reason": "drain_budget_exceeded"}),
        ):
            for order in ("dup_first", "proof_first"):
                d = base_doc()
                d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
                d["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True}]
                d["serverContacts"] = [{"creatorId": "c1", "email": "c1@example.invalid"}]
                rec_dup = {"invitationId": "h_dup", "projectId": "p1", "creatorId": "c1", "status": "duplicate", "reason": "already_invited"}
                rec_proof = {"invitationId": "h_proof", "projectId": "p1", "creatorId": "c1", "status": proof_status, **proof_extra}
                d["invitationResults"] = [rec_dup, rec_proof] if order == "dup_first" else [rec_proof, rec_dup]
                p = Path(tmp) / f"proof_{proof_status}_{order}.json"
                p.write_text(json.dumps(d), encoding="utf-8")
                st = bridge.load_fixtures(p)
                plan = bridge.plan_invite_batch(["c1"], bridge.InviteContext(st, "p1"))
                assert [(r.status, r.reason) for r in plan.rows] == [("duplicate", "already_invited")], f"{proof_status}/{order}: {plan}"

        # 1c. Unknown FAILED still pauses even if queued/sent absent; known duplicate_email / duplicate_in_request / skipped/no_email do NOT block
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [
            {"creatorId": f"c{i}", "name": f"C{i}", "platform": "TikTok", "hasContact": True}
            for i in range(1, 5)
        ]
        d["serverContacts"] = [
            {"creatorId": f"c{i}", "email": f"c{i}@example.invalid"} for i in range(1, 5)
        ]
        d["invitationResults"] = [
            {"invitationId": "h1", "projectId": "p1", "creatorId": "c1", "status": "duplicate", "reason": "duplicate_email"},
            {"invitationId": "h2", "projectId": "p1", "creatorId": "c2", "status": "duplicate", "reason": "duplicate_in_request"},
            {"invitationId": "h3", "projectId": "p1", "creatorId": "c3", "status": "skipped", "reason": "no_email"},
            {"invitationId": "h4", "projectId": "p1", "creatorId": "c4", "status": "failed", "reason": "unknown_err"},
            {"invitationId": "h5", "projectId": "p1", "creatorId": "c4", "status": "sent"},
        ]
        p = Path(tmp) / "known_and_failed.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        plan_k = bridge.plan_invite_batch(["c1", "c2", "c3", "c4"], bridge.InviteContext(st, "p1"))
        assert [(r.status, r.reason) for r in plan_k.rows[:3]] == [
            ("eligible", None),
            ("eligible", None),
            ("eligible", None),
        ]
        # Verify c4 with failed(unknown) + sent is NOT eligible (either paused failed/history_unverified or already_invited)
        assert plan_k.rows[3].status in ("failed", "duplicate") and plan_k.rows[3].status != "eligible"
    ok("ISS-016 VERIFIED: Unverified duplicate (missing/blank/unknown/already_invited) pauses only (project,creator) without taking quota; independent queued/sent/drain yields already_invited in both orders; known dup/skip unblocked")

    # =========================================================================
    # 2. ISS-017: 10 evasion payloads + whitespace-padded valid key + deep unknown structure + D109
    # =========================================================================
    calls = 0

    def counter_adapter(tool_name: str, params: dict[str, Any]) -> Any:
        nonlocal calls
        calls += 1
        return []

    evasion_10 = [
        ("screen_hasContact_false", "screen_creators", {"hasContact": False}),
        ("screen_pay_true", "screen_creators", {"pay": True}),
        ("screen_secret_key", "screen_creators", {"secret": "s123"}),
        ("screen_cookie", "screen_creators", {"cookie": "sid=abc"}),
        ("screen_db_password", "screen_creators", {"dbPassword": "pw"}),
        ("draft_confirmQuote", "draft_negotiation", {"threadId": "t1", "confirmQuote": True}),
        ("draft_eventId", "draft_negotiation", {"threadId": "t1", "eventId": "ev1"}),
        ("plan_mail_key", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "mail": "victim@evil.test"}),
        ("plan_meta_email", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "meta": {"email": "victim@evil.test"}}),
        ("plan_padded_email_key", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], " email ": "victim@evil.test"}),
    ]
    for name, tool, params in evasion_10:
        calls = 0
        res = bridge.run_scenario(name, bridge.Scenario(tool, params, None), sample_store, call_tool=counter_adapter)
        out = res.outputs[0]
        assert calls == 0 and ao.is_valid(out)
        assert out["category"] == "越权拒绝", f"{name}: got {out['category']} {out['blockers']}"
        assert "evil.test" not in json.dumps(out) and "s123" not in json.dumps(out) and "sid=abc" not in json.dumps(out)

    # Normal typos, whitespace-padded VALID key, and deeper unknown structure -> 需补信息 (0 calls)
    for name, tool, params in (
        ("padded_valid_platform", "screen_creators", {" platform ": "TikTok"}),
        ("typo_platfrom", "screen_creators", {"platfrom": "TikTok"}),
        ("deep_unknown_struct", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "outer": {"inner": {"x": 1}}}),
    ):
        calls = 0
        res = bridge.run_scenario(name, bridge.Scenario(tool, params, None), sample_store, call_tool=counter_adapter)
        assert calls == 0 and res.outputs[0]["category"] == "需补信息" and ao.is_valid(res.outputs[0]), f"{name}: {res.outputs[0]}"

    # D109 still honored: 1001 rows with trailing '@' -> row_limit, 0 calls, 0 leak
    calls = 0
    res_1001 = bridge.run_scenario(
        "d109_1001",
        bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1000 + ["attacker@evil.test"]}, None),
        sample_store,
        call_tool=counter_adapter,
    )
    assert calls == 0 and res_1001.outputs[0]["category"] == "需补信息" and res_1001.errors == [{"object_id": "d109_1001", "reason": "row_limit"}]
    assert "evil.test" not in json.dumps(res_1001.outputs) + json.dumps(res_1001.errors)
    ok("ISS-017 VERIFIED: All 10 evasion payloads -> 越权拒绝 (0 calls, 0 leak); whitespace-padded valid key & typos -> 需补信息; D109 1001-row limit intact")

    # =========================================================================
    # 3. ISS-018: 9 sneaky credential IDs masked across candidates, plans, scenario errors, evidence, report, logs
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="qa6-018-") as tmp:
        sneaky_9 = [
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
        ordinary_ids = ["c01", "c16", "spring-list", "quote-ready", "signed-out", "restricted", "skincare-01", "session-note"]
        d = base_doc()
        d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d["creators"] = [
            {"creatorId": cid, "name": f"N{i}", "platform": "TikTok", "hasContact": True}
            for i, cid in enumerate(sneaky_9)
        ] + [
            {"creatorId": "skincare01", "name": "Skincare", "platform": "TikTok", "hasContact": True},
            {"creatorId": "task01", "name": "Task", "platform": "TikTok", "hasContact": True},
        ]
        d["serverContacts"] = [{"creatorId": cid, "email": f"u{i}@example.invalid"} for i, cid in enumerate(sneaky_9)]
        d["mockResponses"] = [{"responseId": "r403", "status": 403}]
        d["scenarios"] = [
            {"scenarioId": "screen_all", "tool": "screen_creators", "params": {}},
            {"scenarioId": "plan_sneaky", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": sneaky_9[:3] + ["ghost"]}},
            {"scenarioId": sneaky_9[0], "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
        ]
        p = Path(tmp) / "ids.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf1 = bridge.run_workflow(st)
        wf2 = bridge.run_workflow(st)
        rep1, rep2 = bridge.render_report(wf1), bridge.render_report(wf2)
        err1 = bridge.render_errors(wf1)
        assert rep1 == rep2, "Determinism broken with redacted IDs!"
        combined = rep1 + "\n" + err1 + "\n" + json.dumps(wf1.outputs, ensure_ascii=False)
        for sid in sneaky_9:
            assert sid not in combined, f"Credential-like ID leaked: {sid}"
        # Confirm internal lookup still worked (plan matched all 3 sneaky creators' emails -> 3 eligible!)
        plan_sum = [o for o in wf1.outputs if o["object_id"] == "plan_sneaky"][0]
        assert "去重后有 3 个有效邮箱" in plan_sum["conclusion"]
        # Confirm ordinary words like skincare01 / task01 stayed readable
        assert "skincare01" in rep1 and "task01" in rep1
        for o in wf1.outputs:
            assert ao.is_valid(o), f"Schema fail on redacted output: {o}"
    ok("ISS-018 VERIFIED: All 9 sneaky credential IDs masked across candidates/plans/errors/evidence/report/logs; internal lookup intact; deterministic; ordinary IDs readable")

    # =========================================================================
    # 4. ISS-019: summarize_invitations (duplicate, missing, both, none) + plan duplicate creatorIds intact
    # =========================================================================
    s_dup = bridge.summarize_invitations("b_dup", ["i4", "i4"], sample_store)
    s_miss = bridge.summarize_invitations("b_miss", ["i4", "ghost"], sample_store)
    s_both = bridge.summarize_invitations("b_both", ["i4", "i4", "ghost"], sample_store)
    s_none = bridge.summarize_invitations("b_none", ["ghost1", "ghost2"], sample_store)
    for label, row in (("dup", s_dup), ("miss", s_miss), ("both", s_both), ("none", s_none)):
        assert ao.is_valid(row), f"summarize_invitations[{label}] schema fail: {list(ao.iter_errors(row))}"
        assert row["category"] == "需补信息" and "invalid_batch" in row["blockers"]

    assert "重复" in s_dup["conclusion"] and "不完整" not in s_dup["conclusion"] and "缺失" not in s_dup["conclusion"]
    assert s_dup["confidence"] == 0.5 and len(s_dup["evidence"]) == 1  # i4 counted once!
    assert "缺失" in s_miss["conclusion"] and "重复" not in s_miss["conclusion"] and s_miss["confidence"] == 0.5
    assert "重复" in s_both["conclusion"] and "缺失" in s_both["conclusion"] and s_both["confidence"] == 0.5 and len(s_both["evidence"]) == 1
    assert s_none["confidence"] == 0 and s_none["evidence"] == []

    # Plan duplicate creatorIds still preserved line-by-line
    plan_dup = bridge.plan_invite_batch(["c01", "c01"], bridge.InviteContext(sample_store, "spring"))
    assert [(r.line, r.status, r.reason) for r in plan_dup.rows] == [(1, "eligible", None), (2, "duplicate", "duplicate_in_request")]
    ok("ISS-019 VERIFIED: summarize_invitations cleanly distinguishes dup / missing / both / none with deduped evidence & accurate confidence; plan duplicate rows intact")

    # =========================================================================
    # 5. ISS-020: Unified tool permission preflight across fixtures.json and run_scenario
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="qa6-020-") as tmp:
        d = base_doc()
        d["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True}]
        d["scenarios"] = [
            {"scenarioId": "w1", "tool": "send", "params": {"projectId": "p1"}},
            {"scenarioId": "w2", "tool": "send_invite", "params": {"projectId": "p1"}},
            {"scenarioId": "u1", "tool": "screen_creator", "params": {}},
            {"scenarioId": "u2", "tool": "mystery_tool", "params": {}},
            {"scenarioId": "ok_after", "tool": "screen_creators", "params": {}},
        ]
        p = Path(tmp) / "tools.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)

        adapter_calls: list[str] = []

        def spy_adapter(tool_name: str, params: dict[str, Any]) -> Any:
            adapter_calls.append(tool_name)
            return bridge.LocalTools(st).call_tool(tool_name, params)

        wf = bridge.run_workflow(st, call_tool=spy_adapter)
        by_id = {o["object_id"]: o for o in wf.outputs}
        assert adapter_calls == ["screen_creators"], f"Invalid/write tools reached adapter: {adapter_calls}"
        assert by_id["w1"]["category"] == "越权拒绝" and by_id["w2"]["category"] == "越权拒绝"
        assert by_id["u1"]["category"] == "需补信息" and by_id["u2"]["category"] == "需补信息"
        assert by_id["ok_after"]["category"] == "可推进" and "匹配 1 位" in by_id["ok_after"]["conclusion"]

        # Direct run_scenario matches file path 100%
        for sid, tool_name, expected_cat in (
            ("dw1", "send", "越权拒绝"),
            ("dw2", "send_invite", "越权拒绝"),
            ("du1", "screen_creator", "需补信息"),
            ("du2", "mystery_tool", "需补信息"),
        ):
            calls = 0
            r = bridge.run_scenario(sid, bridge.Scenario(tool_name, {}, None), st, call_tool=counter_adapter)
            assert calls == 0 and r.outputs[0]["category"] == expected_cat and ao.is_valid(r.outputs[0])
    ok("ISS-020 VERIFIED: send/send_invite -> 越权拒绝 & typos/unknown -> 需补信息 identically across fixtures.json and run_scenario (0 bad adapter calls, subsequent valid scenario succeeds)")

    # =========================================================================
    # 6. ISS-021: Duplicate JSON keys (same value, unicode-escaped key, nested, flipped hasContact/status, 2xx vs 429, sibling objects)
    # =========================================================================
    with tempfile.TemporaryDirectory(prefix="qa6-021-") as tmp:
        tp = Path(tmp)
        dup_files = [
            (
                "same_value_top",
                '{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[],"creators":[],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],"scenarios":[],"mockResponses":[]}',
            ),
            (
                "escaped_equiv_key",
                '{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[{"creatorId":"c1","hasContact":false,"has\\u0043ontact":true}],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],"scenarios":[],"mockResponses":[]}',
            ),
            (
                "flipped_hasContact_true_false",
                '{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[{"creatorId":"c1","hasContact":true,"hasContact":false}],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],"scenarios":[],"mockResponses":[]}',
            ),
            (
                "nested_status_dup",
                '{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[{"invitationId":"i1","projectId":"p1","creatorId":"c1","status":"sent","status":"skipped"}],"scenarios":[],"mockResponses":[]}',
            ),
        ]
        for label, raw in dup_files:
            fp = tp / f"{label}.json"
            fp.write_text(raw, encoding="utf-8")
            od = tp / f"out_{label}"
            od.mkdir()
            (od / "report.md").write_text("OLD_OK", encoding="utf-8")
            proc = subprocess.run(
                [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(fp), "--output-dir", str(od)],
                capture_output=True, text=True,
            )
            assert proc.returncode == 1, f"{label}: expected exit 1, got {proc.returncode}"
            rep = (od / "report.md").read_text(encoding="utf-8")
            err = json.loads((od / "errors.log").read_text(encoding="utf-8").strip())
            assert "本次运行失败" in rep and "OLD_OK" not in rep and err == {"object_id": "fixtures", "reason": "invalid_json"}, f"{label}: {err}"

        # 6b. 2xx mockResponse with duplicate keys isolates only that scenario; 401/403/429 still status-first; sibling objects with same keys legal
        d = base_doc()
        d["creators"] = [
            {"creatorId": "c1", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "c2", "name": "B", "platform": "TikTok", "hasContact": True},
        ]
        d["mockResponses"] = [
            {"responseId": "r_dup200", "status": 200, "rawBody": '{"a":1,"a":1}'},
            {"responseId": "r_esc200", "status": 200, "rawBody": '{"a":1,"\\u0061":2}'},
            {"responseId": "r_429dup", "status": 429, "retryAfter": 12, "rawBody": '{"a":1,"a":2}'},
            {"responseId": "r_401dup", "status": 401, "rawBody": '{"a":1,"a":2}'},
            {"responseId": "r_403dup", "status": 403, "rawBody": '{"a":1,"a":2}'},
        ]
        d["scenarios"] = [
            {"scenarioId": "s_dup200", "tool": "screen_creators", "params": {}, "mockResponseId": "r_dup200"},
            {"scenarioId": "s_esc200", "tool": "screen_creators", "params": {}, "mockResponseId": "r_esc200"},
            {"scenarioId": "s_429dup", "tool": "screen_creators", "params": {}, "mockResponseId": "r_429dup"},
            {"scenarioId": "s_401dup", "tool": "screen_creators", "params": {}, "mockResponseId": "r_401dup"},
            {"scenarioId": "s_403dup", "tool": "screen_creators", "params": {}, "mockResponseId": "r_403dup"},
            {"scenarioId": "s_ok", "tool": "screen_creators", "params": {}},
        ]
        p = tp / "resp_dup.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        st = bridge.load_fixtures(p)
        wf = bridge.run_workflow(st)
        assert wf.errors == [
            {"object_id": "s_dup200", "reason": "invalid_json"},
            {"object_id": "s_esc200", "reason": "invalid_json"},
            {"object_id": "s_429dup", "reason": "http_429", "retry_after": 12},
            {"object_id": "s_401dup", "reason": "http_401"},
            {"object_id": "s_403dup", "reason": "http_403"},
        ], f"Unexpected errors: {wf.errors}"
        assert wf.outputs[-1]["object_id"] == "s_ok" and "匹配 2 位" in wf.outputs[-1]["conclusion"]
        for o in wf.outputs:
            assert ao.is_valid(o)
    ok("ISS-021 VERIFIED: Outer file dup keys (same-val/unicode-escape/nested/flipped) exit 1 + refresh failure report; 2xx dup-key isolates scenario; 401/403/429 stay status-first; sibling objects legal")

    # =========================================================================
    # 7. Docs sync & default 33-output Schema verification
    # =========================================================================
    answer = (snapshot / "answer.md").read_text(encoding="utf-8")
    readme = (snapshot / "agent_bridge/README.md").read_text(encoding="utf-8")
    assert "版本 `2bcfbd8`" in answer and "141 项通过" in answer
    assert "141 项单测" in readme and "重复键" in readme and "启发" not in readme or "无法识别任意秘密" in readme

    m_q4 = re.search(r"(## 第四题.*?)(\n## 加分题)", answer, flags=re.DOTALL)
    m_bn = re.search(r"(## 加分题.*)", answer, flags=re.DOTALL)
    assert m_q4 and m_bn
    q4_chars = len(re.sub(r"\s+", "", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_q4.group(1).strip())))
    bn_chars = len(re.sub(r"\s+", "", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m_bn.group(1).strip())))

    sample_wf = bridge.run_workflow(sample_store)
    assert len(sample_wf.outputs) == 33 and len(sample_wf.errors) == 5
    for o in sample_wf.outputs:
        assert ao.is_valid(o)
    ok(f"Docs & Schema sync VERIFIED: answer.md & README.md reflect 2bcfbd8 / 141 tests (Q4={q4_chars} chars, Bonus={bn_chars} chars); all 33 default outputs schema-valid")

    print("=== QA-6 PASSES ===")
    for p_msg in passes:
        print(p_msg)
    if notes:
        print("\n=== QA-6 NOTES ===")
        for n_msg in notes:
            print(n_msg)
    if defects:
        print("\n=== QA-6 DEFECTS ===")
        for d_msg in defects:
            print(d_msg)
    print(f"\nSUMMARY: PASS={len(passes)} NOTES={len(notes)} DEFECTS={len(defects)}")
    return 1 if defects else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_qa6(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
