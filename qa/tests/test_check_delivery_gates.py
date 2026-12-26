"""Self-tests for qa/tests/check_delivery_gates.py (Python 3.12 stdlib)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from check_delivery_gates import (
    compare_reports,
    run_all_gates,
)


def _create_minimal_valid_repo(root: Path) -> None:
    (root / "agent_bridge/fixtures").mkdir(parents=True, exist_ok=True)
    (root / "answer.md").write_text("# Answer\n", encoding="utf-8")
    (root / "agent_bridge/agent_bridge.py").write_text(
        "def call_tool(tool_name, params):\n    return {}\n", encoding="utf-8"
    )
    (root / "agent_bridge/fixtures/fixtures.json").write_text('{"sample": []}\n', encoding="utf-8")
    tests_body = "\n".join(f"def test_case_{i}():\n    assert True\n" for i in range(6))
    (root / "agent_bridge/test_agent_bridge.py").write_text(tests_body, encoding="utf-8")
    (root / "agent_bridge/README.md").write_text("# README\n", encoding="utf-8")

    report = (
        "## 可推进\n- item-1\n"
        "## 需补信息\n- skipped/no_email 未发送，请补齐联系方式\n"
        "## 需人确认\n- failed/drain_budget_exceeded 需重试（下轮异步队列自动认领，绝不标 sent）\n"
        "## 越权拒绝\n- custom_email 已拒绝\n"
        "## 成本受限\n- 429 需按 Retry-After 退避\n"
    )
    errors = "[429] rate_limited: retry_after=15\n"
    (root / "agent_bridge/report.md").write_text(report, encoding="utf-8")
    (root / "report.md").write_text(report, encoding="utf-8")
    (root / "agent_bridge/errors.log").write_text(errors, encoding="utf-8")
    (root / "errors.log").write_text(errors, encoding="utf-8")


class TestDeliveryGates(unittest.TestCase):
    def test_valid_minimal_snapshot_passes_all_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            results = run_all_gates(root)
            fails = [r for r in results if r.status == "FAIL"]
            self.assertEqual(fails, [], f"Unexpected failures: {fails}")

    def test_detects_missing_required_file_and_sync_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            (root / "answer.md").unlink()
            (root / "report.md").write_text("stale report\n", encoding="utf-8")
            results = {r.check_id: r for r in run_all_gates(root)}
            self.assertEqual(results["GATE-LAYOUT-01"].status, "FAIL")
            self.assertEqual(results["GATE-SYNC-REPORT"].status, "FAIL")

    def test_detects_insufficient_unit_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            (root / "agent_bridge/test_agent_bridge.py").write_text(
                "def test_only_one():\n    assert 1 == 1\n", encoding="utf-8"
            )
            results = {r.check_id: r for r in run_all_gates(root)}
            self.assertEqual(results["GATE-UNITTEST-COUNT"].status, "FAIL")

    def test_detects_env_file_and_hardcoded_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            (root / ".env").write_text("FOO=bar\n", encoding="utf-8")
            (root / "agent_bridge/agent_bridge.py").write_text(
                'TOKEN = "' + 'sk-' + 'live-1234567890abcdefghijklmnop"\n', encoding="utf-8"
            )
            results = {r.check_id: r for r in run_all_gates(root)}
            self.assertEqual(results["GATE-SEC-ENV"].status, "FAIL")
            self.assertEqual(results["GATE-SEC-CONTENT"].status, "FAIL")

    def test_detects_semantic_red_lines_in_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            bad_report = (
                "## 可推进\n"
                "- creator-1: skipped/no_email 已发送\n"
                "- creator-2: failed/drain_budget_exceeded 永久失败\n"
            )
            (root / "agent_bridge/report.md").write_text(bad_report, encoding="utf-8")
            (root / "report.md").write_text(bad_report, encoding="utf-8")
            results = {r.check_id: r for r in run_all_gates(root)}
            self.assertEqual(results["GATE-SEM-SKIPPED-SENT"].status, "FAIL")
            self.assertEqual(results["GATE-SEM-DRAIN"].status, "FAIL")

    def test_detects_secret_in_git_history_even_after_deletion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_valid_repo(root)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "qa@example.test"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "QA Bot"], cwd=root, check=True)
            (root / ".env").write_text("API_KEY=" + "ghp_" + "1234567890abcdefghijklmnopqrstuv\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "chore: accidental env"], cwd=root, check=True, capture_output=True)
            (root / ".env").unlink()
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "chore: remove env"], cwd=root, check=True, capture_output=True)

            results = {r.check_id: r for r in run_all_gates(root, git_repo=root)}
            self.assertEqual(results["GATE-SEC-ENV"].status, "PASS")
            self.assertEqual(results["GATE-GIT-ENV"].status, "FAIL")
            self.assertEqual(results["GATE-GIT-SECRET"].status, "FAIL")

    def test_compare_reports_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "r1.md"
            p2 = Path(tmp) / "r2.md"
            p3 = Path(tmp) / "r3.md"
            p1.write_text("# Report\nline 1\n", encoding="utf-8")
            p2.write_text("# Report\nline 1\n", encoding="utf-8")
            p3.write_text("# Report\nline 2\n", encoding="utf-8")
            self.assertEqual(compare_reports(p1, p2).status, "PASS")
            self.assertEqual(compare_reports(p1, p3).status, "FAIL")


if __name__ == "__main__":
    unittest.main()
