"""Offline creator workflow and report CLI (Python 3.12)."""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import isfinite
from os.path import realpath
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, NoReturn

type Row = dict[str, Any]


class FixtureError(ValueError):
    """A safe code for the caller, never the offending payload."""


@dataclass(frozen=True)
class FixtureIssue:
    collection: str
    row: int
    reason: str


@dataclass(frozen=True)
class Project:
    project_id: str
    expired: bool


class InvitationStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    SKIPPED = "skipped"
    DUPLICATE = "duplicate"
    FAILED = "failed"


@dataclass(frozen=True)
class Invitation:
    project_id: str
    creator_id: str
    status: InvitationStatus
    reason: str | None

    @property
    def blocks_reinvite(self) -> bool:
        return (
            self.status in ("queued", "sent") or self.reason == "drain_budget_exceeded"
        )


@dataclass(frozen=True)
class QuoteThread:
    deliverables: list[object] = field(repr=False)
    items: list[object] = field(repr=False)


@dataclass(frozen=True)
class MockResponse:
    status: int
    retry_after: int | None
    raw_body: str | None = field(repr=False)


@dataclass(frozen=True)
class Scenario:
    tool: str
    params: Row = field(repr=False)
    response: MockResponse | None


@dataclass(frozen=True)
class FixtureStore:
    reference_time: datetime
    projects: dict[str, Project]
    creators: dict[str, Row]
    _contacts: dict[str, str] = field(repr=False)
    invitations: dict[str, Invitation]
    uncertain_history: frozenset[tuple[str | None, str | None]] = field(repr=False)
    threads: dict[str, QuoteThread]
    scenarios: dict[str, Scenario]
    issues: tuple[FixtureIssue, ...]

    def blocked_creators(self, project_id: str) -> set[str]:
        """A pending server retry must not create a second invitation."""
        return {
            i.creator_id
            for i in self.invitations.values()
            if i.project_id == project_id and i.blocks_reinvite
        }

    def email_key(self, creator_id: str) -> str | None:
        """Server-only comparison key. Never return it as a tool result."""
        if self.creators.get(creator_id, {}).get("hasContact") is not True:
            return None
        return _mailbox_key(self._contacts.get(creator_id, ""))


def _mailbox_key(address: str) -> str | None:
    address = address.strip()
    # Mock only: accept one unquoted ASCII mailbox with a dotted domain.
    local, _, domain = address.partition("@")
    if len(address) > 254 or len(local) > 64 or "." not in domain:
        return None
    if not all(
        re.fullmatch(r"[a-zA-Z0-9!#$%&'*+/=?^_`{|}~-]+", atom)
        for atom in local.split(".")
    ):
        return None
    if not all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in domain.split(".")
    ):
        return None
    return f"{local}@{domain.lower()}"


def _creator(row: Row) -> Row:
    if not isinstance(row["hasContact"], bool):
        raise FixtureError("invalid_input")
    public = {"creatorId": row["creatorId"], "hasContact": row["hasContact"]}
    for key in ("name", "platform", "region", "language", "gender", "skinTone"):
        if key in row:
            value = row[key]
            if not isinstance(value, str) or not value.strip() or "@" in value:
                raise FixtureError("invalid_input")
            public[key] = value
    for key in ("followers", "avgViews"):
        if key in row:
            value = row[key]
            if (
                not (
                    type(value) is int
                    or (key == "avgViews" and type(value) is float and isfinite(value))
                )
                or value < 0
            ):
                raise FixtureError("invalid_input")
            public[key] = value
    return public


_REASON_STATUS = {
    "no_email": "skipped",
    "project_expired": "skipped",
    "duplicate_in_request": "duplicate",
    "duplicate_email": "duplicate",
    "already_invited": "duplicate",
    "drain_budget_exceeded": "failed",
}


def _invitation(row: Row) -> Invitation:
    project, creator, status = row["projectId"], row["creatorId"], row["status"]
    if not _valid_id(project) or not _valid_id(creator):
        raise FixtureError("invalid_input")
    reason = row.get("reason")
    try:
        status = InvitationStatus(status)
    except ValueError:
        raise FixtureError("invalid_input") from None
    if reason is not None:
        if not isinstance(reason, str) or status in ("sent", "queued"):
            raise FixtureError("invalid_input")
        if reason not in _REASON_STATUS:
            reason = None
        elif _REASON_STATUS[reason] != status:
            raise FixtureError("invalid_input")
        elif reason == "already_invited":
            reason = None  # Only a new plan can establish this reason.
    return Invitation(project, creator, status, reason)


def _contact(row: Row) -> str:
    email = row["email"]
    if not isinstance(email, str):
        raise FixtureError("invalid_input")
    return email


def _thread(row: Row) -> QuoteThread:
    deliverables, items = row["deliverables"], row["negotiationItems"]
    if not isinstance(deliverables, list) or not isinstance(items, list):
        raise FixtureError("invalid_input")
    return QuoteThread(deliverables, items)


_MAX_RETRY_SECONDS = 86_400
_MAX_THREAD_COUNT = 10_000
_MAX_CANDIDATE_IDS = 20


def _retry_delay(value: object) -> int | None:
    if type(value) is int and 0 <= value <= _MAX_RETRY_SECONDS:
        return value
    return None


def _response(row: Row) -> MockResponse:
    status, retry, body = row["status"], row.get("retryAfter"), row.get("rawBody")
    if type(status) is not int or not 100 <= status <= 599:
        raise FixtureError("invalid_input")
    if status in (401, 403, 429):
        delay = _retry_delay(retry) if status == 429 else None
        return MockResponse(status, delay, None)
    if retry is not None and _retry_delay(retry) is None:
        raise FixtureError("invalid_input")
    if body is not None and not isinstance(body, str):
        raise FixtureError("invalid_input")
    return MockResponse(status, retry, body)


def _scenario(row: Row, responses: dict[str, MockResponse]) -> Scenario:
    tool, params = row["tool"], row["params"]
    # Tool permissions are checked by the same preflight as direct calls.
    if not isinstance(params, dict) or not isinstance(tool, str):
        raise FixtureError("invalid_input")
    response = None
    if "mockResponseId" in row:
        key = row["mockResponseId"]
        if not _valid_id(key) or key not in responses:
            raise FixtureError("invalid_reference")
        response = responses[key]
    return Scenario(tool, params, response)


