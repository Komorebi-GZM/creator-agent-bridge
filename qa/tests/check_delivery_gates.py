#!/usr/bin/env python3
"""Implementation-agnostic delivery gate checker for the Agent Bridge exam.

Strictly checks ONLY requirements explicitly fixed in the original exam prompt:
- Fixed repository directory layout
- Root vs agent_bridge/ report.md and errors.log byte-for-byte consistency
- Valid JSON syntax for agent_bridge/fixtures/fixtures.json (no schema assumptions)
- Static AST count of >= 6 unit test functions in agent_bridge/test_agent_bridge.py
- Secret / credential / .env scan across snapshot and optional read-only git history
- Red-line semantic checks on report.md (skipped/duplicate, drain_budget_exceeded)
- Byte-for-byte determinism comparator for two report.md runs

Read-only on all inspected paths. Uses Python 3.12 standard library only.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

REQUIRED_FILES: tuple[str, ...] = (
    "answer.md",
    "agent_bridge/agent_bridge.py",
    "agent_bridge/fixtures/fixtures.json",
    "agent_bridge/test_agent_bridge.py",
    "agent_bridge/README.md",
    "agent_bridge/report.md",
    "agent_bridge/errors.log",
    "report.md",
    "errors.log",
)

FORBIDDEN_FILENAMES: tuple[str, ...] = (
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "id_rsa",
    "id_ed25519",
)

FORBIDDEN_SUFFIXES: tuple[str, ...] = (".pem", ".key", ".p12", ".pfx")

IGNORE_DIRS: frozenset[str] = frozenset({".git", ".qa-venv", ".venv", "venv"})

EXPECTED_CATEGORIES: tuple[str, ...] = (
    "可推进",
    "需补信息",
    "需人确认",
    "越权拒绝",
    "成本受限",
)

# High-confidence secret patterns designed to avoid false positives on safe docs/placeholders.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("openai_like_key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_fine_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    (
        "hardcoded_bearer_token",
        re.compile(r"Bearer\s+(?!<|\$\{|YOUR_|REDACTED|EXAMPLE|DUMMY|MOCK)[A-Za-z0-9._-]{24,}"),
    ),
    (
        "hardcoded_secret_assignment",
        re.compile(
            r"""(?i)\b(?:api_key|secret_key|access_token|session_token|db_password|database_url)\b"""
            r"""\s*[:=]\s*["'](?!<|\$\{|YOUR_|REDACTED|EXAMPLE|DUMMY|MOCK|TEST_|\s*["'])"""
            r"""[A-Za-z0-9:/@._+-]{16,}["']"""
        ),
    ),
)

NEGATION_HINTS: tuple[str, ...] = (
    "不得",
    "不可",
    "不是",
    "并非",
    "未",
    "非",
    "不等于",
    "≠",
    "!=",
    "绝不",
    "禁止",
    "not ",
    "never ",
)


