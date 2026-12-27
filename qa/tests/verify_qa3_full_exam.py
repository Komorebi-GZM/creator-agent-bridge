#!/usr/bin/env python3
"""Independent QA-3 full-exam & cross-artifact consistency verifier.

Operates read-only on an unpacked QA-3 snapshot directory.
Checks:
- Relative markdown link targets inside answer.md and agent_bridge/README.md
- Q4 mandatory coverage & one-page density metrics
- Bonus mandatory 4 dimensions & one-page density metrics
- Independent re-verification of all 5 Q4 self-check claims + truncated-input recovery
- Cross-file consistency across answer.md, README.md, report.md, errors.log, and agent_bridge.py
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path


def check_relative_links(md_path: Path, root: Path) -> list[str]:
    notes: list[str] = []
    text = md_path.read_text(encoding="utf-8")
    rel_links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", text)
    broken: list[str] = []
    ext_links: list[str] = []
    for href in rel_links:
        if href.startswith(("http://", "https://", "mailto:", "#")):
            ext_links.append(href)
            continue
        target = (md_path.parent / href.split("#")[0]).resolve()
        if not target.exists():
            broken.append(f"{md_path.relative_to(root)} -> {href}")
    assert not broken, f"Broken relative links: {broken}"
    notes.append(
        f"[PASS] {md_path.relative_to(root)}: all relative links resolve ({len(rel_links) - len(ext_links)} local, {len(ext_links)} external)"
    )
    return notes


def section_metrics(label: str, text: str) -> tuple[str, int, int]:
    # Strip markdown URL targets to approximate rendered text density
    rendered = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    chars_no_ws = len(re.sub(r"\s+", "", rendered))
    lines = len([ln for ln in rendered.splitlines() if ln.strip()])
    # Rough A4 11pt 18mm margin capacity for CJK prose with headings/tables: ~1500-1800 rendered chars
    status = "PASS" if chars_no_ws <= 1700 else "WARN"
    return f"[{status}] {label} density: {chars_no_ws} rendered non-ws chars, {lines} non-empty lines (A4 1-page check)", chars_no_ws, lines


def run_qa3_audit(snapshot: Path, py312_stdlib: Path) -> int:
    notes: list[str] = []
    findings: list[str] = []

    answer_path = snapshot / "answer.md"
    readme_path = snapshot / "agent_bridge/README.md"
    report_path = snapshot / "report.md"
    errors_path = snapshot / "errors.log"
    code_path = snapshot / "agent_bridge/agent_bridge.py"

    answer = answer_path.read_text(encoding="utf-8")
    readme = readme_path.read_text(encoding="utf-8")
    report = report_path.read_text(encoding="utf-8")
    errors_txt = errors_path.read_text(encoding="utf-8")
    code = code_path.read_text(encoding="utf-8")

    # 1. Link resolution
    notes.extend(check_relative_links(answer_path, snapshot))
    notes.extend(check_relative_links(readme_path, snapshot))

    # 2. Extract Q4 and Bonus sections
    m_q4 = re.search(r"(## 第四题.*?)(\n## 加分题)", answer, flags=re.DOTALL)
    m_bn = re.search(r"(## 加分题.*)", answer, flags=re.DOTALL)
    assert m_q4, "Missing Q4 section"
    assert m_bn, "Missing Bonus section"
    q4 = m_q4.group(1).strip()
    bn = m_bn.group(1).strip()

    q4_msg, q4_chars, _ = section_metrics("Q4", q4)
    bn_msg, bn_chars, _ = section_metrics("Bonus", bn)
    notes.append(q4_msg)
    notes.append(bn_msg)

    # 3. Q4 mandatory item audit
    q4_required_needles = {
        "CLI_config_flags": ("--fixtures", "--output-dir"),
        "gateway_config": ("固定服务地址", "超时", "工具白名单"),
        "claude_code_skill_mcp": ("Claude Code", "SKILL.md", "MCP", "inputSchema"),
        "n8n_http_error": ("n8n", "HTTP Request", "Switch", "statusCode", "Wait"),
        "no_creds_reason": ("会话凭据", "服务端密钥", "重放"),
        "retry_429_owner": ("调用方", "Retry-After"),
        "retry_drain_owner": ("投递服务", "15 秒", "5 条", "30 秒", "drain_budget_exceeded", "服务端下轮重试"),
        "human_confirm_all_rules": ("二.1", "二.2", "二.3", "二.4", "刷新", "确认报价"),
        "self_fix_loop": ("自修", "3cf4e34", "d2c975f"),
        "incident_sync_3parts": ("10:05", "10:30", "永久失败", "勿补发"),
    }
    for check_name, needles in q4_required_needles.items():
        missing = [n for n in needles if n not in q4]
        assert not missing, f"Q4 missing {check_name}: {missing}"
    notes.append(f"[PASS] Q4 mandatory element matrix: {len(q4_required_needles)}/{len(q4_required_needles)} groups present")

    # Count numbered self-check items in Q4
    self_checks = re.findall(r"(?m)^\d+\.\s+.+", q4)
    assert len(self_checks) >= 5, f"Q4 self-check count {len(self_checks)} < 5"
    notes.append(f"[PASS] Q4 numbered self-check records: {len(self_checks)} (>=5)")

    # Check if Q4 contains structured code/YAML/JSON skeleton blocks for Claude Code / n8n
    q4_code_blocks = re.findall(r"```", q4)
    if not q4_code_blocks:
        findings.append(
            "[OBS-Q4-SKELETON-FORMAT] Q4 describes Claude Code (SKILL.md/MCP) and n8n (HTTP/Switch/Wait) structural fields in compact prose bullets with no YAML/JSON skeleton block (zero credentials; scannability vs 1-page density trade-off)"
        )

    # Check if Q4 marks paid search cost-auth as product assumption vs platform rule 二.1
    if "成本授权后才查付费数据或提取邮箱（二.1）" in q4 and "假设" not in q4:
        findings.append(
            "[OBS-Q4-ASSUMPTION-LABEL] Q4 cites '成本授权后才查付费数据或提取邮箱（二.1）' without repeating Q1.3's '(本方案的保守假设)' qualifier"
        )

    # Check if Q4 incident sync message explicitly states drain_budget_exceeded is retryable & not sent
    m_inc = re.search(r"\*\*上线演练.*?\*\*(.+)", q4)
    assert m_inc
    inc_text = m_inc.group(1)
    if "非永久失败" not in inc_text and "并非永久失败" not in inc_text and "下轮重试" not in inc_text:
        findings.append(
            "[OBS-Q4-INCIDENT-EXPLICIT] Q4 incident sync msg implies retry via '初判状态映射有误... 抽查下一轮重试', but does not explicitly state '预算耗尽属待服务端下轮重试，非永久失败且未送达'"
        )

    # Check external commit-pinned GitHub URL in Q4
    ext_urls = re.findall(r"https?://[^\s)]+", q4)
    if ext_urls:
        notes.append(f"[INFO] Q4 contains {len(ext_urls)} external documentation URLs (reachability not verified in offline QA)")

    # 4. Bonus mandatory 4-dimension audit
    bn_checks = {
        "user_and_scene": ("品牌运营", "新品会", "手机"),
        "scope_and_non_goals": ("抖音", "城市", "垂类", "暂不自动定价", "后续版本"),
        "metrics_and_validation": ("中位用时", "状态误报率", "6 名运营", "两周", "盲审"),
        "risks_and_mitigation": ("误信结论", "越权触达", "暂停扩围", "立即停用"),
    }
    for check_name, needles in bn_checks.items():
        missing = [n for n in needles if n not in bn]
        assert not missing, f"Bonus missing {check_name}: {missing}"
    notes.append(f"[PASS] Bonus 4-dimension matrix: {len(bn_checks)}/{len(bn_checks)} present")

    # Check if Bonus metrics have explicit numeric stop/go thresholds
    if not re.search(r"\d+%", bn):
        findings.append(
            "[OBS-BONUS-METRIC-THRESHOLD] Bonus defines two falsifiable metrics with clear pilot protocol, but uses directional pass criteria ('用时缩短、误报率不升') without pre-set numeric threshold (e.g. >=X% time saved or 0% severe false-sent)"
        )

    # 5. Independent re-execution of Q4 self-check items #1-#5 and truncated-input recovery
    # Item 3: parse errors.log line-by-line
    err_objs = [json.loads(line) for line in errors_txt.splitlines() if line.strip()]
    assert len(err_objs) == 5
    reasons = [o["reason"] for o in err_objs]
    assert reasons == ["missing_field", "http_429", "http_401", "http_403", "invalid_json"], f"Unexpected reasons: {reasons}"
    assert err_objs[1].get("retry_after") == 15
    assert "### `quote-ready`" in report and "草稿「感谢报价。" in report

    # Item 4: spring-list 9 rows, 3 unique emails, row 4 no_email skipped
    assert "项目 spring 共 9 行，去重后有 3 个有效邮箱" in report
    assert "### `spring-list:4:c03`\n\n无有效邮箱，已跳过。" in report

    # Item 5: i5 drain_budget_exceeded retry message
    assert "### `i5`\n\n投递预算耗尽，本轮失败。\n\n- **下一步** 需重试，由服务端下轮处理，请勿重建邀请。" in report
    notes.append("[PASS] Q4 self-checks #3/#4/#5 independently verified against unpacked report.md and errors.log")

    # Truncated input + recovery flow in isolated temp dir (per QA-3.md item 4)
    with tempfile.TemporaryDirectory(prefix="qa3-trunc-") as tmp:
        tp = Path(tmp)
        out_dir = tp / "out"
        p1 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--output-dir", str(out_dir)],
            capture_output=True, text=True,
        )
        assert p1.returncode == 0
        good_rep = (out_dir / "report.md").read_bytes()
        good_err = (out_dir / "errors.log").read_bytes()

        trunc_in = tp / "truncated.json"
        raw_src = (snapshot / "agent_bridge/fixtures/fixtures.json").read_text(encoding="utf-8")
        trunc_in.write_text(raw_src[:200], encoding="utf-8")

        p2 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(trunc_in), "--output-dir", str(out_dir)],
            capture_output=True, text=True,
        )
        assert p2.returncode == 1
        assert "本次运行失败" in (out_dir / "report.md").read_text(encoding="utf-8")
        assert json.loads((out_dir / "errors.log").read_text(encoding="utf-8").strip()) == {"object_id": "fixtures", "reason": "invalid_json"}

        # Recover with original valid input
        p3 = subprocess.run(
            [str(py312_stdlib), "-I", "-S", str(snapshot / "agent_bridge/agent_bridge.py"), "--fixtures", str(snapshot / "agent_bridge/fixtures/fixtures.json"), "--output-dir", str(out_dir)],
            capture_output=True, text=True,
        )
        assert p3.returncode == 0
        assert (out_dir / "report.md").read_bytes() == good_rep
        assert (out_dir / "errors.log").read_bytes() == good_err
        notes.append("[PASS] Truncated-input failure refresh (exit 1 -> failure report) and full recovery (exit 0 -> byte-identical) verified")

    # 6. Cross-file consistency (5 categories, key numbers, Q4 retry wording vs README/code)
    for cat in ("越权拒绝", "成本受限", "需补信息", "需人确认", "可推进"):
        assert cat in answer and cat in report and cat in code and cat in readme, f"Category {cat} missing across files"
    assert "33 条结论" in report and "33 条结论" in readme and "33 条结论" in q4
    assert "113 项" in readme and "113 项" in q4
    assert "至少等待 15 秒" in report

    # Check subtle cross-doc discrepancy: Q2 says "有限重试", Q4 says "至多再试一次/补试一次" (more specific), README says "不实际等待"
    if "补试一次" in q4 and "有限重试" in answer and "离线样例只说明重试责任，不实际等待" in readme:
        notes.append("[PASS] Cross-file retry semantics consistent (Q2 finite retry -> Q4 concretizes to <=1 replay in live gateway; offline CLI does not retry)")

    # Check subtle discrepancy: Q2.1 plan_invite_batch item 4 vs Q1.3 row 8
    # Q1.3 row 8 says: "不绕过批量限制或重复创建已排队、已发送的邀请。" (omits waiting-for-retry drain_budget_exceeded, which Q2 item 4 added in 25de30c)
    if "已排队、已发送的邀请" in answer and "drain_budget_exceeded" in answer:
        m_q13 = re.search(r"### 3\. 权限清单(.*?)### 4\.", answer, flags=re.DOTALL)
        if m_q13 and "重试" not in m_q13.group(1):
            findings.append(
                "[OBS-CROSS-Q1-Q2-RETRY-DEDUP] Q2.1 item 4 (updated in 25de30c) specifies that pending drain_budget_exceeded retries are also excluded from re-inviting, while Q1.3 row 8 still only mentions '已排队、已发送的邀请' (minor wording sync gap)"
            )

    # Check README vs Q4 self-check claim about test count / personal verification
    if "提交人本人独立运行及核对范围待交付前确认" in readme:
        notes.append("[PASS] README honestly flags that submitter personal final verification is still pending M8")

    print("=== QA-3 FULL EXAM AUDIT NOTES ===")
    for n in notes:
        print(n)
    print("\n=== QA-3 OBSERVATIONS / FINDINGS ===")
    for f in findings:
        print(f)
    print(f"\nSUMMARY: NOTES={len(notes)} FINDINGS={len(findings)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    args = parser.parse_args()
    return run_qa3_audit(args.snapshot, args.py312)


if __name__ == "__main__":
    raise SystemExit(main())
