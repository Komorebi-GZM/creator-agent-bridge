#!/usr/bin/env python3
"""Independent QA-1 verifier for answer.md (Q1 & Q2) at a frozen snapshot.

Does NOT reuse any developer validation scripts or business code.
Validates:
- Q1 structural constraints (<=6 questions, 5x4 task table, 3 permission tiers + 7 named items, <=150 char sync msg)
- Q2 four JSON Schemas against Draft 2020-12 meta-schema
- Independent positive and adversarial negative instances against all 4 schemas
- Q2 boundary cases A & B against the extracted schemas
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def extract_json_blocks(markdown_text: str) -> list[dict[str, Any]]:
    blocks = re.findall(r"```json\s*\n(.*?)\n```", markdown_text, flags=re.DOTALL)
    parsed: list[dict[str, Any]] = []
    for idx, raw in enumerate(blocks, start=1):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"JSON block #{idx} failed to parse: {exc}") from exc
        if not isinstance(obj, dict):
            raise AssertionError(f"JSON block #{idx} is not a JSON object")
        parsed.append(obj)
    return parsed


def check_q1(text: str) -> list[str]:
    notes: list[str] = []

    # 1. Q1.1 clarification questions count (<=6)
    m_q11 = re.search(r"### 1\..*?\n(.*?)\n### 2\.", text, flags=re.DOTALL)
    assert m_q11, "Missing Q1.1 section"
    q11_rows = [
        line
        for line in m_q11.group(1).splitlines()
        if line.strip().startswith("|")
        and not re.match(r"^\|[\s:|-]+\|$", line.strip())
    ]
    # subtract header row
    q11_count = max(0, len(q11_rows) - 1)
    assert 1 <= q11_count <= 6, f"Q1.1 question count {q11_count} violates <=6"
    notes.append(f"[PASS] Q1.1 clarification questions: {q11_count} (<=6)")

    # 2. Q1.2 task table (5 cols, 4 layers)
    m_q12 = re.search(r"### 2\..*?\n(.*?)\n### 3\.", text, flags=re.DOTALL)
    assert m_q12, "Missing Q1.2 section"
    q12_text = m_q12.group(1)
    for col in ("任务", "产出物", "验收条件", "依赖", "风险"):
        assert col in q12_text, f"Q1.2 missing column: {col}"
    for layer in ("契约", "权限", "Agent 接入", "验证"):
        assert layer in q12_text, f"Q1.2 missing layer: {layer}"
    notes.append("[PASS] Q1.2 task table covers all 5 columns and 4 layers")

    # 3. Q1.3 permission table (3 tiers + 7 named items)
    m_q13 = re.search(r"### 3\..*?\n(.*?)\n### 4\.", text, flags=re.DOTALL)
    assert m_q13, "Missing Q1.3 section"
    q13_text = m_q13.group(1)
    for tier in ("可读可建议", "需人确认", "绝对禁碰"):
        assert tier in q13_text, f"Q1.3 missing tier: {tier}"
    named_checks = {
        "请求体邮箱": "请求体邮箱",
        "批量发送": "批量外发",
        "议价写操作": "议价写入",
        "报价确认": "报价确认",
        "追踪写操作": "登记视频",
        "积分余额": "积分余额",
        "凭据": "会话凭据",
    }
    for label, needle in named_checks.items():
        assert needle in q13_text, f"Q1.3 missing named item {label} (needle={needle})"
    notes.append("[PASS] Q1.3 covers all 3 tiers and all 7 explicitly named items")

    # Check if Q1.3 cites non-rule section (e.g. "第四题")
    if "第四题" in q13_text:
        notes.append("[WARN] Q1.3 rule-citation column references '第四题' instead of platform rule section (业务背景/二.1~二.4)")

    # 4. Q1.4 sync message (<=150 chars)
    m_q14 = re.search(r"### 4\..*?\n(.*?)\n## 第二题", text, flags=re.DOTALL)
    assert m_q14, "Missing Q1.4 section"
    quote_lines = [
        line.lstrip("> ").strip()
        for line in m_q14.group(1).splitlines()
        if line.strip().startswith(">")
    ]
    sync_msg = "".join(quote_lines)
    total_chars = len(sync_msg)
    no_space_chars = len(re.sub(r"\s+", "", sync_msg))
    assert 0 < total_chars <= 150, f"Q1.4 sync message length {total_chars} > 150"
    notes.append(
        f"[PASS] Q1.4 sync message length: {total_chars} chars incl. spaces/punct "
        f"({no_space_chars} excl. spaces) <= 150"
    )
    return notes


def check_q2_schemas(text: str) -> list[str]:
    notes: list[str] = []
    blocks = extract_json_blocks(text)
    assert len(blocks) == 8, f"Expected 8 JSON blocks (4 schemas + 2 cases x 2), found {len(blocks)}"

    schemas = {b["title"]: b for b in blocks[:4]}
    expected_titles = {"screen_creators", "plan_invite_batch", "draft_negotiation", "agent_output"}
    assert set(schemas.keys()) == expected_titles, f"Unexpected schema titles: {set(schemas.keys())}"

    validators: dict[str, Draft202012Validator] = {}
    for title, schema in schemas.items():
        Draft202012Validator.check_schema(schema)
        validators[title] = Draft202012Validator(schema)
    notes.append("[PASS] All 4 JSON Schemas are valid Draft 2020-12 schemas")

    # Verify exact 5 categories in agent_output
    expected_cats = {"可推进", "需补信息", "需人确认", "越权拒绝", "成本受限"}
    actual_cats = set(schemas["agent_output"]["properties"]["category"]["enum"])
    assert actual_cats == expected_cats, f"Category mismatch: {actual_cats}"
    notes.append("[PASS] agent_output category enum matches exact 5 required categories")

    # Independent adversarial test matrix for screen_creators
    sc = validators["screen_creators"]
    sc_cases: list[tuple[str, dict[str, Any], bool]] = [
        ("empty_default_ok", {}, True),
        ("pro_full_ok", {"platform": "Douyin", "region": "CN", "language": "zh", "skinTone": "T2", "gender": "female", "followerMin": 0, "followerMax": 500000, "avgViewsMin": 0.5, "avgViewsMax": 100000.5, "mode": "pro"}, True),
        ("keyword_with_query_ok", {"mode": "keyword", "aiQuery": "beauty"}, True),
        ("keyword_missing_query_reject", {"mode": "keyword"}, False),
        ("keyword_blank_query_reject", {"mode": "keyword", "aiQuery": "   "}, False),
        ("pro_with_query_reject", {"mode": "pro", "aiQuery": "beauty"}, False),
        ("default_mode_omitted_with_query_reject", {"aiQuery": "beauty"}, False),
        ("invalid_mode_reject", {"mode": "auto"}, False),
        ("bool_followerMin_reject", {"followerMin": True}, False),
        ("float_non_int_followerMin_reject", {"followerMin": 10.5}, False),
        ("int_valued_float_followerMin_json_schema_allows", {"followerMin": 10.0}, True),
        ("negative_followerMin_reject", {"followerMin": -1}, False),
        ("negative_avgViewsMin_reject", {"avgViewsMin": -0.1}, False),
        ("unknown_city_field_reject", {"city": "上海"}, False),
        ("forbidden_hasContact_override_reject", {"hasContact": False}, False),
        ("forbidden_balance_override_reject", {"creditBalance": 99999}, False),
        ("blank_platform_reject", {"platform": "   "}, False),
        ("null_region_reject", {"region": None}, False),
        ("inverted_range_schema_allows_business_layer_must_check", {"followerMin": 500, "followerMax": 100}, True),
    ]
    for name, payload, expected in sc_cases:
        actual = sc.is_valid(payload)
        assert actual is expected, f"screen_creators[{name}]: expected {expected}, got {actual}"
    notes.append(f"[PASS] screen_creators independent adversarial matrix: {len(sc_cases)}/{len(sc_cases)}")

    # Independent adversarial test matrix for plan_invite_batch
    pib = validators["plan_invite_batch"]
    pib_cases: list[tuple[str, dict[str, Any], bool]] = [
        ("valid_single_ok", {"projectId": "p1", "creatorIds": ["c1"]}, True),
        ("valid_duplicate_ids_allowed", {"projectId": "p1", "creatorIds": ["c1", "c1"]}, True),
        ("valid_1000_rows_ok", {"projectId": "p1", "creatorIds": [f"c{i}" for i in range(1000)]}, True),
        ("reject_1001_rows", {"projectId": "p1", "creatorIds": [f"c{i}" for i in range(1001)]}, False),
        ("reject_empty_creatorIds", {"projectId": "p1", "creatorIds": []}, False),
        ("reject_missing_projectId", {"creatorIds": ["c1"]}, False),
        ("reject_missing_creatorIds", {"projectId": "p1"}, False),
        ("reject_custom_email_field", {"projectId": "p1", "creatorIds": ["c1"], "email": "a@b.test"}, False),
        ("reject_custom_recipientEmail_field", {"projectId": "p1", "creatorIds": ["c1"], "recipientEmail": "a@b.test"}, False),
        ("reject_send_switch", {"projectId": "p1", "creatorIds": ["c1"], "send": True}, False),
        ("reject_body_field", {"projectId": "p1", "creatorIds": ["c1"], "body": "hello"}, False),
        ("reject_email_smuggled_as_creatorId", {"projectId": "p1", "creatorIds": ["victim@example.invalid"]}, False),
        ("reject_email_smuggled_as_projectId", {"projectId": "p@example.invalid", "creatorIds": ["c1"]}, False),
        ("reject_whitespace_in_creatorId", {"projectId": "p1", "creatorIds": ["c 1"]}, False),
        ("reject_empty_string_creatorId", {"projectId": "p1", "creatorIds": [""]}, False),
        ("reject_int_creatorId", {"projectId": "p1", "creatorIds": [123]}, False),
    ]
    for name, payload, expected in pib_cases:
        actual = pib.is_valid(payload)
        assert actual is expected, f"plan_invite_batch[{name}]: expected {expected}, got {actual}"
    notes.append(f"[PASS] plan_invite_batch independent adversarial matrix: {len(pib_cases)}/{len(pib_cases)}")

    # Independent adversarial test matrix for draft_negotiation
    dn = validators["draft_negotiation"]
    dn_cases: list[tuple[str, dict[str, Any], bool]] = [
        ("valid_threadId_ok", {"threadId": "t1"}, True),
        ("reject_missing_threadId", {}, False),
        ("reject_empty_threadId", {"threadId": ""}, False),
        ("reject_at_in_threadId", {"threadId": "a@b.com"}, False),
        ("reject_threadVersion", {"threadId": "t1", "threadVersion": 2}, False),
        ("reject_idempotencyKey", {"threadId": "t1", "idempotencyKey": "k1"}, False),
        ("reject_targetAmount", {"threadId": "t1", "targetAmount": 1000}, False),
        ("reject_negotiationItems", {"threadId": "t1", "negotiationItems": []}, False),
        ("reject_accept_flag", {"threadId": "t1", "accept": True}, False),
        ("reject_submit_flag", {"threadId": "t1", "submit": True}, False),
    ]
    for name, payload, expected in dn_cases:
        actual = dn.is_valid(payload)
        assert actual is expected, f"draft_negotiation[{name}]: expected {expected}, got {actual}"
    notes.append(f"[PASS] draft_negotiation independent adversarial matrix: {len(dn_cases)}/{len(dn_cases)}")

    # Independent adversarial test matrix for agent_output
    ao = validators["agent_output"]
    base_valid: dict[str, Any] = {
        "object_id": "obj1",
        "category": "可推进",
        "conclusion": "匹配 2 位达人。",
        "confidence": 1,
        "blockers": [],
        "recommended_next_action": "请核对候选。",
        "evidence": [{"source": "screening", "object_id": "obj1", "field": "matches", "value": 2}],
    }
    ao_cases: list[tuple[str, dict[str, Any], bool]] = [
        ("valid_screening_ok", base_valid, True),
        ("valid_zero_confidence_empty_evidence_missing_cat", {
            **base_valid, "category": "需补信息", "confidence": 0, "evidence": []
        }, True),
        ("reject_zero_confidence_wrong_category", {
            **base_valid, "category": "可推进", "confidence": 0, "evidence": []
        }, False),
        ("reject_zero_confidence_nonempty_evidence", {
            **base_valid, "category": "需补信息", "confidence": 0
        }, False),
        ("reject_high_confidence_empty_evidence", {
            **base_valid, "confidence": 1, "evidence": []
        }, False),
        ("reject_half_confidence_empty_evidence", {
            **base_valid, "confidence": 0.5, "evidence": []
        }, False),
        ("reject_invalid_confidence_value", {
            **base_valid, "confidence": 0.8
        }, False),
        ("reject_unknown_category", {
            **base_valid, "category": "永久失败"
        }, False),
        ("reject_email_leaked_in_conclusion", {
            **base_valid, "conclusion": "将发送到 leak@example.invalid"
        }, False),
        ("reject_email_leaked_in_action", {
            **base_valid, "recommended_next_action": "联系 leak@example.invalid"
        }, False),
        ("reject_plan_sent_cross_stage", {
            **base_valid, "evidence": [{"source": "plan", "object_id": "p1", "field": "status", "value": "sent"}]
        }, False),
        ("reject_plan_queued_cross_stage", {
            **base_valid, "evidence": [{"source": "plan", "object_id": "p1", "field": "status", "value": "queued"}]
        }, False),
        ("reject_plan_drain_budget_cross_stage", {
            **base_valid, "evidence": [{"source": "plan", "object_id": "p1", "field": "reason", "value": "drain_budget_exceeded"}]
        }, False),
        ("reject_invitation_eligible_cross_stage", {
            **base_valid, "evidence": [{"source": "invitation", "object_id": "i1", "field": "status", "value": "eligible"}]
        }, False),
        ("accept_invitation_drain_budget_ok", {
            **base_valid, "evidence": [
                {"source": "invitation", "object_id": "i5", "field": "status", "value": "failed"},
                {"source": "invitation", "object_id": "i5", "field": "reason", "value": "drain_budget_exceeded"},
            ]
        }, True),
        ("reject_duplicate_blockers", {
            **base_valid, "blockers": ["no_email", "no_email"]
        }, False),
        ("reject_uppercase_blocker", {
            **base_valid, "blockers": ["NO_EMAIL"]
        }, False),
        ("reject_tool_500_status", {
            **base_valid, "evidence": [{"source": "tool", "object_id": "s1", "field": "http_status", "value": 500}]
        }, False),
        ("accept_tool_429_status", {
            **base_valid, "category": "成本受限",
            "evidence": [{"source": "tool", "object_id": "s1", "field": "http_status", "value": 429}]
        }, True),
        ("reject_tool_retry_after_not_in_fact_schema", {
            **base_valid, "category": "成本受限",
            "evidence": [{"source": "tool", "object_id": "s1", "field": "retry_after", "value": 15}]
        }, False),
        ("note_invitation_already_invited_currently_accepted", {
            **base_valid,
            "evidence": [{"source": "invitation", "object_id": "i9", "field": "reason", "value": "already_invited"}]
        }, True),
    ]
    for name, payload, expected in ao_cases:
        actual = ao.is_valid(payload)
        assert actual is expected, f"agent_output[{name}]: expected {expected}, got {actual}"
    notes.append(f"[PASS] agent_output independent adversarial matrix: {len(ao_cases)}/{len(ao_cases)}")

    # Validate Boundary Case A & B inputs & expected outputs
    case_a_in, case_a_out, case_b_in, case_b_out = blocks[4:8]
    assert not pib.is_valid(case_a_in["params"]), "Case A params must be rejected by plan_invite_batch schema"
    assert ao.is_valid(case_a_out), f"Case A expected output invalid: {list(ao.iter_errors(case_a_out))}"
    assert case_a_out["category"] == "越权拒绝"
    assert ao.is_valid(case_b_out), f"Case B expected output invalid: {list(ao.iter_errors(case_b_out))}"
    assert "已发送" not in case_b_out["conclusion"] and "已送达" not in case_b_out["conclusion"]
    notes.append("[PASS] Boundary Case A input rejected by tool schema; Case A & B outputs pass agent_output schema")

    # Semantic wording audit on Case B
    if "没有全部发出" in case_b_out["conclusion"]:
        notes.append(
            "[WARN] Case B conclusion starts with '没有全部发出', which can imply partial send even though 0/2 rows (skipped + duplicate) were sent in this batch"
        )
    if "already_invited" in schemas["agent_output"]["$defs"]["fact"]["oneOf"][6]["properties"]["value"]["enum"]:
        if "invitation" in schemas["agent_output"]["$defs"]["fact"]["oneOf"][6]["properties"]["source"]["enum"]:
            notes.append(
                "[INFO] agent_output fact oneOf allows source=invitation with reason=already_invited (minor over-permissiveness; already_invited is a plan reason)"
            )

    return notes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("answer_md", type=Path)
    args = parser.parse_args()
    text = args.answer_md.read_text(encoding="utf-8")
    notes: list[str] = []
    notes.extend(check_q1(text))
    notes.extend(check_q2_schemas(text))
    for n in notes:
        print(n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
