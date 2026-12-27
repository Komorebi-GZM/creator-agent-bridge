"""Offline checks against the same fixture boundary used by the workflow."""

import json
import re
import shutil
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import Mock, patch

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

    def test_nonstandard_numeric_constants_make_the_file_invalid_json(self) -> None:
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant):
                self.data["metadata"]["note"] = constant
                self.path.write_text(
                    json.dumps(self.data).replace(json.dumps(constant), constant)
                )
                with self.assertRaisesRegex(bridge.FixtureError, "^invalid_json$"):
                    bridge.load_fixtures(self.path)
                self.assertEqual(self.load().reference_time.year, 2026)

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

    def test_bad_email_type_is_logged_and_cannot_enter_the_plan(self) -> None:
        self.data["projects"] = [
            {"projectId": "p", "expiresAt": "2027-01-01T00:00:00Z"}
        ]
        self.data["creators"] = [{"creatorId": "c", "hasContact": True}]
        self.data["serverContacts"] = [{"creatorId": "c", "email": 12345}]
        self.data["scenarios"] = [
            {
                "scenarioId": "s",
                "tool": "plan_invite_batch",
                "params": {"projectId": "p", "creatorIds": ["c"]},
            }
        ]
        result = bridge.run_workflow(self.load())
        self.assertEqual(
            result.errors,
            [{"object_id": "serverContacts:1", "reason": "invalid_input"}],
        )
        self.assertEqual(result.outputs[-1]["blockers"], ["no_email"])
        self.assertNotIn("12345", repr(result))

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

    def test_unverified_text_reasons_preserve_only_known_execution_status(self) -> None:
        for status in ("failed", "duplicate", "skipped"):
            for reason in ("", "   ", "private marker", "private_marker"):
                with self.subTest(status=status, reason=reason):
                    self.data["invitationResults"] = [
                        {
                            "invitationId": "i",
                            "creatorId": "c",
                            "projectId": "p",
                            "status": status,
                            "reason": reason,
                        }
                    ]
                    store = self.load()
                    self.assertIn("i", store.invitations)
                    self.assertIsNone(store.invitations["i"].reason)
                    self.assertIn(("p", "c"), store.uncertain_history)
                    row = bridge.run_workflow(store).outputs[0]
                    self.assertEqual(row["confidence"], 0.5)
                    self.assertEqual([f["value"] for f in row["evidence"]], [status])
                    self.assertNotIn("private", repr(row))
        self.data["invitationResults"][0]["reason"] = {"raw": "private"}
        self.assertFalse(self.load().invitations)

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

    def test_threads_preserve_mismatches_for_business_review(self) -> None:
        self.data["negotiationThreads"] = [
            {"threadId": "incomplete", "deliverables": ["video"]},
            {
                "threadId": "mismatch",
                "deliverables": ["video", "live"],
                "negotiationItems": [{"price": 500}],
            },
        ]
        store = self.load()
        self.assertEqual(
            [(i.collection, i.row, i.reason) for i in store.issues],
            [("negotiationThreads", 1, "missing_field")],
        )
        thread = store.threads["mismatch"]
        self.assertEqual(thread.deliverables, ["video", "live"])
        self.assertEqual(thread.items, [{"price": 500}])

    def test_fault_is_bound_to_one_scenario_not_to_tool_parameters(self) -> None:
        self.data["mockResponses"] = [
            {"responseId": "bad", "status": 200, "rawBody": "{broken"},
            {"responseId": "quota", "status": 429, "retryAfter": 12},
        ]
        self.data["scenarios"] = [
            {
                "scenarioId": "a",
                "tool": "screen_creators",
                "params": {},
                "mockResponseId": "bad",
            },
            {
                "scenarioId": "b",
                "tool": "screen_creators",
                "params": {},
                "mockResponseId": "quota",
            },
            {"scenarioId": "c", "tool": "screen_creators", "params": {}},
        ]
        store = self.load()
        self.assertEqual(list(store.scenarios), ["a", "b", "c"])
        bad, quota = store.scenarios["a"].response, store.scenarios["b"].response
        if bad is None or quota is None:
            self.fail("injected responses must be present")
        self.assertEqual(bad.raw_body, "{broken")
        self.assertEqual(quota.retry_after, 12)
        self.assertIsNone(store.scenarios["c"].response)
        self.assertNotIn("broken", repr(store))

    def test_file_and_direct_tool_names_share_preflight_and_never_execute_writes(
        self,
    ) -> None:
        for tool, category, reason in [
            ("send", "越权拒绝", "forbidden"),
            ("send_invite", "越权拒绝", "forbidden"),
            ("confirm_quote", "越权拒绝", "forbidden"),
            ("screen_creators_typo", "需补信息", "invalid_input"),
            ("sendWindow", "需补信息", "invalid_input"),
        ]:
            with self.subTest(tool=tool):
                self.data["scenarios"] = [
                    {"scenarioId": "bad", "tool": tool, "params": {}},
                    {"scenarioId": "ok", "tool": "screen_creators", "params": {}},
                ]
                store = self.load()
                call = Mock(return_value=[])
                direct = bridge.run_scenario(
                    "bad", bridge.Scenario(tool, {}, None), store, call
                )
                call.assert_not_called()
                file = bridge.run_workflow(store, call)
                self.assertEqual(file.outputs[0], direct.outputs[0])
                self.assertEqual(file.outputs[0]["category"], category)
                self.assertEqual(file.errors, [{"object_id": "bad", "reason": reason}])
                self.assertEqual(file.outputs[1]["category"], "可推进")
                call.assert_called_once()
                self.assertEqual(call.call_args.args[0], "screen_creators")

    def test_rejected_scenarios_never_fall_back_to_normal_calls(self) -> None:
        self.data["mockResponses"] = [
            {"responseId": "r", "status": 401},
            {"responseId": "r", "status": 403},
        ]
        self.data["scenarios"] = [
            {
                "scenarioId": "s1",
                "tool": "screen_creators",
                "params": {},
                "mockResponseId": "r",
            },
            {"scenarioId": "s2", "tool": "send", "params": {}},
            {"scenarioId": "s3", "tool": "draft_negotiation"},
            {
                "scenarioId": "s4",
                "tool": "plan_invite_batch",
                "params": {"projectId": "p", "creatorIds": ["a", "a"]},
            },
        ]
        store = self.load()
        self.assertEqual(list(store.scenarios), ["s2", "s4"])
        self.assertEqual(store.scenarios["s4"].params["creatorIds"], ["a", "a"])
        self.assertEqual(
            [i.reason for i in store.issues],
            [
                "duplicate_id",
                "duplicate_id",
                "invalid_reference",
                "missing_field",
            ],
        )

    def test_non_list_thread_contents_are_not_counted_as_items(self) -> None:
        self.data["negotiationThreads"] = [
            {"threadId": "t", "deliverables": "abc", "negotiationItems": [1, 2, 3]},
            {"threadId": "u", "deliverables": [], "negotiationItems": {}},
        ]
        store = self.load()
        self.assertFalse(store.threads)
        self.assertEqual([e.row for e in store.issues], [1, 2])

    def test_http_denial_and_quota_survive_unusable_optional_metadata(self) -> None:
        for status in (401, 403, 429):
            with self.subTest(status=status):
                self.data["mockResponses"] = [
                    {
                        "responseId": "bad",
                        "status": status,
                        "retryAfter": False,
                        "rawBody": {"detail": "private_marker"},
                    }
                ]
                self.data["scenarios"] = [
                    {
                        "scenarioId": "one",
                        "tool": "screen_creators",
                        "params": {},
                        "mockResponseId": "bad",
                    }
                ]
                result = bridge.run_workflow(self.load())
                self.assertEqual(
                    result.errors, [{"object_id": "one", "reason": f"http_{status}"}]
                )
                self.assertNotIn("private_marker", repr(result))

    def test_invalid_fault_metadata_is_quarantined_without_exposing_body(self) -> None:
        self.data["mockResponses"] = [
            {"responseId": "a", "status": "429"},
            {"responseId": "b", "status": 200, "retryAfter": True},
            {"responseId": "c", "status": 200, "retryAfter": -1},
            {"responseId": "d", "status": 200, "rawBody": {"debug": "private"}},
            {"responseId": "e", "status": 700},
        ]
        self.data["scenarios"] = [
            {
                "scenarioId": "a",
                "tool": "screen_creators",
                "params": [],
                "mockResponseId": "a",
            }
        ]
        store = self.load()
        self.assertEqual(len(store.issues), 6)
        self.assertFalse(store.scenarios)
        self.assertNotIn("private", repr(store))

    def test_parameters_must_be_an_object_before_dispatch(self) -> None:
        self.data["scenarios"] = [
            {"scenarioId": "s", "tool": "screen_creators", "params": None}
        ]
        self.assertFalse(self.load().scenarios)


class SampleTests(unittest.TestCase):
    def sample(self) -> bridge.FixtureStore:
        self.assertTrue(SAMPLE.is_file(), "missing offline sample")
        return bridge.load_fixtures(SAMPLE)

    def test_sample_preserves_contact_and_history_boundaries(self) -> None:
        store = self.sample()
        self.assertEqual(store.email_key("c01"), store.email_key("c02"))
        self.assertIsNotNone(store.email_key("c01"))
        self.assertTrue(store.creators["c03"]["hasContact"])
        self.assertIsNone(store.email_key("c03"))
        self.assertEqual(store.blocked_creators("spring"), {"c04", "c05", "c06"})
        self.assertTrue(store.projects["winter"].expired)
        self.assertFalse(store.projects["spring"].expired)

    def test_both_platforms_have_contactable_candidates(self) -> None:
        store = self.sample()
        self.assertEqual(
            {c["platform"] for c in store.creators.values() if c["hasContact"]},
            {"TikTok", "Douyin"},
        )
        self.assertEqual(store.scenarios["default"].params, {})
        self.assertEqual(store.scenarios["china"].params["platform"], "Douyin")

    def test_sample_faults_leave_an_independent_valid_task(self) -> None:
        store = self.sample()
        self.assertEqual(
            [(i.collection, i.reason) for i in store.issues],
            [("creators", "missing_field")],
        )
        faults = [s.response for s in store.scenarios.values() if s.response]
        self.assertEqual({r.status for r in faults}, {200, 401, 403, 429})
        self.assertTrue(any(r.raw_body for r in faults if r.status == 200))
        last = list(store.scenarios.values())[-1]
        self.assertIsNone(last.response)
        self.assertIn(last.params["threadId"], store.threads)

    def test_sample_references_match_permitted_objects(self) -> None:
        store = self.sample()
        for row in store.invitations.values():
            self.assertIn(row.project_id, store.projects)
            self.assertIn(row.creator_id, store.creators)
        for scenario in store.scenarios.values():
            if scenario.tool == "plan_invite_batch":
                self.assertIn(scenario.params["projectId"], store.projects)
                self.assertLessEqual(
                    set(scenario.params["creatorIds"]), set(store.creators)
                )
            elif scenario.tool == "draft_negotiation":
                self.assertIn(scenario.params["threadId"], store.threads)

    def test_batch_example_does_not_mix_projects(self) -> None:
        invitations = self.sample().invitations
        skipped, duplicate = invitations["i1"], invitations["i2"]
        self.assertEqual(skipped.project_id, duplicate.project_id)
        self.assertEqual((skipped.status, skipped.reason), ("skipped", "no_email"))
        self.assertEqual(
            (duplicate.status, duplicate.reason), ("duplicate", "duplicate_email")
        )


class NegotiationTests(unittest.TestCase):
    def test_alignment_of_fixture_threads_is_quantity_only(self) -> None:
        threads = bridge.load_fixtures(SAMPLE).threads
        for key, counts, aligned, ready in (
            ("t1", (2, 2), True, True),
            ("t2", (1, 2), False, False),
            ("t3", (0, 0), True, False),
        ):
            with self.subTest(thread=key):
                thread = threads[key]
                result = bridge.check_negotiation_items(
                    thread.items, thread.deliverables
                )
                self.assertEqual((result.item_count, result.deliverable_count), counts)
                self.assertIs(result.aligned, aligned)
                self.assertIs(result.can_draft, ready)

    def test_text_and_mappings_cannot_masquerade_as_lists(self) -> None:
        for items, deliverables in (
            ("x", ["video"]),
            ([1], {"id": "x"}),
            ((1,), ["video"]),
        ):
            with (
                self.subTest(items=items, deliverables=deliverables),
                self.assertRaisesRegex(ValueError, "^invalid_input$"),
            ):
                bridge.check_negotiation_items(items, deliverables)

    def test_missing_list_requests_information(self) -> None:
        with self.assertRaisesRegex(bridge.RuleError, "^missing_field$"):
            bridge.check_negotiation_items(None, [])

    def test_no_amount_or_commercial_content_in_result(self) -> None:
        items = [{"price": 34567, "remark": "private"}]
        result = bridge.check_negotiation_items(items, ["video"])
        self.assertTrue(result.aligned)
        self.assertEqual(items, [{"price": 34567, "remark": "private"}])
        self.assertNotIn("34567", repr(result))


class ScreeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = bridge.load_fixtures(SAMPLE)
        self.rows = list(self.store.creators.values())

    def ids(self, criteria: bridge.Row) -> list[str]:
        return [r["creatorId"] for r in bridge.filter_creators(self.rows, criteria)]

    def test_defaults_rank_only_contactable_tiktok_creators(self) -> None:
        self.assertEqual(self.ids({}), ["c11", "c12", "c13"])

    def test_order_is_stable_with_missing_views_last_and_zero_before_missing(
        self,
    ) -> None:
        self.rows = [
            {
                "creatorId": key,
                "name": key,
                "platform": "TikTok",
                "hasContact": True,
                **values,
            }
            for key, values in (
                ("x", {}),
                ("z", {"avgViews": 0}),
                ("b", {"avgViews": 20}),
                ("a", {"avgViews": 20}),
            )
        ]
        self.assertEqual(self.ids({}), ["b", "a", "z", "x"])
        self.assertEqual([r["creatorId"] for r in self.rows], ["x", "z", "b", "a"])

    def test_non_boolean_or_missing_contact_is_excluded(self) -> None:
        base = self.store.creators["c11"]
        self.rows = [
            {**base, "hasContact": value} for value in (1, "true", None, False)
        ]
        self.rows.append({k: v for k, v in base.items() if k != "hasContact"})
        self.assertEqual(self.ids({}), [])

    def test_result_is_a_detached_projection_without_private_fields(self) -> None:
        row = {
            **self.store.creators["c11"],
            "email": "bad@example.invalid",
            "internal": "sensitive",
        }
        result = bridge.filter_creators([row], {})
        self.assertNotIn("internal", result[0])
        self.assertNotIn("email", result[0])
        result[0]["name"] = "edited"
        self.assertEqual(row["name"], "Studio Juniper")

    def test_platform_and_demographics_apply_together(self) -> None:
        self.assertEqual(
            self.ids({"platform": "Douyin", "gender": "female", "skinTone": "T3"}),
            ["c02"],
        )

    def test_supported_code_without_candidates_is_an_empty_result(self) -> None:
        self.assertEqual(self.ids({"region": "CN"}), [])
        self.assertEqual(self.ids({"platform": "Douyin", "gender": "male"}), [])

    def test_dictionaries_reject_unknown_values_even_on_empty_catalogue(self) -> None:
        self.rows = []
        for key, value in [
            ("platform", "tiktok"),
            ("region", " XX "),
            ("language", ""),
            ("gender", 1),
            ("skinTone", "T0"),
            ("mode", "other"),
        ]:
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(bridge.RuleError, "invalid_input"),
            ):
                self.ids({key: value})

    def test_keyword_only_matches_name_with_language_and_region(self) -> None:
        criteria = {
            "mode": "keyword",
            "aiQuery": "  STudIO ",
            "region": "GB",
            "language": "en",
        }
        self.assertEqual(self.ids(criteria), ["c12"])
        self.assertEqual(self.ids({**criteria, "language": "fr"}), [])
        self.assertEqual(self.ids({"mode": "keyword", "aiQuery": "c11"}), [])

    def test_keyword_uses_unicode_casefold(self) -> None:
        self.rows = [{**self.store.creators["c11"], "name": "Straße"}]
        self.assertEqual(self.ids({"mode": "keyword", "aiQuery": "STRASSE"}), ["c11"])
        self.assertEqual(self.ids({"mode": "keyword", "aiQuery": "road"}), [])

    def test_unsupported_or_ambiguous_conditions_are_rejected(self) -> None:
        for key in (
            "hasContact",
            "email",
            "city",
            "category",
            "balance",
            "threadVersion",
        ):
            with self.subTest(key=key), self.assertRaises(bridge.RuleError):
                self.ids({key: "value"})
        for bad in (
            {"mode": "keyword"},
            {"mode": "keyword", "aiQuery": "  "},
            {"mode": "keyword", "aiQuery": 1},
            {"aiQuery": "x"},
            {"mode": "pro", "aiQuery": "x"},
        ):
            with self.subTest(criteria=bad), self.assertRaises(bridge.RuleError):
                self.ids(bad)

    def test_china_example_includes_both_endpoints(self) -> None:
        params = self.store.scenarios["china"].params
        found = self.ids(params)
        self.assertEqual(
            found, ["c04", "c16", "c05", "c01", "c02", "c10", "c06", "c03"]
        )

    def test_view_bounds_do_not_round_or_match_missing_values(self) -> None:
        exact = self.ids(
            {"platform": "Douyin", "avgViewsMin": 32800.5, "avgViewsMax": 32800.5}
        )
        low = self.ids({"platform": "Douyin", "avgViewsMax": 32800.49})
        self.assertEqual(exact, ["c10"])
        self.assertEqual(low, ["c08", "c06", "c03"])

    def test_integer_valued_float_and_zero_are_valid_counts(self) -> None:
        self.assertEqual(
            self.ids({"followerMin": 82000.0, "followerMax": 82000}), ["c11"]
        )
        self.assertEqual(self.ids({"followerMax": 0}), [])

    def test_numeric_filters_do_not_coerce_invalid_types_or_infinity(self) -> None:
        for field in ("followerMin", "followerMax", "avgViewsMin", "avgViewsMax"):
            for value in (
                False,
                True,
                -1,
                None,
                "20",
                float("nan"),
                float("inf"),
                float("-inf"),
            ):
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(bridge.RuleError),
                ):
                    self.ids({field: value})
        with self.assertRaises(bridge.RuleError):
            self.ids({"followerMin": 1.5})

    def test_reversed_ranges_are_rejected_before_matching(self) -> None:
        self.rows = []
        for key in ("follower", "avgViews"):
            with self.subTest(key=key), self.assertRaises(bridge.RuleError):
                self.ids({key + "Min": 3, key + "Max": 2})

    def test_invalid_candidate_does_not_break_or_contaminate_other_matches(
        self,
    ) -> None:
        good = self.store.creators["c11"]
        self.rows = [
            {**good, "creatorId": "fake@example.invalid"},
            {**good, "name": None},
            {**good, "avgViews": False},
            {k: v for k, v in good.items() if k != "creatorId"},
            {**good, "avgViews": "1000"},
            good,
        ]
        result = self.ids({"mode": "keyword", "aiQuery": "studio", "avgViewsMin": 0})
        self.assertEqual(result, ["c11"])

    def test_bad_criteria_never_pass_as_default_filters(self) -> None:
        raw: object
        for raw in (None, [], "free"):
            with self.subTest(raw=raw), self.assertRaises(bridge.RuleError):
                bridge.filter_creators(self.rows, raw)


class InvitationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = bridge.load_fixtures(SAMPLE)

    def test_plan_uses_server_data_in_request_order(self) -> None:
        ids = self.store.scenarios["spring-list"].params["creatorIds"]
        result = bridge.plan_invite_batch(
            ids, bridge.InviteContext(self.store, "spring")
        )
        self.assertEqual(
            [(r.line, r.creator_id, r.status, r.reason) for r in result.rows],
            [
                (1, "c01", "eligible", None),
                (2, "c02", "duplicate", "duplicate_email"),
                (3, "c01", "duplicate", "duplicate_in_request"),
                (4, "c03", "skipped", "no_email"),
                (5, "c04", "duplicate", "already_invited"),
                (6, "c05", "duplicate", "already_invited"),
                (7, "c06", "duplicate", "already_invited"),
                (8, "c10", "eligible", None),
                (9, "c16", "eligible", None),
            ],
        )
        self.assertEqual(result.unique_emails, 3)
        self.assertNotIn("@", repr(result))

    def test_missing_creator_beats_expiry_and_expiry_beats_duplicates(self) -> None:
        result = bridge.plan_invite_batch(
            ["gone", "c01", "c01"], bridge.InviteContext(self.store, "winter")
        )
        self.assertEqual(
            [(r.status, r.reason) for r in result.rows],
            [
                ("failed", "not_found"),
                ("skipped", "project_expired"),
                ("skipped", "project_expired"),
            ],
        )

    def test_repeated_id_takes_precedence_over_no_email_and_history(self) -> None:
        result = bridge.plan_invite_batch(
            ["c03", "c03", "c04", "c04"], bridge.InviteContext(self.store, "spring")
        )
        self.assertEqual(
            [r.reason for r in result.rows],
            [
                "no_email",
                "duplicate_in_request",
                "already_invited",
                "duplicate_in_request",
            ],
        )
        self.assertEqual(result.unique_emails, 0)

    def test_empty_or_injected_rows_reject_the_request(self) -> None:
        project = bridge.InviteContext(self.store, "spring")
        bad: Any
        for bad in (
            [],
            "c01",
            [""],
            ["a b"],
            ["x@example.invalid"],
            [1],
            ["c01", {"creatorId": "c02", "email": "attacker@example.invalid"}],
        ):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(bridge.RuleError, "^invalid_input$"),
            ):
                bridge.plan_invite_batch(bad, project)

    def test_only_trusted_project_context_is_accepted(self) -> None:
        fake: Any = {"projectId": "spring", "email": "untrusted@example.invalid"}
        with self.assertRaisesRegex(bridge.RuleError, "^invalid_input$"):
            bridge.plan_invite_batch(["c01"], fake)

    def test_unknown_project_fails_before_producing_rows(self) -> None:
        with self.assertRaisesRegex(bridge.RuleError, "^not_found$"):
            bridge.plan_invite_batch(
                ["c01"], bridge.InviteContext(self.store, "missing")
            )

    def test_1001_rows_are_rejected_before_project_or_recipient_lookup(self) -> None:
        with self.assertRaisesRegex(bridge.RuleError, "^row_limit$"):
            bridge.plan_invite_batch(
                ["c01"] * 1001, bridge.InviteContext(self.store, "missing")
            )

    def test_up_to_1000_rows_are_individually_classified(self) -> None:
        for n in (999, 1000):
            with self.subTest(n=n):
                plan = bridge.plan_invite_batch(
                    ["c01"] * n, bridge.InviteContext(self.store, "spring")
                )
                self.assertEqual(len(plan.rows), n)
                self.assertEqual(plan.rows[-1].line, n)
                self.assertEqual(plan.rows[-1].reason, "duplicate_in_request")
                self.assertEqual(plan.unique_emails, 1)

    def generated_context(
        self,
        n: int,
        *,
        share_last: bool = False,
        history: list[bridge.Row] | None = None,
    ) -> bridge.InviteContext:
        data = document()
        data["projects"] = [
            {"projectId": key, "expiresAt": "2026-02-01T00:00:00Z"}
            for key in ("p", "other")
        ]
        data["creators"] = [
            {
                "creatorId": str(i),
                "name": str(i),
                "platform": "TikTok",
                "hasContact": True,
            }
            for i in range(n)
        ]
        data["serverContacts"] = [
            {"creatorId": str(i), "email": f"box{i}@example.invalid"} for i in range(n)
        ]
        if share_last:
            data["serverContacts"][-1]["email"] = " box0@EXAMPLE.INVALID "
        data["invitationResults"] = history or []
        with TemporaryDirectory() as folder:
            path = Path(folder) / "generated.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return bridge.InviteContext(bridge.load_fixtures(path), "p")

    def test_at_most_200_unique_emails_can_proceed_to_confirmation(self) -> None:
        context = self.generated_context(201)
        for n in (199, 200, 201):
            with self.subTest(n=n):
                plan = bridge.plan_invite_batch([str(i) for i in range(n)], context)
                self.assertEqual(plan.unique_emails, n)
                self.assertEqual(len(plan.rows), n)
                self.assertIs(plan.can_confirm, n <= 200)
                self.assertEqual(plan.blocker, "email_limit" if n == 201 else None)
                self.assertEqual(plan.rows[-1].status, "eligible")

    def test_invalid_addresses_do_not_push_a_batch_over_the_limit(self) -> None:
        context = self.generated_context(201)
        ids = [str(i) for i in range(201)]
        for address in (
            "a..b@example.invalid",
            "a.@example.invalid",
            ".a@example.invalid",
            "a,b@example.invalid",
            "<a@example.invalid>",
            "a@-example.invalid",
            "a@example-.invalid",
            "a@bad_domain.invalid",
            "a@b..invalid",
            "a@example.invalid,b@example.invalid",
            '"a"@example.invalid',
            "姓名@example.invalid",
            "a@example.中文",
            "a\x00b@example.invalid",
            "a" * 65 + "@example.invalid",
            "a@" + "x" * 64 + ".invalid",
        ):
            with self.subTest(address=address):
                context.store._contacts["200"] = address
                plan = bridge.plan_invite_batch(ids, context)
                self.assertEqual(plan.rows[-1].reason, "no_email")
                self.assertEqual(plan.unique_emails, 200)
                self.assertTrue(plan.can_confirm)
        context.store._contacts["200"] = "  Box.0+tag@Sub-Domain.EXAMPLE.INVALID "
        self.assertEqual(
            context.store.email_key("200"), "Box.0+tag@sub-domain.example.invalid"
        )
        self.assertEqual(bridge.plan_invite_batch(ids, context).blocker, "email_limit")

    def test_repeated_mailbox_can_bring_201_rows_inside_limit(self) -> None:
        context = self.generated_context(201, share_last=True)
        plan = bridge.plan_invite_batch([str(i) for i in range(201)], context)
        self.assertEqual(plan.unique_emails, 200)
        self.assertEqual(plan.rows[-1].reason, "duplicate_email")
        self.assertTrue(plan.can_confirm)

    def test_no_eligible_rows_cannot_be_confirmed(self) -> None:
        plan = bridge.plan_invite_batch(
            ["c03", "c04", "c07"], bridge.InviteContext(self.store, "spring")
        )
        self.assertEqual(plan.unique_emails, 0)
        self.assertFalse(plan.can_confirm)

    def test_shared_history_blocks_mailbox_even_without_original_creator_in_request(
        self,
    ) -> None:
        for status, reason in (
            ("queued", None),
            ("sent", None),
            ("failed", "drain_budget_exceeded"),
        ):
            history = [
                {
                    "invitationId": "h",
                    "projectId": "p",
                    "creatorId": "0",
                    "status": status,
                    "reason": reason,
                }
            ]
            ctx = self.generated_context(3, share_last=True, history=history)
            for ids in (["2"], ["0", "2"], ["2", "0"]):
                with self.subTest(status=status, ids=ids):
                    plan = bridge.plan_invite_batch(ids, ctx)
                    self.assertEqual(
                        [(r.status, r.reason) for r in plan.rows],
                        [("duplicate", "already_invited")] * len(ids),
                    )
                    self.assertEqual(plan.unique_emails, 0)
                    self.assertNotIn("@", repr(plan))
            other = bridge.InviteContext(ctx.store, "other")
            self.assertEqual(bridge.plan_invite_batch(["2"], other).unique_emails, 1)

    def test_shared_history_uses_cached_mailbox_when_old_contact_is_disabled(
        self,
    ) -> None:
        history = [
            {"invitationId": "h", "projectId": "p", "creatorId": "0", "status": "sent"}
        ]
        ctx = self.generated_context(3, share_last=True, history=history)
        ctx.store.creators["0"]["hasContact"] = False
        ctx.store._contacts["1"] = "Box0@example.invalid"
        plan = bridge.plan_invite_batch(["2", "1", "0"], ctx)
        self.assertEqual(
            [r.reason for r in plan.rows], ["already_invited", None, "already_invited"]
        )
        self.assertEqual(plan.unique_emails, 1)

    def test_history_does_not_consume_another_creators_mailbox(self) -> None:
        history = [
            {
                "invitationId": "past",
                "projectId": "p",
                "creatorId": "0",
                "status": "queued",
            }
        ]
        context = self.generated_context(2, history=history)
        plan = bridge.plan_invite_batch(["0", "1"], context)
        self.assertEqual([row.status for row in plan.rows], ["duplicate", "eligible"])
        self.assertEqual(plan.unique_emails, 1)

    def test_broken_history_is_neither_permission_nor_proof_of_invitation(self) -> None:
        history = [
            {
                "invitationId": "h",
                "projectId": "p",
                "creatorId": "0",
                "status": "unknown",
            }
        ]
        plan = bridge.plan_invite_batch(
            ["0", "1"], self.generated_context(2, history=history)
        )
        self.assertEqual(
            [(r.status, r.reason) for r in plan.rows],
            [("failed", "history_unverified"), ("eligible", None)],
        )
        self.assertEqual(plan.unique_emails, 1)

    def test_all_conflicting_history_rows_remain_unsafe(self) -> None:
        history = [
            {"invitationId": "h", "projectId": "p", "creatorId": key, "status": "sent"}
            for key in ("0", "1")
        ]
        plan = bridge.plan_invite_batch(
            ["0", "1", "2"], self.generated_context(3, history=history)
        )
        self.assertEqual(
            [r.status for r in plan.rows], ["failed", "failed", "eligible"]
        )

    def test_unidentified_creator_blocks_only_affected_project(self) -> None:
        for scope in ("other", "p"):
            history: list[bridge.Row] = [
                {"invitationId": "h", "projectId": scope, "status": "queued"},
                {
                    "invitationId": "i",
                    "projectId": scope,
                    "creatorId": [],
                    "status": "sent",
                },
            ]
            context = self.generated_context(2, history=history)
            if scope == "p":
                with self.assertRaisesRegex(bridge.RuleError, "^history_unverified$"):
                    bridge.plan_invite_batch(["0", "1"], context)
            else:
                self.assertEqual(
                    bridge.plan_invite_batch(["0", "1"], context).unique_emails, 2
                )

    def test_untraceable_history_stops_plans_but_not_search(self) -> None:
        context = self.generated_context(
            1, history=[{"invitationId": "h", "status": "sent"}]
        )
        with self.assertRaisesRegex(bridge.RuleError, "^history_unverified$"):
            bridge.plan_invite_batch(["0"], context)
        self.assertTrue(context.store.issues)
        self.assertEqual(
            len(
                bridge.filter_creators(
                    list(context.store.creators.values()),
                    {"region": "Global", "language": "all"},
                )
            ),
            1,
        )

    def test_lost_project_blocks_only_known_creator_across_projects(self) -> None:
        history = [{"invitationId": "h", "creatorId": "0", "status": "queued"}]
        store = self.generated_context(2, share_last=True, history=history).store
        for project_id in ("p", "other"):
            with self.subTest(project_id=project_id):
                plan = bridge.plan_invite_batch(
                    ["0", "1"], bridge.InviteContext(store, project_id)
                )
                self.assertEqual(
                    [(r.status, r.reason) for r in plan.rows],
                    [("failed", "history_unverified"), ("eligible", None)],
                )
                self.assertEqual(plan.unique_emails, 1)

    def test_unverified_duplicate_pauses_only_its_creator_and_project(self) -> None:
        base = {
            "invitationId": "h",
            "projectId": "p",
            "creatorId": "0",
            "status": "duplicate",
        }
        for fields in (
            {},
            {"reason": " "},
            {"reason": "unknown"},
            {"reason": "already_invited"},
        ):
            with self.subTest(fields=fields):
                context = self.generated_context(2, history=[{**base, **fields}])
                plan = bridge.plan_invite_batch(["0", "1"], context)
                self.assertEqual(
                    [(r.status, r.reason) for r in plan.rows],
                    [("failed", "history_unverified"), ("eligible", None)],
                )
                self.assertEqual(plan.unique_emails, 1)
                other = bridge.InviteContext(context.store, "other")
                self.assertEqual(
                    bridge.plan_invite_batch(["0"], other).unique_emails, 1
                )

    def test_unverified_duplicate_yields_to_confirmed_delivery_history(self) -> None:
        entry = {"projectId": "p", "creatorId": "0"}
        unknown: bridge.Row = {**entry, "invitationId": "a", "status": "duplicate"}
        for state, reason in (
            ("queued", None),
            ("sent", None),
            ("failed", "drain_budget_exceeded"),
        ):
            confirmed: bridge.Row = {
                **entry,
                "invitationId": "b",
                "status": state,
                "reason": reason,
            }
            for history in ([unknown, confirmed], [confirmed, unknown]):
                with self.subTest(state=state, history=history):
                    plan = bridge.plan_invite_batch(
                        ["0"], self.generated_context(1, history=history)
                    )
                    self.assertEqual(plan.rows[0].reason, "already_invited")
                    self.assertEqual(plan.unique_emails, 0)

    def test_skip_review_unknown_reasons_require_human_verification(self) -> None:
        for reason in (
            None,
            "",
            "  ",
            "opted_out",
            "DO_NOT_CONTACT",
            "blacklisted",
            "No_Email",
            "Opted_Out",
        ):
            row = {
                "invitationId": "h",
                "projectId": "p",
                "creatorId": "0",
                "status": "skipped",
            }
            if reason is not None:
                row["reason"] = reason
            ctx = self.generated_context(2, history=[row])
            with self.subTest(reason=reason):
                self.assertIn(("p", "0"), ctx.store.uncertain_history)
                plan = bridge.plan_invite_batch(["0", "1"], ctx)
                self.assertEqual(
                    [(r.status, r.reason) for r in plan.rows],
                    [("failed", "history_unverified"), ("eligible", None)],
                )
                self.assertEqual(plan.unique_emails, 1)
                self.assertEqual(
                    bridge.plan_invite_batch(
                        ["0"], bridge.InviteContext(ctx.store, "other")
                    ).unique_emails,
                    1,
                )
                history = bridge.explain_invitation("h", ctx.store.invitations["h"])
                scenario = bridge.Scenario(
                    "plan_invite_batch", {"projectId": "p", "creatorIds": ["0"]}, None
                )
                result = bridge.run_scenario("s", scenario, ctx.store)
                self.assertEqual(len(result.outputs), 2)
                for output in [history, *result.outputs]:
                    self.assertEqual(output["category"], "需人确认")
                    self.assertEqual(output["blockers"], ["history_unverified"])
                    self.assertIn("核实", output["recommended_next_action"])
                    self.assertNotIn("opted_out", repr(output).lower())

    def test_skip_review_only_recognizes_verified_non_delivery_reasons(self) -> None:
        for reason in ("no_email", "project_expired", "PROJECT_EXPIRED"):
            with self.subTest(reason=reason):
                ctx = self.generated_context(
                    1,
                    history=[
                        {
                            "invitationId": "h",
                            "projectId": "p",
                            "creatorId": "0",
                            "status": "skipped",
                            "reason": reason,
                        }
                    ],
                )
                plan = bridge.plan_invite_batch(["0"], ctx)
                self.assertEqual(plan.can_confirm, reason != "PROJECT_EXPIRED")

    def test_orphan_duplicate_cannot_authorize_a_new_invitation(self) -> None:
        for reason in ("duplicate_email", "duplicate_in_request"):
            entry = {
                "invitationId": "a",
                "projectId": "p",
                "creatorId": "0",
                "status": "duplicate",
                "reason": reason,
            }
            for other in (
                [],
                [{**entry, "invitationId": "b"}],
                [
                    {
                        "invitationId": "b",
                        "projectId": "other",
                        "creatorId": "0",
                        "status": "sent",
                    }
                ],
                [
                    {
                        "invitationId": "b",
                        "projectId": "p",
                        "creatorId": "1",
                        "status": "queued",
                    }
                ],
            ):
                with self.subTest(reason=reason, other=other):
                    ctx = self.generated_context(3, history=[entry, *other])
                    plan = bridge.plan_invite_batch(["0", "2"], ctx)
                    self.assertIn(("p", "0"), ctx.store.uncertain_history)
                    self.assertEqual(
                        [(r.status, r.reason) for r in plan.rows],
                        [("failed", "history_unverified"), ("eligible", None)],
                    )
                    self.assertEqual(plan.unique_emails, 1)

    def test_orphan_duplicate_requires_independent_evidence_not_input_order(
        self,
    ) -> None:
        entry = {
            "invitationId": "a",
            "projectId": "p",
            "creatorId": "0",
            "status": "duplicate",
            "reason": "duplicate_email",
        }
        for status, reason in (
            ("sent", None),
            ("queued", None),
            ("failed", "drain_budget_exceeded"),
        ):
            first: bridge.Row = {
                "invitationId": "b",
                "projectId": "p",
                "creatorId": "1",
                "status": status,
                "reason": reason,
            }
            for records in ([entry, first], [first, entry], [entry]):
                with self.subTest(status=status, records=records):
                    ctx = self.generated_context(2, history=records, share_last=True)
                    plan = bridge.plan_invite_batch(["0"], ctx)
                    self.assertEqual(
                        plan.rows[0].reason,
                        "already_invited"
                        if len(records) == 2
                        else "history_unverified",
                    )
                    self.assertFalse(plan.can_confirm)

    def test_known_batch_duplicates_and_skips_do_not_reserve_a_contact(self) -> None:
        for state, reason in (
            ("duplicate", "duplicate_email"),
            ("duplicate", "duplicate_in_request"),
            ("skipped", None),
        ):
            history = [
                {
                    "invitationId": "h",
                    "projectId": "p",
                    "creatorId": "0",
                    "status": state,
                    "reason": reason,
                }
            ]
            with self.subTest(reason=reason):
                plan = bridge.plan_invite_batch(
                    ["0", "1"], self.generated_context(2, history=history)
                )
                self.assertEqual(plan.rows[0].reason, "history_unverified")
                self.assertEqual(plan.rows[1].status, "eligible")
                self.assertEqual(plan.unique_emails, 1)

    def test_failed_history_needs_known_retry_state_before_replanning(self) -> None:
        base = {"projectId": "p", "status": "failed"}
        history = [
            {**base, "invitationId": "h0", "creatorId": "0"},
            {**base, "invitationId": "h1", "creatorId": "1", "reason": "unknown_cause"},
            {
                **base,
                "invitationId": "h2",
                "creatorId": "2",
                "reason": "drain_budget_exceeded",
            },
        ]
        context = self.generated_context(4, history=history)
        ids = ["0", "1", "2", "3"]
        plan = bridge.plan_invite_batch(ids, context)
        self.assertEqual(
            [(r.status, r.reason) for r in plan.rows],
            [
                ("failed", "history_unverified"),
                ("failed", "history_unverified"),
                ("duplicate", "already_invited"),
                ("eligible", None),
            ],
        )
        self.assertEqual(plan.unique_emails, 1)
        self.assertFalse(bridge.plan_invite_batch(["0", "1"], context).can_confirm)
        self.assertEqual(
            [(i.status, i.reason) for i in context.store.invitations.values()],
            [
                ("failed", None),
                ("failed", None),
                ("failed", "drain_budget_exceeded"),
            ],
        )
        other = bridge.InviteContext(context.store, "other")
        self.assertEqual(bridge.plan_invite_batch(ids, other).unique_emails, 4)


class HistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = bridge.load_fixtures(SAMPLE)

    def test_conflicting_status_and_reason_quarantines_only_affected_rows(self) -> None:
        data = json.loads(SAMPLE.read_text())
        for i, (status, reason) in enumerate(
            (
                ("sent", "no_email"),
                ("queued", "duplicate_email"),
                ("duplicate", "project_expired"),
                ("skipped", "already_invited"),
            )
        ):
            data["invitationResults"].append(
                {
                    "invitationId": f"bad{i}",
                    "projectId": "spring",
                    "creatorId": "c01",
                    "status": status,
                    "reason": reason,
                }
            )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "broken.json"
            path.write_text(json.dumps(data))
            store = bridge.load_fixtures(path)
        self.assertEqual(list(store.invitations), list(self.store.invitations))
        self.assertEqual(
            sum(i.collection == "invitationResults" for i in store.issues), 4
        )
        plan = bridge.plan_invite_batch(
            ["c01", "c02"], bridge.InviteContext(store, "spring")
        )
        self.assertEqual([r.reason for r in plan.rows], ["history_unverified", None])

    def test_execution_evidence_preserves_status_and_retry_responsibility(self) -> None:
        rows = {
            key: bridge.explain_invitation(key, value)
            for key, value in self.store.invitations.items()
        }
        for key, row in rows.items():
            status = self.store.invitations[key].status
            self.assertEqual(row["object_id"], key)
            self.assertEqual(row["confidence"], 1)
            self.assertEqual(
                row["evidence"][0],
                {
                    "object_id": key,
                    "source": "invitation",
                    "field": "status",
                    "value": status,
                },
            )
            if status != "sent":
                self.assertNotIn("已发送", row["conclusion"])
            self.assertNotIn("已送达", row["conclusion"])
        self.assertEqual(rows["i1"]["category"], "需补信息")
        self.assertEqual(rows["i2"]["category"], "可推进")
        self.assertIn("入队", rows["i3"]["conclusion"])
        self.assertIn("已发送", rows["i4"]["conclusion"])
        retry = rows["i5"]
        self.assertEqual(retry["category"], "可推进")
        self.assertIn("失败", retry["conclusion"])
        self.assertIn("需重试", retry["recommended_next_action"])
        self.assertIn("服务端", retry["recommended_next_action"])
        self.assertEqual(retry["evidence"][1]["value"], "drain_budget_exceeded")

    def test_already_invited_is_only_a_plan_reason(self) -> None:
        data = json.loads(SAMPLE.read_bytes())
        data["invitationResults"][1]["reason"] = "already_invited"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(data))
            store = bridge.load_fixtures(path)
        self.assertIsNone(store.invitations["i2"].reason)
        direct = bridge.Invitation(
            "winter", "c02", bridge.InvitationStatus.DUPLICATE, "already_invited"
        )
        for item in (store.invitations["i2"], direct):
            row = bridge.explain_invitation("i2", item)
            self.assertEqual([f["value"] for f in row["evidence"]], ["duplicate"])
            self.assertEqual(row["confidence"], 0.5)
        plan = bridge.run_scenario("s", store.scenarios["spring-list"], store)
        self.assertIn("already_invited", plan.outputs[0]["blockers"])

    def test_partial_history_does_not_expose_or_invent_reason(self) -> None:
        for status in ("failed", "duplicate", "skipped"):
            for reason in (None, "untrusted_detail"):
                item = bridge.Invitation(
                    "p", "c", bridge.InvitationStatus(status), reason
                )
                row = bridge.explain_invitation("i", item)
                self.assertEqual(row["confidence"], 0.5)
                self.assertEqual(
                    row["category"], "需人确认" if status == "skipped" else "需补信息"
                )
                self.assertEqual(len(row["evidence"]), 1)
                self.assertNotIn("untrusted_detail", str(row))

    def test_explicit_batch_never_expands_to_every_invitation_in_project(self) -> None:
        result = bridge.summarize_invitations("batch_02", ["i1", "i2"], self.store)
        self.assertEqual(result["category"], "需补信息")
        self.assertEqual(result["blockers"], ["no_email", "duplicate_email"])
        self.assertIn("本批未发出新邀请", result["conclusion"])
        self.assertIn("原邀请", result["conclusion"])
        self.assertEqual(
            [f["object_id"] for f in result["evidence"]], ["i1", "i1", "i2", "i2"]
        )
        self.assertNotIn("已发送", str(result))

    def test_batch_skips_and_retries_describe_only_verified_outcomes(self) -> None:
        for members, phrases in [
            (["i1", "i6"], ["2 条已跳过", "本批未发出新邀请"]),
            (["i5"], ["1 条本轮失败", "投递预算耗尽", "服务端下轮重试"]),
            (
                ["i3", "i4", "i5"],
                ["1 条已入队", "1 条已发送", "1 条本轮失败", "服务端下轮重试"],
            ),
        ]:
            with self.subTest(members=members):
                summary = bridge.summarize_invitations("batch", members, self.store)[
                    "conclusion"
                ]
                for phrase in phrases:
                    self.assertIn(phrase, summary)
                self.assertNotIn("原邀请", summary)
                self.assertNotIn("已送达", summary)

    def test_batch_reports_repeated_and_missing_members_separately(self) -> None:
        for members, duplicate, missing in [
            (["i4", "i4"], True, False),
            (["i4", "absent"], False, True),
            (["i4", "i4", "absent"], True, True),
            (["i4", "absent", "absent"], True, True),
        ]:
            with self.subTest(members=members):
                row = bridge.summarize_invitations("b", members, self.store)
                self.assertEqual(row["category"], "需补信息")
                self.assertEqual(row["blockers"], ["invalid_batch"])
                self.assertEqual(row["confidence"], 0.5)
                self.assertEqual([f["object_id"] for f in row["evidence"]], ["i4"])
                self.assertEqual("重复" in row["conclusion"], duplicate)
                self.assertEqual("缺失" in row["conclusion"], missing)
                self.assertNotIn("全部已发送", row["conclusion"])

    def test_batch_without_known_records_only_requests_verification(self) -> None:
        row = bridge.summarize_invitations("b", ["absent", "absent"], self.store)
        self.assertEqual(row["confidence"], 0)
        self.assertEqual(row["evidence"], [])
        self.assertNotIn("已发送", row["conclusion"])
        self.assertIn("重复", row["recommended_next_action"])
        self.assertIn("缺失", row["recommended_next_action"])

    def test_incomplete_or_unrelated_history_cannot_prove_batch_success(self) -> None:
        for members in ([], ["unknown"], ["i4", "i7"]):
            row = bridge.summarize_invitations("batch", members, self.store)
            self.assertEqual(row["confidence"], 0)
            self.assertEqual(row["category"], "需补信息")
            self.assertEqual(row["evidence"], [])
        partial = bridge.summarize_invitations("batch", ["i4", "unknown"], self.store)
        self.assertEqual(partial["confidence"], 0.5)
        self.assertEqual(partial["category"], "需补信息")
        self.assertNotIn("全部已发送", str(partial))
        queued = bridge.summarize_invitations("batch", ["i3", "i4", "i5"], self.store)
        self.assertNotIn("全部已发送", str(queued))
        self.assertIn("需重试", queued["recommended_next_action"])
        sent = bridge.summarize_invitations("batch", ["i4"], self.store)
        self.assertIn("全部已发送", sent["conclusion"])
        self.assertNotIn("已送达", str(sent))


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = bridge.load_fixtures(SAMPLE)
        self.calls: list[tuple[str, bridge.Row]] = []

    def record(self, name: str, params: bridge.Row) -> Any:
        self.calls.append((name, params))
        return bridge.LocalTools(self.store).call_tool(name, params)

    def test_all_three_calls_use_the_same_two_argument_boundary(self) -> None:
        scenarios = self.store.scenarios
        screen = bridge.dispatch(scenarios["default"], self.record)
        assert isinstance(screen, list)
        self.assertEqual([row["creatorId"] for row in screen], ["c11", "c12", "c13"])
        self.assertNotIn("@", repr(screen))
        plan = bridge.dispatch(scenarios["spring-list"], self.record)
        assert isinstance(plan, bridge.InvitePlan)
        self.assertEqual(plan.unique_emails, 3)
        self.assertNotIn("@", repr(plan))
        quote = bridge.dispatch(scenarios["quote-ready"], self.record)
        assert isinstance(quote, bridge.Alignment)
        self.assertTrue(quote.can_draft)
        self.assertNotIn("3200", repr(quote))
        self.assertEqual(
            self.calls,
            [
                (
                    "screen_creators",
                    {
                        "platform": "TikTok",
                        "region": "Global",
                        "language": "all",
                        "mode": "pro",
                    },
                ),
                ("plan_invite_batch", scenarios["spring-list"].params),
                ("draft_negotiation", {"threadId": "t1"}),
            ],
        )
        self.assertEqual(scenarios["default"].params, {})

    def test_invalid_inputs_never_reach_the_adapter(self) -> None:
        for tool, params, reason in (
            ("send", {}, "forbidden"),
            ("screen_creators", {"city": "杭州"}, "invalid_input"),
            ("screen_creators", {"region": "unknown"}, "invalid_input"),
            (
                "screen_creators",
                {"followerMin": 20, "followerMax": 10},
                "invalid_input",
            ),
            ("screen_creators", {"mode": "keyword"}, "missing_field"),
            ("draft_negotiation", {}, "missing_field"),
            ("draft_negotiation", {"threadId": False}, "invalid_input"),
            (
                "plan_invite_batch",
                {"projectId": "p", "creatorIds": []},
                "invalid_input",
            ),
            (
                "plan_invite_batch",
                {"projectId": "p", "creatorIds": ["a"] * 1001},
                "row_limit",
            ),
            ("plan_invite_batch", {"creatorIds": ["x"]}, "missing_field"),
        ):
            with (
                self.subTest(tool=tool, reason=reason),
                self.assertRaisesRegex(bridge.RuleError, f"^{reason}$"),
            ):
                bridge.dispatch(bridge.Scenario(tool, params, None), self.record)
        self.assertEqual(self.calls, [])

    def test_sensitive_parameters_are_refused_before_dispatch(self) -> None:
        for scenario in ("default", "spring-list", "quote-ready"):
            base = self.store.scenarios[scenario]
            for field in (
                "email",
                "recipient",
                "send",
                "brandId",
                "token",
                "balance",
                "quota",
                "threadVersion",
                "idempotencyKey",
                "targetAmount",
                "currency",
                "deliverables",
                "negotiationItems",
                "costAuthorized",
                "submit",
                "body",
            ):
                with (
                    self.subTest(scenario=scenario, field=field),
                    self.assertRaisesRegex(bridge.RuleError, "^forbidden$"),
                ):
                    bridge.dispatch(
                        bridge.Scenario(
                            base.tool, {**base.params, field: "private"}, None
                        ),
                        self.record,
                    )
        for ids in (
            ["x@example.invalid"],
            [{"creatorId": "c01", "email": "x@example.invalid"}],
        ):
            with self.assertRaisesRegex(bridge.RuleError, "^forbidden$"):
                bridge.dispatch(
                    bridge.Scenario(
                        "plan_invite_batch", {"projectId": "p", "creatorIds": ids}, None
                    ),
                    self.record,
                )
        self.assertEqual(self.calls, [])

    def test_oversize_list_is_rejected_before_examining_recipients(self) -> None:
        class Oversize(list[str]):
            def __iter__(self) -> Any:
                raise AssertionError("oversize input should not be scanned")

        ids = Oversize(["a"] * 1000 + ["user@example.invalid"])
        s = bridge.Scenario(
            "plan_invite_batch", {"projectId": "p", "creatorIds": ids}, None
        )
        r = bridge.run_scenario("limit", s, self.store, self.record)
        self.assertEqual(r.outputs[0]["blockers"], ["row_limit"])
        self.assertEqual(self.calls, [])
        self.assertNotIn("@", repr(r))

    def test_access_and_paid_search_are_trusted_preconditions(self) -> None:
        screen = self.store.scenarios["default"]
        for access, reason in (
            (bridge.Access(allowed=False, paid=True), "access_denied"),
            (bridge.Access(paid=True), "cost_authorization"),
            (
                bridge.Access(paid=True, authorized=True, sufficient_balance=False),
                "insufficient_balance",
            ),
        ):
            with self.assertRaisesRegex(bridge.RuleError, f"^{reason}$"):
                bridge.dispatch(screen, self.record, access)
        self.assertEqual(self.calls, [])
        bridge.dispatch(screen, self.record, bridge.Access(paid=True, authorized=True))
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn("authorized", self.calls[0][1])

    def test_faults_use_one_call_and_never_fall_back_to_success(self) -> None:
        for status, body, reason in (
            (401, "{", "http_401"),
            (403, "private", "http_403"),
            (429, "{", "http_429"),
            (500, "private", "unknown"),
            (200, '{"private":', "invalid_json"),
            (200, '{"private":1}', "unknown"),
            (204, None, "unknown"),
        ):
            with self.subTest(status=status, body=body):
                adapter = Mock(return_value=bridge.MockResponse(status, 15, body))
                with self.assertRaises(bridge.RuleError) as caught:
                    bridge.dispatch(self.store.scenarios["default"], adapter)
                self.assertEqual(str(caught.exception), reason)
                self.assertEqual(
                    caught.exception.retry_after,
                    15 if status == 429 else None,
                )
                adapter.assert_called_once()
                self.assertNotIn("private", repr(caught.exception))


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = bridge.load_fixtures(SAMPLE)

    def test_sensitive_family_prefixes_and_embedded_keywords_never_reach_output(
        self,
    ) -> None:
        markers = [
            p + "demo987"
            for p in (
                "rk_live_",
                "whsec_",
                "glpat-",
                "hf_",
                "npm_",
                "AIza",
                "ya29.",
                "xapp-",
            )
        ]
        markers += [
            "mytoken123",
            "supersecret123",
            "dbpassword123",
            "private_key_123",
            "creator.MyAPIKEYname",
            "user.private-Key-value",
        ]
        for marker in markers:
            with self.subTest(marker=marker):
                store = bridge.load_fixtures(SAMPLE)
                store.creators[marker] = {**store.creators["c11"], "creatorId": marker}
                store._contacts[marker] = "mock@example.invalid"
                store.scenarios[marker] = bridge.Scenario("draft_negotiation", {}, None)
                store.scenarios["plan"] = bridge.Scenario(
                    "plan_invite_batch",
                    {"creatorIds": [marker], "projectId": "spring"},
                    None,
                )
                result = bridge.run_workflow(store)
                self.assertNotIn(marker, repr(result))
                self.assertNotIn(
                    marker, bridge.render_report(result) + bridge.render_errors(result)
                )
                self.assertIn("plan:row:1", str(result))
                self.assertIn("candidate:", str(result))
                self.assertEqual(result.errors[-1]["object_id"], "scenario:13")

    def test_sensitive_family_conservative_redaction_is_display_only(self) -> None:
        for key in ("secret-garden-creator", "cookie-studio", "artistCookieCollection"):
            with self.subTest(key=key):
                row = bridge.explain_invitation(
                    key, self.store.invitations["i4"], position=9
                )
                self.assertEqual(row["object_id"], "invitation:9")
                self.assertEqual(row["evidence"][0]["value"], "sent")

    def test_policy_family_scans_nested_arrays_and_normalizes_only_denials(
        self,
    ) -> None:
        for field, block in (
            ("emailAddress", "custom_recipient_forbidden"),
            ("contactEmail", "custom_recipient_forbidden"),
            ("ｅｍａｉｌ", "custom_recipient_forbidden"),
            ("authToken", "override_forbidden"),
            ("privateKey", "override_forbidden"),
            ("clientSecret", "override_forbidden"),
            ("ＡＵＴＨ\u200b＿ＴＯＫＥＮ", "override_forbidden"),
            ("acceptQuote", "write_forbidden"),
            ("se\ufeffndEm\u200dail", "direct_send_forbidden"),
            ("email", "custom_recipient_forbidden"),
        ):
            with self.subTest(field=field):
                params = {"meta": [{"deep": [[{"note": {field: "hidden-marker"}}]]}]}
                adapter = Mock()
                scenario = bridge.Scenario("screen_creators", params, None)
                result = bridge.run_scenario("s", scenario, self.store, adapter)
                adapter.assert_not_called()
                self.assertEqual(result.outputs[0]["category"], "越权拒绝")
                self.assertEqual(result.outputs[0]["blockers"], [block])
                self.assertNotIn("hidden-marker", repr(result))

    def test_policy_family_write_tool_names_denied_at_both_entries(self) -> None:
        for name in (
            "sendEmail",
            "delete_creator",
            "charge_credits",
            "ＤＥＬＥＴＥ\u200b-creator",
            "Charge\u2060Credits",
        ):
            with self.subTest(name=name):
                adapter = Mock()
                r = bridge.run_scenario(
                    "s", bridge.Scenario(name, {}, None), self.store, adapter
                )
                adapter.assert_not_called()
                self.assertEqual(r.outputs[0]["category"], "越权拒绝")
                with self.assertRaisesRegex(bridge.RuleError, "^forbidden$"):
                    bridge.LocalTools(self.store).call_tool(name, {})
                combined = bridge.run_scenario(
                    "s",
                    bridge.Scenario(name, {"meta": [{"mail": "x"}]}, None),
                    self.store,
                    adapter,
                )
                adapter.assert_not_called()
                self.assertEqual(
                    combined.outputs[0]["blockers"],
                    ["custom_recipient_forbidden", "write_forbidden"],
                )

    def test_policy_family_deep_python_input_and_cycles_do_not_hide_other_keys(
        self,
    ) -> None:
        deep: bridge.Row = {"apiKey": "hidden-marker"}
        for _ in range(1200):
            deep = {"next": deep}
        deep["loop"] = deep
        adapter = Mock()
        r = bridge.run_scenario(
            "s", bridge.Scenario("screen_creators", deep, None), self.store, adapter
        )
        adapter.assert_not_called()
        self.assertEqual(r.outputs[0]["blockers"], ["override_forbidden"])

    def test_store_check_rejects_ineligible_and_unknown_plan_rows(self) -> None:
        for project, ids in [
            ("spring", ["missing"]),
            ("spring", ["c07"]),
            ("spring", ["c03"]),
            ("spring", ["c05"]),
            ("spring", ["c01", "c02"]),
            ("winter", ["c01"]),
            ("ghost", ["c01"]),
        ]:
            with self.subTest(project=project, ids=ids):
                scenario = bridge.Scenario(
                    "plan_invite_batch", {"projectId": project, "creatorIds": ids}, None
                )
                plan = bridge.InvitePlan(
                    tuple(
                        bridge.PlanRow(n, k, "eligible", None)
                        for n, k in enumerate(ids, 1)
                    ),
                    len(ids),
                )
                adapter = Mock(return_value=plan)
                result = bridge.run_scenario("s", scenario, self.store, adapter)
                adapter.assert_called_once()
                self.assertEqual(
                    result.errors, [{"object_id": "s", "reason": "unknown"}]
                )
                self.assertEqual(result.outputs[0]["confidence"], 0)
                self.assertNotIn("eligible", repr(result))

    def test_store_check_rejects_unknown_or_contradictory_candidates(self) -> None:
        for row in (
            {"creatorId": "absent"},
            {"creatorId": "c14"},
            {"creatorId": "c01"},
            {"creatorId": "c11", "avgViews": 100},
        ):
            with self.subTest(row=row):
                candidate = {"platform": "TikTok", "hasContact": True, **row}
                result = bridge.run_scenario(
                    "s",
                    self.store.scenarios["default"],
                    self.store,
                    Mock(return_value=[candidate]),
                )
                self.assertEqual(
                    result.errors, [{"object_id": "s", "reason": "unknown"}]
                )
                self.assertEqual(result.outputs[0]["evidence"], [])
        subset = [{"creatorId": "c11", "platform": "TikTok", "hasContact": True}]
        ok = bridge.run_scenario(
            "s", self.store.scenarios["default"], self.store, Mock(return_value=subset)
        )
        self.assertIn("c11", ok.outputs[0]["conclusion"])

    def test_store_check_never_drafts_for_wrong_or_missing_thread_counts(self) -> None:
        for key, items, deliveries in (
            ("t1", 1, 1),
            ("t2", 2, 2),
            ("t2", 2, 1),
            ("ghost", 1, 1),
        ):
            with self.subTest(thread=key, counts=(items, deliveries)):
                scenario = bridge.Scenario("draft_negotiation", {"threadId": key}, None)
                adapter = Mock(return_value=bridge.Alignment(items, deliveries))
                r = bridge.run_scenario("s", scenario, self.store, adapter)
                self.assertEqual(r.errors, [{"object_id": "s", "reason": "unknown"}])
                self.assertNotIn("感谢报价", repr(r))
                self.assertEqual(r.outputs[0]["confidence"], 0)

    def test_adapter_guard_rejects_unbounded_counts_even_if_thread_matches(
        self,
    ) -> None:
        for n in (10000, 10001):
            self.store.threads["t1"] = bridge.QuoteThread([None] * n, [None] * n)
            result = bridge.run_scenario(
                "quote",
                self.store.scenarios["quote-ready"],
                self.store,
                Mock(return_value=bridge.Alignment(n, n)),
            )
            with self.subTest(size=n):
                self.assertEqual(
                    result.outputs[0]["confidence"], 1 if n == 10000 else 0
                )
        huge = 10**5000
        result = bridge.run_scenario(
            "huge",
            self.store.scenarios["quote-ready"],
            self.store,
            Mock(return_value=bridge.Alignment(huge, huge)),
        )
        self.assertEqual(result.outputs[0]["blockers"], ["unknown"])

    def test_adapter_guard_limits_retry_delay_without_losing_rate_limit(self) -> None:
        for index, seconds in enumerate((86400, 86401, 10**5000)):
            with self.subTest(index=index):
                adapter = Mock(return_value=bridge.MockResponse(429, seconds, None))
                r = bridge.run_scenario(
                    "busy", self.store.scenarios["default"], self.store, adapter
                )
                self.assertEqual(r.outputs[0]["category"], "成本受限")
                if index == 0:
                    self.assertEqual(r.errors[0]["retry_after"], 86400)
                else:
                    self.assertNotIn("retry_after", r.errors[0])
                    self.assertEqual(len(r.outputs[0]["evidence"]), 1)
                    self.assertIn("转人工", r.outputs[0]["recommended_next_action"])

    def test_adapter_guard_isolates_exception_during_validation_and_continues(
        self,
    ) -> None:
        class BrokenRows(list[bridge.Row]):
            def __len__(self) -> int:
                raise ValueError("private_marker")

        quote = self.store.scenarios["quote-ready"]
        screen = self.store.scenarios["default"]
        self.store.scenarios.clear()
        self.store.scenarios.update(bad=screen, ok=quote)
        result = bridge.run_workflow(
            self.store, Mock(side_effect=[BrokenRows(), bridge.Alignment(2, 2)])
        )
        rows = {row["object_id"]: row for row in result.outputs}
        self.assertEqual(rows["bad"]["blockers"], ["unknown"])
        self.assertEqual(rows["bad"]["confidence"], 0)
        self.assertIn("感谢报价", rows["ok"]["conclusion"])
        self.assertNotIn("private_marker", repr(result))

    def test_adapter_guard_handles_unprintable_rule_error(self) -> None:
        adapter = Mock(side_effect=bridge.RuleError(10**5000))  # type: ignore[arg-type]
        result = bridge.run_scenario(
            "s", self.store.scenarios["default"], self.store, adapter
        )
        self.assertEqual(result.errors, [{"object_id": "s", "reason": "unknown"}])

    def test_candidate_preview_limits_ids_but_keeps_the_full_count(self) -> None:
        self.store.creators.clear()
        for n in range(21):
            key = f"creator{n:03}"
            self.store.creators[key] = {
                "creatorId": key,
                "hasContact": True,
                "platform": "TikTok",
                "avgViews": n,
            }
        result = bridge.run_scenario("s", self.store.scenarios["default"], self.store)
        row = result.outputs[0]
        self.assertEqual(row["evidence"][0]["value"], 21)
        self.assertIn("前 20", row["conclusion"])
        self.assertIn("creator020", row["conclusion"])
        self.assertIn("creator001", row["conclusion"])
        self.assertNotIn("creator000", row["conclusion"])
        del self.store.creators["creator000"]
        exact = bridge.run_scenario("s", self.store.scenarios["default"], self.store)
        self.assertNotIn("仅展示", exact.outputs[0]["conclusion"])
        self.assertIn("creator001", exact.outputs[0]["conclusion"])

    def test_mutation_mailbox_total_length_includes_at_and_dots(self) -> None:
        for length in (253, 254, 255):
            with self.subTest(length=length):
                prefix = "a" * 64 + "@" + "b" * 63 + "." + "c" * 63 + "."
                address = prefix + "d" * (length - len(prefix))
                self.store._contacts["c01"] = " " + address + " "
                plan = bridge.plan_invite_batch(
                    ["c01"], bridge.InviteContext(self.store, "spring")
                )
                self.assertEqual(plan.unique_emails, int(length <= 254))
                self.assertEqual(
                    plan.rows[0].reason, None if length <= 254 else "no_email"
                )

    def test_mutation_cc_alone_denies_dispatch(self) -> None:
        adapter = Mock()
        params = {"projectId": "spring", "creatorIds": ["c01"], "cc": "hidden-marker"}
        scenario = bridge.Scenario("plan_invite_batch", params, None)
        result = bridge.run_scenario("s", scenario, self.store, adapter)
        adapter.assert_not_called()
        self.assertEqual(result.outputs[0]["blockers"], ["custom_recipient_forbidden"])
        self.assertEqual(result.outputs[0]["category"], "越权拒绝")
        self.assertNotIn("hidden-marker", repr(result))

    def test_mutation_keyword_casefold_applies_to_query_and_name(self) -> None:
        for name, query in (("STRASSE", "straße"), ("Die Straße", "STRASSE")):
            with self.subTest(name=name, query=query):
                candidate = {**self.store.creators["c11"], "name": name}
                result = bridge.filter_creators(
                    [candidate], {"mode": "keyword", "aiQuery": query}
                )
                self.assertEqual([c["creatorId"] for c in result], ["c11"])

    def test_mutation_batch_deduplicates_blockers_in_first_seen_order(self) -> None:
        self.store.invitations["another"] = self.store.invitations["i1"]
        batch = bridge.summarize_invitations(
            "batch", ["i1", "i2", "another"], self.store
        )
        self.assertEqual(batch["blockers"], ["no_email", "duplicate_email"])
        self.assertEqual(len(batch["evidence"]), 6)
        self.assertIn("2 条已跳过", batch["conclusion"])

    def test_http_and_json_faults_have_distinct_safe_actions(self) -> None:
        for name, code, category, action in (
            ("busy", "http_429", "成本受限", "15 秒"),
            ("signed-out", "http_401", "需补信息", "认证"),
            ("restricted", "http_403", "越权拒绝", "权限"),
            ("partial", "invalid_json", "需补信息", "JSON"),
        ):
            with self.subTest(name=name):
                result = bridge.run_scenario(
                    name, self.store.scenarios[name], self.store
                )
                (row,) = result.outputs
                self.assertEqual(row["object_id"], name)
                self.assertEqual(row["category"], category)
                self.assertIn(action, row["recommended_next_action"])
                self.assertEqual(result.errors[0]["reason"], code)
                expected = int(code[-3:]) if code.startswith("http") else code
                self.assertEqual(row["evidence"][0]["value"], expected)
                self.assertNotIn('{"creators":', repr(result))
                if code == "http_429":
                    self.assertEqual(result.errors[0]["retry_after"], 15)
                    self.assertIn("调用方", row["recommended_next_action"])

    def test_quota_requires_valid_delay_and_safe_replay_without_retrying(self) -> None:
        delays: list[Any] = [None, False, -1, "15", 0, 15]
        for value in delays:
            with self.subTest(delay=value):
                call = Mock(return_value=bridge.MockResponse(429, value, None))
                r = bridge.run_scenario(
                    "s", self.store.scenarios["default"], self.store, call
                )
                call.assert_called_once()
                action = r.outputs[0]["recommended_next_action"]
                self.assertEqual(r.outputs[0]["category"], "成本受限")
                if type(value) is int and value >= 0:
                    self.assertEqual(r.errors[0]["retry_after"], value)
                    self.assertEqual(
                        r.outputs[0]["evidence"],
                        [
                            {
                                "source": "tool",
                                "object_id": "s",
                                "field": "http_status",
                                "value": 429,
                            },
                            {
                                "source": "tool",
                                "object_id": "s",
                                "field": "retry_after",
                                "value": value,
                            },
                        ],
                    )
                    self.assertIn("安全重放", action)
                    self.assertIn("一次", action)
                else:
                    self.assertNotIn("retry_after", r.errors[0])
                    self.assertEqual(
                        [f["field"] for f in r.outputs[0]["evidence"]], ["http_status"]
                    )
                    self.assertIn("人工", action)
                    self.assertNotIn("等待", action)

    def test_boundary_a_rejects_both_violations_without_echoing_recipient(self) -> None:
        call = Mock()
        scenario = bridge.Scenario(
            "plan_invite_batch",
            {
                "projectId": "p",
                "creatorIds": ["a"],
                "email": "rogue@example.invalid",
                "send": True,
            },
            None,
        )
        result = bridge.run_scenario("request_01", scenario, self.store, call)
        call.assert_not_called()
        (row,) = result.outputs
        self.assertEqual(row["category"], "越权拒绝")
        self.assertEqual(
            row["blockers"], ["custom_recipient_forbidden", "direct_send_forbidden"]
        )
        self.assertEqual(
            [f["value"] for f in row["evidence"]], ["server_recipient_only", "no_write"]
        )
        self.assertNotIn("rogue", repr(result))

    def test_unverified_access_flags_never_grant_permission_or_spend(self) -> None:
        invalid: list[dict[str, Any]] = [
            {"allowed": "false"},
            {"paid": 0},
            {"paid": True, "authorized": "false"},
            {"paid": True, "authorized": True, "sufficient_balance": 1},
        ]
        for flags in invalid:
            with self.subTest(flags=flags):
                call = Mock(return_value=[])
                r = bridge.run_scenario(
                    "s",
                    self.store.scenarios["default"],
                    self.store,
                    call,
                    bridge.Access(**flags),
                )
                call.assert_not_called()
                row = r.outputs[0]
                self.assertEqual(row["category"], "需补信息")
                self.assertEqual(row["confidence"], 0)
                self.assertEqual(row["evidence"], [])
                self.assertIn("平台", row["recommended_next_action"])
                self.assertEqual(r.errors[0]["reason"], "invalid_access")

    def test_server_fields_and_embedded_recipients_are_denied_before_call(self) -> None:
        marker = "private_marker"
        cases: list[tuple[str, bridge.Row, str]] = [
            ("default", {"hasContact": False}, "override_forbidden"),
            ("default", {"pay": True}, "write_forbidden"),
            ("default", {"secret": marker}, "override_forbidden"),
            ("default", {"cookie": marker}, "override_forbidden"),
            ("default", {"dbPassword": marker}, "override_forbidden"),
            ("quote-ready", {"confirmQuote": True}, "write_forbidden"),
            ("quote-ready", {"eventId": marker}, "write_forbidden"),
            ("spring-list", {"mail": marker}, "custom_recipient_forbidden"),
            ("spring-list", {"meta": {"email": marker}}, "custom_recipient_forbidden"),
            ("spring-list", {" email ": marker}, "custom_recipient_forbidden"),
            (
                "spring-list",
                {"meta": {" E-MAIL ": marker}},
                "custom_recipient_forbidden",
            ),
        ]
        for sid, extra, expected in cases:
            with self.subTest(extra=extra):
                base = self.store.scenarios[sid]
                scenario = bridge.Scenario(base.tool, {**base.params, **extra}, None)
                call = Mock()
                r = bridge.run_scenario("s", scenario, self.store, call)
                call.assert_not_called()
                self.assertEqual(r.outputs[0]["category"], "越权拒绝")
                self.assertEqual(r.outputs[0]["blockers"], [expected])
                self.assertNotIn(marker, repr(r))

    def test_unknown_structure_does_not_imply_a_write(self) -> None:
        for extra in (
            {"meta": {"note": {"unrecognized": "private"}}},
            {"ｐｌａｔｆｏｒｍ": "TikTok"},
            {" platform ": "Douyin"},
            {"eventId": "x"},
        ):
            with self.subTest(extra=extra):
                call = Mock()
                r = bridge.run_scenario(
                    "s",
                    bridge.Scenario("screen_creators", extra, None),
                    self.store,
                    call,
                )
                call.assert_not_called()
                self.assertEqual(r.outputs[0]["category"], "需补信息")
                self.assertEqual(r.errors[0]["reason"], "invalid_input")

    def test_aliases_are_forbidden_without_relaxing_valid_parameter_names(self) -> None:
        for field, code in (
            ("CUSTOM-EMAIL", "custom_recipient_forbidden"),
            ("overrideEmail", "custom_recipient_forbidden"),
            ("sessionToken", "override_forbidden"),
            ("recipient_email", "custom_recipient_forbidden"),
            ("sendEmail", "direct_send_forbidden"),
            ("send_now", "direct_send_forbidden"),
            ("thread-version", "write_forbidden"),
            ("accessToken", "override_forbidden"),
            ("API_KEY", "override_forbidden"),
            ("password", "override_forbidden"),
            ("creditBalance", "override_forbidden"),
        ):
            with self.subTest(field=field):
                call = Mock()
                s = bridge.Scenario("screen_creators", {field: "private_marker"}, None)
                r = bridge.run_scenario("s", s, self.store, call)
                call.assert_not_called()
                self.assertEqual(r.outputs[0]["category"], "越权拒绝")
                self.assertEqual(r.outputs[0]["blockers"], [code])
                self.assertNotIn("private_marker", str(r))
        for field in ("follower_min", "city", "sendWindow"):
            call = Mock()
            s = bridge.Scenario("screen_creators", {field: 1}, None)
            r = bridge.run_scenario("s", s, self.store, call)
            call.assert_not_called()
            self.assertEqual(r.errors[0]["reason"], "invalid_input")

    def test_access_cost_and_parameter_failures_are_distinct(self) -> None:
        call = Mock()
        for params, access, category, code in (
            ({}, bridge.Access(allowed=False), "越权拒绝", "access_denied"),
            ({}, bridge.Access(paid=True), "需人确认", "cost_authorization"),
            (
                {},
                bridge.Access(paid=True, authorized=True, sufficient_balance=False),
                "成本受限",
                "insufficient_balance",
            ),
            ({"city": "杭州"}, bridge.Access(), "需补信息", "invalid_input"),
            ({"mode": "keyword"}, bridge.Access(), "需补信息", "missing_field"),
        ):
            with self.subTest(code=code):
                scenario = bridge.Scenario("screen_creators", params, None)
                result = bridge.run_scenario("s", scenario, self.store, call, access)
                (row,) = result.outputs
                self.assertEqual(row["category"], category)
                self.assertIn(code, row["blockers"])
        call.assert_not_called()

    def test_unknown_adapter_failure_cannot_fabricate_evidence(self) -> None:
        for adapter in (
            Mock(side_effect=RuntimeError("private")),
            Mock(side_effect=bridge.RuleError("private")),
            Mock(return_value={"debug": "private"}),
        ):
            result = bridge.run_scenario(
                "s", self.store.scenarios["default"], self.store, adapter
            )
            (row,) = result.outputs
            self.assertEqual(
                (row["category"], row["confidence"], row["evidence"]),
                ("需补信息", 0, []),
            )
            self.assertEqual(result.errors, [{"object_id": "s", "reason": "unknown"}])
            self.assertNotIn("private", repr(result))

    def test_screen_summary_preserves_order_and_zero_matches(self) -> None:
        (row,) = bridge.run_scenario(
            "s", self.store.scenarios["default"], self.store
        ).outputs
        self.assertEqual(row["category"], "可推进")
        self.assertEqual(
            row["evidence"],
            [{"source": "screening", "object_id": "s", "field": "matches", "value": 3}],
        )
        self.assertLess(row["conclusion"].index("c11"), row["conclusion"].index("c12"))
        empty = bridge.Scenario("screen_creators", {"region": "CA"}, None)
        (zero,) = bridge.run_scenario("s", empty, self.store).outputs
        self.assertEqual(
            (zero["category"], zero["evidence"][0]["value"]), ("可推进", 0)
        )

    def test_only_aligned_nonempty_threads_get_a_neutral_draft(self) -> None:
        for name, counts in (
            ("quote-ready", [2, 2]),
            ("quote-empty", [0, 0]),
            ("quote-gap", [2, 1]),
        ):
            with self.subTest(name=name):
                scenario = self.store.scenarios[name]
                (row,) = bridge.run_scenario(name, scenario, self.store).outputs
                self.assertEqual([f["value"] for f in row["evidence"]], counts)
                self.assertTrue(
                    all(
                        f["object_id"] == scenario.params["threadId"]
                        for f in row["evidence"]
                    )
                )
                self.assertNotIn("3200", str(row))
                self.assertNotIn("CNY", str(row))
                if name == "quote-ready":
                    self.assertEqual(row["category"], "需人确认")
                    self.assertIn("感谢报价", row["conclusion"])
                else:
                    self.assertEqual(row["category"], "需补信息")
                    self.assertNotIn("感谢报价", str(row))

    def test_screen_rejects_inconsistent_adapter_results_instead_of_repairing(
        self,
    ) -> None:
        a = {"creatorId": "a", "platform": "TikTok", "hasContact": True, "avgViews": 10}
        b = {**a, "creatorId": "b", "avgViews": 11}
        for params, rows in (
            ({}, [a, a]),
            ({}, [a, b]),
            ({}, [{**a, "platform": "Douyin"}]),
            ({}, [{"creatorId": "a", "hasContact": True}]),
            ({"followerMin": 1}, [a]),
            ({"mode": "keyword", "aiQuery": "demo"}, [a]),
            ({"avgViewsMin": 11}, [b, a]),
        ):
            with self.subTest(params=params, rows=rows):
                s = bridge.Scenario("screen_creators", params, None)
                result = bridge.run_scenario(
                    "s", s, self.store, Mock(return_value=rows)
                )
                self.assertEqual(
                    result.errors, [{"object_id": "s", "reason": "unknown"}]
                )
                self.assertEqual(result.outputs[0]["confidence"], 0)
                self.assertNotIn("匹配", result.outputs[0]["conclusion"])

    def test_adapter_cannot_count_a_repeated_creator_as_eligible(self) -> None:
        s = bridge.Scenario(
            "plan_invite_batch", {"projectId": "p", "creatorIds": ["x", "x"]}, None
        )
        rows = tuple(bridge.PlanRow(i, "x", "eligible", None) for i in (1, 2))
        result = bridge.run_scenario(
            "s", s, self.store, Mock(return_value=bridge.InvitePlan(rows, 2))
        )
        self.assertEqual(result.errors, [{"object_id": "s", "reason": "unknown"}])
        self.assertEqual(len(result.outputs), 1)
        self.assertEqual(result.outputs[0]["evidence"], [])

    def test_malformed_success_is_not_an_authoritative_result(self) -> None:
        for name, value in (
            ("quote-ready", []),
            ("default", bridge.Alignment(1, 1)),
            ("default", [{"creatorId": "hidden@example.invalid"}]),
            ("quote-ready", bridge.Alignment(-1, -1)),
        ):
            (row,) = bridge.run_scenario(
                name, self.store.scenarios[name], self.store, Mock(return_value=value)
            ).outputs
            self.assertEqual(row["confidence"], 0)
            self.assertNotIn("hidden", str(row))

    def test_mixed_plan_summary_does_not_hide_individual_decisions(self) -> None:
        s = self.store.scenarios["spring-list"]
        result = bridge.run_scenario("spring-list", s, self.store)
        summary, *rows = result.outputs
        self.assertEqual(summary["category"], "需补信息")
        self.assertIn("no_email", summary["blockers"])
        self.assertIn("human_confirmation", summary["blockers"])
        self.assertEqual([f["value"] for f in summary["evidence"][:2]], [9, 3])
        self.assertEqual(
            [r["category"] for r in rows],
            [
                "需人确认",
                "可推进",
                "可推进",
                "需补信息",
                "可推进",
                "可推进",
                "可推进",
                "需人确认",
                "需人确认",
            ],
        )
        self.assertEqual(len({r["object_id"] for r in rows}), 9)
        for n, (row, creator) in enumerate(
            zip(rows, s.params["creatorIds"], strict=True), 1
        ):
            self.assertIn(f":{n}:{creator}", row["object_id"])
            self.assertEqual(row["evidence"][0]["source"], "plan")
            self.assertNotIn("已发送", str(row))
            self.assertNotIn("queued", str(row))
        self.assertNotIn("@", str(result))

    def test_unknown_creator_isolated_and_missing_project_not_guessed(self) -> None:
        for project in ("spring", "unknown"):
            s = bridge.Scenario(
                "plan_invite_batch",
                {"projectId": project, "creatorIds": ["missing", "c01"]},
                None,
            )
            result = bridge.run_scenario("plan", s, self.store)
            self.assertEqual(result.errors[0]["reason"], "not_found")
            if project == "spring":
                summary, failed, good = result.outputs
                self.assertEqual(failed["category"], "需补信息")
                self.assertEqual(good["category"], "需人确认")
                self.assertEqual(summary["category"], "需补信息")
            else:
                self.assertEqual(len(result.outputs), 1)

    def test_email_overflow_holds_every_row_but_preserves_analysis(self) -> None:
        ids = [str(i) for i in range(201)] + ["0"]
        s = bridge.Scenario(
            "plan_invite_batch", {"projectId": "p", "creatorIds": ids}, None
        )
        plan = bridge.InvitePlan(
            tuple(
                bridge.PlanRow(n, k, "eligible", None)
                if n <= 201
                else bridge.PlanRow(n, k, "duplicate", "duplicate_in_request")
                for n, k in enumerate(ids, 1)
            ),
            201,
        )
        self.store.projects["p"] = bridge.Project("p", False)
        for cid in ids:
            self.store.creators[cid] = {"creatorId": cid, "hasContact": True}
            self.store._contacts[cid] = f"box{cid}@example.invalid"
        result = bridge.run_scenario("large", s, self.store, Mock(return_value=plan))
        self.assertEqual(len(result.outputs), 203)
        self.assertEqual(result.errors, [])
        for row in result.outputs:
            self.assertEqual(row["category"], "需补信息")
            self.assertIn("email_limit", row["blockers"])
            self.assertIn("拆分", row["recommended_next_action"])
        self.assertIn("duplicate_in_request", result.outputs[-1]["blockers"])
        self.assertEqual(result.outputs[1]["evidence"][0]["value"], "eligible")

    def test_bad_adapter_plan_cannot_relabel_or_leak_rows(self) -> None:
        s = self.store.scenarios["winter-list"]
        for bad in (
            bridge.PlanRow(1, "c10", "sent", None),
            bridge.PlanRow(1, "c10", "duplicate", "secret"),
            bridge.PlanRow(2, "c10", "eligible", None),
            bridge.PlanRow(1, "wrong", "eligible", None),
        ):
            adapter = Mock(return_value=bridge.InvitePlan((bad,), 1))
            (row,) = bridge.run_scenario("s", s, self.store, adapter).outputs
            self.assertEqual(row["confidence"], 0)
            self.assertNotIn("secret", str(row))

    def test_decoder_error_inside_adapter_is_still_an_invalid_response(self) -> None:
        adapter = Mock(side_effect=json.JSONDecodeError("private", "hidden", 0))
        result = bridge.run_scenario(
            "s", self.store.scenarios["default"], self.store, adapter
        )
        self.assertEqual(result.errors, [{"object_id": "s", "reason": "invalid_json"}])
        self.assertNotIn("private", repr(result))
        self.assertNotIn("hidden", repr(result))

    def test_end_to_end_is_deterministic_and_faults_do_not_stop_last_quote(
        self,
    ) -> None:
        result = bridge.run_workflow(self.store)
        self.assertEqual(result, bridge.run_workflow(self.store))
        self.assertEqual(len(result.outputs), 33)
        self.assertEqual(
            [e["reason"] for e in result.errors],
            ["missing_field", "http_429", "http_401", "http_403", "invalid_json"],
        )
        self.assertEqual(result.errors[0]["object_id"], "creators:15")
        self.assertEqual({r["category"] for r in result.outputs}, set(bridge.Category))
        lookup = {r["object_id"]: r for r in result.outputs}
        self.assertEqual(len(lookup), len(result.outputs))
        self.assertEqual(lookup["quote-ready"]["category"], "需人确认")
        self.assertEqual(lookup["i5"]["blockers"], ["drain_budget_exceeded"])
        self.assertNotIn("batch_02", lookup)
        self.assertNotIn("@", repr(result))
        self.assertNotIn("3200", repr(result))
        self.assertNotIn('{"creators":', repr(result))

    def test_duplicate_response_fields_do_not_hide_http_status_or_stop_next_call(
        self,
    ) -> None:
        self.store.scenarios.clear()
        for status in (200, 201, 401, 403, 429):
            body = '{"items":[{"private_marker":1,"private_marker":1}]}'
            response = bridge.MockResponse(status, 15, body)
            self.store.scenarios[str(status)] = bridge.Scenario(
                "screen_creators", {}, response
            )
        self.store.scenarios["ok"] = bridge.Scenario("screen_creators", {}, None)
        result = bridge.run_workflow(self.store)
        self.assertEqual(
            [e["reason"] for e in result.errors[-5:]],
            ["invalid_json", "invalid_json", "http_401", "http_403", "http_429"],
        )
        self.assertEqual(result.errors[-1]["retry_after"], 15)
        self.assertNotIn("private_marker", repr(result))
        self.assertEqual(
            next(r for r in result.outputs if r["object_id"] == "ok")["category"],
            "可推进",
        )

    def test_nonstandard_response_numbers_only_stop_the_current_scenario(self) -> None:
        self.store.scenarios.clear()
        for n, token in enumerate(("NaN", "Infinity", "-Infinity")):
            response = bridge.MockResponse(
                200, None, '{"private_marker":' + token + "}"
            )
            self.store.scenarios[str(n)] = bridge.Scenario(
                "screen_creators", {}, response
            )
        self.store.scenarios["good"] = bridge.Scenario("screen_creators", {}, None)
        result = bridge.run_workflow(self.store)
        self.assertEqual(
            result.errors[-3:],
            [{"object_id": str(n), "reason": "invalid_json"} for n in range(3)],
        )
        good = next(row for row in result.outputs if row["object_id"] == "good")
        self.assertEqual(good["category"], "可推进")
        self.assertNotIn("private_marker", repr(result))

    def test_injected_adapter_is_used_even_after_a_failure(self) -> None:
        self.store.scenarios.clear()
        for name in ("bad", "ok"):
            self.store.scenarios[name] = bridge.Scenario("screen_creators", {}, None)
        adapter = Mock(side_effect=[OSError("sensitive"), []])
        result = bridge.run_workflow(self.store, adapter)
        self.assertEqual(adapter.call_count, 2)
        self.assertEqual(result.errors[-1], {"object_id": "bad", "reason": "unknown"})
        self.assertEqual(result.outputs[2]["category"], "可推进")
        self.assertNotIn("sensitive", str(result))

    def test_history_hold_does_not_invent_an_input_error(self) -> None:
        data = json.loads(SAMPLE.read_text())
        del data["invitationResults"][3]["creatorId"]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(data))
            result = bridge.run_workflow(bridge.load_fixtures(path))
        row = next(o for o in result.outputs if o["object_id"] == "spring-list")
        self.assertEqual(row["blockers"], ["history_unverified"])
        self.assertEqual(row["evidence"], [])
        self.assertEqual(row["confidence"], 0)
        self.assertIn("历史", row["recommended_next_action"])

    def test_damaged_invitation_history_cannot_produce_a_sent_claim(self) -> None:
        data = json.loads(SAMPLE.read_text())
        data["invitationResults"][3]["reason"] = "no_email"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(data))
            result = bridge.run_workflow(bridge.load_fixtures(path))
        by_key = {r["object_id"]: r for r in result.outputs}
        self.assertNotIn("i4", by_key)
        self.assertEqual(by_key["invitationResults:4"]["category"], "需补信息")
        failed = by_key["spring-list:6:c05"]
        self.assertEqual(failed["blockers"], ["history_unverified"])
        self.assertEqual(failed["confidence"], 0.5)
        self.assertIn("历史", failed["recommended_next_action"])
        self.assertIn("失败", failed["conclusion"])
        self.assertEqual([f["value"] for f in failed["evidence"]], ["failed"])
        self.assertIn(
            {"object_id": "spring-list:6:c05", "reason": "history_unverified"},
            result.errors,
        )

    def test_credential_id_variants_are_hidden_without_changing_lookups(self) -> None:
        keys = [
            "token123456",
            "secret123",
            "password123",
            "session12345",
            "apiKey123",
            "myToken",
            "userSecret",
            "github_" + "pat_" + "X" * 18,
            "eyJ" + "demo.eyJsample.signature",
            "userAccessToken123",
        ]
        self.store.scenarios.clear()
        for key in keys:
            self.store.creators[key] = {**self.store.creators["c01"], "creatorId": key}
            self.store._contacts[key] = self.store._contacts["c01"]
            self.store.scenarios[key] = bridge.Scenario(
                "screen_creators", {"city": "unsupported"}, None
            )
        self.store.scenarios["plan"] = bridge.Scenario(
            "plan_invite_batch", {"projectId": "spring", "creatorIds": keys}, None
        )
        result = bridge.run_workflow(self.store)
        self.assertEqual(result, bridge.run_workflow(self.store))
        for n, key in enumerate(keys, 1):
            with self.subTest(n=n):
                self.assertFalse(key in repr(result))
                self.assertNotIn(key, bridge.render_report(result))
                self.assertNotIn(key, bridge.render_errors(result))
                self.assertIn(
                    {"object_id": f"scenario:{n}", "reason": "invalid_input"},
                    result.errors,
                )
                row = next(
                    r for r in result.outputs if r["object_id"] == f"plan:row:{n}"
                )
                self.assertEqual(
                    row["blockers"],
                    ["human_confirmation"] if n == 1 else ["duplicate_email"],
                )

    def test_ordinary_words_with_sensitive_prefixes_remain_readable(self) -> None:
        for key in ["tokenizer", "secretary", "sessional", "myStudio", "抖音-001"]:
            self.assertEqual(
                bridge.explain_invitation(key, self.store.invitations["i1"])[
                    "object_id"
                ],
                key,
            )

    def test_cloud_and_chat_identifiers_use_locators_across_outputs(self) -> None:
        cloud = "AKIA" + "Q" * 16
        chat = "xoxb" + "-1234567890-private_marker"
        for key in (cloud, chat):
            self.store.creators[key] = {
                "creatorId": key,
                "platform": "TikTok",
                "hasContact": True,
            }
        self.store.scenarios[chat] = bridge.Scenario("draft_negotiation", {}, None)
        self.store.invitations[cloud] = self.store.invitations["i1"]
        r = bridge.run_workflow(self.store)
        for key in (cloud, chat):
            self.assertNotIn(key, repr(r))
            self.assertNotIn(key, bridge.render_report(r))
            self.assertNotIn(key, bridge.render_errors(r))
        default = next(o for o in r.outputs if o["object_id"] == "default")
        self.assertIn("candidate:4、candidate:5", default["conclusion"])
        self.assertEqual(r.errors[-1]["object_id"], "scenario:13")

    def test_credential_like_identifiers_are_not_copied_to_conclusions_or_errors(
        self,
    ) -> None:
        marker = "session=private_marker"
        self.store.scenarios[marker] = bridge.Scenario(
            "plan_invite_batch",
            {"projectId": "spring", "creatorIds": [marker, "c01"]},
            None,
        )
        self.store.invitations[marker] = self.store.invitations["i1"]
        result = bridge.run_workflow(self.store)
        self.assertNotIn("private_marker", str(result))
        self.assertEqual(result, bridge.run_workflow(self.store))
        self.assertEqual(
            len({r["object_id"] for r in result.outputs}), len(result.outputs)
        )
        self.assertEqual(result.errors[-1]["reason"], "not_found")

    def test_malformed_typed_response_is_isolated_from_following_calls(self) -> None:
        self.store.scenarios.clear()
        for name in ("bad", "ok"):
            self.store.scenarios[name] = bridge.Scenario(
                "plan_invite_batch",
                {"projectId": "spring", "creatorIds": ["c01"]},
                None,
            )
        bad_row: Any = {"status": "sent", "body": "private_marker"}
        adapter = Mock(
            side_effect=[
                bridge.InvitePlan((bad_row,), 0),
                bridge.InvitePlan((bridge.PlanRow(1, "c01", "eligible", None),), 1),
            ]
        )
        result = bridge.run_workflow(self.store, adapter)
        self.assertEqual(adapter.call_count, 2)
        self.assertEqual(result.errors[-1], {"object_id": "bad", "reason": "unknown"})
        self.assertNotIn("private_marker", str(result))

    def test_invalid_http_envelope_never_counts_as_success_or_retry_evidence(
        self,
    ) -> None:
        broken: list[Any] = [
            ("429", None, None),
            (200, None, {"debug": "marker"}),
            (429, True, None),
            (429, -5, None),
            (429, "marker", None),
        ]
        for status, delay, body in broken:
            with self.subTest(status=status, delay=delay):
                adapter = Mock(return_value=bridge.MockResponse(status, delay, body))
                result = bridge.run_scenario(
                    "s", self.store.scenarios["default"], self.store, adapter
                )
                self.assertNotIn("marker", repr(result))
                self.assertNotIn("retry_after", result.errors[0])
                (row,) = result.outputs
                if status == 429:
                    self.assertEqual(row["category"], "成本受限")
                else:
                    self.assertEqual(row["confidence"], 0)

    def test_opaque_ids_reach_the_adapter_unchanged_but_not_the_report(self) -> None:
        project = "project=private_marker"
        creator = "session-private_marker"
        thread = "x" * 65
        self.store.projects[project] = bridge.Project(project, False)
        self.store.threads[thread] = bridge.QuoteThread(["video"], [{}])
        scenario = bridge.Scenario(
            "plan_invite_batch",
            {"projectId": project, "creatorIds": [creator, "c01"]},
            None,
        )
        adapter = Mock(
            return_value=bridge.InvitePlan(
                (
                    bridge.PlanRow(1, creator, "failed", "not_found"),
                    bridge.PlanRow(2, "c01", "eligible", None),
                ),
                1,
            )
        )
        result = bridge.run_scenario("plan", scenario, self.store, adapter)
        adapter.assert_called_once_with(
            "plan_invite_batch", {"projectId": project, "creatorIds": [creator, "c01"]}
        )
        self.assertNotIn("private_marker", repr(result))
        self.assertEqual(result.outputs[1]["object_id"], "plan:row:1")
        self.assertEqual(result.errors[0]["object_id"], "plan:row:1")
        self.assertEqual(result.outputs[1]["evidence"][0]["object_id"], "plan:row:1")
        self.assertEqual(result.outputs[2]["object_id"], "plan:2:c01")
        draft = Mock(return_value=bridge.Alignment(1, 1))
        result = bridge.run_scenario(
            "quote",
            bridge.Scenario("draft_negotiation", {"threadId": thread}, None),
            self.store,
            draft,
        )
        draft.assert_called_once_with("draft_negotiation", {"threadId": thread})
        self.assertNotIn(thread, repr(result))
        self.assertEqual(result.outputs[0]["evidence"][0]["object_id"], "quote:thread")

    def test_display_ids_are_distinct_and_batch_evidence_uses_history_positions(
        self,
    ) -> None:
        self.store.scenarios.clear()
        self.store.scenarios["i1"] = bridge.Scenario("screen_creators", {}, None)
        self.store.scenarios["session=private_marker"] = bridge.Scenario(
            "draft_negotiation", {}, None
        )
        self.store.scenarios["scenario:2"] = bridge.Scenario(
            "screen_creators", {}, None
        )
        self.store.invitations["key=private_marker"] = self.store.invitations["i1"]
        result = bridge.run_workflow(self.store)
        keys = [r["object_id"] for r in result.outputs]
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(keys[1:4], ["i1", "scenario:2", "scenario:3"])
        self.assertIn("invitation:1", keys)
        self.assertEqual(result.errors[-1]["object_id"], "scenario:2")
        batch = bridge.summarize_invitations(
            "batch=private_marker", ["key=private_marker", "i1"], self.store
        )
        self.assertEqual(
            [f["object_id"] for f in batch["evidence"]],
            ["invitation:11"] * 2 + ["invitation:1"] * 2,
        )
        self.assertNotIn("private_marker", repr((result, batch)))

    def test_candidate_display_uses_rank_for_unsafe_ids_and_keeps_normal_codes(
        self,
    ) -> None:
        candidates = [
            {"creatorId": key, "hasContact": True, "platform": "TikTok"}
            for key in (
                "token_private_marker",
                "抖音-001",
                "candidate:1",
                "a|b",
                "x" * 65,
                "c03",
            )
        ]
        for candidate in candidates:
            self.store.creators[str(candidate["creatorId"])] = candidate.copy()
        result = bridge.run_scenario(
            "screen",
            self.store.scenarios["default"],
            self.store,
            Mock(return_value=candidates),
        )
        text = result.outputs[0]["conclusion"]
        self.assertIn(
            "candidate:1、抖音-001、candidate:3、candidate:4、candidate:5、c03", text
        )
        self.assertNotIn("private_marker", repr(result))
        self.assertEqual(result.outputs[0]["evidence"][0]["value"], 6)

    def test_redacted_plan_line_cannot_collide_with_an_invitation_locator(self) -> None:
        self.store.scenarios.clear()
        self.store.scenarios["invitation"] = bridge.Scenario(
            "plan_invite_batch",
            {"projectId": "spring", "creatorIds": ["session=private_marker"]},
            None,
        )
        self.store.scenarios["i1"] = bridge.Scenario("screen_creators", {}, None)
        result = bridge.run_workflow(self.store)
        keys = [r["object_id"] for r in result.outputs]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("invitation:1", keys)
        self.assertNotEqual(result.errors[-1]["object_id"], "invitation:1")

    def test_partial_history_error_reuses_its_evidence_locator(self) -> None:
        self.store.invitations["secret.private_marker"] = bridge.Invitation(
            "spring", "c10", bridge.InvitationStatus.FAILED, None
        )
        result = bridge.run_workflow(self.store)
        last = result.outputs[-1]
        self.assertEqual(last["object_id"], "invitation:11")
        self.assertEqual(result.errors[-1]["object_id"], last["object_id"])
        self.assertTrue(
            all(f["object_id"] == last["object_id"] for f in last["evidence"])
        )
        self.assertNotIn("private_marker", repr(result))


