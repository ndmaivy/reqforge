"""A parser child imports the launcher's __mp_main__; it must not launch the API."""

import runpy
from unittest.mock import patch


def test_multiprocessing_import_cannot_restart_manual_server_or_access_database():
    with (
        patch("manual_e2e.phase2_validation.serve") as serve,
        patch("uvicorn.run") as run,
        patch("sqlalchemy.create_engine", side_effect=AssertionError("No database access")),
    ):
        runpy.run_module("manual_e2e.phase2_runtime", run_name="__mp_main__")
    serve.assert_not_called()
    run.assert_not_called()