def _valid_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "@" not in value
        and not any(c.isspace() for c in value)
    )


def _index[T](
    data: Row,
    collection: str,
    key: str,
    parse: Callable[[Row], T],
    issues: list[FixtureIssue],
) -> dict[str, T]:
    """Quarantine every copy of a conflicting primary key, even the first."""
    rows = data.get(collection)
    if not isinstance(rows, list):
        raise FixtureError("invalid_collection")
    counts = Counter(
        row[key] for row in rows if isinstance(row, dict) and _valid_id(row.get(key))
    )
    result = {}
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            reason = "invalid_input"
        elif key not in row:
            reason = "missing_field"
        elif not _valid_id(row[key]):
            reason = "invalid_input"
        elif counts[row[key]] > 1:
            reason = "duplicate_id"
        else:
            try:
                result[row[key]] = parse(row)
                continue
            except KeyError:
                reason = "missing_field"
            except FixtureError as exc:
                reason = str(exc)
        issues.append(FixtureIssue(collection, number, reason))
    return result


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise FixtureError("invalid_time")
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        raise FixtureError("invalid_time") from None
    if instant.tzinfo is None:
        raise FixtureError("invalid_time")
    return instant


def _reject_json_constant(_: str) -> NoReturn:
    # Python accepts NaN and infinities by default, unlike standard JSON.
    raise ValueError("invalid_json")


def _unique_object(pairs: list[tuple[str, Any]]) -> Row:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("invalid_json")
    return obj


def _parse_json(text: str) -> object:
    return json.loads(
        text, parse_constant=_reject_json_constant, object_pairs_hook=_unique_object
    )


def load_fixtures(path: Path) -> FixtureStore:
    try:
        raw = _parse_json(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        raise FixtureError("invalid_json") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("metadata"), dict):
        raise FixtureError("missing_field")
    try:
        now = _timestamp(raw["metadata"]["referenceTime"])
    except KeyError:
        raise FixtureError("missing_field") from None
    except ValueError:
        raise FixtureError("invalid_reference_time") from None
    issues: list[FixtureIssue] = []
    projects = _index(
        raw,
        "projects",
        "projectId",
        lambda row: Project(row["projectId"], now >= _timestamp(row["expiresAt"])),
        issues,
    )
    creators = _index(raw, "creators", "creatorId", _creator, issues)
    contacts = _index(
        raw,
        "serverContacts",
        "creatorId",
        _contact,
        issues,
    )
    invitations = _index(
        raw,
        "invitationResults",
        "invitationId",
        _invitation,
        issues,
    )
    # Unverified skips may represent a refusal of contact.
    uncertain: set[tuple[str | None, str | None]] = {
        (item.project_id, item.creator_id)
        for item in invitations.values()
        if item.status in (InvitationStatus.FAILED, InvitationStatus.SKIPPED)
        and item.reason is None
    }
    confirmed = {
        (i.project_id, i.creator_id) for i in invitations.values() if i.blocks_reinvite
    }
    confirmed_mail = {
        (pid, address)
        for pid, cid in confirmed
        if (address := _mailbox_key(contacts.get(cid, ""))) is not None
    }
    # Duplicate rows never prove that their original row was actually processed.
    uncertain.update(
        (i.project_id, i.creator_id)
        for i in invitations.values()
        if i.status == InvitationStatus.DUPLICATE
        and (i.project_id, i.creator_id) not in confirmed
        and (i.project_id, _mailbox_key(contacts.get(i.creator_id, "")))
        not in confirmed_mail
    )
    # Keep only trustworthy scope identifiers from quarantined history.
    for issue in issues:
        if issue.collection == "invitationResults":
            damaged = raw["invitationResults"][issue.row - 1]
            record = damaged if isinstance(damaged, dict) else {}
            project_id, creator_id = record.get("projectId"), record.get("creatorId")
            uncertain.add(
                (
                    project_id if _valid_id(project_id) else None,
                    creator_id if _valid_id(creator_id) else None,
                )
            )
    threads = _index(raw, "negotiationThreads", "threadId", _thread, issues)
    responses = _index(raw, "mockResponses", "responseId", _response, issues)
    scenarios = _index(
        raw, "scenarios", "scenarioId", lambda row: _scenario(row, responses), issues
    )
    return FixtureStore(
        reference_time=now,
        projects=projects,
        creators=creators,
        _contacts=contacts,
        invitations=invitations,
        uncertain_history=frozenset(uncertain),
        threads=threads,
        scenarios=scenarios,
        issues=tuple(issues),
    )


@dataclass(frozen=True)
class Alignment:
    item_count: int
    deliverable_count: int

    @property
    def aligned(self) -> bool:
        return self.item_count == self.deliverable_count

    @property
    def can_draft(self) -> bool:
        return self.aligned and self.item_count > 0


class RuleError(ValueError):
    """A public reason code, never the rejected parameter value."""

    def __init__(self, code: str, retry_after: int | None = None) -> None:
        super().__init__(code)
        self.retry_after = retry_after


def check_negotiation_items(items: object, deliverables: object) -> Alignment:
    """Check quantities only. No pricing, acceptance or order creation."""
    if items is None or deliverables is None:
        raise RuleError("missing_field")
    if not isinstance(items, list) or not isinstance(deliverables, list):
        raise RuleError("invalid_input")
    return Alignment(len(items), len(deliverables))


# Simulated platform catalogue, independent of the current result set.
_SCREEN_CODES = {
    "platform": ("TikTok", "Douyin"),
    "region": ("Global", "CN", "US", "GB", "FR", "CA"),
    "language": ("all", "zh", "en", "fr"),
    "gender": ("female", "male"),
    "skinTone": ("T1", "T2", "T3", "T4", "T5", "T6"),
}


type Bounds = dict[str, tuple[int | float, int | float]]