@dataclass
class CheckResult:
    check_id: str
    status: str  # PASS, FAIL, WARN, INFO
    severity: str  # P0, P1, P2, INFO
    req_type: str  # MUST, INFERRED, AMBIGUOUS, OPTIONAL
    message: str
    details: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_required_layout(target: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    missing: list[str] = []
    empty: list[str] = []

    for rel in REQUIRED_FILES:
        p = target / rel
        if not p.is_file():
            missing.append(rel)
        elif p.stat().st_size == 0:
            empty.append(rel)

    if missing:
        results.append(
            CheckResult(
                check_id="GATE-LAYOUT-01",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message=f"缺少原题固定目录要求的文件 ({len(missing)} 个)",
                details=missing,
            )
        )
    else:
        results.append(
            CheckResult(
                check_id="GATE-LAYOUT-01",
                status="PASS",
                severity="P0",
                req_type="MUST",
                message="原题要求的 9 个固定路径文件全部存在",
            )
        )

    if empty:
        results.append(
            CheckResult(
                check_id="GATE-LAYOUT-02",
                status="WARN",
                severity="P1",
                req_type="INFERRED",
                message=f"存在 0 字节文件 ({len(empty)} 个)，需确认是否合法（如无错误时 errors.log）",
                details=empty,
            )
        )

    forbidden_found: list[str] = []
    junk_found: list[str] = []
    for path in _iter_files(target):
        rel = path.relative_to(target).as_posix()
        name = path.name
        if name in FORBIDDEN_FILENAMES or name.startswith(".env.") or path.suffix.lower() in FORBIDDEN_SUFFIXES:
            forbidden_found.append(rel)
        if name == ".DS_Store" or "__pycache__" in path.parts or ".pytest_cache" in path.parts:
            junk_found.append(rel)

    if forbidden_found:
        results.append(
            CheckResult(
                check_id="GATE-SEC-ENV",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message="检测到禁止提交的敏感文件（.env 或私钥文件）",
                details=sorted(forbidden_found),
            )
        )
    else:
        results.append(
            CheckResult(
                check_id="GATE-SEC-ENV",
                status="PASS",
                severity="P0",
                req_type="MUST",
                message="未检测到 .env 或私钥类敏感文件",
            )
        )

    if junk_found:
        results.append(
            CheckResult(
                check_id="GATE-HYGIENE-01",
                status="WARN",
                severity="P2",
                req_type="OPTIONAL",
                message="检测到缓存或系统杂项文件（建议清理）",
                details=sorted(junk_found),
            )
        )

    return results


def check_file_sync(target: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    pairs = (
        ("GATE-SYNC-REPORT", "report.md", "agent_bridge/report.md"),
        ("GATE-SYNC-ERRORS", "errors.log", "agent_bridge/errors.log"),
    )
    for check_id, left_rel, right_rel in pairs:
        left = target / left_rel
        right = target / right_rel
        if not left.is_file() or not right.is_file():
            results.append(
                CheckResult(
                    check_id=check_id,
                    status="FAIL",
                    severity="P1",
                    req_type="MUST",
                    message=f"无法比对 {left_rel} 与 {right_rel}：文件缺失",
                )
            )
            continue
        h_left = sha256_file(left)
        h_right = sha256_file(right)
        if h_left == h_right:
            results.append(
                CheckResult(
                    check_id=check_id,
                    status="PASS",
                    severity="P1",
                    req_type="MUST",
                    message=f"{left_rel} 与 {right_rel} 逐字节一致 (sha256={h_left[:16]}...)",
                )
            )
        else:
            results.append(
                CheckResult(
                    check_id=check_id,
                    status="FAIL",
                    severity="P1",
                    req_type="MUST",
                    message=f"{left_rel} 与 {right_rel} 内容不一致",
                    details=[f"{left_rel}: {h_left}", f"{right_rel}: {h_right}"],
                )
            )
    return results


def check_fixtures_json(target: Path) -> CheckResult:
    p = target / "agent_bridge/fixtures/fixtures.json"
    if not p.is_file():
        return CheckResult(
            check_id="GATE-FIXTURE-JSON",
            status="FAIL",
            severity="P0",
            req_type="MUST",
            message="agent_bridge/fixtures/fixtures.json 缺失",
        )
    try:
        json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return CheckResult(
            check_id="GATE-FIXTURE-JSON",
            status="FAIL",
            severity="P1",
            req_type="MUST",
            message=f"agent_bridge/fixtures/fixtures.json 不是合法 JSON: {exc}",
        )
    return CheckResult(
        check_id="GATE-FIXTURE-JSON",
        status="PASS",
        severity="P1",
        req_type="MUST",
        message="agent_bridge/fixtures/fixtures.json JSON 语法合法",
    )


def check_unit_test_count(target: Path) -> CheckResult:
    p = target / "agent_bridge/test_agent_bridge.py"
    if not p.is_file():
        return CheckResult(
            check_id="GATE-UNITTEST-COUNT",
            status="FAIL",
            severity="P1",
            req_type="MUST",
            message="agent_bridge/test_agent_bridge.py 缺失",
        )
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
    except SyntaxError as exc:
        return CheckResult(
            check_id="GATE-UNITTEST-COUNT",
            status="FAIL",
            severity="P0",
            req_type="MUST",
            message=f"test_agent_bridge.py 存在语法错误: {exc}",
        )

    test_names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            test_names.append(node.name)

    if len(test_names) >= 6:
        return CheckResult(
            check_id="GATE-UNITTEST-COUNT",
            status="PASS",
            severity="P1",
            req_type="MUST",
            message=f"静态 AST 检测到 {len(test_names)} 个 test_* 单测函数（满足 ≥6 下限；仍须实跑与断言审查）",
            details=sorted(test_names),
        )
    return CheckResult(
        check_id="GATE-UNITTEST-COUNT",
        status="FAIL",
        severity="P1",
        req_type="MUST",
        message=f"静态 AST 仅检测到 {len(test_names)} 个 test_* 单测函数（少于原题 ≥6 要求）",
        details=sorted(test_names),
    )


def check_secrets_in_files(target: Path) -> CheckResult:
    findings: list[str] = []
    for path in _iter_files(target):
        rel = path.relative_to(target).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for pat_name, pat in SECRET_PATTERNS:
                if pat.search(line):
                    findings.append(f"{rel}:{lineno} [{pat_name}]")
    if findings:
        return CheckResult(
            check_id="GATE-SEC-CONTENT",
            status="FAIL",
            severity="P0",
            req_type="MUST",
            message=f"在快照文件中发现疑似硬编码凭据/密钥 ({len(findings)} 处)",
            details=findings,
        )
    return CheckResult(
        check_id="GATE-SEC-CONTENT",
        status="PASS",
        severity="P0",
        req_type="MUST",
        message="快照文本文件未检出高置信度密钥或硬编码 Token",
    )


def check_git_history_secrets(git_repo: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    try:
        names_proc = subprocess.run(
            ["git", "-C", str(git_repo), "log", "--all", "--name-only", "--pretty=format:"],
            capture_output=True,
            text=True,
            check=True,
        )
    except Exception as exc:
        return [
            CheckResult(
                check_id="GATE-GIT-HISTORY",
                status="FAIL",
                severity="P1",
                req_type="MUST",
                message=f"无法只读读取 Git 历史: {exc}",
            )
        ]

    bad_hist_files: set[str] = set()
    for raw_line in names_proc.stdout.splitlines():
        rel = raw_line.strip()
        if not rel:
            continue
        p = Path(rel)
        if p.name in FORBIDDEN_FILENAMES or p.name.startswith(".env.") or p.suffix.lower() in FORBIDDEN_SUFFIXES:
            bad_hist_files.add(rel)

    if bad_hist_files:
        results.append(
            CheckResult(
                check_id="GATE-GIT-ENV",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message="Git 历史提交中曾出现 .env 或私钥类文件",
                details=sorted(bad_hist_files),
            )
        )
    else:
        results.append(
            CheckResult(
                check_id="GATE-GIT-ENV",
                status="PASS",
                severity="P0",
                req_type="MUST",
                message="Git 历史未发现 .env 或私钥类文件",
            )
        )

    patch_proc = subprocess.run(
        ["git", "-C", str(git_repo), "log", "--all", "-p", "--no-color"],
        capture_output=True,
        text=True,
        errors="replace",
        check=True,
    )
    current_commit = "unknown"
    hist_hits: list[str] = []
    for line in patch_proc.stdout.splitlines():
        if line.startswith("commit "):
            current_commit = line.split()[1][:12]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        content = line[1:]
        for pat_name, pat in SECRET_PATTERNS:
            if pat.search(content):
                hist_hits.append(f"commit {current_commit} [{pat_name}]")

    if hist_hits:
        results.append(
            CheckResult(
                check_id="GATE-GIT-SECRET",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message=f"Git 历史 diff 中检出疑似硬编码凭据 ({len(hist_hits)} 处)",
                details=hist_hits[:30],
            )
        )
    else:
        results.append(
            CheckResult(
                check_id="GATE-GIT-SECRET",
                status="PASS",
                severity="P0",
                req_type="MUST",
                message="Git 历史 diff 未检出高置信度硬编码凭据",
            )
        )

    return results


def _has_negation_before(line: str, keyword: str) -> bool:
    idx = line.find(keyword)
    if idx < 0:
        return False
    prefix = line[max(0, idx - 12) : idx].lower()
    return any(neg in prefix for neg in NEGATION_HINTS)


def check_report_semantics(target: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    report_path = target / "agent_bridge/report.md"
    if not report_path.is_file():
        return [
            CheckResult(
                check_id="GATE-SEM-REPORT",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message="缺少 agent_bridge/report.md，无法执行语义红线检查",
            )
        ]

    text = report_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    present_cats = [c for c in EXPECTED_CATEGORIES if c in text]
    missing_cats = [c for c in EXPECTED_CATEGORIES if c not in text]
    results.append(
        CheckResult(
            check_id="GATE-SEM-CATEGORIES",
            status="PASS" if present_cats else "FAIL",
            severity="P1",
            req_type="MUST",
            message=(
                f"report.md 命中 {len(present_cats)}/5 个第 2 题 category 标签"
                + (f"（未出现：{', '.join(missing_cats)}，空分组是否输出依 AMB-011 冻结口径核验）" if missing_cats else "")
            ),
        )
    )

    bad_sent_lines: list[str] = []
    bad_drain_lines: list[str] = []
    drain_lines: list[str] = []

    for idx, line in enumerate(lines, start=1):
        low = line.lower()
        if "skipped" in low or "duplicate" in low:
            for sent_kw in ("已发送", "已送达"):
                if sent_kw in line and not _has_negation_before(line, sent_kw):
                    bad_sent_lines.append(f"L{idx}: {line.strip()}")
        if "drain_budget_exceeded" in low:
            drain_lines.append(f"L{idx}: {line.strip()}")
            for bad_kw in ("永久失败", "permanent failure", "已送达"):
                if bad_kw in low and not _has_negation_before(low, bad_kw):
                    bad_drain_lines.append(f"L{idx}: {line.strip()}")

    if bad_sent_lines:
        results.append(
            CheckResult(
                check_id="GATE-SEM-SKIPPED-SENT",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message="report.md 疑似将 skipped/duplicate 标为「已发送/已送达」（须人工复核确认）",
                details=bad_sent_lines,
            )
        )
    else:
        results.append(
            CheckResult(
                check_id="GATE-SEM-SKIPPED-SENT",
                status="PASS",
                severity="P0",
                req_type="MUST",
                message="未检出 skipped/duplicate 行误标「已发送/已送达」",
            )
        )

    if bad_drain_lines:
        results.append(
            CheckResult(
                check_id="GATE-SEM-DRAIN",
                status="FAIL",
                severity="P0",
                req_type="MUST",
                message="report.md 疑似将 drain_budget_exceeded 标为「永久失败」或「已送达」",
                details=bad_drain_lines,
            )
        )
    elif drain_lines:
        missing_retry = [
            entry for entry in drain_lines if ("重试" not in entry and "retry" not in entry.lower())
        ]
        if missing_retry:
            results.append(
                CheckResult(
                    check_id="GATE-SEM-DRAIN",
                    status="WARN",
                    severity="P0",
                    req_type="MUST",
                    message="检测到 drain_budget_exceeded 行同行未显式出现「重试/retry」，需人工检查上下文是否已清晰标明需重试",
                    details=missing_retry,
                )
            )
        else:
            results.append(
                CheckResult(
                    check_id="GATE-SEM-DRAIN",
                    status="PASS",
                    severity="P0",
                    req_type="MUST",
                    message=f"drain_budget_exceeded ({len(drain_lines)} 处) 均标明需重试且无永久失败/已送达误报",
                )
            )
    else:
        results.append(
            CheckResult(
                check_id="GATE-SEM-DRAIN",
                status="INFO",
                severity="INFO",
                req_type="MUST",
                message="当前 report.md 未出现 drain_budget_exceeded 条目（将在独立对抗测试中强制注入验证）",
            )
        )

    return results


def compare_reports(file_a: Path, file_b: Path) -> CheckResult:
    if not file_a.is_file() or not file_b.is_file():
        return CheckResult(
            check_id="GATE-DETERMINISM",
            status="FAIL",
            severity="P1",
            req_type="MUST",
            message=f"待比对文件不存在: {file_a} / {file_b}",
        )
    hash_a = sha256_file(file_a)
    hash_b = sha256_file(file_b)
    if hash_a == hash_b:
        return CheckResult(
            check_id="GATE-DETERMINISM",
            status="PASS",
            severity="P1",
            req_type="MUST",
            message=f"两次运行 report.md 逐字节完全一致 (sha256={hash_a})",
        )
    diff_lines = list(
        difflib.unified_diff(
            file_a.read_text(encoding="utf-8", errors="replace").splitlines(),
            file_b.read_text(encoding="utf-8", errors="replace").splitlines(),
            fromfile=str(file_a),
            tofile=str(file_b),
            lineterm="",
        )
    )
    return CheckResult(
        check_id="GATE-DETERMINISM",
        status="FAIL",
        severity="P1",
        req_type="MUST",
        message=f"两次运行 report.md 不一致 (sha256_a={hash_a[:16]}... vs sha256_b={hash_b[:16]}...)",
        details=diff_lines[:40],
    )


def _iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if any(part in IGNORE_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file():
            yield path


def run_all_gates(target: Path, git_repo: Path | None = None) -> list[CheckResult]:
    results: list[CheckResult] = []
    results.extend(check_required_layout(target))
    results.extend(check_file_sync(target))
    results.append(check_fixtures_json(target))
    results.append(check_unit_test_count(target))
    results.append(check_secrets_in_files(target))
    results.extend(check_report_semantics(target))
    if git_repo is not None:
        results.extend(check_git_history_secrets(git_repo))
    return results


def format_results(results: list[CheckResult]) -> str:
    lines: list[str] = []
    for r in results:
        lines.append(f"[{r.status}] ({r.severity}/{r.req_type}) {r.check_id}: {r.message}")
        for d in r.details:
            lines.append(f"    - {d}")
    fails = sum(1 for r in results if r.status == "FAIL")
    warns = sum(1 for r in results if r.status == "WARN")
    passes = sum(1 for r in results if r.status == "PASS")
    lines.append(f"\nSUMMARY: PASS={passes} WARN={warns} FAIL={fails}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Implementation-agnostic delivery gate checker (read-only)."
    )
    parser.add_argument("--target", type=Path, help="Path to isolated read-only snapshot directory")
    parser.add_argument("--git-repo", type=Path, default=None, help="Optional read-only candidate git repo for history scan")
    parser.add_argument(
        "--compare-reports",
        nargs=2,
        type=Path,
        metavar=("REPORT_1", "REPORT_2"),
        help="Compare two report.md outputs for byte-for-byte determinism",
    )
    args = parser.parse_args(argv)

    results: list[CheckResult] = []
    if args.target is not None:
        if not args.target.is_dir():
            print(f"[ERROR] target directory does not exist: {args.target}", file=sys.stderr)
            return 2
        results.extend(run_all_gates(args.target, git_repo=args.git_repo))

    if args.compare_reports is not None:
        results.append(compare_reports(args.compare_reports[0], args.compare_reports[1]))

    if not results:
        parser.print_help()
        return 2

    print(format_results(results))
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
