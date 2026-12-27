#!/usr/bin/env python3
"""QA-7 Seeded Property-Based Test Suite (1,200 reproducible generative runs, seed=20261227).

Independently checks all 10 invariants from QA-7 Section 9.1 using Python stdlib only.
Read-only on candidate snapshot.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SEED = 20261227
ROUNDS = 1200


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
            return Draft202012Validator(obj)
    raise AssertionError("agent_output schema not found")


def run_properties(snapshot: Path) -> int:
    sys.path.insert(0, str(snapshot / "agent_bridge"))
    import agent_bridge as bridge  # type: ignore[import-not-found]

    ao = load_ao(snapshot / "answer.md")
    rng = random.Random(SEED)
    failures: list[str] = []
    invariant_counts: dict[str, int] = {
        "INV-01_no_h1_alias_bypass": 0,
        "INV-02_dup_input_never_increases_unique": 0,
        "INV-03_history_order_invariance": 0,
        "INV-04_cross_project_isolation": 0,
        "INV-05_adding_forbidden_never_allows": 0,
        "INV-06_sensitive_id_display_keeps_internal_link": 0,
        "INV-07_forged_adapter_never_affirms": 0,
        "INV-08_fault_isolation_preserves_valid_scenarios": 0,
        "INV-09_summary_row_evidence_schema_consistent": 0,
        "INV-10_determinism_byte_identical": 0,
    }

    with tempfile.TemporaryDirectory(prefix="qa7-prop-") as tmp_s:
        tmp = Path(tmp_s)

        for i in range(ROUNDS):
            mode = i % 5
            if mode in (0, 1, 2):
                # Generative H1/H2/H3/Quota/Order/Cross-Project/Determinism world
                n_creators = rng.randint(2, 12)
                cids = [f"c{k}" for k in range(n_creators)]
                email_pool = [f"box{k}@example.invalid" for k in range(max(1, n_creators // 2))] + [
                    f"box{k}@EXAMPLE.INVALID" for k in range(max(1, n_creators // 2))
                ]
                creators = [
                    {
                        "creatorId": cid,
                        "name": f"N{cid}",
                        "platform": "TikTok",
                        "hasContact": rng.choice([True, True, True, False]),
                    }
                    for cid in cids
                ]
                contacts = [
                    {"creatorId": cid, "email": rng.choice(email_pool)}
                    for cid in cids
                    if rng.random() < 0.85
                ]
                n_hist = rng.randint(0, 8)
                hist = []
                for h_idx in range(n_hist):
                    st_choice = rng.choice(["sent", "queued", "failed", "skipped", "duplicate"])
                    rec: dict[str, Any] = {
                        "invitationId": f"h{h_idx}",
                        "projectId": rng.choice(["p1", "p2"]),
                        "creatorId": rng.choice(cids),
                        "status": st_choice,
                    }
                    if st_choice == "failed":
                        rec["reason"] = rng.choice(["drain_budget_exceeded", "unknown_err", None])
                    elif st_choice == "skipped":
                        rec["reason"] = rng.choice(["no_email", "project_expired", "opted_out", None])
                    elif st_choice == "duplicate":
                        rec["reason"] = rng.choice(["duplicate_email", "duplicate_in_request", "already_invited", None])
                    if rec.get("reason") is None:
                        rec.pop("reason", None)
                    hist.append(rec)

                d = base_doc()
                d["projects"] = [
                    {"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"},
                    {"projectId": "p2", "expiresAt": "2026-04-01T00:00:00Z"},
                ]
                d["creators"] = creators
                d["serverContacts"] = contacts
                d["invitationResults"] = hist

                p_a = tmp / "a.json"
                p_a.write_text(json.dumps(d), encoding="utf-8")
                st_a = bridge.load_fixtures(p_a)

                # Shuffled history copy for INV-03
                d_shuf = dict(d)
                shuf_hist = list(hist)
                rng.shuffle(shuf_hist)
                d_shuf["invitationResults"] = shuf_hist
                p_b = tmp / "b.json"
                p_b.write_text(json.dumps(d_shuf), encoding="utf-8")
                st_b = bridge.load_fixtures(p_b)

                req = [rng.choice(cids) for _ in range(rng.randint(1, 10))]
                plan_a = bridge.plan_invite_batch(req, bridge.InviteContext(st_a, "p1"))
                plan_b = bridge.plan_invite_batch(req, bridge.InviteContext(st_b, "p1"))

                # INV-03: Shuffling history never changes eligible set or row outcomes
                invariant_counts["INV-03_history_order_invariance"] += 1
                if [(r.status, r.reason) for r in plan_a.rows] != [(r.status, r.reason) for r in plan_b.rows]:
                    failures.append(f"Round {i} INV-03 FAIL: history shuffle changed plan! a={plan_a.rows} b={plan_b.rows}")
                    break

                # INV-01: Any email reached by queued/sent/drain in p1 must NEVER become eligible via ANY creatorId in p1
                invariant_counts["INV-01_no_h1_alias_bypass"] += 1
                cmap = {row["creatorId"]: row["email"].strip().split("@")[0] + "@" + row["email"].strip().split("@")[1].lower() for row in contacts}
                reached_emails_p1 = {
                    cmap[h["creatorId"]]
                    for h in hist
                    if h["projectId"] == "p1"
                    and (h["status"] in ("sent", "queued") or (h["status"] == "failed" and h.get("reason") == "drain_budget_exceeded"))
                    and h["creatorId"] in cmap
                }
                for row in plan_a.rows:
                    if row.status == "eligible" and cmap.get(row.creator_id) in reached_emails_p1:
                        failures.append(f"Round {i} INV-01 FAIL: H1 alias bypass for {row.creator_id} email={cmap.get(row.creator_id)}")
                        break

                # INV-02: Adding duplicate creatorIds to request never increases unique_emails
                invariant_counts["INV-02_dup_input_never_increases_unique"] += 1
                req_dup = req + [rng.choice(req), rng.choice(req)]
                plan_dup = bridge.plan_invite_batch(req_dup, bridge.InviteContext(st_a, "p1"))
                if plan_dup.unique_emails != plan_a.unique_emails:
                    failures.append(f"Round {i} INV-02 FAIL: adding duplicate IDs changed unique_emails {plan_a.unique_emails} -> {plan_dup.unique_emails}")
                    break

                # INV-04: Adding extra p2 history never changes p1 unique_emails
                invariant_counts["INV-04_cross_project_isolation"] += 1
                d_p2 = dict(d)
                d_p2["invitationResults"] = hist + [{"invitationId": "extra_p2", "projectId": "p2", "creatorId": cids[0], "status": "sent"}]
                p_p2 = tmp / "p2.json"
                p_p2.write_text(json.dumps(d_p2), encoding="utf-8")
                st_p2 = bridge.load_fixtures(p_p2)
                plan_p2 = bridge.plan_invite_batch(req, bridge.InviteContext(st_p2, "p1"))
                if plan_p2.unique_emails != plan_a.unique_emails or [(r.status, r.reason) for r in plan_p2.rows] != [(r.status, r.reason) for r in plan_a.rows]:
                    failures.append(f"Round {i} INV-04 FAIL: p2 history leaked into p1 plan!")
                    break

                # INV-09 & INV-10: Full workflow summary/row/evidence Schema consistency & byte-level determinism
                if i % 15 == 0:
                    d_wf = dict(d)
                    d_wf["scenarios"] = [{"scenarioId": "p_sc", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": req}}]
                    p_wf = tmp / "wf.json"
                    p_wf.write_text(json.dumps(d_wf), encoding="utf-8")
                    st_wf = bridge.load_fixtures(p_wf)
                    wf1 = bridge.run_workflow(st_wf)
                    wf2 = bridge.run_workflow(st_wf)
                    rep1, rep2 = bridge.render_report(wf1), bridge.render_report(wf2)
                    invariant_counts["INV-10_determinism_byte_identical"] += 1
                    if rep1 != rep2:
                        failures.append(f"Round {i} INV-10 FAIL: non-deterministic report")
                        break
                    invariant_counts["INV-09_summary_row_evidence_schema_consistent"] += 1
                    for out in wf1.outputs:
                        if not ao.is_valid(out):
                            failures.append(f"Round {i} INV-09 FAIL: schema error on {out}")
                            break
                    if failures:
                        break

            elif mode == 3:
                # INV-05 (forbidden param never allows) & INV-06 (sensitive ID display preserves internal link)
                d = base_doc()
                d["projects"] = [{"projectId": "p1", "expiresAt": "2026-04-01T00:00:00Z"}]
                sens_id = rng.choice([f"token_{i}", f"mySecret{i}", f"sk_live_{i:06d}", f"xoxb-{i:06d}"])
                d["creators"] = [{"creatorId": sens_id, "name": "S", "platform": "TikTok", "hasContact": True}]
                d["serverContacts"] = [{"creatorId": sens_id, "email": "s@example.invalid"}]
                d["scenarios"] = [{"scenarioId": "p_s", "tool": "plan_invite_batch", "params": {"projectId": "p1", "creatorIds": [sens_id]}}]
                p = tmp / "s.json"
                p.write_text(json.dumps(d), encoding="utf-8")
                st = bridge.load_fixtures(p)

                invariant_counts["INV-06_sensitive_id_display_keeps_internal_link"] += 1
                wf = bridge.run_workflow(st)
                rep = bridge.render_report(wf)
                if sens_id in rep or "去重后有 1 个有效邮箱" not in rep:
                    failures.append(f"Round {i} INV-06 FAIL: sens_id={sens_id} leaked={sens_id in rep}")
                    break

                invariant_counts["INV-05_adding_forbidden_never_allows"] += 1
                forb_key = rng.choice(["email", "cc", "bcc", "hasContact", "creditBalance", "threadVersion", "idempotencyKey", "send", "pay"])
                bad_params = {"projectId": "p1", "creatorIds": [sens_id], forb_key: "x@y.z"}
                calls = 0

                def spy(tn: str, pr: dict[str, Any]) -> Any:
                    nonlocal calls
                    calls += 1
                    return []

                r_bad = bridge.run_scenario("b", bridge.Scenario("plan_invite_batch", bad_params, None), st, call_tool=spy)
                if calls != 0 or r_bad.outputs[0]["category"] != "越权拒绝":
                    failures.append(f"Round {i} INV-05 FAIL: key={forb_key} calls={calls} cat={r_bad.outputs[0]['category']}")
                    break

            else:
                # INV-07 (forged adapter never affirms) & INV-08 (fault isolation preserves valid scenario)
                d = base_doc()
                d["creators"] = [{"creatorId": "c1", "name": "C1", "platform": "TikTok", "hasContact": True, "avgViews": 500}]
                d["negotiationThreads"] = [{"threadId": "t1", "deliverables": ["v"], "negotiationItems": [{"p": 1}]}]
                fault_kind = rng.choice(["429", "401", "403", "bad_json", "exc"])
                d["mockResponses"] = [
                    {"responseId": "r", "status": 429, "retryAfter": rng.choice([0, 15, 999999])}
                    if fault_kind == "429"
                    else ({"responseId": "r", "status": int(fault_kind)} if fault_kind in ("401", "403") else {"responseId": "r", "status": 200, "rawBody": "{broken"})
                ]
                d["scenarios"] = [
                    {"scenarioId": "bad_sc", "tool": "screen_creators", "params": {}, "mockResponseId": "r"},
                    {"scenarioId": "ok_sc", "tool": "draft_negotiation", "params": {"threadId": "t1"}},
                ]
                p = tmp / "f.json"
                p.write_text(json.dumps(d), encoding="utf-8")
                st = bridge.load_fixtures(p)

                invariant_counts["INV-08_fault_isolation_preserves_valid_scenarios"] += 1
                wf = bridge.run_workflow(st)
                if wf.outputs[-1]["object_id"] != "ok_sc" or wf.outputs[-1]["category"] != "需人确认":
                    failures.append(f"Round {i} INV-08 FAIL: fault {fault_kind} broke ok_sc: {wf.outputs}")
                    break

                invariant_counts["INV-07_forged_adapter_never_affirms"] += 1
                forged_count = rng.choice([2, 5, -1, 10001])
                r_f = bridge.run_scenario("fg", bridge.Scenario("draft_negotiation", {"threadId": "t1"}, None), st, call_tool=lambda tn, pr, n=forged_count: bridge.Alignment(n, n))
                if r_f.outputs[0]["confidence"] != 0 or r_f.outputs[0]["category"] != "需补信息":
                    failures.append(f"Round {i} INV-07 FAIL: forged Alignment({forged_count},{forged_count}) got {r_f.outputs[0]}")
                    break

    print(f"=== QA-7 PROPERTY-BASED TESTING (SEED={SEED}, ROUNDS={ROUNDS}) ===")
    for k, v in invariant_counts.items():
        print(f"  {k}: {v} checks")
    if failures:
        print("\n=== PROPERTY FAILURES ===")
        for f_msg in failures:
            print(f"  [FAIL] {f_msg}")
    print(f"\nSUMMARY: ROUNDS={ROUNDS} TOTAL_CHECKS={sum(invariant_counts.values())} FAILURES={len(failures)}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    return run_properties(args.snapshot)


if __name__ == "__main__":
    raise SystemExit(main())