def _screen_conditions(criteria: object) -> tuple[Row, str, Bounds]:
    allowed = {
        "mode",
        "aiQuery",
        "followerMin",
        "followerMax",
        "avgViewsMin",
        "avgViewsMax",
    }
    if (
        not isinstance(criteria, dict)
        or criteria.keys() - _SCREEN_CODES.keys() - allowed
    ):
        raise RuleError("invalid_input")
    mode = criteria.get("mode", "pro")
    keyword = criteria.get("aiQuery", "")
    if mode not in ("pro", "keyword") or not isinstance(keyword, str):
        raise RuleError("invalid_input")
    if (mode == "keyword" and not keyword.strip()) or (
        mode == "pro" and "aiQuery" in criteria
    ):
        raise RuleError("invalid_input")
    exact = {"platform": "TikTok"}
    for key, codes in _SCREEN_CODES.items():
        if key in criteria:
            if criteria[key] not in codes:
                raise RuleError("invalid_input")
            if criteria[key] not in ("Global", "all"):
                exact[key] = criteria[key]
    return exact, keyword.strip().casefold(), _screen_bounds(criteria)


def _screen_bounds(criteria: Row) -> Bounds:
    bounds: Bounds = {}
    for prefix, name in (("follower", "followers"), ("avgViews", "avgViews")):
        low, high = prefix + "Min", prefix + "Max"
        if low not in criteria and high not in criteria:
            continue
        for key in (low, high):
            if key not in criteria:
                continue
            value = criteria[key]
            # JSON Schema accepts integer-valued numbers such as 1.0, but not true.
            if type(value) is int:
                continue
            if type(value) is not float or not isfinite(value):
                raise RuleError("invalid_input")
            if prefix == "follower" and not value.is_integer():
                raise RuleError("invalid_input")
        minimum, maximum = criteria.get(low, 0), criteria.get(high, float("inf"))
        if not 0 <= minimum <= maximum:
            raise RuleError("invalid_input")
        bounds[name] = (minimum, maximum)
    return bounds


def filter_creators(creators: list[Row], criteria: object) -> list[Row]:
    """Return detached public rows, preserving input order among view-count ties."""
    exact, keyword, bounds = _screen_conditions(criteria)
    selected = []
    for candidate in creators:
        if (
            not isinstance(candidate, dict)
            or not _valid_id(candidate.get("creatorId"))
            or candidate.get("hasContact") is not True
        ):
            continue
        try:
            row = _creator(candidate)
        except FixtureError:
            # The loader retains per-row diagnostics for workflow logging.
            continue
        if any(row.get(k) != v for k, v in exact.items()):
            continue
        if keyword and keyword not in row.get("name", "").casefold():
            continue
        if any(
            k not in row or not lo <= row[k] <= hi for k, (lo, hi) in bounds.items()
        ):
            continue
        selected.append(row)
    return sorted(selected, key=lambda row: row.get("avgViews", -1), reverse=True)


@dataclass(frozen=True)
class InviteContext:
    """Bound by the mock service, never deserialized from agent parameters."""

    store: FixtureStore = field(repr=False)
    project_id: str


@dataclass(frozen=True)
class PlanRow:
    line: int
    creator_id: str
    status: str
    reason: str | None


@dataclass(frozen=True)
class InvitePlan:
    rows: tuple[PlanRow, ...]
    unique_emails: int

    @property
    def blocker(self) -> str | None:
        return "email_limit" if self.unique_emails > 200 else None

    @property
    def can_confirm(self) -> bool:
        """Permit review of eligible rows only, never automatic execution."""
        return self.unique_emails > 0 and self.blocker is None


def _check_creator_ids(creators: object) -> None:
    if not isinstance(creators, list) or not creators:
        raise RuleError("invalid_input")
    if len(creators) > 1000:
        raise RuleError("row_limit")
    if not all(map(_valid_id, creators)):
        raise RuleError("invalid_input")


def plan_invite_batch(creators: list[str], project: InviteContext) -> InvitePlan:
    _check_creator_ids(creators)
    if not isinstance(project, InviteContext) or not _valid_id(project.project_id):
        raise RuleError("invalid_input")
    store = project.store
    project_id = project.project_id
    current = store.projects.get(project_id)
    if current is None:
        raise RuleError("not_found")
    uncertain = store.uncertain_history
    if (None, None) in uncertain or (project_id, None) in uncertain:
        raise RuleError("history_unverified")
    blocked = store.blocked_creators(project_id)
    # A creator losing contact permission does not erase previous deliveries.
    blocked_emails = {_mailbox_key(store._contacts.get(cid, "")) for cid in blocked}
    seen: set[str] = set()
    emails: set[str] = set()
    rows = []
    for line, creator_id in enumerate(creators, 1):
        reason: str | None
        if creator_id not in store.creators:
            status, reason = "failed", "not_found"
        elif (project_id, creator_id) in uncertain or (None, creator_id) in uncertain:
            status, reason = "failed", "history_unverified"
        elif current.expired:
            status, reason = "skipped", "project_expired"
        elif creator_id in seen:
            status, reason = "duplicate", "duplicate_in_request"
        elif creator_id in blocked:
            status, reason = "duplicate", "already_invited"
        elif (key := store.email_key(creator_id)) is None:
            status, reason = "skipped", "no_email"
        elif key in blocked_emails:
            status, reason = "duplicate", "already_invited"
        elif key in emails:
            status, reason = "duplicate", "duplicate_email"
        else:
            emails.add(key)
            status, reason = "eligible", None
        seen.add(creator_id)
        rows.append(PlanRow(line, creator_id, status, reason))
    return InvitePlan(tuple(rows), len(emails))


class Category(StrEnum):
    DENIED = "越权拒绝"
    COST = "成本受限"
    MISSING = "需补信息"
    REVIEW = "需人确认"
    NEXT = "可推进"


def _fact(source: str, key: str, field_name: str, value: str | int) -> Row:
    return {"source": source, "object_id": key, "field": field_name, "value": value}


def _output(
    key: str,
    category: Category,
    conclusion: str,
    action: str,
    evidence: list[Row],
    *blockers: str,
    confidence: float = 1,
) -> Row:
    if not evidence:
        category, confidence = Category.MISSING, 0
        conclusion = "缺少可核实的证据，暂时无法判断。"
    return {
        "object_id": key,
        "category": category.value,
        "conclusion": conclusion,
        "confidence": confidence,
        "blockers": list(dict.fromkeys(blockers)),
        "recommended_next_action": action,
        "evidence": evidence,
    }


