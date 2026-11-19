"""Offline safety checks; no DB, Docker, pytest fixtures or provider calls."""

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from manual_e2e import integrated as runner


class IntegratedSafetyTests(unittest.TestCase):
    def setUp(self):
        guard = patch.object(
            runner,
            "engine_for",
            side_effect=AssertionError("Offline tests must mock database access"),
        )
        guard.start()
        self.addCleanup(guard.stop)

    def test_urls_are_fixed_and_never_include_passwords(self):
        from sqlalchemy.engine import make_url

        for target in (runner.API, runner.INTEGRITY, runner.MANUAL):
            url = make_url(runner.url_for(target))
            self.assertEqual((url.host, url.port, url.database), ("127.0.0.1", 55432, target))
            self.assertIsNone(url.password)
        for target in ("reqforge", "reqforge_gap2c_manual_test", "reqforge_gap5b_manual_test"):
            with self.assertRaises(RuntimeError):
                runner.url_for(target)

    def test_environment_drops_inherited_connection_overrides_and_cleanup(self):
        with patch.dict(
            os.environ,
            {
                "PGSERVICE": "unsafe",
                "PGHOST": "other",
                "PGPASSWORD": "not-test",
                "TEST_DATABASE_URL": "unsafe",
                "REQFORGE_ALLOW_TEST_DB_CLEANUP": "YES",
            },
        ):
            env = runner.clean_environment("synthetic-test-secret")
        self.assertNotIn("PGHOST", env)
        self.assertNotIn("PGSERVICE", env)
        self.assertNotIn("TEST_DATABASE_URL", env)
        self.assertNotIn("REQFORGE_ALLOW_TEST_DB_CLEANUP", env)
        self.assertEqual(env["PGPASSWORD"], "synthetic-test-secret")
        self.assertEqual(env["DATABASE_URL"], "sqlite://")

    def test_graph_is_pinned_without_database_access(self):
        runner.verify_graph()

    def test_docker_failure_prevents_credential_read_and_connections(self):
        with (
            patch.object(
                runner, "verify_container", side_effect=RuntimeError("Docker unavailable")
            ),
            patch.object(runner.subprocess, "run") as read,
            patch.object(runner, "engine_for") as connect,
        ):
            with self.assertRaises(RuntimeError):
                runner.authenticate(True)
            read.assert_not_called()
            connect.assert_not_called()

    def test_prepare_cannot_create_manual_database_if_any_suite_fails(self):
        with (
            patch.object(runner, "verify_graph"),
            patch.object(runner, "provision", return_value=True) as provision,
            patch.object(runner, "run_suite", side_effect=RuntimeError("tests failed")),
        ):
            with self.assertRaises(RuntimeError):
                runner.prepare("synthetic")
            self.assertEqual(
                [call.args[0] for call in provision.call_args_list], [runner.API, runner.INTEGRITY]
            )

    def test_manual_creation_is_after_all_three_passing_suites(self):
        calls = []
        with (
            patch.object(runner, "verify_graph"),
            patch.object(
                runner, "provision", side_effect=lambda db, *a, **k: calls.append(db) or True
            ),
            patch.object(
                runner, "run_suite", side_effect=lambda p, name, *a, **k: calls.append(name)
            ),
            patch.object(runner, "verify"),
            patch.object(runner, "audit_automated"),
        ):
            runner.prepare("synthetic")
        self.assertEqual(
            calls, [runner.API, runner.INTEGRITY, "api", "concurrency", "integrity", runner.MANUAL]
        )

    def test_existing_manual_database_is_read_only(self):
        engine, connection = MagicMock(), MagicMock()
        engine.connect.return_value.execution_options.return_value.__enter__.return_value = (
            connection
        )
        connection.scalar.side_effect = ["postgres", 1]
        with (
            patch.object(runner, "verify_container", return_value="container-id"),
            patch.object(runner, "engine_for", return_value=engine),
            patch.object(runner, "verify") as verify,
            patch.object(runner, "migrate") as migrate,
        ):
            self.assertFalse(runner.provision(runner.MANUAL, "synthetic"))
            verify.assert_called_once_with(runner.MANUAL, "synthetic")
            connection.exec_driver_sql.assert_not_called()
            migrate.assert_not_called()

    def test_unsafe_creation_is_rejected_before_docker_or_database_access(self):
        with (
            patch.object(runner, "verify_container") as docker,
            patch.object(runner, "engine_for") as connect,
        ):
            with self.assertRaises(RuntimeError):
                runner.provision("reqforge", "synthetic")
            docker.assert_not_called()
            connect.assert_not_called()

    def test_readonly_audit_accepts_only_exact_documented_metadata_differences(self):
        engine = MagicMock()
        constraint = SimpleNamespace(
            name="ck_requirement_version_json",
            table=SimpleNamespace(name="requirement_versions"),
            sqltext="jsonb_typeof(content_snapshot) = 'object'::text AND "
            "jsonb_typeof(changed_fields) = 'array'::text",
        )
        with (
            patch.object(runner, "verify"),
            patch.object(runner, "engine_for", return_value=engine),
            patch("alembic.migration.MigrationContext.configure"),
            patch(
                "alembic.autogenerate.compare_metadata",
                return_value=[("remove_constraint", constraint)],
            ),
        ):
            runner.audit_automated("synthetic")
            constraint.sqltext = "true"
            with self.assertRaises(RuntimeError):
                runner.audit_automated("synthetic")

    def test_server_checks_manual_schema_before_starting_worker_or_uvicorn(self):
        with (
            patch.object(runner, "verify", side_effect=RuntimeError("missing schema")),
            patch("uvicorn.run") as launch,
        ):
            with self.assertRaises(RuntimeError):
                runner.serve("synthetic")
            launch.assert_not_called()

    def test_server_is_loopback_only_with_no_startup_seed_or_real_ai(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(runner, "verify", return_value={"database": runner.MANUAL}),
            patch("uvicorn.run") as launch,
        ):
            runner.serve("synthetic")
        self.assertEqual(launch.call_args.kwargs, {"host": "127.0.0.1", "port": 18000})
        app = launch.call_args.args[0]
        self.assertTrue(
            any(getattr(route, "path", None) == "/manual-e2e/identity" for route in app.routes)
        )


