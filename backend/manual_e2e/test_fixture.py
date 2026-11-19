"""Offline checks: python -m unittest manual_e2e.test_fixture. No pytest/conftest/database."""

from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID

from app.core.config import Settings
from app.modules.analysis.need_matching.policy import configured_policy
from app.modules.analysis.need_matching.scoring import NeedCandidate, match_feedback
from manual_e2e.fixture import EXPORT, LOGIN, QUERY, SECOND_LOGIN, UNLINK, ManualMatchingAI
from manual_e2e.safety import require_manual_url

NEED = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
FEEDBACK = "33333333-3333-4333-8333-333333333333"
URL = "postgresql+psycopg://test@127.0.0.1:55432/reqforge_gap2c_manual_test"
DESCRIPTION = "Người dùng cần đăng nhập Google."


def output(scenario, text, identifiers=(NEED,)):
    context = {
        "project": {"name": f"[GAP2C:{scenario}]"},
        "feedback": [{"id": FEEDBACK, "content": text}],
        "existing_needs": [
            {"id": identifier, "title": LOGIN, "description": DESCRIPTION}
            for identifier in identifiers
        ],
    }
    return asyncio.run(ManualMatchingAI().analyze_feedback(context))


def evaluate(text, identifiers=(NEED,)):
    policy = configured_policy(Settings(_env_file=None, database_url="sqlite://"))
    return match_feedback(
        text,
        [NeedCandidate(UUID(identifier), LOGIN + "\n" + DESCRIPTION) for identifier in identifiers],
        policy,
    )


class ManualFixtureTests(unittest.TestCase):
    def test_container_guard_accepts_only_expected_isolated_container(self):
        from manual_e2e.database import validate_container

        valid = {
            "id": "test-id",
            "name": "/reqforge-gap5a-pgtest",
            "image": "postgres:16",
            "running": True,
            "ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55432"}]},
            "mounts": [],
        }
        self.assertEqual(validate_container(valid), "test-id")
        for invalid in (
            {**valid, "name": "/wrong-container"},
            {**valid, "ports": {"5432/tcp": [{"HostIp": "0.0.0.0", "HostPort": "55432"}]}},
            {**valid, "image": "postgres:15"},
            {**valid, "mounts": [{"Type": "volume", "Name": "any-volume"}]},
        ):
            with self.assertRaises(RuntimeError):
                validate_container(invalid)

    def test_unavailable_docker_stops_provision_before_any_database_connection(self):
        from manual_e2e.database import provision

        with (
            patch.dict(os.environ, {}, clear=True),
            patch(
                "manual_e2e.database.verify_container", side_effect=RuntimeError("Docker paused")
            ),
            patch("manual_e2e.database.create_engine") as connect,
        ):
            with self.assertRaises(RuntimeError):
                provision(URL)
            connect.assert_not_called()

    def test_existing_database_is_never_created_reset_or_migrated(self):
        from manual_e2e.database import provision

        connection = MagicMock()
        connection.execute.return_value.one.return_value = ("postgres", "160005")
        connection.scalar.return_value = 1
        engine = MagicMock()
        engine.connect.return_value.execution_options.return_value.__enter__.return_value = (
            connection
        )
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("manual_e2e.database.verify_container", return_value="test-id"),
            patch("manual_e2e.database.create_engine", return_value=engine),
            patch("manual_e2e.database.verify_database", return_value={"database": "manual-test"}),
            patch("manual_e2e.database.command.upgrade") as migrate,
            patch("builtins.print"),
        ):
            self.assertFalse(provision(URL)["created"])
            connection.exec_driver_sql.assert_not_called()
            migrate.assert_not_called()

    def test_match_response_agrees_with_real_policy(self):
        result = evaluate(QUERY)
        self.assertEqual(result.decision, "MATCH")
        self.assertEqual(
            output("MATCH", QUERY).candidate_needs[0].matched_existing_need_id,
            result.proposed_need_id,
        )

    def test_unknown_requires_review_and_keeps_confidence_null(self):
        self.assertEqual(evaluate("Google").decision, "NEEDS_REVIEW")
        self.assertIsNone(output("UNKNOWN", "Google").candidate_needs[0].confidence)

    def test_veto_remains_a_backend_exclusion(self):
        result = evaluate(UNLINK)
        self.assertEqual(result.decision, "NO_MATCH")
        self.assertIn("different_action", result.ranked_candidates[0].exclusions)
        self.assertEqual(
            output("VETO", UNLINK).candidate_needs[0].matched_existing_need_id, UUID(NEED)
        )

    def test_near_tie_really_uses_two_distinct_candidates(self):
        result = evaluate(QUERY, (NEED, OTHER))
        self.assertEqual(result.reason, "top_candidates_too_close")
        self.assertEqual(result.ranked_candidates[0].score, result.ranked_candidates[1].score)
        self.assertIsNone(
            output("NEAR_TIE", SECOND_LOGIN).candidate_needs[0].matched_existing_need_id
        )

    def test_disagreement_does_not_change_backend_score(self):
        self.assertEqual(evaluate(QUERY).decision, "MATCH")
        self.assertIsNone(output("DISAGREE", QUERY).candidate_needs[0].matched_existing_need_id)

    def test_no_match_and_fresh_bootstrap_have_no_existing_id(self):
        self.assertEqual(evaluate(EXPORT).decision, "NO_MATCH")
        self.assertIsNone(output("NO_MATCH", EXPORT).candidate_needs[0].matched_existing_need_id)
        self.assertIsNone(output("MATCH", LOGIN, ()).candidate_needs[0].matched_existing_need_id)

    def test_stub_fallback_does_not_invent_existing_match(self):
        self.assertIsNone(output("UNCONFIGURED", QUERY).candidate_needs[0].matched_existing_need_id)

    def test_ranking_and_fixture_selection_are_stable(self):
        self.assertEqual(evaluate(QUERY, (NEED, OTHER)), evaluate(QUERY, (OTHER, NEED)))
        first = output("MATCH", QUERY, (NEED, OTHER))
        self.assertEqual(first, output("MATCH", QUERY, (OTHER, NEED)))

    def test_database_guard_rejects_production_manual_old_and_connection_overrides(self):
        with patch.dict(os.environ, {}, clear=True):
            for url in (
                None,
                URL.replace("55432", "5432"),
                URL.replace("55432", "55433"),
                URL.replace("reqforge_gap2c_manual_test", "reqforge"),
                URL.replace("127.0.0.1", "localhost"),
                URL + "?host=other",
                URL.replace("gap2c_manual", "gap5b_api"),
            ):
                with self.assertRaises(RuntimeError):
                    require_manual_url(url)
            self.assertEqual(require_manual_url(URL), URL)

    def test_cleanup_flag_is_forbidden_even_for_valid_manual_target(self):
        with patch.dict(os.environ, {"REQFORGE_ALLOW_TEST_DB_CLEANUP": "YES"}):
            with self.assertRaises(RuntimeError):
                require_manual_url(URL)

    def test_preflight_failure_never_imports_or_starts_real_application(self):
        from manual_e2e.server import build_app

        with (
            patch.dict(os.environ, {"DATABASE_URL": URL}),
            patch("manual_e2e.server.verify_database", side_effect=RuntimeError("not ready")),
            patch("app.core.config.get_settings") as settings,
        ):
            with self.assertRaises(RuntimeError):
                build_app()
            settings.assert_not_called()


if __name__ == "__main__":
    unittest.main()