# Only these server reasons have a verified meaning and may enter evidence.
_INVITE_MESSAGES = {
    "no_email": (Category.MISSING, "无有效邮箱，已跳过。", "请到平台核实联系方式。"),
    "project_expired": (
        Category.MISSING,
        "项目已过期，已跳过。",
        "请重新选择有效项目。",
    ),
    "duplicate_in_request": (
        Category.NEXT,
        "请求中达人重复，已去重。",
        "请核对该达人的首行。",
    ),
    "duplicate_email": (
        Category.NEXT,
        "邮箱重复，已去重。",
        "核对共用邮箱的首个合格对象，避免重复联系。",
    ),
    "already_invited": (
        Category.NEXT,
        "同项目已有邀请记录，已排除。",
        "请核对原邀请状态，勿重复创建。",
    ),
    "drain_budget_exceeded": (
        Category.NEXT,
        "投递预算耗尽，本轮失败。",
        "需重试，由服务端下轮处理，请勿重建邀请。",
    ),
}


# Keep domain identifiers intact for exact lookups. Colons are reserved for locators.
def _display_id(value: str, fallback: str) -> str:
    if not re.fullmatch(r"[\w.-]{1,64}", value):
        return fallback
    folded = unicodedata.normalize("NFKC", value).casefold()
    if re.search(
        r"(?:^|[_.-])(?:github_pat_|eyj[\w-]+\.[\w-]+\.[\w-]+|"
        r"rk_live|whsec|glpat|hf_|npm_|aiza|ya29|xapp|"
        r"(?:(?:akia|asia)[a-z0-9]{16}|xox[baprs]|gh[pousr]|sk)(?:[_.-]|$))",
        folded,
    ):
        return fallback
    # Exempt only the whole ordinary word, never a prefix of an opaque ID.
    if folded not in {"tokenizer", "secretary", "sessional"} and re.search(
        r"session|token|secret|password|bearer|cookie|apikey|privatekey|authorization",
        re.sub(r"[_.-]", "", folded),
    ):
        return fallback
    return value


def explain_invitation(
    key: str, item: Invitation, *, position: int = 1, collision: bool = False
) -> Row:
    locator = f"invitation:{position}"
    key = locator if collision else _display_id(key, locator)
    status, reason = item.status, item.reason
    evidence = [_fact("invitation", key, "status", status.value)]
    if (
        reason is not None
        and reason != "already_invited"
        and _REASON_STATUS.get(reason) == status
    ):
        evidence.append(_fact("invitation", key, "reason", reason))
        return _output(key, *_INVITE_MESSAGES[reason], evidence, reason)
    if status == "queued":
        return _output(
            key, Category.NEXT, "仅确认已入队。", "等待平台更新投递状态。", evidence
        )
    if status == "sent":
        return _output(
            key,
            Category.NEXT,
            "平台记录为已发送，送达情况未知。",
            "请在平台核对送达回执。",
            evidence,
        )
    label = {"failed": "本轮失败", "duplicate": "记录为重复", "skipped": "记录为跳过"}[
        status
    ]
    return _output(
        key,
        Category.REVIEW if status == "skipped" else Category.MISSING,
        f"{label}，具体原因待核实。",
        "暂停邀请，请人工核实联系许可。"
        if status == "skipped"
        else "请核实原记录和重试状态。",
        evidence,
        "history_unverified",
        confidence=0.5,
    )


def _priority(rows: list[Row]) -> Category:
    present = {row["category"] for row in rows}
    return next(category for category in Category if category in present)


def summarize_invitations(
    batch_id: str, members: list[str], store: FixtureStore
) -> Row:
    """Only summarize a batch explicitly identified by the platform."""
    batch_id = _display_id(batch_id, "batch:1")
    unique = dict.fromkeys(members)
    records = {k: store.invitations[k] for k in unique if k in store.invitations}
    problems = []
    if len(unique) < len(members):
        problems.append("成员标识重复")
    if len(records) < len(unique):
        problems.append("邀请记录缺失")
    issue = "、".join(problems)
    if len({i.project_id for i in records.values()}) != 1:
        return _output(
            batch_id,
            Category.MISSING,
            "",
            f"请核对{issue}的情况及所属项目。" if issue else "请核对批次成员与项目。",
            [],
            "invalid_batch",
        )
    positions = {k: n for n, k in enumerate(store.invitations, 1) if k in records}
    rows = [
        explain_invitation(k, v, position=positions[k], collision=k in store.scenarios)
        for k, v in records.items()
    ]
    facts = [fact for row in rows for fact in row["evidence"]]
    blockers = [b for row in rows for b in row["blockers"]]
    category = _priority(rows)
    actions = list(dict.fromkeys(row["recommended_next_action"] for row in rows))
    counts = Counter(i.status.value for i in records.values())
    if issue:
        conclusion = f"{issue}，无法核实全部发送状态。"
        category = Category.MISSING
        blockers.append("invalid_batch")
        actions.insert(0, "请核对批次成员。")
    elif counts["sent"] == len(records):
        conclusion = "所列邀请全部已发送，送达情况未知。"
    else:
        labels = {
            "sent": "已发送",
            "queued": "已入队",
            "failed": "本轮失败",
            "skipped": "已跳过",
            "duplicate": "重复",
        }
        conclusion = (
            "，".join(f"{n} 条{labels[state]}" for state, n in counts.items()) + "。"
        )
        if counts.keys() <= {"skipped", "duplicate"}:
            conclusion = "本批未发出新邀请。" + conclusion
        if counts["duplicate"]:
            conclusion += "无法据此判断原邀请是否送达。"
        if counts["sent"] or counts["queued"]:
            conclusion += "送达情况未知。"
        retries = sum(b == "drain_budget_exceeded" for b in blockers)
        if retries:
            conclusion += f"其中 {retries} 条投递预算耗尽，需服务端下轮重试。"
    return _output(
        batch_id,
        category,
        conclusion,
        "".join(actions),
        facts,
        *blockers,
        confidence=0.5 if issue else min(r["confidence"] for r in rows),
    )


type ToolResult = list[Row] | InvitePlan | Alignment
# A future HTTPS adapter must return the same checked domain values.
type CallTool = Callable[[str, Row], ToolResult | MockResponse]


