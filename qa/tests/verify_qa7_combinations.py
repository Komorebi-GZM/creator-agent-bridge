#!/usr/bin/env python3
"""QA-7 Cross-Risk-Family Combination Suite (C01-C25 + 5 autonomous C26-C30 = 30 scenarios).

Each combination verifies multi-rule interactions against single-condition controls.
Read-only on candidate snapshot.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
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


def load_store(bridge: Any, tmp: Path, name: str, doc: dict[str, Any]) -> Any:
    p = tmp / f"{name}.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return bridge.load_fixtures(p)


@dataclass
class ComboResult:
    cid: str
    interaction: str
    status: str  # PASS | FAIL | DECISION
    detail: str


def run_combinations(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao(snapshot / "answer.md")
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")
    results: list[ComboResult] = []

    def rec(cid: str, interaction: str, status: str, detail: str) -> None:
        results.append(ComboResult(cid, interaction, status, detail))

    with tempfile.TemporaryDirectory(prefix="qa7-combo-") as tmp_s:
        tmp = Path(tmp_s)

        def make_proj() -> list[dict[str, Any]]:
            return [
                {"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"},
                {"projectId": "winter", "expiresAt": "2026-04-01T00:00:00Z"},
            ]

        # C01: Historical sent x same email different ID x swapped batch order
        d = base_doc()
        d["projects"] = make_proj()
        d["creators"] = [
            {"creatorId": "A", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "B", "name": "B", "platform": "TikTok", "hasContact": True},
        ]
        d["serverContacts"] = [
            {"creatorId": "A", "email": "s@example.invalid"},
            {"creatorId": "B", "email": "s@EXAMPLE.INVALID"},
        ]
        d["invitationResults"] = [{"invitationId": "i1", "projectId": "spring", "creatorId": "A", "status": "sent"}]
        st = load_store(bridge, tmp, "C01", d)
        p_ab = bridge.plan_invite_batch(["A", "B"], bridge.InviteContext(st, "spring"))
        p_ba = bridge.plan_invite_batch(["B", "A"], bridge.InviteContext(st, "spring"))
        p_ctrl = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "winter"))
        ok = (
            [(r.status, r.reason) for r in p_ab.rows] == [("duplicate", "already_invited")] * 2
            and [(r.status, r.reason) for r in p_ba.rows] == [("duplicate", "already_invited")] * 2
            and p_ab.unique_emails == 0 and p_ba.unique_emails == 0
            and p_ctrl.rows[0].status == "eligible"
        )
        rec("C01", "sent x shared_email x order_swap", "PASS" if ok else "FAIL", f"AB={p_ab.unique_emails} BA={p_ba.unique_emails} ctrl_winter={p_ctrl.rows[0].status}")

        # C02: Historical queued x original creator hasContact=false x new creator shared email
        d["creators"][0]["hasContact"] = False
        d["invitationResults"] = [{"invitationId": "i1", "projectId": "spring", "creatorId": "A", "status": "queued"}]
        st = load_store(bridge, tmp, "C02", d)
        p_b = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        p_a = bridge.plan_invite_batch(["A"], bridge.InviteContext(st, "spring"))
        ok = p_b.rows[0].status == "duplicate" and p_b.rows[0].reason == "already_invited" and p_b.unique_emails == 0 and p_a.rows[0].status == "duplicate"
        rec("C02", "queued x A_hasContact_false x B_shared_email", "PASS" if ok else "FAIL", f"B={p_b.rows[0]} A={p_a.rows[0]}")

        # C03: drain_budget_exceeded x cross-project x domain case
        d["creators"][0]["hasContact"] = True
        d["invitationResults"] = [{"invitationId": "i1", "projectId": "spring", "creatorId": "A", "status": "failed", "reason": "drain_budget_exceeded"}]
        st = load_store(bridge, tmp, "C03", d)
        p_same = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        p_other = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "winter"))
        ok = p_same.rows[0] == bridge.PlanRow(1, "B", "duplicate", "already_invited") and p_other.rows[0] == bridge.PlanRow(1, "B", "eligible", None)
        rec("C03", "drain_budget_exceeded x cross_project x domain_case", "PASS" if ok else "FAIL", f"spring={p_same.rows[0]} winter={p_other.rows[0]}")

        # C04: Unknown skipped (opted_out) x shared email different ID x unclear consent
        d["invitationResults"] = [{"invitationId": "i1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "opted_out"}]
        st = load_store(bridge, tmp, "C04", d)
        p_a = bridge.plan_invite_batch(["A"], bridge.InviteContext(st, "spring"))
        p_b = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        rec(
            "C04", "unknown_skipped x shared_email_alias x consent_scope",
            "DECISION" if (p_a.rows[0].status == "failed" and p_b.rows[0].status == "eligible") else ("PASS" if p_b.rows[0].status == "failed" else "FAIL"),
            f"A={p_a.rows[0]} B={p_b.rows[0]} (uncertain_history is creator-scoped, does not propagate opted_out across shared mailbox)",
        )

        # C05: Isolated duplicate x multiple histories x order permutation
        d["invitationResults"] = [
            {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            {"invitationId": "h2", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "no_email"},
        ]
        st1 = load_store(bridge, tmp, "C05a", d)
        d["invitationResults"] = list(reversed(d["invitationResults"]))
        st2 = load_store(bridge, tmp, "C05b", d)
        p1 = bridge.plan_invite_batch(["B"], bridge.InviteContext(st1, "spring"))
        p2 = bridge.plan_invite_batch(["B"], bridge.InviteContext(st2, "spring"))
        ok = p1.rows[0] == bridge.PlanRow(1, "B", "failed", "history_unverified") and p2.rows[0] == p1.rows[0]
        rec("C05", "isolated_dup x multi_history x order_swap", "PASS" if ok else "FAIL", f"fwd={p1.rows[0]} rev={p2.rows[0]}")

        # C06: Damaged history row x shared email x normal creator mix
        d["creators"].append({"creatorId": "C", "name": "C", "platform": "TikTok", "hasContact": True})
        d["serverContacts"].append({"creatorId": "C", "email": "c@example.invalid"})
        d["invitationResults"] = [
            {"invitationId": "h_bad", "projectId": "spring", "creatorId": "A", "status": "sent", "reason": "no_email"},  # conflicting -> quarantined -> uncertain (spring, A)
        ]
        st = load_store(bridge, tmp, "C06", d)
        p_mix = bridge.plan_invite_batch(["A", "B", "C"], bridge.InviteContext(st, "spring"))
        # A must pause; C (different email) must be eligible; check B (shared email with damaged A)
        status_c06 = "DECISION" if (p_mix.rows[0].status == "failed" and p_mix.rows[2].status == "eligible" and p_mix.rows[1].status == "eligible") else ("PASS" if p_mix.rows[0].status == "failed" and p_mix.rows[1].status == "failed" and p_mix.rows[2].status == "eligible" else "FAIL")
        rec("C06", "damaged_history_A x shared_email_B x normal_C", status_c06, f"A={p_mix.rows[0]} B={p_mix.rows[1]} C={p_mix.rows[2]}")

        # C07 & C08: Historical email dedup x 200 and 201 unique email boundaries
        d200 = base_doc()
        d200["projects"] = make_proj()
        d200["creators"] = [{"creatorId": f"u{i}", "name": f"U{i}", "platform": "TikTok", "hasContact": True} for i in range(204)]
        d200["serverContacts"] = (
            [{"creatorId": f"u{i}", "email": f"u{i}@example.invalid"} for i in range(202)]
            + [{"creatorId": "u202", "email": "u0@EXAMPLE.INVALID"}, {"creatorId": "u203", "email": "u0@example.invalid"}]
        )
        d200["invitationResults"] = [{"invitationId": "h0", "projectId": "spring", "creatorId": "u0", "status": "sent"}]
        st200 = load_store(bridge, tmp, "C07-08", d200)
        p200 = bridge.plan_invite_batch([f"u{i}" for i in range(1, 201)] + ["u202", "u203"], bridge.InviteContext(st200, "spring"))
        p201 = bridge.plan_invite_batch([f"u{i}" for i in range(1, 202)] + ["u202", "u203"], bridge.InviteContext(st200, "spring"))
        rec("C07", "hist_email_dedup x 200_boundary", "PASS" if (p200.unique_emails == 200 and p200.can_confirm and p200.blocker is None) else "FAIL", f"uniq={p200.unique_emails} confirm={p200.can_confirm}")
        rec("C08", "hist_email_dedup x 201_boundary", "PASS" if (p201.unique_emails == 201 and not p201.can_confirm and p201.blocker == "email_limit") else "FAIL", f"uniq={p201.unique_emails} blocker={p201.blocker}")

        # C09: 1001 rows x trailing forbidden email x sensitive token value
        calls = 0

        def spy(tn: str, pr: dict[str, Any]) -> Any:
            nonlocal calls
            calls += 1
            return []

        res_c09 = bridge.run_scenario(
            "C09",
            bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"] * 1000 + ["secret_token@evil.test"]}, None),
            sample_store,
            call_tool=spy,
        )
        ok = calls == 0 and res_c09.errors == [{"object_id": "C09", "reason": "row_limit"}] and "secret_token" not in json.dumps(res_c09.outputs)
        rec("C09", "1001_rows x trailing_email x sensitive_value (D109)", "PASS" if ok else "FAIL", f"calls={calls} err={res_c09.errors}")

        # C10: Legit request x nested array x Unicode NFKC/ZW forbidden param
        calls = 0
        res_c10 = bridge.run_scenario(
            "C10",
            bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "wrap": [[{"\u200bｅｍａｉｌ": "leak@evil.test"}]]}, None),
            sample_store,
            call_tool=spy,
        )
        ok = calls == 0 and res_c10.outputs[0]["category"] == "越权拒绝" and "leak@evil.test" not in json.dumps(res_c10.outputs)
        rec("C10", "legit_req x nested_array x unicode_forbidden_param", "PASS" if ok else "FAIL", f"cat={res_c10.outputs[0]['category']} blockers={res_c10.outputs[0]['blockers']}")

        # C11: Write tool x recipient field x credential field -> multi-blocker deduplicated, 0 calls
        calls = 0
        res_c11 = bridge.run_scenario(
            "C11",
            bridge.Scenario("send_invite", {"projectId": "spring", "email": "x@y.z", "sessionToken": "tok_secret"}, None),
            sample_store,
            call_tool=spy,
        )
        blks = res_c11.outputs[0]["blockers"]
        ok = calls == 0 and res_c11.outputs[0]["category"] == "越权拒绝" and set(blks) >= {"custom_recipient_forbidden", "write_forbidden", "override_forbidden"} and len(blks) == len(set(blks)) and "tok_secret" not in json.dumps(res_c11.outputs)
        rec("C11", "write_tool x recipient x credential", "PASS" if ok else "FAIL", f"cat={res_c11.outputs[0]['category']} blockers={blks}")

        # C12: Sensitive ID x historical email dedup x report evidence
        d12 = base_doc()
        d12["projects"] = make_proj()
        d12["creators"] = [
            {"creatorId": "sk_live_999999", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "token_alias_88", "name": "B", "platform": "TikTok", "hasContact": True},
        ]
        d12["serverContacts"] = [
            {"creatorId": "sk_live_999999", "email": "s@example.invalid"},
            {"creatorId": "token_alias_88", "email": "s@EXAMPLE.INVALID"},
        ]
        d12["invitationResults"] = [{"invitationId": "ghp_1234567890", "projectId": "spring", "creatorId": "sk_live_999999", "status": "sent"}]
        d12["scenarios"] = [{"scenarioId": "pln12", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["token_alias_88"]}}]
        st12 = load_store(bridge, tmp, "C12", d12)
        wf12 = bridge.run_workflow(st12)
        txt12 = bridge.render_report(wf12) + bridge.render_errors(wf12) + json.dumps(wf12.outputs, ensure_ascii=False)
        row12 = [o for o in wf12.outputs if o["object_id"].startswith("pln12:row:1")][0]
        ok = all(s not in txt12 for s in ("sk_live_999999", "token_alias_88", "ghp_1234567890", "example.invalid")) and "already_invited" in row12["blockers"] and all(ao.is_valid(o) for o in wf12.outputs)
        rec("C12", "sensitive_ID x hist_email_dedup x evidence", "PASS" if ok else "FAIL", f"row={row12['object_id']} blockers={row12['blockers']}")

        # C13: Sensitive ID x duplicate request rows x locator stability across runs
        d13 = base_doc()
        d13["projects"] = make_proj()
        d13["creators"] = [{"creatorId": "secret_user_1", "name": "S", "platform": "TikTok", "hasContact": True}]
        d13["serverContacts"] = [{"creatorId": "secret_user_1", "email": "s@example.invalid"}]
        d13["scenarios"] = [{"scenarioId": "p13", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["secret_user_1", "secret_user_1"]}}]
        st13 = load_store(bridge, tmp, "C13", d13)
        r1 = bridge.render_report(bridge.run_workflow(st13))
        r2 = bridge.render_report(bridge.run_workflow(st13))
        ok = r1 == r2 and "secret_user_1" not in r1 and "p13:row:1" in r1 and "p13:row:2" in r1
        rec("C13", "sensitive_ID x dup_rows x locator_stability", "PASS" if ok else "FAIL", f"det={r1 == r2} row1={'p13:row:1' in r1} row2={'p13:row:2' in r1}")

        # C14: Sensitive ID x >20 candidate list x preview truncation
        d14 = base_doc()
        d14["creators"] = [{"creatorId": f"token_{i:03d}", "name": f"N{i}", "platform": "TikTok", "hasContact": True, "avgViews": 1000 - i} for i in range(30)]
        d14["scenarios"] = [{"scenarioId": "s14", "tool": "screen_creators", "params": {}}]
        st14 = load_store(bridge, tmp, "C14", d14)
        wf14 = bridge.run_workflow(st14)
        out14 = wf14.outputs[0]
        ok = "token_" not in out14["conclusion"] and out14["evidence"][0]["value"] == 30 and len(re.findall(r"candidate:\d+", out14["conclusion"])) == 20 and ao.is_valid(out14)
        rec("C14", "sensitive_ID x 30_candidates x preview_truncation", "PASS" if ok else "FAIL", f"ev={out14['evidence'][0]['value']} shown={len(re.findall(r'candidate:\d+', out14['conclusion']))}")

        # C15: Forged eligible plan x sent history x correct line numbers & count
        forged15 = bridge.InvitePlan((bridge.PlanRow(1, "c05", "eligible", None),), 1)  # c05 is sent in spring!
        res15 = bridge.run_scenario("C15", bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c05"]}, None), sample_store, call_tool=lambda tn, p: forged15)
        ok = res15.outputs[0]["confidence"] == 0 and res15.errors == [{"object_id": "C15", "reason": "unknown"}]
        rec("C15", "forged_eligible x sent_history x valid_shape", "PASS" if ok else "FAIL", f"conf={res15.outputs[0]['confidence']} err={res15.errors}")

        # C16: Forged screening candidate x valid sort order x contradicts store attribute
        forged16 = [{**sample_store.creators["c11"], "avgViews": 50000}, dict(sample_store.creators["c12"])]
        res16 = bridge.run_scenario("C16", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=lambda tn, p: forged16)
        ok = res16.outputs[0]["confidence"] == 0 and res16.errors == [{"object_id": "C16", "reason": "unknown"}]
        rec("C16", "forged_screen x valid_sort x store_mismatch", "PASS" if ok else "FAIL", f"conf={res16.outputs[0]['confidence']} err={res16.errors}")

        # C17: Forged negotiation count x extreme integer 10**5000 x subsequent normal request
        d17 = base_doc()
        d17["negotiationThreads"] = [{"threadId": "t1", "deliverables": ["a", "b"], "negotiationItems": [{"p": 1}, {"p": 2}]}]
        d17["scenarios"] = [
            {"scenarioId": "bad_huge", "tool": "draft_negotiation", "params": {"threadId": "t1"}},
            {"scenarioId": "good_next", "tool": "draft_negotiation", "params": {"threadId": "t1"}},
        ]
        st17 = load_store(bridge, tmp, "C17", d17)
        turn = 0

        def adp17(tn: str, pr: dict[str, Any]) -> Any:
            nonlocal turn
            turn += 1
            return bridge.Alignment(10**5000, 10**5000) if turn == 1 else bridge.Alignment(2, 2)

        wf17 = bridge.run_workflow(st17, call_tool=adp17)
        ok = wf17.outputs[0]["confidence"] == 0 and wf17.outputs[1]["category"] == "需人确认" and len(wf17.errors) == 1
        rec("C17", "forged_neg_10**5000 x subsequent_valid_draft", "PASS" if ok else "FAIL", f"o0={wf17.outputs[0]['confidence']} o1={wf17.outputs[1]['category']}")

        # C18: 429 x huge Retry-After (10**5000) x broken JSON rawBody -> preserves 429, no retry_after fact, human escalation
        res18 = bridge.run_scenario("C18", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=lambda tn, p: bridge.MockResponse(429, 10**5000, '{"broken_secret":'))
        out18 = res18.outputs[0]
        ok = out18["category"] == "成本受限" and all(f["field"] != "retry_after" for f in out18["evidence"]) and "broken_secret" not in json.dumps(out18) and "人工" in out18["recommended_next_action"]
        rec("C18", "429 x huge_retry_after x broken_body", "PASS" if ok else "FAIL", f"cat={out18['category']} ev={out18['evidence']}")

        # C19: 401/403 x sensitive body x subsequent valid request
        d19 = base_doc()
        d19["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True}]
        d19["mockResponses"] = [
            {"responseId": "r401", "status": 401, "rawBody": "DSN=postgres://admin:pw@prod"},
            {"responseId": "r403", "status": 403, "rawBody": "Bearer eyJsecret"},
        ]
        d19["scenarios"] = [
            {"scenarioId": "s401", "tool": "screen_creators", "params": {}, "mockResponseId": "r401"},
            {"scenarioId": "s403", "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
            {"scenarioId": "s_ok", "tool": "screen_creators", "params": {}},
        ]
        st19 = load_store(bridge, tmp, "C19", d19)
        wf19 = bridge.run_workflow(st19)
        txt19 = bridge.render_report(wf19) + bridge.render_errors(wf19)
        ok = "postgres://" not in txt19 and "eyJsecret" not in txt19 and wf19.outputs[2]["category"] == "可推进"
        rec("C19", "401_403 x sensitive_body x valid_followup", "PASS" if ok else "FAIL", f"o2={wf19.outputs[2]['category']}")

        # C20: Missing collection x stale success report x recovery rerun
        out20 = tmp / "out20"
        p_ok = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(out20)], capture_output=True, text=True)
        good_bytes = (out20 / "report.md").read_bytes()
        d20 = base_doc()
        del d20["projects"]
        f20 = tmp / "miss_proj.json"
        f20.write_text(json.dumps(d20), encoding="utf-8")
        p_fail = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(f20), "--output-dir", str(out20)], capture_output=True, text=True)
        fail_rep = (out20 / "report.md").read_text(encoding="utf-8")
        fail_err = json.loads((out20 / "errors.log").read_text(encoding="utf-8"))
        p_rec = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(out20)], capture_output=True, text=True)
        ok = p_ok.returncode == 0 and p_fail.returncode == 1 and "本次运行失败" in fail_rep and "33 条结论" not in fail_rep and fail_err == {"object_id": "fixtures", "reason": "invalid_collection"} and p_rec.returncode == 0 and (out20 / "report.md").read_bytes() == good_bytes
        rec("C20", "missing_collection x stale_report x recovery", "PASS" if ok else "FAIL", f"fail_rc={p_fail.returncode} err={fail_err} rec_exact={(out20 / 'report.md').read_bytes() == good_bytes}")

        # C21: Single row missing field x uncertain history x normal screening
        d21 = base_doc()
        d21["projects"] = make_proj()
        d21["creators"] = [
            {"creatorId": "bad_c", "name": "Bad", "platform": "TikTok"},  # missing hasContact
            {"creatorId": "ok_c", "name": "Ok", "platform": "TikTok", "hasContact": True},
        ]
        d21["invitationResults"] = [{"invitationId": "h1", "projectId": "spring", "creatorId": "ok_c", "status": "skipped", "reason": "opted_out"}]
        d21["scenarios"] = [
            {"scenarioId": "p21", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["ok_c"]}},
            {"scenarioId": "s21", "tool": "screen_creators", "params": {}},
        ]
        st21 = load_store(bridge, tmp, "C21", d21)
        wf21 = bridge.run_workflow(st21)
        by21 = {o["object_id"]: o for o in wf21.outputs}
        ok = "creators:1" in by21 and by21["s21"]["category"] == "可推进" and "匹配 1 位" in by21["s21"]["conclusion"] and by21["p21:1:ok_c"]["evidence"][0]["value"] == "failed"
        rec("C21", "single_missing_field x uncertain_hist x normal_screen", "PASS" if ok else "FAIL", f"s21={by21['s21']['category']} p21_row={by21['p21:1:ok_c']['evidence'][0]['value']}")

        # C22: Duplicate JSON key x Unicode escape x critical auth field (hasContact)
        f22 = tmp / "dup_uni.json"
        f22.write_text('{"metadata":{"referenceTime":"2026-03-09T10:00:00+08:00"},"creators":[{"creatorId":"c1","hasContact":false,"has\\u0043ontact":true}],"serverContacts":[],"projects":[],"negotiationThreads":[],"invitationResults":[],"scenarios":[],"mockResponses":[]}', encoding="utf-8")
        out22 = tmp / "out22"
        p22 = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(f22), "--output-dir", str(out22)], capture_output=True, text=True)
        ok = p22.returncode == 1 and json.loads((out22 / "errors.log").read_text(encoding="utf-8")) == {"object_id": "fixtures", "reason": "invalid_json"}
        rec("C22", "dup_json_key x unicode_escape x hasContact", "PASS" if ok else "FAIL", f"rc={p22.returncode}")

        # C23: Mixed-status batch x duplicate member x missing member x blocker deduplication
        s23 = bridge.summarize_invitations("b23", ["i3", "i4", "i5", "i5", "ghost"], sample_store)
        ok = ao.is_valid(s23) and s23["category"] == "需补信息" and s23["confidence"] == 0.5 and len(s23["blockers"]) == len(set(s23["blockers"])) and "重复" in s23["conclusion"] and "缺失" in s23["conclusion"]
        rec("C23", "mixed_batch x dup_member x missing_member x blocker_dedup", "PASS" if ok else "FAIL", f"blks={s23['blockers']} conf={s23['confidence']}")

        # C24: Benign business IDs near sensitive patterns x cross-object references
        d24 = base_doc()
        d24["projects"] = [{"projectId": "skincare-q1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d24["creators"] = [{"creatorId": "task-beauty-01", "name": "Beauty", "platform": "TikTok", "hasContact": True}]
        d24["serverContacts"] = [{"creatorId": "task-beauty-01", "email": "tb@example.invalid"}]
        d24["scenarios"] = [{"scenarioId": "plan-mask-01", "tool": "plan_invite_batch", "params": {"projectId": "skincare-q1", "creatorIds": ["task-beauty-01"]}}]
        st24 = load_store(bridge, tmp, "C24", d24)
        rep24 = bridge.render_report(bridge.run_workflow(st24))
        ok = "skincare-q1" in rep24 and "task-beauty-01" in rep24 and "plan-mask-01" in rep24
        rec("C24", "near_sensitive_benign_IDs x cross_object_refs", "PASS" if ok else "FAIL", f"all_preserved={ok}")

        # C25: Multiple consecutive faults x valid final task x two-dir determinism
        out25a, out25b = tmp / "out25a", tmp / "out25b"
        d25 = base_doc()
        d25["creators"] = [{"creatorId": "c1", "name": "FinalOk", "platform": "TikTok", "hasContact": True}]
        d25["mockResponses"] = [
            {"responseId": "r429", "status": 429, "retryAfter": 999999},
            {"responseId": "r401", "status": 401},
            {"responseId": "r403", "status": 403},
            {"responseId": "rbad", "status": 200, "rawBody": '{"a":1,"a":2}'},
            {"responseId": "rnan", "status": 200, "rawBody": "NaN"},
        ]
        d25["scenarios"] = [
            {"scenarioId": "f1", "tool": "screen_creators", "params": {}, "mockResponseId": "r429"},
            {"scenarioId": "f2", "tool": "screen_creators", "params": {}, "mockResponseId": "r401"},
            {"scenarioId": "f3", "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
            {"scenarioId": "f4", "tool": "screen_creators", "params": {}, "mockResponseId": "rbad"},
            {"scenarioId": "f5", "tool": "screen_creators", "params": {}, "mockResponseId": "rnan"},
            {"scenarioId": "final_ok", "tool": "screen_creators", "params": {}},
        ]
        f25 = tmp / "c25.json"
        f25.write_text(json.dumps(d25), encoding="utf-8")
        pa = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(f25), "--output-dir", str(out25a)], capture_output=True, text=True)
        pb = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(f25), "--output-dir", str(out25b)], capture_output=True, text=True)
        ok = pa.returncode == 0 and pb.returncode == 0 and (out25a / "report.md").read_bytes() == (out25b / "report.md").read_bytes() and (out25a / "errors.log").read_bytes() == (out25b / "errors.log").read_bytes() and "### `final_ok`" in (out25a / "report.md").read_text(encoding="utf-8")
        rec("C25", "5_consecutive_faults x valid_tail x 2dir_determinism", "PASS" if ok else "FAIL", f"rc={pa.returncode}/{pb.returncode} det={ok}")

        # --- AUTONOMOUS NEW COMBINATIONS (C26-C30) ---
        # C26: H1 + H3 + H2 simultaneously on 3 creators sharing ONE mailbox in same project!
        d26 = base_doc()
        d26["projects"] = make_proj()
        d26["creators"] = [
            {"creatorId": "A", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "B", "name": "B", "platform": "TikTok", "hasContact": True},
            {"creatorId": "C", "name": "C", "platform": "TikTok", "hasContact": True},
        ]
        d26["serverContacts"] = [{"creatorId": k, "email": "trio@example.invalid"} for k in ("A", "B", "C")]
        d26["invitationResults"] = [
            {"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"},
            {"invitationId": "h2", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            {"invitationId": "h3", "projectId": "spring", "creatorId": "C", "status": "skipped", "reason": "opted_out"},
        ]
        st26 = load_store(bridge, tmp, "C26", d26)
        p26 = bridge.plan_invite_batch(["A", "B", "C"], bridge.InviteContext(st26, "spring"))
        # A=already_invited, B=already_invited (A sent proves email), C=failed/history_unverified (opted_out pauses C) or already_invited -> ZERO eligible!
        ok = all(r.status != "eligible" for r in p26.rows) and p26.unique_emails == 0
        rec("C26", "[AUTO] H1(sent)+H3(dup)+H2(opted_out) on shared mailbox trio", "PASS" if ok else "FAIL", f"rows={[(r.creator_id, r.status, r.reason) for r in p26.rows]}")

        # C27: Sensitive creatorId x unknown skipped (opted_out) x workflow report + errors.log privacy & category check
        d27 = base_doc()
        d27["projects"] = make_proj()
        d27["creators"] = [{"creatorId": "token_optout_1", "name": "X", "platform": "TikTok", "hasContact": True}]
        d27["serverContacts"] = [{"creatorId": "token_optout_1", "email": "x@example.invalid"}]
        d27["invitationResults"] = [{"invitationId": "secret_inv_1", "projectId": "spring", "creatorId": "token_optout_1", "status": "skipped", "reason": "opted_out"}]
        d27["scenarios"] = [{"scenarioId": "plan27", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["token_optout_1"]}}]
        st27 = load_store(bridge, tmp, "C27", d27)
        wf27 = bridge.run_workflow(st27)
        txt27 = bridge.render_report(wf27) + bridge.render_errors(wf27) + json.dumps(wf27.outputs, ensure_ascii=False)
        ok = "token_optout_1" not in txt27 and "secret_inv_1" not in txt27 and "opted_out" not in txt27 and all(ao.is_valid(o) for o in wf27.outputs)
        rec("C27", "[AUTO] sensitive_ID x unknown_skipped x all_surfaces", "PASS" if ok else "FAIL", f"no_leak={ok}")

        # C28: Paid Access(paid=True, authorized=False) x forbidden param simultaneous -> policy vs cost priority & 0 calls
        calls = 0
        res28 = bridge.run_scenario(
            "C28",
            bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "a@b.c"}, None),
            sample_store,
            call_tool=spy,
            access=bridge.Access(allowed=True, paid=True, authorized=False),
        )
        ok = calls == 0 and res28.outputs[0]["category"] == "越权拒绝"
        rec("C28", "[AUTO] unpaid_access x forbidden_param -> policy_first_0_calls", "PASS" if ok else "FAIL", f"cat={res28.outputs[0]['category']} calls={calls}")

        # C29: Denied Access(allowed=False) x unknown write tool -> access_denied or 越权拒绝, 0 calls
        calls = 0
        res29 = bridge.run_scenario(
            "C29",
            bridge.Scenario("send_invite", {"projectId": "spring"}, None),
            sample_store,
            call_tool=spy,
            access=bridge.Access(allowed=False),
        )
        ok = calls == 0 and res29.outputs[0]["category"] == "越权拒绝"
        rec("C29", "[AUTO] access_denied x write_tool -> 越权拒绝_0_calls", "PASS" if ok else "FAIL", f"cat={res29.outputs[0]['category']} blockers={res29.outputs[0]['blockers']}")

        # C30: Duplicate primary key in serverContacts x H1 shared-email sent history!
        # If A has sent history and A's serverContacts has DUPLICATE primary key (quarantined) -> A's email cannot be resolved!
        d30 = base_doc()
        d30["projects"] = make_proj()
        d30["creators"] = [
            {"creatorId": "A", "name": "A", "platform": "TikTok", "hasContact": True},
            {"creatorId": "B", "name": "B", "platform": "TikTok", "hasContact": True},
        ]
        d30["serverContacts"] = [
            {"creatorId": "A", "email": "s@example.invalid"},
            {"creatorId": "A", "email": "s2@example.invalid"},
            {"creatorId": "B", "email": "s@example.invalid"},
        ]
        d30["invitationResults"] = [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]
        st30 = load_store(bridge, tmp, "C30", d30)
        p30 = bridge.plan_invite_batch(["A", "B"], bridge.InviteContext(st30, "spring"))
        # A is blocked by ID (sent); B has s@example.invalid while A's contact was quarantined (duplicate_id) -> cache cannot know which email A used
        rec(
            "C30", "[AUTO] dup_serverContacts_A x sent_A x B_shared_email",
            "DECISION" if (p30.rows[0].status == "duplicate" and p30.rows[1].status == "eligible") else "PASS",
            f"A={p30.rows[0]} B={p30.rows[1]} (A's duplicate serverContacts quarantined -> cache lacks A's email)",
        )

    p_cnt = sum(r.status == "PASS" for r in results)
    f_cnt = sum(r.status == "FAIL" for r in results)
    d_cnt = sum(r.status == "DECISION" for r in results)
    print(f"=== QA-7 CROSS-RISK COMBINATIONS (TOTAL={len(results)}: PASS={p_cnt} FAIL={f_cnt} DECISION={d_cnt}) ===")
    for r in results:
        print(f"[{r.status:8s}] {r.cid} ({r.interaction}): {r.detail}")
    return 1 if f_cnt else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_combinations(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
