#!/usr/bin/env python3
"""QA-7 Independent Mutation Testing Suite (24 mutations: 4 dev-covered + 20 QA-designed).

Runs each mutation in a completely isolated temporary copy of the unpacked snapshot
against BOTH:
  1) Dev's 166 unit tests (python3.12 -I -S -B -m unittest discover ...)
  2) QA-7's independent black-box suites (verify_qa7_variants.py + verify_qa7_combinations.py)

Verifies syntax compilation before execution so syntax/import errors are NEVER counted
as valid kills. Never touches the candidate repo or original ZIP.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Mutation:
    mid: str
    group: str
    desc: str
    target: str
    replacement: str


MUTATIONS: tuple[Mutation, ...] = (
    # --- 4 Dev-covered baseline mutations ---
    Mutation(
        "MUT-01", "dev-baseline", "Mailbox total length >254 -> >255",
        "if len(address) > 254 or len(local) > 64 or \".\" not in domain:",
        "if len(address) > 255 or len(local) > 64 or \".\" not in domain:",
    ),
    Mutation(
        "MUT-02", "dev-baseline", "Remove 'cc' from forbidden recipient names",
        '        "cc",\n        "bcc",',
        '        "bcc",',
    ),
    Mutation(
        "MUT-03", "dev-baseline", "Degrade aiQuery casefold() -> lower()",
        "return exact, keyword.strip().casefold(), _screen_bounds(criteria)",
        "return exact, keyword.strip().lower(), _screen_bounds(criteria)",
    ),
    Mutation(
        "MUT-04", "dev-baseline", "Remove blocker deduplication in _output",
        '"blockers": list(dict.fromkeys(blockers)),',
        '"blockers": list(blockers),',
    ),
    # --- 16 QA-designed mutations ---
    Mutation(
        "MUT-05", "QA-H1", "Remove historical blocked_emails check in plan_invite_batch",
        '        elif key in blocked_emails:\n            status, reason = "duplicate", "already_invited"\n',
        "",
    ),
    Mutation(
        "MUT-06", "QA-H1", "Use store.email_key(cid) instead of _mailbox_key in blocked_emails (breaks hasContact=false history)",
        '    blocked_emails = {_mailbox_key(store._contacts.get(cid, "")) for cid in blocked}',
        "    blocked_emails = {store.email_key(cid) for cid in blocked}",
    ),
    Mutation(
        "MUT-07", "QA-H2", "Drop InvitationStatus.SKIPPED from uncertain_history",
        "if item.status in (InvitationStatus.FAILED, InvitationStatus.SKIPPED)",
        "if item.status == InvitationStatus.FAILED",
    ),
    Mutation(
        "MUT-08", "QA-H3", "Only quarantine DUPLICATE when reason is None (re-opens H3 isolated duplicate_email)",
        "        if i.status == InvitationStatus.DUPLICATE\n        and (i.project_id, i.creator_id) not in confirmed",
        "        if i.status == InvitationStatus.DUPLICATE\n        and i.reason is None\n        and (i.project_id, i.creator_id) not in confirmed",
    ),
    Mutation(
        "MUT-09", "QA-Scope", "Drop project_id filter in blocked_creators (breaks cross-project isolation)",
        "            if i.project_id == project_id and i.blocks_reinvite",
        "            if i.blocks_reinvite",
    ),
    Mutation(
        "MUT-10", "QA-Policy", "Walk only dicts in _policy_blocks (skip nested lists/arrays)",
        "        if not isinstance(obj, (dict, list)) or id(obj) in visited:",
        "        if not isinstance(obj, dict) or id(obj) in visited:",
    ),
    Mutation(
        "MUT-11", "QA-Policy", "Drop NFKC normalization in _policy_name",
        '    folded = unicodedata.normalize("NFKC", name).casefold()',
        "    folded = name.casefold()",
    ),
    Mutation(
        "MUT-12", "QA-Adapter", "Skip store cross-check for injected plan_invite_batch adapter",
        "        if scenario.tool == \"plan_invite_batch\" and isinstance(result, InvitePlan):\n            if call_tool is not None:",
        "        if scenario.tool == \"plan_invite_batch\" and isinstance(result, InvitePlan):\n            if False and call_tool is not None:",
    ),
    Mutation(
        "MUT-13", "QA-Adapter", "Skip store count cross-check for draft_negotiation adapter",
        "            if thread is None or result != check_negotiation_items(\n                thread.items, thread.deliverables\n            ):",
        "            if thread is None:",
    ),
    Mutation(
        "MUT-14", "QA-Limit", "Relax unique_emails cap > 200 -> > 201",
        '        return "email_limit" if self.unique_emails > 200 else None',
        '        return "email_limit" if self.unique_emails > 201 else None',
    ),
    Mutation(
        "MUT-15", "QA-Limit", "Relax 1000-row cap > 1000 -> > 1001 in _prepare",
        '    if tool == "plan_invite_batch" and isinstance(ids, list) and len(ids) > 1000:',
        '    if tool == "plan_invite_batch" and isinstance(ids, list) and len(ids) > 1001:',
    ),
    Mutation(
        "MUT-16", "QA-Limit", "Relax _MAX_RETRY_SECONDS 86_400 -> 86_401",
        "_MAX_RETRY_SECONDS = 86_400",
        "_MAX_RETRY_SECONDS = 86_401",
    ),
    Mutation(
        "MUT-17", "QA-Limit", "Relax _MAX_THREAD_COUNT 10_000 -> 10_001",
        "_MAX_THREAD_COUNT = 10_000",
        "_MAX_THREAD_COUNT = 10_001",
    ),
    Mutation(
        "MUT-18", "QA-Preview", "Remove candidate preview truncation [:_MAX_CANDIDATE_IDS]",
        "    ids = [\n        _display_id(value, f\"candidate:{rank}\")\n        for rank, value in enumerate(keys[:_MAX_CANDIDATE_IDS], 1)\n    ]",
        "    ids = [\n        _display_id(value, f\"candidate:{rank}\")\n        for rank, value in enumerate(keys, 1)\n    ]",
    ),
    Mutation(
        "MUT-19", "QA-Isolation", "Remove validation-stage Exception catch in run_scenario",
        "    except Exception:  # noqa: BLE001 - malformed adapter values can fail during validation\n        return _failure(key, scenario, RuleError(\"unknown\"))",
        "",
    ),
    Mutation(
        "MUT-20", "QA-H3", "Remove confirmed_mail exemption when updating uncertain for DUPLICATE (breaks H3 shared-email proof)",
        '        and (i.project_id, _mailbox_key(contacts.get(i.creator_id, "")))\n        not in confirmed_mail',
        "",
    ),
    Mutation(
        "MUT-21", "QA-Policy", "Drop Cf (zero-width) stripping in _policy_name",
        '        if c not in "_-\\u034f" and not c.isspace() and unicodedata.category(c) != "Cf"',
        '        if c not in "_-\\u034f" and not c.isspace()',
    ),
    Mutation(
        "MUT-22", "QA-H1", "Lowercase mailbox local-part in _mailbox_key (violates D26 local-part case preservation)",
        '    return f"{local}@{domain.lower()}"',
        '    return f"{local.lower()}@{domain.lower()}"',
    ),
    Mutation(
        "MUT-23", "QA-Adapter", "Skip trusted store field cross-check in _screen_output",
        '    if any(\n        any(source.get(field) != value for field, value in row.items())\n        for row, source in zip(checked, trusted, strict=True)\n    ) or keys != [r["creatorId"] for r in filter_creators(trusted, criteria)]:',
        '    if False:',
    ),
    Mutation(
        "MUT-24", "QA-Masking", "Drop embedded sensitive-word check in _display_id",
        '    if folded not in {"tokenizer", "secretary", "sessional"} and re.search(\n        r"session|token|secret|password|bearer|cookie|apikey|privatekey|authorization",\n        re.sub(r"[_.-]", "", folded),\n    ):\n        return fallback',
        '    if False:\n        return fallback',
    ),
)


def _parse_var_fails(stdout: str) -> int:
    for ln in stdout.splitlines():
        if ln.strip().startswith("TOTAL"):
            for tok in ln.split():
                if tok.startswith("FAIL="):
                    return int(tok.split("=")[1])
    return -1


def run_mutations(snapshot: Path, py312_stdlib: Path, py312_js: Path) -> int:
    qa_dir = Path(__file__).resolve().parent
    orig_src = (snapshot / "agent_bridge/agent_bridge.py").read_text(encoding="utf-8")

    # Dynamically measure unmutated baseline on QA-7 variants so kill detection never relies on stale constants
    p_base = subprocess.run(
        [str(py312_js), "-B", str(qa_dir / "verify_qa7_variants.py"), "--snapshot", str(snapshot), "--py312", str(py312_stdlib)],
        capture_output=True, text=True,
    )
    baseline_var_fails = _parse_var_fails(p_base.stdout)
    if baseline_var_fails < 0:
        print("ERROR: failed to measure baseline verify_qa7_variants.py FAIL count")
        return 2

    rows: list[tuple[str, str, str, str, str]] = []
    killed_dev = killed_qa_only = survived = invalid = 0

    for mut in MUTATIONS:
        occ = orig_src.count(mut.target)
        if occ != 1:
            rows.append((mut.mid, mut.group, "INVALID", "INVALID", f"target match count={occ} ({mut.desc})"))
            invalid += 1
            continue

        mutated_src = orig_src.replace(mut.target, mut.replacement, 1)
        with tempfile.TemporaryDirectory(prefix=f"qa7-mut-{mut.mid}-") as tmp_s:
            copy_dir = Path(tmp_s) / "repo"
            shutil.copytree(snapshot, copy_dir)
            target_file = copy_dir / "agent_bridge/agent_bridge.py"
            target_file.write_text(mutated_src, encoding="utf-8")

            # Verify valid Python syntax (syntax errors must NEVER count as kills)
            comp = subprocess.run([str(py312_stdlib), "-B", "-m", "py_compile", str(target_file)], capture_output=True, text=True)
            if comp.returncode != 0:
                rows.append((mut.mid, mut.group, "INVALID_SYNTAX", "SKIP", mut.desc))
                invalid += 1
                continue

            # 1) Run dev's 166 unit tests
            p_dev = subprocess.run(
                [str(py312_stdlib), "-I", "-S", "-B", "-m", "unittest", "discover", "-s", "agent_bridge", "-p", "test_*.py"],
                cwd=str(copy_dir), capture_output=True, text=True,
            )
            dev_killed = p_dev.returncode != 0

            # 2) Run QA-7 combinations + variants
            p_combo = subprocess.run(
                [str(py312_js), "-B", str(qa_dir / "verify_qa7_combinations.py"), "--snapshot", str(copy_dir), "--py312", str(py312_stdlib)],
                capture_output=True, text=True,
            )
            p_var = subprocess.run(
                [str(py312_js), "-B", str(qa_dir / "verify_qa7_variants.py"), "--snapshot", str(copy_dir), "--py312", str(py312_stdlib)],
                capture_output=True, text=True,
            )
            combo_killed = p_combo.returncode != 0
            var_fails = _parse_var_fails(p_var.stdout)
            qa_killed = combo_killed or (p_var.returncode not in (0, 1)) or var_fails < 0 or var_fails > baseline_var_fails

            if dev_killed:
                status = "KILLED_BY_DEV"
                killed_dev += 1
            elif qa_killed:
                status = "KILLED_BY_QA_ONLY"
                killed_qa_only += 1
            else:
                status = "SURVIVED"
                survived += 1
            rows.append((mut.mid, mut.group, f"dev={'KILLED' if dev_killed else 'SURV'}", f"qa={'KILLED' if qa_killed else 'SURV'}", f"[{status}] {mut.desc}"))

    print(f"=== QA-7 INDEPENDENT MUTATION TESTING RESULTS ({len(MUTATIONS)} MUTATIONS, baseline_var_fails={baseline_var_fails}) ===")
    for mid, grp, d_res, q_res, info in rows:
        print(f"  {mid} ({grp:12s}) | {d_res:11s} | {q_res:10s} | {info}")
    print(f"\nSUMMARY: TOTAL={len(MUTATIONS)} KILLED_BY_DEV={killed_dev} KILLED_BY_QA_ONLY={killed_qa_only} SURVIVED={survived} INVALID={invalid}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--py312", type=Path, required=True)
    parser.add_argument("--py312-js", type=Path, required=True)
    args = parser.parse_args()
    return run_mutations(args.snapshot, args.py312, args.py312_js)


if __name__ == "__main__":
    raise SystemExit(main())