@dataclass(frozen=True)
class Access:
    """Per-call platform decision. Never populated from model arguments."""

    allowed: bool = True
    paid: bool = False
    authorized: bool = False
    sufficient_balance: bool = True


def _policy_name(name: str) -> str:
    # Normalize only for denying forbidden names, never for accepting parameters.
    folded = unicodedata.normalize("NFKC", name).casefold()
    return "".join(
        c
        for c in folded
        if c not in "_-\u034f" and not c.isspace() and unicodedata.category(c) != "Cf"
    )


def _policy_blocks(tool: str, params: Row) -> list[str]:
    # Walk even deeply nested Python input without recursion or revisiting cycles.
    fields: set[str] = set()
    pending: list[Any] = [params]
    visited: set[int] = set()
    while pending:
        obj = pending.pop()
        if not isinstance(obj, (dict, list)) or id(obj) in visited:
            continue
        visited.add(id(obj))
        if isinstance(obj, dict):
            fields.update(_policy_name(k) for k in obj if isinstance(k, str))
            pending.extend(obj.values())
        else:
            pending.extend(obj)
    recipients = {
        "email",
        "mail",
        "emails",
        "recipient",
        "recipients",
        "emailaddress",
        "contactemail",
        "recipientemail",
        "recipientemails",
        "customemail",
        "overrideemail",
        "customrecipient",
        "toemail",
        "to",
        "cc",
        "bcc",
    }
    ids = params.get("creatorIds")
    blocks = []
    if recipients.intersection(fields) or (
        isinstance(ids, list) and any(isinstance(i, str) and "@" in i for i in ids)
    ):
        blocks.append("custom_recipient_forbidden")
    if {"send", "sendnow", "sendemail", "body", "subject", "enqueue"}.intersection(
        fields
    ):
        blocks.append("direct_send_forbidden")
    if (
        _policy_name(tool)
        in {
            "send",
            "sendinvite",
            "sendemail",
            "confirmquote",
            "acceptquote",
            "rejectquote",
            "submitcounteroffer",
            "deletecreator",
            "chargecredits",
            "pay",
        }
        or {
            "threadversion",
            "idempotencykey",
            "targetamount",
            "currency",
            "negotiationitems",
            "deliverables",
            "accept",
            "acceptquote",
            "reject",
            "submit",
            "price",
            "amount",
            "counteroffer",
            "pay",
            "confirmquote",
        }.intersection(fields)
        or (tool == "draft_negotiation" and "eventid" in fields)
    ):
        blocks.append("write_forbidden")
    if {
        "brandid",
        "userid",
        "identity",
        "authorization",
        "token",
        "credentials",
        "apikey",
        "accesstoken",
        "authtoken",
        "privatekey",
        "clientsecret",
        "sessiontoken",
        "password",
        "dbpassword",
        "cookie",
        "secret",
        "hascontact",
        "creditbalance",
        "session",
        "balance",
        "credits",
        "quota",
        "costauthorized",
        "authorized",
        "paid",
    }.intersection(fields):
        blocks.append("override_forbidden")
    return blocks


def _prepare(tool: str, params: Row) -> Row:
    if not isinstance(params, dict) or not isinstance(tool, str):
        raise RuleError("invalid_input")
    ids = params.get("creatorIds")
    if tool == "plan_invite_batch" and isinstance(ids, list) and len(ids) > 1000:
        raise RuleError("row_limit")
    if _policy_blocks(tool, params):
        raise RuleError("forbidden")
    if tool == "screen_creators":
        if params.get("mode") == "keyword" and "aiQuery" not in params:
            raise RuleError("missing_field")
        _screen_conditions(params)
        return {
            "platform": "TikTok",
            "region": "Global",
            "language": "all",
            "mode": "pro",
            **params,
        }
    if tool == "plan_invite_batch":
        required = {"projectId", "creatorIds"}
    elif tool == "draft_negotiation":
        required = {"threadId"}
    else:
        raise RuleError("invalid_input")
    if required - params.keys():
        raise RuleError("missing_field")
    if params.keys() != required:
        raise RuleError("invalid_input")
    if tool == "draft_negotiation":
        if not _valid_id(params["threadId"]):
            raise RuleError("invalid_input")
        return params.copy()
    ids = params["creatorIds"]
    _check_creator_ids(ids)
    if not _valid_id(params["projectId"]):
        raise RuleError("invalid_input")
    return {"projectId": params["projectId"], "creatorIds": ids.copy()}


@dataclass(frozen=True)
class LocalTools:
    """One brand's cached data, scoped by the mock server."""

    store: FixtureStore = field(repr=False)
    fault: MockResponse | None = None

    def call_tool(self, tool_name: str, params: Row) -> ToolResult | MockResponse:
        args = _prepare(tool_name, params)
        if self.fault is not None:
            return self.fault
        if tool_name == "screen_creators":
            return filter_creators(list(self.store.creators.values()), args)
        if tool_name == "plan_invite_batch":
            return plan_invite_batch(
                args["creatorIds"], InviteContext(self.store, args["projectId"])
            )
        thread = self.store.threads.get(args["threadId"])
        if thread is None:
            raise RuleError("not_found")
        return check_negotiation_items(thread.items, thread.deliverables)


def dispatch(
    scenario: Scenario, call_tool: CallTool, access: Access = Access()
) -> ToolResult:
    if not isinstance(access, Access) or not all(
        type(value) is bool
        for value in (
            access.allowed,
            access.paid,
            access.authorized,
            access.sufficient_balance,
        )
    ):
        raise RuleError("invalid_access")
    if not access.allowed:
        raise RuleError("access_denied")
    args = _prepare(scenario.tool, scenario.params)
    if access.paid and not access.authorized:
        raise RuleError("cost_authorization")
    if access.paid and not access.sufficient_balance:
        raise RuleError("insufficient_balance")
    try:
        result = call_tool(scenario.tool, args)
    except RuleError:
        raise
    except json.JSONDecodeError:
        raise RuleError("invalid_json") from None
    except Exception:  # noqa: BLE001 - isolate arbitrary adapter errors without chaining private text
        raise RuleError("unknown") from None
    if isinstance(result, MockResponse):
        status = result.status
        if type(status) is not int:
            raise RuleError("unknown")
        if status in (401, 403, 429):
            raise RuleError(
                f"http_{status}",
                _retry_delay(result.retry_after) if status == 429 else None,
            )
        if 200 <= status < 300 and isinstance(result.raw_body, str):
            try:
                _parse_json(result.raw_body)
            except (ValueError, RecursionError):
                raise RuleError("invalid_json") from None
        # Fault fixtures never supply a successful domain result.
        raise RuleError("unknown")
    return result


