"""Local data boundary for the creator workflow (Python 3.12)."""

import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import isfinite
from pathlib import Path
from typing import Any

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


@dataclass(frozen=True)
class FixtureStore:
    reference_time: datetime
    projects: dict[str, Project]
    creators: dict[str, Row]
    _contacts: dict[str, str] = field(repr=False)
    invitations: dict[str, Invitation]
    issues: tuple[FixtureIssue, ...]

    def blocked_creators(self, project_id: str) -> set[str]:
        """A pending server retry must not create a second invitation."""
        return {
            i.creator_id
            for i in self.invitations.values()
            if i.project_id == project_id
            and (i.status in ("queued", "sent") or i.reason == "drain_budget_exceeded")
        }

    def email_key(self, creator_id: str) -> str | None:
        """Server-only comparison key. Never return it as a tool result."""
        if self.creators.get(creator_id, {}).get("hasContact") is not True:
            return None
        address = self._contacts.get(creator_id, "").strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", address):
            return None
        local, domain = address.split("@")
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


def _invitation(row: Row) -> Invitation:
    project, creator, status = row["projectId"], row["creatorId"], row["status"]
    if not _valid_id(project) or not _valid_id(creator):
        raise FixtureError("invalid_input")
    reason = row.get("reason")
    try:
        status = InvitationStatus(status)
    except ValueError:
        raise FixtureError("invalid_input") from None
    if reason == "drain_budget_exceeded" and status != "failed":
        raise FixtureError("invalid_input")
    if reason is not None and not _valid_id(reason):
        raise FixtureError("invalid_input")
    return Invitation(project, creator, status, reason)


def _valid_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "@" not in value
        and not any(c.isspace() for c in value)
    )


def _index[T](
    rows: list[Row],
    collection: str,
    key: str,
    parse: Callable[[Row], T],
    issues: list[FixtureIssue],
) -> dict[str, T]:
    """Quarantine every copy of a conflicting primary key, even the first."""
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


def load_fixtures(path: Path) -> FixtureStore:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise FixtureError("invalid_json") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("metadata"), dict):
        raise FixtureError("missing_field")
    try:
        now = _timestamp(raw["metadata"]["referenceTime"])
    except KeyError:
        raise FixtureError("missing_field") from None
    except ValueError:
        raise FixtureError("invalid_reference_time") from None
    for key in (
        "creators",
        "serverContacts",
        "projects",
        "negotiationThreads",
        "invitationResults",
        "scenarios",
        "mockResponses",
    ):
        if not isinstance(raw.get(key), list):
            raise FixtureError("invalid_collection")
    issues: list[FixtureIssue] = []
    projects = _index(
        raw["projects"],
        "projects",
        "projectId",
        lambda row: Project(row["projectId"], now >= _timestamp(row["expiresAt"])),
        issues,
    )
    creators = _index(raw["creators"], "creators", "creatorId", _creator, issues)
    contacts = _index(
        raw["serverContacts"],
        "serverContacts",
        "creatorId",
        lambda row: row["email"] if isinstance(row["email"], str) else "",
        issues,
    )
    invitations = _index(
        raw["invitationResults"],
        "invitationResults",
        "invitationId",
        _invitation,
        issues,
    )
    return FixtureStore(now, projects, creators, contacts, invitations, tuple(issues))