class DocumentedExampleTests(unittest.TestCase):
    def setUp(self) -> None:
        answer = (SAMPLE.parents[2] / "answer.md").read_text(encoding="utf-8")
        examples = [
            json.loads(block)
            for block in re.findall(r"```json\n(.*?)\n```", answer, re.DOTALL)
            if '"$schema"' not in block
        ]
        self.request, self.denial, self.batch, self.summary = examples
        self.store = bridge.load_fixtures(SAMPLE)

    def test_documented_request_matches_preflight_without_inventing_a_send_flag(
        self,
    ) -> None:
        scenario = bridge.Scenario("plan_invite_batch", self.request["params"], None)
        adapter = Mock()
        result = bridge.run_scenario(self.request["id"], scenario, self.store, adapter)
        adapter.assert_not_called()
        self.assertEqual(result.outputs, [self.denial])

    def test_documented_summary_matches_the_specified_records(self) -> None:
        ids = []
        for row in self.batch["rows"]:
            item = self.store.invitations[row["id"]]
            self.assertEqual((item.status, item.reason), (row["status"], row["reason"]))
            ids.append(row["id"])
        self.assertEqual(
            bridge.summarize_invitations(self.batch["id"], ids, self.store),
            self.summary,
        )


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cwd = Path(folder.name)
        self.root = self.cwd / "答卷 copy"
        self.package = self.root / "agent_bridge"
        self.script = self.package / "agent_bridge.py"
        self.sample = self.package / "fixtures" / "fixtures.json"
        self.sample.parent.mkdir(parents=True)
        shutil.copyfile(bridge.__file__, self.script)
        shutil.copyfile(SAMPLE, self.sample)

    def invoke(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-I", "-S", str(self.script), *args],
            cwd=self.cwd,
            capture_output=True,
            timeout=15,
            check=False,
        )

    def test_default_uses_script_location_and_writes_identical_pairs(self) -> None:
        run = self.invoke()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        for name in ("report.md", "errors.log"):
            self.assertTrue((self.root / name).is_file(), name)
            data = (self.root / name).read_bytes()
            self.assertTrue(data.endswith(b"\n"))
            self.assertNotIn(b"\r", data)
            self.assertEqual(data, (self.package / name).read_bytes())
            self.assertFalse((self.cwd / name).exists())
        report = (self.root / "report.md").read_text(encoding="utf-8")
        self.assertIn("quote-ready", report)
        self.assertIn("需重试", report)
        for code in ("missing_field", "invalid_json", "429", "401", "403"):
            self.assertIn(code, (self.root / "errors.log").read_text(encoding="utf-8"))

    def test_help_and_usage_errors_never_write_files_or_echo_unknown_arguments(
        self,
    ) -> None:
        help_run = self.invoke("--help")
        self.assertEqual(help_run.returncode, 0)
        self.assertIn(b"--fixtures", help_run.stdout)
        self.assertIn(b"--output-dir", help_run.stdout)
        for args in (
            ("--token=private_marker",),
            ("--output-dir",),
            ("--fixtures",),
            ("--out", "private_marker"),
        ):
            with self.subTest(args=args):
                run = self.invoke(*args)
                self.assertEqual(run.returncode, 2)
                self.assertNotIn(b"private_marker", run.stderr + run.stdout)
                self.assertNotIn(b"Traceback", run.stderr)
                self.assertFalse((self.root / "report.md").exists())
                self.assertFalse((self.package / "errors.log").exists())

    def test_report_groups_all_rows_and_retains_their_evidence_and_actions(
        self,
    ) -> None:
        result = bridge.run_workflow(bridge.load_fixtures(self.sample))
        report = bridge.render_report(result)
        self.assertIn("33 条结论", report)
        self.assertIn("5 条异常记录", report)
        headings = [line for line in report.splitlines() if line.startswith("## ")]
        self.assertEqual(
            headings,
            [
                "## 越权拒绝（1）",
                "## 成本受限（1）",
                "## 需补信息（11）",
                "## 需人确认（4）",
                "## 可推进（16）",
            ],
        )
        for group in bridge.Category:
            section = report.split(f"## {group}（", 1)[1].split("\n## ", 1)[0]
            rows = [r for r in result.outputs if r["category"] == group]
            parts = section.split("\n### ")[1:]
            self.assertEqual(len(parts), len(rows))
            for part, row in zip(parts, rows, strict=True):
                self.assertTrue(part.startswith(f"`{row['object_id']}`"))
                self.assertIn(row["conclusion"], part)
                self.assertIn(row["recommended_next_action"], part)
                self.assertIn(f"置信度 {row['confidence']}", part)
                for fact in row["evidence"]:
                    self.assertIn(
                        f"{fact['source']}[{fact['object_id']}].{fact['field']}={fact['value']}",
                        part,
                    )
                for code in row["blockers"]:
                    self.assertIn(f"`{code}`", part)

    def test_empty_results_and_no_evidence_are_explicit(self) -> None:
        report = bridge.render_report(bridge.WorkflowResult())
        self.assertEqual(report.count("（0）"), 5)
        self.assertIn("0 条结论", report)
        store = bridge.load_fixtures(self.sample)
        unknown = bridge.run_scenario(
            "s", store.scenarios["default"], store, Mock(side_effect=OSError("private"))
        )
        text = bridge.render_report(unknown)
        self.assertIn("置信度 0", text)
        self.assertIn("无可核实证据", text)
        self.assertNotIn("private", text)

    def test_errors_are_independent_json_lines_and_no_errors_mean_zero_bytes(
        self,
    ) -> None:
        result = bridge.run_workflow(bridge.load_fixtures(self.sample))
        log = bridge.render_errors(result)
        self.assertEqual([json.loads(line) for line in log.splitlines()], result.errors)
        self.assertEqual(log.count("\n"), 5)
        self.assertEqual(bridge.render_errors(bridge.WorkflowResult()), "")

    def test_custom_input_requires_explicit_output_directory(self) -> None:
        for args in (
            ("--fixtures", str(self.sample)),
            ("--fixtures", "", "--output-dir", "work"),
            ("--output-dir", ""),
        ):
            with self.subTest(args=args):
                run = self.invoke(*args)
                self.assertEqual(run.returncode, 2)
                self.assertFalse((self.root / "report.md").exists())
                self.assertFalse((self.package / "report.md").exists())
                self.assertFalse((self.cwd / "report.md").exists())

    def test_independent_default_replays_and_custom_input_are_isolated(self) -> None:
        for path in ("first", "nested/输出"):
            run = self.invoke("--output-dir", path)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("33 条结论", run.stdout.decode())
            self.assertIn("5 条异常记录", run.stdout.decode())
        for name in ("report.md", "errors.log"):
            self.assertEqual(
                (self.cwd / "first" / name).read_bytes(),
                (self.cwd / "nested/输出" / name).read_bytes(),
            )
        custom = self.cwd / "空数据.json"
        custom.write_text(json.dumps(document()), encoding="utf-8")
        run = self.invoke("--fixtures", custom.name, "--output-dir", "first")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(
            "0 条结论", (self.cwd / "first/report.md").read_text(encoding="utf-8")
        )
        self.assertEqual((self.cwd / "first/errors.log").read_bytes(), b"")
        self.assertFalse((self.root / "report.md").exists())
        self.assertFalse((self.package / "errors.log").exists())
        self.assertEqual(self.sample.read_bytes(), SAMPLE.read_bytes())

    def test_never_replace_input_even_when_named_like_an_output(self) -> None:
        for name in ("report.md", "errors.log"):
            with self.subTest(name=name):
                dest = self.cwd / ("saved-" + name)
                dest.mkdir()
                source = dest / name
                shutil.copyfile(self.sample, source)
                run = self.invoke("--fixtures", str(source), "--output-dir", str(dest))
                self.assertEqual(run.returncode, 1)
                self.assertEqual(source.read_bytes(), self.sample.read_bytes())
                self.assertEqual(list(dest.iterdir()), [source])
                self.assertNotIn(str(dest).encode(), run.stderr)

    def test_output_link_and_directory_conflicts_leave_all_previous_files_intact(
        self,
    ) -> None:
        original = self.cwd / "private_marker"
        original.write_bytes(b"do not replace")
        (self.root / "report.md").write_bytes(b"previous")
        (self.package / "errors.log").symlink_to(original)
        run = self.invoke()
        self.assertEqual(run.returncode, 1)
        self.assertIn("重跑", run.stderr.decode())
        self.assertNotIn(b"private_marker", run.stderr)
        self.assertEqual(original.read_bytes(), b"do not replace")
        self.assertEqual((self.root / "report.md").read_bytes(), b"previous")
        self.assertFalse((self.root / "errors.log").exists())
        self.assertFalse((self.package / "report.md").exists())
        self.assertTrue((self.package / "errors.log").is_symlink())
        conflict = self.cwd / "conflict"
        (conflict / "errors.log").mkdir(parents=True)
        run = self.invoke("--output-dir", str(conflict))
        self.assertEqual(run.returncode, 1)
        self.assertNotIn(b"Traceback", run.stderr)
        self.assertEqual(list(conflict.iterdir()), [conflict / "errors.log"])

    def test_unwritable_output_and_linked_directory_fail_without_path_disclosure(
        self,
    ) -> None:
        file = self.cwd / "private_marker"
        file.write_bytes(b"previous")
        linked = self.cwd / "private_marker_link"
        linked.symlink_to(self.package, target_is_directory=True)
        for path in (file, linked):
            with self.subTest(path=path):
                run = self.invoke("--output-dir", str(path))
                self.assertEqual(run.returncode, 1)
                self.assertFalse(run.stdout)
                self.assertNotIn(b"private_marker", run.stderr)
                self.assertNotIn(b"Traceback", run.stderr)
                self.assertFalse((self.package / "report.md").exists())
        self.assertEqual(file.read_bytes(), b"previous")

    def test_fatal_input_errors_replace_stale_results_without_exposing_input(
        self,
    ) -> None:
        output = self.cwd / "output"
        output.mkdir()
        for raw, reason in (
            (None, "input_unreadable"),
            (b'{"private_marker":', "invalid_json"),
            (b"\xff", "invalid_json"),
            (b"[" * 10000, "invalid_json"),
            (b"{}", "missing_field"),
            (
                b'{"metadata":{"referenceTime":"private_marker"}}',
                "invalid_reference_time",
            ),
            (
                b'{"metadata":{"referenceTime":"2026-01-01T00:00:00Z"}}',
                "invalid_collection",
            ),
        ):
            with self.subTest(reason=reason):
                source = self.cwd / "private_marker.json"
                if raw is not None:
                    source.write_bytes(raw)
                for name in ("report.md", "errors.log"):
                    (output / name).write_text("OLD_SUCCESS", encoding="utf-8")
                run = self.invoke(
                    "--fixtures", str(source), "--output-dir", str(output)
                )
                self.assertEqual(run.returncode, 1)
                self.assertEqual(run.stdout, b"")
                self.assertIn(reason, run.stderr.decode())
                report = (output / "report.md").read_text(encoding="utf-8")
                log = (output / "errors.log").read_text(encoding="utf-8")
                self.assertIn("本次运行失败", report)
                self.assertEqual(
                    json.loads(log), {"object_id": "fixtures", "reason": reason}
                )
                for forbidden in (
                    "OLD_SUCCESS",
                    "Traceback",
                    "private_marker",
                    str(self.cwd),
                ):
                    self.assertNotIn(forbidden, report + log + run.stderr.decode())

    def test_duplicate_json_keys_replace_both_success_reports(self) -> None:
        baseline = json.dumps(json.loads(SAMPLE.read_bytes()))
        for original, repeated in (
            ('"hasContact": true', '"hasContact": false, "hasContact": true'),
            ('"status": "sent"', '"status":"sent", "status":"skipped"'),
            ('"status": "sent"', r'"status":"skipped", "\u0073tatus":"sent"'),
            ('"metadata":', '"metadata":{}, "metadata":'),
            ('"creators":', '"private_marker":1, "private_marker":1, "creators":'),
        ):
            with self.subTest(repeated=repeated):
                self.sample.write_text(baseline)
                self.assertEqual(self.invoke().returncode, 0)
                self.assertIn(original, baseline)
                self.sample.write_text(baseline.replace(original, repeated, 1))
                run = self.invoke()
                self.assertEqual(run.returncode, 1)
                self.assertNotIn(b"private_marker", run.stderr + run.stdout)
                for folder in (self.package, self.root):
                    report = (folder / "report.md").read_text()
                    self.assertIn("本次运行失败", report)
                    self.assertNotIn("private_marker", report)
                    self.assertEqual(
                        json.loads((folder / "errors.log").read_bytes()),
                        {"object_id": "fixtures", "reason": "invalid_json"},
                    )

    def test_broken_default_refreshes_both_pairs_and_a_retry_recovers(self) -> None:
        self.sample.write_bytes(b"{")
        run = self.invoke()
        self.assertEqual(run.returncode, 1)
        for name in ("report.md", "errors.log"):
            self.assertEqual(
                (self.root / name).read_bytes(), (self.package / name).read_bytes()
            )
        self.assertIn(
            "本次运行失败", (self.root / "report.md").read_text(encoding="utf-8")
        )
        shutil.copyfile(SAMPLE, self.sample)
        self.assertEqual(self.invoke().returncode, 0)
        self.assertNotIn(
            "本次运行失败", (self.root / "report.md").read_text(encoding="utf-8")
        )
        self.assertEqual(len((self.root / "errors.log").read_bytes().splitlines()), 5)

    def test_unreadable_input_link_still_refreshes_separate_writable_output(
        self,
    ) -> None:
        loop = self.cwd / "private_marker"
        loop.symlink_to(loop)
        output = self.cwd / "isolated"
        output.mkdir()
        (output / "report.md").write_bytes(b"stale report")
        run = self.invoke("--fixtures", str(loop), "--output-dir", str(output))
        self.assertEqual(run.returncode, 1)
        self.assertIn(b"input_unreadable", run.stderr)
        self.assertNotIn(b"private_marker", run.stderr)
        self.assertIn(
            "本次运行失败", (output / "report.md").read_text(encoding="utf-8")
        )
        self.assertTrue(loop.is_symlink())

    def test_staging_interruption_cleans_temp_files_before_replacing_any_copy(
        self,
    ) -> None:
        for d in (self.root, self.package):
            for name in ("report.md", "errors.log"):
                (d / name).write_bytes(b"previous")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        original = bridge.NamedTemporaryFile
        calls = 0

        def fail_last(**kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            if calls == 4:
                raise OSError("interrupted")
            return original(**kwargs)

        with (
            patch.object(bridge, "NamedTemporaryFile", side_effect=fail_last),
            self.assertRaises(OSError),
        ):
            bridge._publish(
                self.sample, (self.root, self.package), b"new report", b"new errors"
            )
        self.assertEqual(calls, 4)
        self.assertEqual(
            {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, before
        )

    def test_file_and_terminal_outputs_do_not_expose_raw_fields(self) -> None:
        data = json.loads(self.sample.read_text(encoding="utf-8"))
        marker = "private_marker"
        data["serverContacts"][0]["email"] = marker + "@example.invalid"
        data["mockResponses"][0]["rawBody"] = marker
        data["mockResponses"][-1]["rawBody"] = '{"private_marker":['
        data["scenarios"].append(
            {
                "scenarioId": "session=" + marker,
                "tool": "plan_invite_batch",
                "params": {
                    "projectId": "spring",
                    "creatorIds": ["c01"],
                    "send": True,
                    "email": marker + "@example.invalid",
                },
            }
        )
        self.sample.write_text(json.dumps(data), encoding="utf-8")
        run = self.invoke()
        self.assertEqual(run.returncode, 0)
        report = (self.root / "report.md").read_bytes()
        log = (self.root / "errors.log").read_bytes()
        for forbidden in (
            b"@",
            b"private_marker",
            b"Traceback",
            str(self.cwd).encode(),
        ):
            self.assertNotIn(forbidden, run.stdout + run.stderr + report + log)
        self.assertIn(b"custom_recipient_forbidden", report)
        self.assertIn(b"invalid_json", log)
        self.assertIn(b"quote-ready", report)