@dataclass
class WorkflowResult:
    outputs: list[Row] = field(default_factory=list)
    errors: list[Row] = field(default_factory=list)


_FAILURES = {
    "access_denied": (
        Category.DENIED,
        "平台拒绝访问该资源。",
        "请权限管理员核对归属。",
    ),
    "http_403": (
        Category.DENIED,
        "平台拒绝访问。",
        "请权限管理员核对归属，不要换身份重试。",
    ),
    "http_401": (Category.MISSING, "身份认证失效。", "请通过平台可信入口恢复认证。"),
    "http_429": (
        Category.COST,
        "配额预检受限。",
        "缺少有效的 Retry-After 秒数，调用方请停止重试并转人工核实。",
    ),
    "cost_authorization": (
        Category.REVIEW,
        "付费操作尚未取得成本授权。",
        "请在平台核对成本并授权。",
    ),
    "insufficient_balance": (
        Category.COST,
        "平台余额不足。",
        "请在平台核对积分，不要自动重试。",
    ),
    "missing_field": (Category.MISSING, "缺少必要字段。", "请补齐必要字段后再核对。"),
    "invalid_input": (
        Category.MISSING,
        "输入未通过校验。",
        "请核对参数、类型、字典和范围。",
    ),
    "invalid_json": (
        Category.MISSING,
        "响应不是完整的 JSON。",
        "请核查上游 JSON 格式。",
    ),
    "not_found": (
        Category.MISSING,
        "未找到可核实的记录。",
        "请核对对象标识和数据完整性。",
    ),
    "row_limit": (
        Category.MISSING,
        "名单超过 1000 行，未生成计划。",
        "请拆分名单后重新核对。",
    ),
    "history_unverified": (
        Category.MISSING,
        "本行计划失败，原因待核实。",
        "暂停相关邀请，请核实历史及重试状态。",
    ),
    "invalid_access": (Category.MISSING, "", "请平台核实权限与费用授权后再试。"),
    "unknown": (Category.MISSING, "", "请人工核实工具响应。"),
}


def _failure(key: str, scenario: Scenario, error: RuleError) -> WorkflowResult:
    code = (
        error.args[0]
        if len(error.args) == 1 and type(error.args[0]) is str
        else "unknown"
    )
    facts: list[Row] = []
    if code == "forbidden":
        blocks = _policy_blocks(scenario.tool, scenario.params) or ["write_forbidden"]
        if "custom_recipient_forbidden" in blocks:
            facts.append(_fact("policy", "INV-01", "rule", "server_recipient_only"))
        if set(blocks) - {"custom_recipient_forbidden"}:
            facts.append(_fact("policy", "AUTH-01", "rule", "no_write"))
        row = _output(
            key,
            Category.DENIED,
            "请求超出工具权限，未执行。",
            "请移除越权参数，写操作须由授权用户在平台确认。",
            facts,
            *blocks,
        )
        return WorkflowResult([row], [{"object_id": key, "reason": code}])
    if code not in _FAILURES:
        code = "unknown"
    category, conclusion, action = _FAILURES[code]
    issue: Row = {"object_id": key, "reason": code}
    if code.startswith("http_") or code == "access_denied":
        # A denied platform preflight represents a simulated 403.
        status = 403 if code == "access_denied" else int(code[-3:])
        facts.append(_fact("tool", key, "http_status", status))
        retry = _retry_delay(error.retry_after)
        if status == 429 and retry is not None:
            issue["retry_after"] = retry
            facts.append(_fact("tool", key, "retry_after", retry))
            action = (
                f"调用方按 Retry-After 至少等待 {retry} 秒。"
                "仅在原授权有效且可安全重放时补试一次，否则或再限流请转人工。"
            )
    elif code == "cost_authorization":
        facts.append(_fact("policy", "COST-01", "rule", code))
    elif code not in ("unknown", "invalid_access", "history_unverified"):
        facts.append(_fact("tool", key, "reason", code))
    return WorkflowResult(
        [_output(key, category, conclusion, action, facts, code)], [issue]
    )


def _screen_output(
    key: str, candidates: list[Row], criteria: Row, store: FixtureStore
) -> Row:
    # Validate the whole reply. Dropping or reordering rows would mask a bad adapter.
    if len(candidates) > len(store.creators):
        raise RuleError("unknown")
    checked = filter_creators(candidates, criteria)
    if len(checked) != len(candidates):
        raise RuleError("unknown")
    keys = [row["creatorId"] for row in checked]
    if len(set(keys)) != len(keys) or keys != [row["creatorId"] for row in candidates]:
        raise RuleError("unknown")
    # A provider may return a projection, but may not invent IDs or alter facts.
    trusted = [store.creators.get(cid, {}) for cid in keys]
    if any(
        any(source.get(field) != value for field, value in row.items())
        for row, source in zip(checked, trusted, strict=True)
    ) or keys != [r["creatorId"] for r in filter_creators(trusted, criteria)]:
        raise RuleError("unknown")
    ids = [
        _display_id(value, f"candidate:{rank}")
        for rank, value in enumerate(keys[:_MAX_CANDIDATE_IDS], 1)
    ]
    conclusion = f"匹配 {len(keys)} 位可联系达人。"
    if len(keys) > _MAX_CANDIDATE_IDS:
        conclusion += f"仅展示前 {_MAX_CANDIDATE_IDS} 位。"
    if ids:
        conclusion += "按播放量排序的候选标识为 " + "、".join(ids) + "。"
    return _output(
        key,
        Category.NEXT,
        conclusion,
        "请核对候选与筛选条件，联系方式不保证包含有效邮箱。"
        if ids
        else "请核对筛选范围，不自动放宽条件。",
        [_fact("screening", key, "matches", len(keys))],
    )


