# CON-02A — Final PostgreSQL Verification

Verified 2026-11-18. Scope: verify existing Option A; no business logic, API, UI or
migration changes. No CON-03 or Option B implementation.

## Interrupted run: what is known

The original `/tmp/reqforge-con02-pg-concurrency.txt` is still exactly 64 bytes:
63 `.` characters followed by `F`. No traceback, summary or JUnit was saved by that
run. The pytest lastfailed cache does not identify this failure. Its original
exception and cause **cannot be recovered or established** from the available evidence.
Docker later disconnecting is not proof that Docker caused the assertion failure.

Collect-only of the same sorted integration module selection now returns 65 original
items. Item 64 is
`test_worker_leases_postgres.py::test_lost_heartbeat_cancels_provider_and_worker_can_dispatch_again`.
This is an inference about the old `F` position, not a recovered failure report.
That test passed standalone and in both full concurrency runs during this verification.
No production worker change or speculative timing change was made.

## Fresh disposable identity and migration

- Container: `reqforge-con02-final-pgverify`.
- ID: `fa3ae8ad9856a96e9e42a43cdefaaaf2af7fdaf36e9b6b8137fdbc1a2a9c8b7e`.
- Image: `postgres:16-alpine`; running PostgreSQL 16.15.
- Host endpoint: **127.0.0.1:55441**, mapped to container port 5432.
- Database: **reqforge_con02_final_api_test**, role `con02_final_test`.
- PostgreSQL cluster system identifier: `7709397111832174627`.
- Mounts: none; PGDATA is tmpfs. Container was newly created after checking name and
  port availability, and is retained after verification. No existing container was reused.
- Password was randomly generated and passed privately via stdin, never logged or
  placed in a connection URL. Only this new container's credential was accessed.

Before migration/cleanup, the runner checked container ID, image, label, loopback port,
mounts/tmpfs, SQL current_database/current_user/server version and cluster identifier.
The database was new and empty. Upgraded to **20261116_0014**, inserted one synthetic
legacy Feedback into this new database only, then upgraded **0014 → 20261117_0015**.
The sentinel retained its content, NEW status and null import origin. No backfill or
history rewriting occurred. Final revision and all **24 public tables** survived tests.

Schema inspection verified all three new tables, JSONB event snapshots, six CHECKs,
four unique constraints, three explicit indexes, nine RESTRICT FKs, and three enabled
CON-02 triggers. Existing import-batch metadata/trigger was also checked.

The additional PostgreSQL negative test exercises actual INSERT rejection:

- Reversed kept/excluded IDs: trigger SQLSTATE `23514`, expected message.
- Whitespace reason: `23514`, `ck_conflict_exclusion_note`.
- Zero sequence: `23514`, `ck_conflict_event_sequence`.
- Duplicate case/sequence: `23505`, `uq_conflict_event_sequence`.
- Exclusion pointing to an event that excluded a different Feedback: `23503`, exact FK.

Every rejected write uses a savepoint; one valid event/exclusion remains unchanged.
Existing tests verify UPDATE/DELETE `55000` and Feedback deletion FK `23503`.
These guards do not claim absolute immutability against privileged TRUNCATE or disabled
triggers. No runtime-role policy was changed here.

## Results

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| PostgreSQL API regression | 241 | 0 | 0 |
| PostgreSQL concurrency/integration, including new constraint test | 66 | 0 | 0 |
| PostgreSQL Gap 5 integrity | 3 | 0 | 0 |
| **Final PostgreSQL suites (unique tests)** | **310** | **0** | **0** |
| Earlier concurrency repeat, before adding constraint test | 65 | 0 | 0 |
| Standalone suspected worker test | 1 | 0 | 0 |
| SQLite/stub full backend regression | 459 | 0 | 69 |
| Standalone SQLite/mock database-safety tests (included above) | 39 | 0 | 0 |