class IntegratedFixtureTests(unittest.TestCase):
    def context(self):
        from manual_e2e.integrated_fixture import CONTRADICT, EVIDENCE_PROJECT, SUPPORT

        return {
            "project": {"name": EVIDENCE_PROJECT},
            "requirement": {
                "title": "Đăng nhập Google",
                "description": "Hệ thống phải cho phép người dùng đăng nhập bằng Google.",
            },
            "needs": [{"id": "11111111-1111-4111-8111-111111111111"}],
            "feedback": [],
            "grouping_evidence": [
                {"feedback_id": "22222222-2222-4222-8222-222222222222", "content": SUPPORT}
            ],
            "validation_evidence_candidates": [
                {"feedback_id": "22222222-2222-4222-8222-222222222222", "content": SUPPORT},
                {"feedback_id": "33333333-3333-4333-8333-333333333333", "content": CONTRADICT},
                {"feedback_id": "44444444-4444-4444-8444-444444444444", "content": "Other"},
            ],
        }

    def test_verification_has_one_assessment_per_distinct_allowed_id(self):
        from manual_e2e.integrated_fixture import IntegratedManualAI

        context = self.context()
        result = asyncio.run(IntegratedManualAI().validate_requirement(context))
        rows = result.model_dump(mode="json")["evidence_assessments"]
        self.assertEqual(
            [row["relation"] for row in rows], ["SUPPORTS", "CONTRADICTS", "IRRELEVANT"]
        )
        self.assertEqual(len({row["feedback_id"] for row in rows}), 3)
        self.assertTrue(all("giả lập TEST" in row["rationale"] for row in rows))

    def test_unconfigured_project_keeps_honest_nonsemantic_stub(self):
        from manual_e2e.integrated_fixture import IntegratedManualAI

        context = self.context()
        context["project"]["name"] = "Ordinary project"
        result = asyncio.run(IntegratedManualAI().validate_requirement(context))
        self.assertTrue(
            all(row.relation.value == "IRRELEVANT" for row in result.evidence_assessments)
        )

    def test_generation_provenance_is_input_need_not_an_invented_id(self):
        from manual_e2e.integrated_fixture import IntegratedManualAI

        context = self.context()
        row = asyncio.run(IntegratedManualAI().generate_requirements(context)).requirements[0]
        self.assertEqual(str(row.source_need_ids[0]), context["needs"][0]["id"])
        self.assertEqual(row.confidence, 0.6)
        self.assertTrue(row.description.startswith("Hệ thống"))


if __name__ == "__main__":
    unittest.main()
