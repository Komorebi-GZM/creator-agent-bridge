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

    def test_creator_fields_cannot_override_server_contacts(self) -> None:
        self.data["creators"] = [
            {
                "creatorId": "a",
                "name": "小雨",
                "hasContact": True,
                "email": "rogue@example.invalid",
                "extra": {"private": "secret"},
            },
            {"creatorId": "b", "name": "河岸", "hasContact": True},
        ]
        self.data["serverContacts"] = [
            {"creatorId": "a", "email": "  Lin+work@EXAMPLE.INVALID "}
        ]
        store = self.load()
        self.assertIn("a", store.creators)
        self.assertEqual(store.creators["a"]["name"], "小雨")
        self.assertNotIn("email", store.creators["a"])
        self.assertNotIn("extra", store.creators["a"])
        self.assertNotIn("@", repr(store))
        self.assertEqual(store.email_key("a"), "Lin+work@example.invalid")
        self.assertIsNone(store.email_key("b"))
        self.assertIn("b", store.creators)

    def test_only_explicit_contact_flag_allows_email_resolution(self) -> None:
        self.data["creators"] = [
            {"creatorId": "no", "name": "甲", "hasContact": False},
            {"creatorId": "number", "name": "乙", "hasContact": 1},
            {"creatorId": "missing", "name": "丙"},
        ]
        self.data["serverContacts"] = [
            {"creatorId": key, "email": "demo@example.invalid"}
            for key in ("no", "number", "missing", "unknown")
        ]
        store = self.load()
        self.assertEqual(
            [e.reason for e in store.issues], ["invalid_input", "missing_field"]
        )
        for key in ("no", "number", "missing", "unknown"):
            self.assertIsNone(store.email_key(key))

    def test_invalid_or_ambiguous_contacts_cannot_supply_a_recipient(self) -> None:
        self.data["creators"] = [
            {"creatorId": key, "name": key, "hasContact": True}
            for key in ("a", "b", "c", "d")
        ]
        self.data["serverContacts"] = [
            {"creatorId": "a", "email": "one@example.invalid"},
            {"creatorId": "a", "email": "two@example.invalid"},
            {"creatorId": "b", "email": "b at example.invalid"},
            {"creatorId": "c", "email": "two@@example.invalid"},
            {"creatorId": "d", "email": "two@example.invalid"},
        ]
        store = self.load()
        self.assertEqual(
            [e.row for e in store.issues if e.reason == "duplicate_id"], [1, 2]
        )
        for key in ("a", "b", "c"):
            self.assertIsNone(store.email_key(key))
        self.assertEqual(store.email_key("d"), "two@example.invalid")

    def test_structured_or_private_values_cannot_escape_in_public_fields(self) -> None:
        self.data["creators"] = [
            {
                "creatorId": "a",
                "hasContact": True,
                "name": {"email": "x@example.invalid"},
            },
            {"creatorId": "b", "hasContact": True, "name": "x@example.invalid"},
            {
                "creatorId": "c",
                "hasContact": True,
                "name": "valid",
                "followers": "x@example.invalid",
            },
            {
                "creatorId": "d",
                "hasContact": True,
                "name": "正常记录",
                "avgViews": 12.5,
            },
        ]
        loaded = self.load()
        self.assertEqual(list(loaded.creators), ["d"])
        self.assertEqual(loaded.creators["d"]["avgViews"], 12.5)
        self.assertNotIn("@", repr(loaded))

    def test_history_reserves_only_live_or_sent_invitations_for_same_project(
        self,
    ) -> None:
        self.data["invitationResults"] = [
            {
                "invitationId": f"i{n}",
                "projectId": project,
                "creatorId": creator,
                "status": status,
                "reason": reason,
            }
            for n, (project, creator, status, reason) in enumerate(
                [
                    ("p", "a", "skipped", "no_email"),
                    ("p", "a", "queued", None),
                    ("p", "b", "sent", None),
                    ("p", "c", "failed", "drain_budget_exceeded"),
                    ("p", "d", "skipped", "no_email"),
                    ("p", "e", "duplicate", "duplicate_email"),
                    ("other", "f", "queued", None),
                ]
            )
        ]
        store = self.load()
        self.assertEqual(len(store.invitations), 7)
        self.assertEqual(store.blocked_creators("p"), {"a", "b", "c"})
        self.assertEqual(store.blocked_creators("other"), {"f"})
        self.assertEqual(store.invitations["i3"].status, "failed")

    def test_invalid_execution_state_and_missing_fields_are_isolated(self) -> None:
        self.data["invitationResults"] = [
            {
                "invitationId": "i",
                "projectId": "p",
                "creatorId": "c",
                "status": "eligible",
            },
            {"invitationId": "j", "creatorId": "c", "status": "queued"},
            {
                "invitationId": "k",
                "projectId": "p",
                "creatorId": "z",
                "status": "sent",
                "reason": "drain_budget_exceeded",
            },
        ]
        store = self.load()
        self.assertEqual(
            [i.reason for i in store.issues],
            ["invalid_input", "missing_field", "invalid_input"],
        )
        self.assertFalse(store.invitations)