Coverage: **92.78%**, branch coverage enabled, required >=90% satisfied.
Ruff and `git diff --check`: PASS. Frontend/runtime source was not changed and frontend
was not rerun in this verification. No browser or real-provider E2E was executed.
Existing TestClient deprecation and an IMP-01 serializer warning remain non-failing.

The seven CON-02 PostgreSQL cases cover opposing Owner/Editor decisions, one successful
event/exclusion, busy/stale conflicts, rollback/retry, enqueue blocked by the Project gate
(with `pg_blocking_pids`), PENDING/RUNNING AI exclusion refusal, controlled in-flight
Validation, immutable history/FKs, and the new INSERT integrity checks. Events/Queues and
actual PostgreSQL locks synchronize these tests. Existing review, worker lease/fencing,
matching, import, versioning and validation tests also pass.

Full `alembic check` still reports two previously recorded unrelated differences:

- Add `uq_user_need_evidence_review` on `user_need_evidence_reviews`.
- Remove `ck_requirement_version_json` on `requirement_versions`.

CON-02 contributes no schema drift. **Full-repository alembic check is not PASS**;
these old constraints/migrations were not changed to suppress the result.

## Durable artifacts

Host-side reports remain available if Docker disconnects:

- `/tmp/reqforge-con02-final-artifacts/summary.json`.
- `api-1794983970647761000/`: 241 API cases.
- `concurrency-1794984038349748000/`: final 66 cases.
- `integrity-1794984088505744000/`: 3 integrity cases.
- `offline-1794984056933908000/`: full regression and coverage XML.
- `concurrency-1794983927610117000/`: earlier 65-case repeat.
- `suspect-1794983908267306000/`: suspected test standalone.

All relative directories above are under `/tmp/reqforge-con02-final-artifacts/`.
Each has full `pytest.log`, JUnit `junit.xml`, and `events.jsonl`. The optional temporary
plugin writes start/setup/call/teardown/finish events with node ID, outcome and immediate
failure traceback, flushing and fsyncing every event before teardown. Pytest also uses
verbose output and a 45-second faulthandler diagnostic timeout. This avoids depending
on a final summary/XML when interrupted. No `--showlocals` or credential-bearing URL.

Runner: `/tmp/reqforge_con02_final_pgverify.py`; reporting plugin:
`/tmp/reqforge_durable_pytest.py`; read-only schema checker:
`/tmp/reqforge_con02_final_schema_check.py`; pinned state:
`/tmp/reqforge-con02-final-pgverify-state.json`. Provision/schema logs are
`/tmp/reqforge-con02-final-provision.log` and `/tmp/reqforge-con02-final-schema.log`.
Do not rerun provision over an existing resource; it refuses existing container/state.
No automated cleanup is authorized outside the pinned new disposable database.

## Repository changes this verification

- `backend/tests/postgres_safety.py`: add exact new disposable database name.
- `backend/tests/integration/test_validation_locking_postgres.py`: exact new DB/55441 map.
- `backend/tests/unit/test_postgres_test_safety.py`: allowlist/opt-in/wrong-port mock case.
- `backend/tests/integration/test_conflict_reviews_postgres.py`: one INSERT integrity test.
- This report and link from `docs/con02_option_a_implementation.md`.
- `backend/.coverage`: generated coverage artifact; no application changes.

## Safety and conclusion

No database connection, migration or cleanup targeted production 5432, protected TEST
55432–55440 (including old CON-02 verification), or any Manual database. Only names/status
were listed to avoid collisions. No existing container/volume was mounted, restarted,
stopped, removed, migrated or reused; Manual frontend/backend 5175/18001 were untouched.
The new database alone received migration and guarded test cleanup. No real AI call,
commit, push or deploy.

**CON-02A final PostgreSQL verification PASS within the tested scope.** The old failure's
cause remains unverified; it did not recur. Manual Browser E2E remains separate. Use a
separately approved Manual database at 0015 and the checklist in
`con02_option_a_implementation.md`; do not migrate/reset existing protected Manual data
or treat this automated disposable database as a persistent user-test environment.