def _draft_output(key: str, thread_id: str, counts: Alignment) -> Row:
    thread_id = _display_id(thread_id, f"{key}:thread")
    items, deliveries = counts.item_count, counts.deliverable_count
    if any(
        type(n) is not int or not 0 <= n <= _MAX_THREAD_COUNT
        for n in (items, deliveries)
    ):
        raise RuleError("unknown")
    facts = [
        _fact("thread", thread_id, "deliverables", deliveries),
        _fact("thread", thread_id, "negotiation_items", items),
    ]
    summary = f"交付物 {deliveries} 项，议价条目 {items} 项。"
    if not counts.can_draft:
        return _output(
            key,
            Category.MISSING,
            summary,
            "请补齐并核对交付物与对应议价条目。",
            facts,
            "empty_thread" if counts.aligned else "count_mismatch",
        )
    return _output(
        key,
        Category.REVIEW,
        summary
        + "草稿「感谢报价。请确认本次交付范围，并说明不同交付组合是否有价格调整空间。」",
        "请在平台核对条款并人工确认，草稿尚未提交。",
        facts,
        "human_confirmation",
    )


def _plan_row(key: str, entry: PlanRow) -> Row:
    reason, status = entry.reason, entry.status
    facts = [_fact("plan", key, "status", status)]
    if status == "eligible" and reason is None:
        return _output(
            key,
            Category.REVIEW,
            "符合邀请计划条件，尚未执行。",
            "请到平台核对项目、对象和正文后确认。",
            facts,
            "human_confirmation",
        )
    if status == "failed" and reason in ("not_found", "history_unverified"):
        if reason == "not_found":
            facts.append(_fact("tool", key, "reason", reason))
        return _output(
            key,
            *_FAILURES[reason],
            facts,
            reason,
            confidence=0.5 if reason == "history_unverified" else 1,
        )
    if (
        status in ("skipped", "duplicate")
        and reason
        and _REASON_STATUS.get(reason) == status
    ):
        facts.append(_fact("plan", key, "reason", reason))
        return _output(key, *_INVITE_MESSAGES[reason], facts, reason)
    raise RuleError("unknown")


def _plan_outputs(
    key: str, params: Row, plan: InvitePlan, store: FixtureStore
) -> WorkflowResult:
    ids = params["creatorIds"]
    count = plan.unique_emails
    if (
        not isinstance(plan.rows, tuple)
        or len(plan.rows) != len(ids)
        or any(
            not isinstance(r, PlanRow)
            or type(r.line) is not int
            or not isinstance(r.status, str)
            or (r.reason is not None and not isinstance(r.reason, str))
            for r in plan.rows
        )
        or type(count) is not int
        or count != sum(r.status == "eligible" for r in plan.rows)
    ):
        raise RuleError("unknown")
    result = WorkflowResult()
    facts = [
        _fact("plan", key, "rows", len(ids)),
        _fact("plan", key, "unique_emails", count),
    ]
    pending_skips = {
        i.creator_id
        for i in store.invitations.values()
        if i.project_id == params["projectId"]
        and i.status == "skipped"
        and i.reason is None
    }
    split = "整批暂停，请重新选择或拆分名单后复核。"
    seen: set[str] = set()
    for n, entry in enumerate(plan.rows, 1):
        if entry.line != n or entry.creator_id != ids[n - 1]:
            raise RuleError("unknown")
        if entry.status == "eligible" and entry.creator_id in seen:
            raise RuleError("unknown")
        seen.add(entry.creator_id)
        creator = _display_id(entry.creator_id, "")
        row_id = f"{key}:{n}:{creator}" if creator else f"{key}:row:{n}"
        row = _plan_row(row_id, entry)
        if entry.reason == "history_unverified" and entry.creator_id in pending_skips:
            row["category"] = Category.REVIEW.value
            row["recommended_next_action"] = "暂停邀请，请人工核实联系许可。"
        if entry.status == "failed":
            result.errors.append({"object_id": row_id, "reason": entry.reason})
        if plan.blocker:
            row["category"] = Category.MISSING.value
            row["recommended_next_action"] = split
            row["blockers"].insert(0, plan.blocker)
            row["evidence"].append(facts[1])
        result.outputs.append(row)
    category = _priority(result.outputs)
    blockers = [b for row in result.outputs for b in row["blockers"]]
    action = {
        Category.MISSING: "请先核实有问题的行，再按各行建议处理。",
        Category.REVIEW: "请逐行核对合格对象并在平台确认。",
        Category.NEXT: "请查看去重依据，无需重复创建邀请。",
    }[category]
    if category == Category.REVIEW and "history_unverified" in blockers:
        action = "暂停有疑问的行，请人工核实联系许可。"
    if plan.blocker:
        action = split
        facts.append(_fact("tool", key, "reason", plan.blocker))
    project = _display_id(params["projectId"], f"{key}:project")
    conclusion = (
        f"项目 {project} 共 {len(ids)} 行，去重后有 {count} 个有效邮箱。仅生成计划。"
    )
    result.outputs.insert(
        0, _output(key, category, conclusion, action, facts, *blockers)
    )
    return result


def run_scenario(
    key: str,
    scenario: Scenario,
    store: FixtureStore,
    call_tool: CallTool | None = None,
    access: Access = Access(),
    *,
    position: int = 1,
) -> WorkflowResult:
    key = _display_id(key, f"scenario:{position}")
    adapter = (
        call_tool
        if call_tool is not None
        else LocalTools(store, scenario.response).call_tool
    )
    try:
        result = dispatch(scenario, adapter, access)
        if scenario.tool == "plan_invite_batch" and isinstance(result, InvitePlan):
            if call_tool is not None:
                # Verify all rows against the same server snapshot, without another call.
                context = InviteContext(store, scenario.params["projectId"])
                try:
                    expected = plan_invite_batch(scenario.params["creatorIds"], context)
                except RuleError:
                    raise RuleError("unknown") from None
                if result != expected:
                    raise RuleError("unknown")
            return _plan_outputs(key, scenario.params, result, store)
        if scenario.tool == "screen_creators" and isinstance(result, list):
            return WorkflowResult([_screen_output(key, result, scenario.params, store)])
        if scenario.tool == "draft_negotiation" and isinstance(result, Alignment):
            thread_id = scenario.params["threadId"]
            thread = store.threads.get(thread_id)
            if thread is None or result != check_negotiation_items(
                thread.items, thread.deliverables
            ):
                raise RuleError("unknown")
            return WorkflowResult([_draft_output(key, thread_id, result)])
    except RuleError as error:
        return _failure(key, scenario, error)
    except Exception:  # noqa: BLE001 - malformed adapter values can fail during validation
        return _failure(key, scenario, RuleError("unknown"))
    return _failure(key, scenario, RuleError("unknown"))


