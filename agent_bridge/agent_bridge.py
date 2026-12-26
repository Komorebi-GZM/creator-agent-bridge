"""Local data boundary for the creator workflow (Python 3.12)."""

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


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


@dataclass(frozen=True)
class FixtureStore:
    reference_time: datetime
    projects: dict[str, Project]
    issues: tuple[FixtureIssue, ...]


type Row = dict[str, Any]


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
    return FixtureStore(now, projects, tuple(issues))
