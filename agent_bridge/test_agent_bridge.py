"""Offline checks against the same fixture boundary used by the workflow."""

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import agent_bridge as bridge

SAMPLE = Path(__file__).with_name("fixtures") / "fixtures.json"


def document() -> dict[str, Any]:
    return {
        "metadata": {"referenceTime": "2026-01-15T08:00:00+08:00"},
        "creators": [],
        "serverContacts": [],
        "projects": [],
        "negotiationThreads": [],
        "invitationResults": [],
        "scenarios": [],
        "mockResponses": [],
    }


class FixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "input.json"
        self.data = document()

    def load(self) -> bridge.FixtureStore:
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        return bridge.load_fixtures(self.path)

    def test_reference_clock_respects_offset(self) -> None:
        loaded = self.load()
        self.assertEqual(loaded.reference_time, datetime(2026, 1, 15, tzinfo=UTC))

    def test_naive_reference_time_must_not_use_machine_timezone(self) -> None:
        self.data["metadata"]["referenceTime"] = "2026-01-15T08:00:00"
        with self.assertRaisesRegex(ValueError, "^invalid_reference_time$"):
            self.load()

    def test_missing_clock_stops_with_a_safe_code(self) -> None:
        self.data["metadata"] = {}
        with self.assertRaisesRegex(ValueError, "^missing_field$"):
            self.load()

    def test_malformed_file_does_not_expose_raw_json(self) -> None:
        self.path.write_text('{"private":"untrusted",', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "^invalid_json$"):
            bridge.load_fixtures(self.path)

    def test_collection_must_be_an_array(self) -> None:
        self.data["creators"] = {}
        with self.assertRaisesRegex(ValueError, "^invalid_collection$"):
            self.load()

    def test_deadline_is_exclusive_even_across_offsets(self) -> None:
        self.data["projects"] = [
            {"projectId": "p1", "expiresAt": "2026-01-14T19:00:00-05:00"},
            {"projectId": "p2", "expiresAt": "2026-01-15T00:00:01Z"},
        ]
        projects = self.load().projects
        self.assertEqual(set(projects), {"p1", "p2"})
        self.assertTrue(projects["p1"].expired)
        self.assertFalse(projects["p2"].expired)

    def test_bad_deadlines_do_not_hide_valid_projects(self) -> None:
        self.data["projects"] = [
            {"projectId": "missing"},
            {"projectId": "local", "expiresAt": "2026-01-20T12:00:00"},
            {"projectId": "ok", "expiresAt": "2026-01-20T12:00:00Z"},
        ]
        store = self.load()
        self.assertEqual(list(store.projects), ["ok"])
        self.assertEqual(
            [(e.row, e.reason) for e in store.issues],
            [(1, "missing_field"), (2, "invalid_time")],
        )

    def test_duplicate_keys_quarantine_all_copies_without_hiding_neighbors(
        self,
    ) -> None:
        self.data["projects"] = [
            {"projectId": p, "expiresAt": "2026-01-20T12:00:00Z"}
            for p in ["p1", "p2", "p1", "p1"]
        ]
        store = self.load()
        self.assertEqual(list(store.projects), ["p2"])
        self.assertEqual(
            [e.row for e in store.issues if e.reason == "duplicate_id"], [1, 3, 4]
        )

    def test_malformed_rows_do_not_leak_values_into_issues(self) -> None:
        self.data["projects"] = [None, {}, {"projectId": "hidden@example.invalid"}]
        issues = self.load().issues
        self.assertEqual(len(issues), 3)
        self.assertNotIn("hidden", repr(issues))