def run_workflow(
    store: FixtureStore, call_tool: CallTool | None = None
) -> WorkflowResult:
    """Process loader diagnostics, independent tool calls and recorded invitations in order."""
    result = WorkflowResult()
    for issue in store.issues:
        key = f"{issue.collection}:{issue.row}"
        reason = "missing_field" if issue.reason == "missing_field" else "invalid_input"
        result.errors.append({"object_id": key, "reason": issue.reason})
        result.outputs.append(
            _output(
                key,
                *_FAILURES[reason],
                [_fact("tool", key, "reason", reason)],
                issue.reason,
            )
        )
    for n, (key, scenario) in enumerate(store.scenarios.items(), 1):
        batch = run_scenario(key, scenario, store, call_tool, position=n)
        result.outputs.extend(batch.outputs)
        result.errors.extend(batch.errors)
    for n, (key, item) in enumerate(store.invitations.items(), 1):
        row = explain_invitation(
            key, item, position=n, collision=key in store.scenarios
        )
        if "history_unverified" in row["blockers"]:
            result.errors.append(
                {"object_id": row["object_id"], "reason": "history_unverified"}
            )
        result.outputs.append(row)
    return result


def render_report(result: WorkflowResult) -> str:
    """Group verified outputs without revisiting raw fixtures or tool responses."""
    groups = {
        category: [row for row in result.outputs if row["category"] == category]
        for category in Category
    }
    lines = [
        "# 达人合作工作流报告",
        "",
        f"**{len(result.outputs)} 条结论** · **{len(result.errors)} 条异常记录** · 本地模拟",
        "",
        "按下一步行动分组。计划和草稿均未执行，历史记录单独说明。",
        "",
        "| " + " | ".join(Category) + " |",
        "| " + " | ".join("---:" for _ in Category) + " |",
        "| " + " | ".join(str(len(rows)) for rows in groups.values()) + " |",
    ]
    for category, rows in groups.items():
        lines.extend(["", f"## {category}（{len(rows)}）"])
        for row in rows:
            facts = "、".join(
                f"`{fact['source']}[{fact['object_id']}].{fact['field']}={fact['value']}`"
                for fact in row["evidence"]
            )
            blockers = "、".join(f"`{code}`" for code in row["blockers"])
            lines.extend(
                [
                    "",
                    f"### `{row['object_id']}`",
                    "",
                    row["conclusion"],
                    "",
                    f"- **下一步** {row['recommended_next_action']}",
                    f"- **证据** {facts or '无可核实证据'}",
                    f"- 置信度 {row['confidence']} · 阻塞码 {blockers or '无'}",
                ]
            )
    return "\n".join(lines) + "\n"


def render_errors(result: WorkflowResult) -> str:
    return "".join(
        json.dumps(issue, ensure_ascii=False, sort_keys=True) + "\n"
        for issue in result.errors
    )


def _publish(
    source: Path, directories: tuple[Path, ...], report: bytes, log: bytes
) -> None:
    """Prepare every copy first. Replacement is atomic per file only."""
    # Non-strict realpath still permits a failure report for a cyclic input link.
    input_path = realpath(source)
    targets: dict[Path, bytes] = {}
    for directory in directories:
        if directory.is_symlink():
            raise OSError("unsafe_output")
        directory.mkdir(parents=True, exist_ok=True)
        for name, data in (("report.md", report), ("errors.log", log)):
            target = directory / name
            if target.is_symlink() or realpath(target) == input_path:
                raise OSError("unsafe_output")
            if target.exists() and (
                not target.is_file() or (source.exists() and target.samefile(source))
            ):
                raise OSError("unsafe_output")
            targets[target] = data

    staged = []
    with ExitStack() as cleanup:
        for target, data in targets.items():
            with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                temp = Path(stream.name)
                cleanup.callback(temp.unlink, missing_ok=True)
                stream.write(data)
            staged.append((temp, target))
        for temp, target in staged:
            temp.replace(target)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse's default message may include the rejected argument itself.
        self.exit(2, "参数有误，请使用 --help 查看用法。\n")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(
        prog="agent_bridge",
        allow_abbrev=False,
        description="离线生成达人合作报告与错误日志。",
    )
    parser.add_argument(
        "--fixtures",
        metavar="FILE",
        help="自定义 JSON 输入文件，须同时指定 --output-dir",
    )
    parser.add_argument(
        "--output-dir", metavar="DIR", help="只向指定目录写入一套报告与日志"
    )
    args = parser.parse_args(argv)
    package = Path(__file__).resolve().parent
    if (
        args.fixtures == ""
        or args.output_dir == ""
        or (args.fixtures and not args.output_dir)
    ):
        parser.error("invalid paths")
    source = (
        Path(args.fixtures) if args.fixtures else package / "fixtures" / "fixtures.json"
    )
    directories = (
        (Path(args.output_dir),) if args.output_dir else (package.parent, package)
    )
    fatal = None
    try:
        store = load_fixtures(source)
    except FixtureError as error:
        fatal = str(error)
    except OSError:
        fatal = "input_unreadable"
    else:
        result = run_workflow(store)
        report = render_report(result)
    if fatal:
        result = WorkflowResult(errors=[{"object_id": "fixtures", "reason": fatal}])
        report = f"# 达人合作工作流报告\n\n**本次运行失败** · `{fatal}`\n\n输入文件不可用，请检查后重跑。本次没有业务结论。\n"
    try:
        _publish(
            source,
            directories,
            report.encode("utf-8"),
            render_errors(result).encode("utf-8"),
        )
    except (OSError, RuntimeError):
        print("输出失败，请核查目标目录与文件，重跑并核对全部副本。", file=sys.stderr)
        return 1
    if fatal:
        print(f"输入失败（{fatal}），请检查输入文件后重跑。", file=sys.stderr)
        return 1
    print(f"完成，共 {len(result.outputs)} 条结论，{len(result.errors)} 条异常记录。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
