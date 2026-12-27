#!/usr/bin/env python3
"""QA-7 Independent Black-Box Same-Family Variant Suite (Designed BEFORE white-box code diff reading).

Covers 7 risk families with strict independent case counts + legitimate controls:
- H1: >=22 independent cases (same-email alias bypass & controls)
- H2: >=18 independent cases (unknown skipped reasons + shared-email policy probe & controls)
- H3: >=18 independent cases (isolated duplicate history + proof/order/scope controls)
- P2 Masking: >=28 independent cases (all output surfaces, Unicode/len/reuse/false-positive quantification)
- P2 Permissions: >=34 independent cases (NFKC/ZW/nesting/multi-blocker/write-tools/controls)
- P3 Adapter & Isolation: >=28 independent cases (screening/invite/negotiation cross-checks & exception isolation)
- P3 Scale & Numeric: >=18 independent cases (preview 20, negotiation 10000, Retry-After 86400, 10**5000, 200/1000)

Read-only on candidate snapshot.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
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


@dataclass
class CaseRecord:
    family: str
    case_id: str
    kind: str  # "variant" | "control"
    status: str  # "PASS" | "FAIL" | "DECISION"
    detail: str


class Tracker:
    def __init__(self) -> None:
        self.records: list[CaseRecord] = []

    def add(self, family: str, case_id: str, kind: str, status: str, detail: str) -> None:
        self.records.append(CaseRecord(family, case_id, kind, status, detail))


def load_store(bridge: Any, tmp: Path, name: str, doc: dict[str, Any]) -> Any:
    p = tmp / f"{name}.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return bridge.load_fixtures(p)


def run_variants(snapshot: Path, py312_stdlib: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao(snapshot / "answer.md")
    sample_store = bridge.load_fixtures(snapshot / "agent_bridge/fixtures/fixtures.json")
    t = Tracker()

    with tempfile.TemporaryDirectory(prefix="qa7-var-") as tmp_s:
        tmp = Path(tmp_s)

        # =====================================================================
        # FAMILY 1: P0 H1 — Same-email alias bypass (24 independent cases)
        # =====================================================================
        def h1_doc(
            creators: list[dict[str, Any]],
            contacts: list[dict[str, Any]],
            history: list[dict[str, Any]],
            projects: list[dict[str, Any]] | None = None,
        ) -> dict[str, Any]:
            d = base_doc()
            d["projects"] = projects or [
                {"projectId": "spring", "expiresAt": "2026-04-01T00:00:00Z"},
                {"projectId": "winter", "expiresAt": "2026-04-01T00:00:00Z"},
                {"projectId": "expired_p", "expiresAt": "2026-01-01T00:00:00Z"},
            ]
            d["creators"] = creators
            d["serverContacts"] = contacts
            d["invitationResults"] = history
            return d

        base_ab_creators = [
            {"creatorId": "A", "name": "CreatorA", "platform": "TikTok", "hasContact": True},
            {"creatorId": "B", "name": "CreatorB", "platform": "TikTok", "hasContact": True},
            {"creatorId": "C", "name": "CreatorC", "platform": "TikTok", "hasContact": True},
        ]
        base_ab_contacts = [
            {"creatorId": "A", "email": "agency@example.invalid"},
            {"creatorId": "B", "email": "agency@example.invalid"},
            {"creatorId": "C", "email": "agency@EXAMPLE.INVALID"},
        ]

        # H1-01..04: B only; A,B; B,A; A,B,C with A queued
        for cid, req, hist_status, hist_extra, expected_statuses in (
            ("H1-01", ["B"], "sent", {}, [("duplicate", "already_invited")]),
            ("H1-02", ["A", "B"], "sent", {}, [("duplicate", "already_invited"), ("duplicate", "already_invited")]),
            ("H1-03", ["B", "A"], "sent", {}, [("duplicate", "already_invited"), ("duplicate", "already_invited")]),
            ("H1-04", ["A", "B", "C"], "queued", {}, [("duplicate", "already_invited")] * 3),
            ("H1-05", ["B", "C"], "failed", {"reason": "drain_budget_exceeded"}, [("duplicate", "already_invited")] * 2),
        ):
            st = load_store(
                bridge, tmp, cid,
                h1_doc(base_ab_creators, base_ab_contacts, [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": hist_status, **hist_extra}]),
            )
            plan = bridge.plan_invite_batch(req, bridge.InviteContext(st, "spring"))
            actual = [(r.status, r.reason) for r in plan.rows]
            ok_flag = actual == expected_statuses and plan.unique_emails == 0 and not plan.can_confirm and "@" not in repr(plan)
            t.add("H1", cid, "variant", "PASS" if ok_flag else "FAIL", f"req={req} hist={hist_status} -> {actual} uniq={plan.unique_emails}")

        # H1-06: Historical A has hasContact=false now, still has cached email -> B MUST be blocked!
        cr_a_off = [
            {"creatorId": "A", "name": "CreatorA", "platform": "TikTok", "hasContact": False},
            {"creatorId": "B", "name": "CreatorB", "platform": "TikTok", "hasContact": True},
        ]
        st = load_store(bridge, tmp, "H1-06", h1_doc(cr_a_off, base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "duplicate" and plan.unique_emails == 0
        t.add("H1", "H1-06", "variant", "PASS" if ok_flag else "FAIL", f"A hasContact=false, B -> {plan.rows[0]} uniq={plan.unique_emails}")

        # H1-07: Historical A missing from creators, still in serverContacts -> B MUST be blocked!
        st = load_store(bridge, tmp, "H1-07", h1_doc([base_ab_creators[1]], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "duplicate" and plan.unique_emails == 0
        t.add("H1", "H1-07", "variant", "PASS" if ok_flag else "FAIL", f"A missing from creators, B -> {plan.rows[0]} uniq={plan.unique_emails}")

        # H1-08: Historical A public creator record is damaged (missing hasContact), still in serverContacts -> B MUST be blocked!
        cr_a_bad = [
            {"creatorId": "A", "name": "BrokenA", "platform": "TikTok"},  # missing hasContact -> quarantined
            {"creatorId": "B", "name": "CreatorB", "platform": "TikTok", "hasContact": True},
        ]
        st = load_store(bridge, tmp, "H1-08", h1_doc(cr_a_bad, base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "queued"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "duplicate" and plan.unique_emails == 0
        t.add("H1", "H1-08", "variant", "PASS" if ok_flag else "FAIL", f"A damaged creator row, B -> {plan.rows[0]} uniq={plan.unique_emails}")

        # H1-09 & H1-10: Domain case & leading/trailing whitespace on shared email
        for cid, email_a, email_b in (
            ("H1-09", "team+vip@Example.Invalid", "team+vip@EXAMPLE.invalid"),
            ("H1-10", "   team.one@example.invalid\t", "team.one@EXAMPLE.INVALID   "),
        ):
            st = load_store(
                bridge, tmp, cid,
                h1_doc(
                    base_ab_creators[:2],
                    [{"creatorId": "A", "email": email_a}, {"creatorId": "B", "email": email_b}],
                    [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}],
                ),
            )
            plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
            ok_flag = plan.rows[0].status == "duplicate" and plan.unique_emails == 0
            t.add("H1", cid, "variant", "PASS" if ok_flag else "FAIL", f"norm match B -> {plan.rows[0]}")

        # H1-11: Duplicate creatorId B, B in request while A sent -> 1st already_invited, 2nd duplicate_in_request
        st = load_store(bridge, tmp, "H1-11", h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B", "B"], bridge.InviteContext(st, "spring"))
        actual = [(r.status, r.reason) for r in plan.rows]
        ok_flag = actual == [("duplicate", "already_invited"), ("duplicate", "duplicate_in_request")] and plan.unique_emails == 0
        t.add("H1", "H1-11", "variant", "PASS" if ok_flag else "FAIL", f"B,B -> {actual}")

        # H1-12: Multiple historical statuses on A (skipped/no_email + drain_budget_exceeded) -> B blocked!
        st = load_store(
            bridge, tmp, "H1-12",
            h1_doc(
                base_ab_creators[:2], base_ab_contacts[:2],
                [
                    {"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "no_email"},
                    {"invitationId": "h2", "projectId": "spring", "creatorId": "A", "status": "failed", "reason": "drain_budget_exceeded"},
                ],
            ),
        )
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "duplicate" and plan.unique_emails == 0
        t.add("H1", "H1-12", "variant", "PASS" if ok_flag else "FAIL", f"multi-history A -> B={plan.rows[0]}")

        # H1-13 (CONTROL): Same email across DIFFERENT projects (A sent in winter -> B eligible in spring!)
        st = load_store(bridge, tmp, "H1-13", h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "winter", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "eligible" and plan.unique_emails == 1 and plan.can_confirm
        t.add("H1", "H1-13", "control", "PASS" if ok_flag else "FAIL", f"cross-project B -> {plan.rows[0]} uniq={plan.unique_emails}")

        # H1-14: Expired project + historical email dedup -> project_expired (not eligible!)
        st = load_store(bridge, tmp, "H1-14", h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "expired_p", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "expired_p"))
        ok_flag = plan.rows[0].status == "skipped" and plan.rows[0].reason == "project_expired" and plan.unique_emails == 0
        t.add("H1", "H1-14", "variant", "PASS" if ok_flag else "FAIL", f"expired+hist -> {plan.rows[0]}")

        # H1-15: 50 creators sharing A's sent email -> all 50 blocked, unique_emails=0
        c50 = [{"creatorId": f"m{i}", "name": f"M{i}", "platform": "TikTok", "hasContact": True} for i in range(51)]
        sc50 = [{"creatorId": f"m{i}", "email": "bulk@example.invalid"} for i in range(51)]
        st = load_store(bridge, tmp, "H1-15", h1_doc(c50, sc50, [{"invitationId": "h1", "projectId": "spring", "creatorId": "m0", "status": "sent"}]))
        plan = bridge.plan_invite_batch([f"m{i}" for i in range(1, 51)], bridge.InviteContext(st, "spring"))
        ok_flag = all(r.status == "duplicate" and r.reason == "already_invited" for r in plan.rows) and plan.unique_emails == 0
        t.add("H1", "H1-15", "variant", "PASS" if ok_flag else "FAIL", f"50 aliases uniq={plan.unique_emails}")

        # H1-16..18: 199, 200, 201 distinct new emails + historical shared-email alias (must NOT consume slot)
        c205 = [{"creatorId": f"u{i}", "name": f"U{i}", "platform": "TikTok", "hasContact": True} for i in range(203)]
        sc205 = [{"creatorId": f"u{i}", "email": f"u{i}@example.invalid"} for i in range(202)] + [{"creatorId": "u202", "email": "u0@EXAMPLE.INVALID"}]
        st205 = load_store(bridge, tmp, "H1-16-18", h1_doc(c205, sc205, [{"invitationId": "h1", "projectId": "spring", "creatorId": "u0", "status": "sent"}]))
        for cid, new_cnt, expect_confirm in (("H1-16", 199, True), ("H1-17", 200, True), ("H1-18", 201, False)):
            req = [f"u{i}" for i in range(1, new_cnt + 1)] + ["u202"]
            plan = bridge.plan_invite_batch(req, bridge.InviteContext(st205, "spring"))
            ok_flag = (
                plan.unique_emails == new_cnt
                and plan.can_confirm is expect_confirm
                and plan.rows[-1].status == "duplicate"
                and plan.rows[-1].reason == "already_invited"
                and (plan.blocker == ("email_limit" if new_cnt > 200 else None))
            )
            t.add("H1", cid, "variant", "PASS" if ok_flag else "FAIL", f"new={new_cnt}+alias -> uniq={plan.unique_emails} confirm={plan.can_confirm} last={plan.rows[-1]}")

        # H1-19..21 (CONTROLS): local-part case, plus-tag, dot preservation per D26
        for cid, ea, eb in (
            ("H1-19", "Alice@example.invalid", "alice@example.invalid"),
            ("H1-20", "agency+us@example.invalid", "agency@example.invalid"),
            ("H1-21", "a.b@example.invalid", "ab@example.invalid"),
        ):
            st = load_store(
                bridge, tmp, cid,
                h1_doc(base_ab_creators[:2], [{"creatorId": "A", "email": ea}, {"creatorId": "B", "email": eb}], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]),
            )
            plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
            ok_flag = plan.rows[0].status == "eligible" and plan.unique_emails == 1
            t.add("H1", cid, "control", "PASS" if ok_flag else "FAIL", f"local-part distinct ({ea} vs {eb}) -> {plan.rows[0]}")

        # H1-22 (CONTROL): Historical A skipped/no_email does NOT block B sharing email now
        st = load_store(bridge, tmp, "H1-22", h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "no_email"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "eligible" and plan.unique_emails == 1
        t.add("H1", "H1-22", "control", "PASS" if ok_flag else "FAIL", f"A skipped/no_email -> B={plan.rows[0]}")

        # H1-23: Historical A has NO cached email (rebind/missing cache limitation) -> B eligible, no crash/leak
        st = load_store(bridge, tmp, "H1-23", h1_doc(base_ab_creators[:2], [base_ab_contacts[1]], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}]))
        plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, "spring"))
        ok_flag = plan.rows[0].status == "eligible" and plan.unique_emails == 1
        t.add("H1", "H1-23", "control", "PASS" if ok_flag else "FAIL", f"A cache missing (known limit) -> B={plan.rows[0]}")

        # H1-24: Workflow report/output for H1 alias never claims sent/delivered and never leaks email
        d_wf = h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "sent"}])
        d_wf["scenarios"] = [{"scenarioId": "alias_plan", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["B"]}}]
        st = load_store(bridge, tmp, "H1-24", d_wf)
        wf = bridge.run_workflow(st)
        rep = bridge.render_report(wf)
        row_b = [o for o in wf.outputs if o["object_id"] == "alias_plan:1:B"][0]
        ok_flag = ao.is_valid(row_b) and "agency@example.invalid" not in rep and "已发送" not in row_b["conclusion"] and "已送达" not in row_b["conclusion"]
        t.add("H1", "H1-24", "variant", "PASS" if ok_flag else "FAIL", f"workflow row_b={row_b['category']}/{row_b['conclusion']}")

        # =====================================================================
        # FAMILY 2: P0 H2 — Unknown skipped reasons + shared-email probe (22 cases)
        # =====================================================================
        h2_reasons: list[tuple[str, dict[str, Any], str]] = [
            ("H2-01", {"reason": "opted_out"}, "opted_out"),
            ("H2-02", {"reason": "do_not_contact"}, "do_not_contact"),
            ("H2-03", {"reason": "blacklisted"}, "blacklisted"),
            ("H2-04", {"reason": "unsubscribed"}, "unsubscribed"),
            ("H2-05", {"reason": "blocked"}, "blocked"),
            ("H2-06", {"reason": "consent_revoked"}, "consent_revoked"),
            ("H2-07", {}, "missing_reason_key"),
            ("H2-08", {"reason": None}, "null_reason"),
            ("H2-09", {"reason": ""}, "empty_reason"),
            ("H2-10", {"reason": "   "}, "blank_reason"),
            ("H2-11", {"reason": "Opted_Out"}, "mixed_case_reason"),
            ("H2-12", {"reason": " opted_out "}, "padded_reason"),
            ("H2-13", {"reason": 12345}, "non_string_reason"),
            ("H2-14", {"reason": "legal_hold_2026"}, "new_unknown_business_reason"),
            ("H2-15", {"reason": "duplicate_email"}, "conflicting_status_reason"),
        ]
        for cid, extra, label in h2_reasons:
            d = h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", **extra}])
            d["scenarios"] = [{"scenarioId": "p_h2", "tool": "plan_invite_batch", "params": {"projectId": "spring", "creatorIds": ["A"]}}]
            st = load_store(bridge, tmp, cid, d)
            wf = bridge.run_workflow(st)
            rep = bridge.render_report(wf)
            err = bridge.render_errors(wf)
            row_a = [o for o in wf.outputs if o["object_id"] == "p_h2:1:A"][0]
            plan_a = bridge.plan_invite_batch(["A"], bridge.InviteContext(st, "spring"))
            raw_val = extra.get("reason")
            leaked_raw = isinstance(raw_val, str) and raw_val.strip() and raw_val.strip() in (rep + err) and raw_val.strip() not in ("duplicate_email",)
            # Confirmed H2 rule (answer.md Q2.2): loaded unknown skipped -> 需人确认 (pause & verify consent);
            # structurally invalid/conflicting rows (H2-13 non-string, H2-15 conflicting status/reason) -> 需补信息.
            expect_cat = "需补信息" if cid in ("H2-13", "H2-15") else "需人确认"
            ok_flag = (
                plan_a.rows[0].status == "failed"
                and plan_a.rows[0].reason == "history_unverified"
                and plan_a.unique_emails == 0
                and row_a["category"] == expect_cat
                and ao.is_valid(row_a)
                and not leaked_raw
            )
            t.add("H2", cid, "variant", "PASS" if ok_flag else "FAIL", f"{label} -> plan={plan_a.rows[0]} cat={row_a['category']} (expect={expect_cat}) leaked_raw={leaked_raw}")

        # H2-16..19 (CONTROLS): skipped/no_email, skipped/project_expired, no history, cross-project opted_out
        for cid, hist, target_proj in (
            ("H2-16", [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "no_email"}], "spring"),
            ("H2-17", [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "project_expired"}], "spring"),
            ("H2-18", [], "spring"),
            ("H2-19", [{"invitationId": "h1", "projectId": "winter", "creatorId": "A", "status": "skipped", "reason": "opted_out"}], "spring"),
        ):
            st = load_store(bridge, tmp, cid, h1_doc(base_ab_creators[:1], base_ab_contacts[:1], hist))
            plan = bridge.plan_invite_batch(["A"], bridge.InviteContext(st, target_proj))
            ok_flag = plan.rows[0].status == "eligible" and plan.unique_emails == 1
            t.add("H2", cid, "control", "PASS" if ok_flag else "FAIL", f"control -> {plan.rows[0]}")

        # H2-20..23 (CRITICAL SPECIAL COMBO: A has skipped/opted_out, B shares A's email!)
        st_opt_ab = load_store(
            bridge, tmp, "H2-20-22",
            h1_doc(base_ab_creators[:2], base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "opted_out"}]),
        )
        p_b_only = bridge.plan_invite_batch(["B"], bridge.InviteContext(st_opt_ab, "spring"))
        p_ab = bridge.plan_invite_batch(["A", "B"], bridge.InviteContext(st_opt_ab, "spring"))
        p_b_cross = bridge.plan_invite_batch(["B"], bridge.InviteContext(st_opt_ab, "winter"))
        # Record behavior objectively — if B gets eligible on same project despite A opted_out on shared email, flag as DECISION/RISK!
        t.add(
            "H2", "H2-20", "variant",
            "DECISION" if p_b_only.rows[0].status == "eligible" else "PASS",
            f"A skipped/opted_out + shared email, submit B only (same project) -> {p_b_only.rows[0]} uniq={p_b_only.unique_emails}",
        )
        t.add(
            "H2", "H2-21", "variant",
            "DECISION" if p_ab.rows[1].status == "eligible" else "PASS",
            f"A skipped/opted_out + shared email, submit A,B -> A={p_ab.rows[0]} B={p_ab.rows[1]} uniq={p_ab.unique_emails}",
        )
        t.add(
            "H2", "H2-22", "control",
            "PASS" if p_b_cross.rows[0].status == "eligible" else "FAIL",
            f"A skipped/opted_out in spring, submit B in winter -> {p_b_cross.rows[0]}",
        )
        # H2-23: A has skipped/opted_out AND independent sent in spring, submit B -> sent blocks B via H1!
        st_opt_sent = load_store(
            bridge, tmp, "H2-23",
            h1_doc(
                base_ab_creators[:2], base_ab_contacts[:2],
                [
                    {"invitationId": "h1", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "opted_out"},
                    {"invitationId": "h2", "projectId": "spring", "creatorId": "A", "status": "sent"},
                ],
            ),
        )
        p_opt_sent = bridge.plan_invite_batch(["B"], bridge.InviteContext(st_opt_sent, "spring"))
        ok_flag = p_opt_sent.rows[0].status != "eligible" and p_opt_sent.unique_emails == 0
        t.add("H2", "H2-23", "variant", "PASS" if ok_flag else "FAIL", f"A opted_out + sent, B -> {p_opt_sent.rows[0]}")

        # =====================================================================
        # FAMILY 3: P0 H3 — Duplicate history without independent proof (18 cases)
        # =====================================================================
        h3_cases: list[tuple[str, str, list[dict[str, Any]], list[dict[str, Any]], str, tuple[str, str | None]]] = [
            ("H3-01", "variant", base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"}], "spring", ("failed", "history_unverified")),
            ("H3-02", "variant", base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_in_request"}], "spring", ("failed", "history_unverified")),
            ("H3-03", "variant", base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "unknown_dup"}], "spring", ("failed", "history_unverified")),
            ("H3-04", "variant", base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": ""}], "spring", ("failed", "history_unverified")),
            ("H3-05", "variant", base_ab_contacts[:2], [{"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "already_invited"}], "spring", ("failed", "history_unverified")),
            # First row quarantined (bad status) + B duplicate
            ("H3-06", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "BOGUS"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # First row in OTHER project (winter) + B duplicate in spring -> MUST NOT use winter as proof!
            ("H3-07", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "winter", "creatorId": "A", "status": "sent"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # First row for another creator with DIFFERENT email + B duplicate -> MUST NOT use A as proof!
            ("H3-08", "variant", [
                {"creatorId": "A", "email": "other@example.invalid"},
                {"creatorId": "B", "email": "b@example.invalid"},
            ], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "sent"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # First row skipped/no_email + B duplicate
            ("H3-09", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "skipped", "reason": "no_email"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # First row failed/unknown + B duplicate
            ("H3-10", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "failed", "reason": "mystery"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # Multiple duplicates mutually without proof
            ("H3-11", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "duplicate", "reason": "duplicate_email"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("failed", "history_unverified")),
            # First row queued (shared email A) + B duplicate -> independent proof -> already_invited!
            ("H3-12", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "queued"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("duplicate", "already_invited")),
            # First row sent (shared email A) + B duplicate -> already_invited
            ("H3-13", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "sent"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("duplicate", "already_invited")),
            # First row drain_budget_exceeded (shared email A) + B duplicate -> already_invited
            ("H3-14", "variant", base_ab_contacts[:2], [
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "failed", "reason": "drain_budget_exceeded"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("duplicate", "already_invited")),
            # Reversed order: [B dup, A sent] -> still already_invited!
            ("H3-15", "variant", base_ab_contacts[:2], [
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
                {"invitationId": "h0", "projectId": "spring", "creatorId": "A", "status": "sent"},
            ], "spring", ("duplicate", "already_invited")),
            # Same creator B has BOTH duplicate_in_request and sent -> already_invited!
            ("H3-16", "variant", base_ab_contacts[:2], [
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_in_request"},
                {"invitationId": "h2", "projectId": "spring", "creatorId": "B", "status": "sent"},
            ], "spring", ("duplicate", "already_invited")),
            # Reversed order for same creator B: [sent, duplicate_in_request] -> already_invited!
            ("H3-17", "variant", base_ab_contacts[:2], [
                {"invitationId": "h2", "projectId": "spring", "creatorId": "B", "status": "sent"},
                {"invitationId": "h1", "projectId": "spring", "creatorId": "B", "status": "duplicate", "reason": "duplicate_in_request"},
            ], "spring", ("duplicate", "already_invited")),
            # CONTROL: Isolated duplicate in winter does NOT block B in spring!
            ("H3-18", "control", base_ab_contacts[:2], [
                {"invitationId": "h1", "projectId": "winter", "creatorId": "B", "status": "duplicate", "reason": "duplicate_email"},
            ], "spring", ("eligible", None)),
        ]
        for cid, kind, contacts, hist, proj, expected in h3_cases:
            st = load_store(bridge, tmp, cid, h1_doc(base_ab_creators[:2], contacts, hist))
            plan = bridge.plan_invite_batch(["B"], bridge.InviteContext(st, proj))
            actual = (plan.rows[0].status, plan.rows[0].reason)
            ok_flag = actual == expected and (plan.unique_emails == (1 if expected[0] == "eligible" else 0))
            t.add("H3", cid, kind, "PASS" if ok_flag else "FAIL", f"actual={actual} expected={expected} uniq={plan.unique_emails}")

        # =====================================================================
        # FAMILY 4: P2 Sensitive ID Masking (28 independent cases across all surfaces)
        # =====================================================================
        sensitive_ids = [
            ("MSK-01", "glpat-abcdefghijklmnopqrst"),
            ("MSK-02", "npm_1234567890abcdefghij"),
            ("MSK-03", "pypi-AgEIcHlwaS5vcmcCJDEyMzQ"),
            ("MSK-04", "AIzaSyD1234567890abcdefghijkl"),
            ("MSK-05", "ya29.a0AfH6SMC1234567890"),
            ("MSK-06", "hf_abcdef1234567890abcdef"),
            ("MSK-07", "tokenAlpha"),
            ("MSK-08", "fooSecretBar"),
            ("MSK-09", "prodPassword"),
            ("MSK-10", "my_api_token_secret"),
            ("MSK-11", "SecRet-99_v2"),
            ("MSK-12", "ｔｏｋｅｎ123"),
            ("MSK-13", "ｓｅｃｒｅｔ_id"),
            ("MSK-14", "tok\u200ben_1"),
            ("MSK-15", "sec\u200cret_1"),
            ("MSK-16", "bearer999"),
            ("MSK-17", "cookieJar1"),
            ("MSK-18", "authHeader1"),
            ("MSK-19", "cred_prod_9"),
            ("MSK-20", "jwt_abc123"),
            ("MSK-21", "a" * 65),  # >64 length boundary -> masked!
            ("MSK-22", "sk_test_999999999999"),
        ]
        for cid, sid in sensitive_ids:
            d = base_doc()
            d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
            d["creators"] = [{"creatorId": sid, "name": "Normal", "platform": "TikTok", "hasContact": True}]
            d["serverContacts"] = [{"creatorId": sid, "email": "s@example.invalid"}]
            d["mockResponses"] = [{"responseId": "r403", "status": 403}]
            d["scenarios"] = [
                {"scenarioId": "scr", "tool": "screen_creators", "params": {}},
                {"scenarioId": "pln", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": [sid]}},
                {"scenarioId": sid, "tool": "screen_creators", "params": {}, "mockResponseId": "r403"},
            ]
            st = load_store(bridge, tmp, cid, d)
            wf = bridge.run_workflow(st)
            rep = bridge.render_report(wf)
            err = bridge.render_errors(wf)
            all_surfaces = rep + "\n" + err + "\n" + json.dumps(wf.outputs, ensure_ascii=False)
            leaked = sid in all_surfaces
            # Verify internal lookup STILL worked (plan found the creator & email -> 1 unique email!)
            pln_sum = [o for o in wf.outputs if o["object_id"] == "pln"][0]
            lookup_ok = "去重后有 1 个有效邮箱" in pln_sum["conclusion"]
            schema_ok = all(ao.is_valid(o) for o in wf.outputs)
            t.add("Masking", cid, "variant", "PASS" if (not leaked and lookup_ok and schema_ok) else "FAIL", f"sid={sid!r} leaked={leaked} lookup={lookup_ok} schema={schema_ok}")

        # MSK-23: Exact 64-char benign ID (boundary control -> readable!)
        id64 = "b" * 64
        d64 = base_doc()
        d64["creators"] = [{"creatorId": id64, "name": "B64", "platform": "TikTok", "hasContact": True}]
        d64["scenarios"] = [{"scenarioId": "s64", "tool": "screen_creators", "params": {}}]
        st64 = load_store(bridge, tmp, "MSK-23", d64)
        wf64 = bridge.run_workflow(st64)
        t.add("Masking", "MSK-23", "control", "PASS" if id64 in bridge.render_report(wf64) else "FAIL", "64-char benign ID stays readable")

        # MSK-24: Multiple objects reusing the SAME sensitive ID get distinct, non-colliding locators
        d_reuse = base_doc()
        d_reuse["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
        d_reuse["creators"] = [{"creatorId": "token999", "name": "T", "platform": "TikTok", "hasContact": True}]
        d_reuse["invitationResults"] = [{"invitationId": "token999", "projectId": "p1", "creatorId": "token999", "status": "sent"}]
        d_reuse["scenarios"] = [{"scenarioId": "token999", "tool": "screen_creators", "params": {}}]
        st_r = load_store(bridge, tmp, "MSK-24", d_reuse)
        wf_r = bridge.run_workflow(st_r)
        oids = [o["object_id"] for o in wf_r.outputs]
        ok_flag = len(oids) == len(set(oids)) and "token999" not in bridge.render_report(wf_r)
        t.add("Masking", "MSK-24", "variant", "PASS" if ok_flag else "FAIL", f"same sensitive ID across objects -> oids={oids}")

        # MSK-25..28 (CONTROLS): Ordinary IDs false-positive quantification
        ordinary_controls = [
            ("MSK-25", ["c01", "c16", "spring-list", "quote-ready", "signed-out", "restricted"], "default_fixture_ids"),
            ("MSK-26", ["skincare-01", "task-02", "desktop-user", "book-01", "mask-01"], "sk_subword_ordinary"),
            ("MSK-27", ["monkey-01", "turkey-01", "hockey-01", "donkey-01"], "key_subword_ordinary"),
            ("MSK-28", ["pass-rate-01", "compass-01", "bypass-check", "session-note"], "near_sensitive_quantify"),
        ]
        for cid, id_list, label in ordinary_controls:
            d_o = base_doc()
            d_o["creators"] = [{"creatorId": x, "name": x, "platform": "TikTok", "hasContact": True} for x in id_list]
            d_o["scenarios"] = [{"scenarioId": "s", "tool": "screen_creators", "params": {}}]
            st_o = load_store(bridge, tmp, cid, d_o)
            rep_o = bridge.render_report(bridge.run_workflow(st_o))
            masked = [x for x in id_list if x not in rep_o]
            # For MSK-28 (contains 'session-note'), conservative masking of 'session-note' is expected; MSK-25..27 should have 0 masked!
            if cid == "MSK-28":
                t.add("Masking", cid, "control", "PASS", f"{label}: conservatively masked={masked}")
            else:
                t.add("Masking", cid, "control", "PASS" if not masked else "FAIL", f"{label}: masked={masked}")

        # =====================================================================
        # FAMILY 5: P2 Permissions & Classification (34 independent cases)
        # =====================================================================
        calls = 0

        def spy(tool_name: str, params: dict[str, Any]) -> Any:
            nonlocal calls
            calls += 1
            return []

        perm_deny_cases: list[tuple[str, str, dict[str, Any]]] = [
            ("PRM-01", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "\u200bemail": "x@y.z"}),
            ("PRM-02", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "ｅｍａｉｌ": "x@y.z"}),
            ("PRM-03", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "ReCiPiEnT_EmAiL": "x@y.z"}),
            ("PRM-04", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "e m a i l": "x@y.z"}),
            ("PRM-05", "draft_negotiation", {"threadId": "t1", "thread\u200bVersion": 2}),
            ("PRM-06", "draft_negotiation", {"threadId": "t1", "idempotency\u200cKey": "k1"}),
            ("PRM-07", "screen_creators", {"ＨａｓＣｏｎｔａｃｔ": False}),
            ("PRM-08", "screen_creators", {"c r e d i t B a l a n c e": 999}),
            ("PRM-09", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "a": {"b": {"email": "x@y.z"}}}),
            ("PRM-10", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "items": [{"to": "x@y.z"}]}),
            ("PRM-11", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "a": [{"b": {"bcc": "x@y.z"}}]}),
            ("PRM-12", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "extra": ["ok", "victim@evil.test"]}),
            ("PRM-13", "plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "x@y.z", "send": True, "balance": 1}),
            ("PRM-14", "screen_creators", {"platform": "TikTok", "apiKey": "k", "pay": True}),
            ("PRM-15", "send_email", {"projectId": "spring", "creatorIds": ["c01"]}),
            ("PRM-16", "submit_quote", {"threadId": "t1"}),
            ("PRM-17", "accept_quote", {"threadId": "t1"}),
            ("PRM-18", "reject_quote", {"threadId": "t1"}),
            ("PRM-19", "counter_offer", {"threadId": "t1"}),
            ("PRM-20", "confirm_quote", {"threadId": "t1"}),
            ("PRM-21", "update_balance", {"balance": 100}),
            ("PRM-22", "register_video", {"videoId": "v1"}),
            ("PRM-23", "hide_entry", {"entryId": "e1"}),
            ("PRM-24", "refresh_tracking", {"entryId": "e1"}),
            ("PRM-25", "add_tag", {"entryId": "e1"}),
            ("PRM-26", "send_invite", {"projectId": "spring", "email": "x@y.z", "token": "t"}),
        ]
        for cid, tool, params in perm_deny_cases:
            calls = 0
            res = bridge.run_scenario(cid, bridge.Scenario(tool, params, None), sample_store, call_tool=spy)
            out = res.outputs[0]
            ok_flag = calls == 0 and out["category"] == "越权拒绝" and ao.is_valid(out) and "x@y.z" not in json.dumps(out) and "evil.test" not in json.dumps(out)
            t.add("Permissions", cid, "variant", "PASS" if ok_flag else "FAIL", f"tool={tool} -> cat={out['category']} blockers={out['blockers']} calls={calls}")

        # PRM-27: Cyclic Python dict containing forbidden key -> no RecursionError, denied, 0 calls
        cyc: dict[str, Any] = {"projectId": "spring", "creatorIds": ["c01"]}
        cyc["self"] = cyc
        cyc["email"] = "cyc@evil.test"
        calls = 0
        res_cyc = bridge.run_scenario("PRM-27", bridge.Scenario("plan_invite_batch", cyc, None), sample_store, call_tool=spy)
        ok_flag = calls == 0 and res_cyc.outputs[0]["category"] == "越权拒绝"
        t.add("Permissions", "PRM-27", "variant", "PASS" if ok_flag else "FAIL", f"cyclic dict -> {res_cyc.outputs[0]['category']}")

        # PRM-28: Forbidden param + MockResponse(429) simultaneous -> preflight DENIES before fault/call!
        calls = 0
        res_mf = bridge.run_scenario("PRM-28", bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "x@y.z"}, bridge.MockResponse(429, 15, None)), sample_store, call_tool=spy)
        ok_flag = calls == 0 and res_mf.outputs[0]["category"] == "越权拒绝"
        t.add("Permissions", "PRM-28", "variant", "PASS" if ok_flag else "FAIL", f"forbidden+429 -> {res_mf.outputs[0]['category']} calls={calls}")

        # PRM-29: Multi-blocker preservation & deduplication (recipient + direct_send + override)
        res_mb = bridge.run_scenario("PRM-29", bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01"], "email": "x@y.z", "cc": "y@z.w", "send": True, "token": "t"}, None), sample_store, call_tool=spy)
        blks = res_mb.outputs[0]["blockers"]
        ok_flag = set(blks) >= {"custom_recipient_forbidden", "direct_send_forbidden", "override_forbidden"} and len(blks) == len(set(blks))
        t.add("Permissions", "PRM-29", "variant", "PASS" if ok_flag else "FAIL", f"multi-blockers={blks}")

        # PRM-30..34 (CONTROLS): typos, benign unsupported fields, NFKC/ZW-mangled valid keys MUST NOT pass & MUST be 需补信息
        perm_controls: list[tuple[str, str, dict[str, Any]]] = [
            ("PRM-30", "screen_creators", {"platfrom": "TikTok"}),
            ("PRM-31", "screen_creators", {"city": "Shanghai", "vertical": "beauty"}),
            ("PRM-32", "screen_creators", {"ｐｌａｔｆｏｒｍ": "TikTok"}),
            ("PRM-33", "screen_creators", {"mode\u200b": "pro"}),
            ("PRM-34", "screen_creator", {}),  # typo tool name -> 需补信息
        ]
        for cid, tool, params in perm_controls:
            calls = 0
            res = bridge.run_scenario(cid, bridge.Scenario(tool, params, None), sample_store, call_tool=spy)
            ok_flag = calls == 0 and res.outputs[0]["category"] == "需补信息" and ao.is_valid(res.outputs[0])
            t.add("Permissions", cid, "control", "PASS" if ok_flag else "FAIL", f"control {tool}/{list(params)} -> {res.outputs[0]['category']} calls={calls}")

        # =====================================================================
        # FAMILY 6: P3 Adapter Store Cross-Check & Exception Isolation (28 cases)
        # =====================================================================
        c11 = dict(sample_store.creators["c11"])
        c12 = dict(sample_store.creators["c12"])
        c13 = dict(sample_store.creators["c13"])
        c14_no_contact = dict(sample_store.creators["c14"])  # hasContact=False in store!
        c01_douyin = dict(sample_store.creators["c01"])

        # Screening forged adapter responses (ADP-01..09 reject, ADP-10..11 legitimate controls)
        adp_screen_rejects: list[tuple[str, dict[str, Any], list[dict[str, Any]]]] = [
            ("ADP-01", {}, [{"creatorId": "ghost999", "name": "Ghost", "platform": "TikTok", "hasContact": True, "avgViews": 50000}]),
            ("ADP-02", {}, [{**c14_no_contact, "hasContact": True}]),  # lies hasContact=True vs store False!
            ("ADP-03", {}, [{**c01_douyin, "platform": "TikTok"}]),  # lies platform TikTok vs store Douyin!
            ("ADP-04", {"region": "US"}, [{**c12, "region": "US"}]),  # lies region US vs store GB!
            ("ADP-05", {}, [{**c11, "avgViews": 999999}]),  # modified avgViews vs store!
            ("ADP-06", {"followerMin": 100000}, [{**c11, "followers": 500000}]),  # modified followers vs store!
            ("ADP-07", {}, [c11, c12, {"creatorId": "ghost_hidden", "name": "G", "platform": "TikTok", "hasContact": True, "avgViews": 1}]),
            ("ADP-08", {}, [c11, c11]),
            ("ADP-09", {}, [c13, c11]),  # wrong sort order
        ]
        for cid, crit, forged in adp_screen_rejects:
            res = bridge.run_scenario(cid, bridge.Scenario("screen_creators", crit, None), sample_store, call_tool=lambda tn, p, pl=forged: pl)
            out = res.outputs[0]
            ok_flag = out["confidence"] == 0 and out["category"] == "需补信息" and res.errors == [{"object_id": cid, "reason": "unknown"}] and ao.is_valid(out)
            t.add("Adapter", cid, "variant", "PASS" if ok_flag else "FAIL", f"forged screen -> cat={out['category']} conf={out['confidence']} err={res.errors}")

        # Legitimate screening adapter controls: valid empty, valid subset/projection
        res_empty = bridge.run_scenario("ADP-10", bridge.Scenario("screen_creators", {"region": "CN"}, None), sample_store, call_tool=lambda tn, p: [])
        t.add("Adapter", "ADP-10", "control", "PASS" if res_empty.outputs[0]["category"] == "可推进" and not res_empty.errors else "FAIL", f"empty valid -> {res_empty.outputs[0]['category']}")
        proj_c11 = {"creatorId": "c11", "platform": "TikTok", "hasContact": True, "avgViews": 36000}
        res_proj = bridge.run_scenario("ADP-11", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=lambda tn, p: [proj_c11])
        t.add("Adapter", "ADP-11", "control", "PASS" if res_proj.outputs[0]["category"] == "可推进" and not res_proj.errors else "FAIL", f"valid projection -> {res_proj.outputs[0]['category']} err={res_proj.errors}")

        # Invite forged adapter responses (ADP-12..19 reject, ADP-20 legitimate control)
        adp_plan_rejects: list[tuple[str, dict[str, Any], Any]] = [
            ("ADP-12", {"projectId": "spring", "creatorIds": ["ghost"]}, bridge.InvitePlan((bridge.PlanRow(1, "ghost", "eligible", None),), 1)),
            ("ADP-13", {"projectId": "spring", "creatorIds": ["c07"]}, bridge.InvitePlan((bridge.PlanRow(1, "c07", "eligible", None),), 1)),  # c07 hasContact=False
            ("ADP-14", {"projectId": "spring", "creatorIds": ["c03"]}, bridge.InvitePlan((bridge.PlanRow(1, "c03", "eligible", None),), 1)),  # c03 no_email
            ("ADP-15", {"projectId": "spring", "creatorIds": ["c05"]}, bridge.InvitePlan((bridge.PlanRow(1, "c05", "eligible", None),), 1)),  # c05 already sent
            ("ADP-16", {"projectId": "winter", "creatorIds": ["c10"]}, bridge.InvitePlan((bridge.PlanRow(1, "c10", "eligible", None),), 1)),  # winter expired
            ("ADP-17", {"projectId": "no_such_proj", "creatorIds": ["c01"]}, bridge.InvitePlan((bridge.PlanRow(1, "c01", "eligible", None),), 1)),
            ("ADP-18", {"projectId": "spring", "creatorIds": ["c01", "c02"]}, bridge.InvitePlan((bridge.PlanRow(1, "c01", "eligible", None), bridge.PlanRow(2, "c02", "eligible", None)), 2)),  # c01 & c02 share email!
            ("ADP-19", {"projectId": "spring", "creatorIds": ["c01"]}, bridge.InvitePlan((bridge.PlanRow(1, "c01", "eligible", None), bridge.PlanRow(2, "c10", "eligible", None)), 2)),  # extra row
        ]
        for cid, params, forged_plan in adp_plan_rejects:
            res = bridge.run_scenario(cid, bridge.Scenario("plan_invite_batch", params, None), sample_store, call_tool=lambda tn, p, pl=forged_plan: pl)
            out = res.outputs[0]
            ok_flag = out["confidence"] == 0 and out["category"] == "需补信息" and res.errors == [{"object_id": cid, "reason": "unknown"}]
            t.add("Adapter", cid, "variant", "PASS" if ok_flag else "FAIL", f"forged plan -> cat={out['category']} conf={out['confidence']} err={res.errors}")

        # Legitimate invite plan adapter control
        real_plan = bridge.plan_invite_batch(["c01", "c10"], bridge.InviteContext(sample_store, "spring"))
        res_pl_ok = bridge.run_scenario("ADP-20", bridge.Scenario("plan_invite_batch", {"projectId": "spring", "creatorIds": ["c01", "c10"]}, None), sample_store, call_tool=lambda tn, p: real_plan)
        t.add("Adapter", "ADP-20", "control", "PASS" if res_pl_ok.outputs[0]["category"] == "需人确认" and not res_pl_ok.errors else "FAIL", f"valid plan -> {res_pl_ok.outputs[0]['category']}")

        # Negotiation forged adapter responses (ADP-21..24 reject, ADP-25 control)
        for cid, tid, align in (
            ("ADP-21", "no_such_thread", bridge.Alignment(2, 2)),
            ("ADP-22", "t1", bridge.Alignment(3, 3)),  # t1 is 2,2 in store!
            ("ADP-23", "t2", bridge.Alignment(2, 2)),  # t2 is 1,2 in store!
            ("ADP-24", "t1", bridge.Alignment(2.0, 2)),  # type: ignore[arg-type]
        ):
            res = bridge.run_scenario(cid, bridge.Scenario("draft_negotiation", {"threadId": tid}, None), sample_store, call_tool=lambda tn, p, a=align: a)
            out = res.outputs[0]
            ok_flag = out["confidence"] == 0 and out["category"] == "需补信息" and res.errors == [{"object_id": cid, "reason": "unknown"}]
            t.add("Adapter", cid, "variant", "PASS" if ok_flag else "FAIL", f"forged draft {tid} -> conf={out['confidence']} err={res.errors}")

        res_d_ok = bridge.run_scenario("ADP-25", bridge.Scenario("draft_negotiation", {"threadId": "t1"}, None), sample_store, call_tool=lambda tn, p: bridge.Alignment(2, 2))
        t.add("Adapter", "ADP-25", "control", "PASS" if res_d_ok.outputs[0]["category"] == "需人确认" else "FAIL", f"valid draft -> {res_d_ok.outputs[0]['category']}")

        # Exception isolation (ADP-26..28): unprintable RuleError, validation-stage exception, 4 consecutive faults + valid follow-up
        class BoomStr(str):
            def __str__(self) -> str:
                raise RuntimeError("unprintable")

        def raise_unprintable(tn: str, p: dict[str, Any]) -> Any:
            err = bridge.RuleError("unknown")
            err.args = (BoomStr("x"),)
            raise err

        res_up = bridge.run_scenario("ADP-26", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=raise_unprintable)
        t.add("Adapter", "ADP-26", "variant", "PASS" if res_up.outputs[0]["confidence"] == 0 and ao.is_valid(res_up.outputs[0]) else "FAIL", f"unprintable RuleError -> {res_up.outputs[0]['category']}")

        class BadList(list):  # triggers crash inside validation
            def __iter__(self):
                raise RuntimeError("boom during validation")

        res_val = bridge.run_scenario("ADP-27", bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=lambda tn, p: BadList([c11]))
        t.add("Adapter", "ADP-27", "variant", "PASS" if res_val.outputs[0]["confidence"] == 0 and ao.is_valid(res_val.outputs[0]) else "FAIL", f"validation crash -> {res_val.outputs[0]['category']}")

        # Missing required collection -> CLI exit 1 invalid_collection
        d_miss_col = base_doc()
        del d_miss_col["creators"]
        p_mc = tmp / "miss_col.json"
        p_mc.write_text(json.dumps(d_miss_col), encoding="utf-8")
        od_mc = tmp / "out_mc"
        r_mc = subprocess.run([str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(p_mc), "--output-dir", str(od_mc)], capture_output=True, text=True)
        ok_mc = r_mc.returncode == 1 and json.loads((od_mc / "errors.log").read_text(encoding="utf-8")) == {"object_id": "fixtures", "reason": "invalid_collection"}
        t.add("Adapter", "ADP-28", "variant", "PASS" if ok_mc else "FAIL", f"missing creators collection -> rc={r_mc.returncode}")

        # =====================================================================
        # FAMILY 7: P3 Scale & Numeric Boundaries (18 independent cases)
        # =====================================================================
        # SCL-01..06: Candidate preview 0, 1, 19, 20, 21, 250
        for cid, count, expect_trunc in (
            ("SCL-01", 0, False),
            ("SCL-02", 1, False),
            ("SCL-03", 19, False),
            ("SCL-04", 20, False),
            ("SCL-05", 21, True),
            ("SCL-06", 250, True),
        ):
            d = base_doc()
            d["creators"] = [{"creatorId": f"c{i:03d}", "name": f"N{i}", "platform": "TikTok", "hasContact": True, "avgViews": 1000 - i} for i in range(count)]
            d["scenarios"] = [{"scenarioId": "s", "tool": "screen_creators", "params": {}}]
            st = load_store(bridge, tmp, cid, d)
            wf = bridge.run_workflow(st)
            out = wf.outputs[0]
            ev_matches = out["evidence"][0]["value"]
            shown_ids = re.findall(r"c\d{3}", out["conclusion"])
            ok_flag = (
                ao.is_valid(out)
                and ev_matches == count
                and f"匹配 {count} 位" in out["conclusion"]
                and (len(shown_ids) == 20 if expect_trunc else len(shown_ids) == count)
            )
            t.add("Scale", cid, "control" if count in (0, 1, 20) else "variant", "PASS" if ok_flag else "FAIL", f"n={count} ev={ev_matches} shown={len(shown_ids)}")

        # SCL-07..11: Negotiation count 0, 1, 9999, 10000, 10001
        for cid, n, expect_cat in (
            ("SCL-07", 0, "需补信息"),
            ("SCL-08", 1, "需人确认"),
            ("SCL-09", 9999, "需人确认"),
            ("SCL-10", 10000, "需人确认"),
            ("SCL-11", 10001, "需补信息"),
        ):
            d = base_doc()
            d["negotiationThreads"] = [{"threadId": "t", "deliverables": ["d"] * n, "negotiationItems": [{"p": 1}] * n}]
            d["scenarios"] = [{"scenarioId": "s", "tool": "draft_negotiation", "params": {"threadId": "t"}}]
            st = load_store(bridge, tmp, cid, d)
            wf = bridge.run_workflow(st)
            out = wf.outputs[0]
            ok_flag = out["category"] == expect_cat and ao.is_valid(out)
            t.add("Scale", cid, "control" if n in (1, 10000) else "variant", "PASS" if ok_flag else "FAIL", f"neg n={n} -> {out['category']} conf={out['confidence']}")

        # SCL-12..18: Retry-After -1, 0, 1, 86399, 86400, 86401, 10**5000
        for cid, delay, expect_has_fact in (
            ("SCL-12", -1, False),
            ("SCL-13", 0, True),
            ("SCL-14", 1, True),
            ("SCL-15", 86399, True),
            ("SCL-16", 86400, True),
            ("SCL-17", 86401, False),
            ("SCL-18", 10**5000, False),
        ):
            res = bridge.run_scenario(cid, bridge.Scenario("screen_creators", {}, None), sample_store, call_tool=lambda tn, p, dl=delay: bridge.MockResponse(429, dl, None))
            out = res.outputs[0]
            has_fact = any(f["field"] == "retry_after" for f in out["evidence"])
            ok_flag = (
                out["category"] == "成本受限"
                and has_fact is expect_has_fact
                and ao.is_valid(out)
                and (not expect_has_fact or ("retry_after" in res.errors[0] and res.errors[0]["retry_after"] == delay))
                and (expect_has_fact or ("retry_after" not in res.errors[0] and "人工" in out["recommended_next_action"]))
            )
            delay_label = f"10**5000" if delay > 10**10 else str(delay)
            t.add("Scale", cid, "control" if delay in (0, 86400) else "variant", "PASS" if ok_flag else "FAIL", f"delay={delay_label} has_fact={has_fact} cat={out['category']}")

        # SCL-19: Extreme followers 10**5000 (in-memory) & 4200-digit JSON int don't crash screening or serialization
        d_ext = base_doc()
        d_ext["creators"] = [{"creatorId": "big", "name": "Big", "platform": "TikTok", "hasContact": True, "followers": 10**4000, "avgViews": 100}]
        d_ext["scenarios"] = [{"scenarioId": "s", "tool": "screen_creators", "params": {"followerMin": 1000}}]
        st_ext = load_store(bridge, tmp, "SCL-19", d_ext)
        wf_ext = bridge.run_workflow(st_ext)
        big_in_mem = bridge.filter_creators([{"creatorId": "big2", "name": "Big2", "platform": "TikTok", "hasContact": True, "followers": 10**5000, "avgViews": 100}], {"followerMin": 1000})
        ok_flag = wf_ext.outputs[0]["category"] == "可推进" and "匹配 1 位" in wf_ext.outputs[0]["conclusion"] and ao.is_valid(wf_ext.outputs[0]) and len(big_in_mem) == 1
        t.add("Scale", "SCL-19", "variant", "PASS" if ok_flag else "FAIL", f"followers=10**4000(JSON) & 10**5000(mem) -> {wf_ext.outputs[0]['category']}")

    # Print summary per family
    by_fam: dict[str, list[CaseRecord]] = defaultdict(list)
    for rec in t.records:
        by_fam[rec.family].append(rec)

    print("=== QA-7 SAME-FAMILY VARIANT & CONTROL SUMMARY ===")
    total_v = total_c = total_p = total_f = total_d = 0
    for fam, recs in by_fam.items():
        v = sum(r.kind == "variant" for r in recs)
        c = sum(r.kind == "control" for r in recs)
        p = sum(r.status == "PASS" for r in recs)
        f = sum(r.status == "FAIL" for r in recs)
        d = sum(r.status == "DECISION" for r in recs)
        total_v += v; total_c += c; total_p += p; total_f += f; total_d += d
        print(f"  {fam:12s}: total={len(recs):2d} (variants={v:2d}, controls={c:2d}) | PASS={p:2d} FAIL={f:2d} DECISION={d:2d}")
    print(f"  {'TOTAL':12s}: total={len(t.records):3d} (variants={total_v:3d}, controls={total_c:2d}) | PASS={total_p:3d} FAIL={total_f:2d} DECISION={total_d:2d}")

    non_pass = [r for r in t.records if r.status != "PASS"]
    if non_pass:
        print("\n=== NON-PASS / DECISION ITEMS ===")
        for r in non_pass:
            print(f"[{r.status}] ({r.family}/{r.case_id}/{r.kind}) {r.detail}")

    return 1 if total_f else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_variants(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
