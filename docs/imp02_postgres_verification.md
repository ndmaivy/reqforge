# IMP-02 — PostgreSQL Verification

Verified 2026-11-16. Scope: existing IMP-02 APIs and IMP-01 regression; no new application feature.

## Isolated environment

- New container: `reqforge-imp02-pgverify`.
- ID: `2f13d2290b66973901f0872142418f537e68dc75d43deb523efffe56b9caf51c`.
- Image: `postgres:16-alpine`; actual PostgreSQL 16.15.
- Binding: `127.0.0.1:55436 → 5432` only.
- Database: `reqforge_imp02_api_test`; TEST-only role: `imp02_test`.
- Cluster identifier: `7708804342111612963`.
- Storage: `Mounts=[]`, tmpfs `/var/lib/postgresql/data:rw`; no production/Manual volume.
- Alembic head/current: `20261116_0014`; 21 tables including alembic_version.

Docker daemon and existing container names/ports were inspected read-only. The new
name was absent; host port bind and cached PostgreSQL image were checked before
creation. In the newly created cluster, SQLAlchemy verified current_database/current_user,
PostgreSQL 16 and the cluster identity. Only postgres/template0/template1 existed
before creating the disposable API database. No existing database was reused.

Password is random TEST-only material supplied privately through Docker stdin and
read privately from the new container in memory. No password is in source, DSN,
command arguments, report or logs. No production/old TEST credentials were used.

## Migration/schema

Fresh database → 0013 → 0014: PASS. Existing migrations were not edited. No new migration.
A legacy Feedback sentinel created in this new database at 0013 retained its ID/project/
content/NEW status and NULL import origin after 0014. No history backfill occurred.

Verified JSONB feedback_ids, nullable feedback.import_batch_id, same-project composite
FK RESTRICT, importer/undoer/project FKs RESTRICT, count/state CHECK constraints,
UNIQUE(id, project_id), indexes and enabled import batch history trigger. Schema,
revision, actual database and cluster identity were rechecked before/after each suite.
No migration or SQL operation targeted any preexisting database.

## Results

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| PostgreSQL API: `tests/api` | 182 | 0 | 0 |
| PostgreSQL concurrency/integration | 59 | 0 | 0 |
| PostgreSQL Review History integrity | 3 | 0 | 0 |
| **Total PostgreSQL** | **244** | **0** | **0** |
| Mock-only test infrastructure safety unit tests | 34 | 0 | 0 |

Ruff `backend/app backend/tests backend/alembic`: PASS.
`git diff --check`: PASS.

The 7 IMP-02 tests in `tests/api/test_feedback_import_history.py` all passed against
PostgreSQL, covering:

- Independent records for repeated uploads, including identical filenames.
- Correct filename/importer/time/count and members per batch.
- Original file order, member pagination, stable newest-first history with UUID tie-break.
- Undo preserving original metadata/IDs and leaving other batches untouched.
- Deleted Feedback represented by `feedback: null`, never fabricated/replaced content.
- Existing Feedback represented by live edited/archived values, not an invented import snapshot.
- Viewer read, nonmember/unauthenticated denial, cross-project isolation.
- Inconsistent manifests cannot expose content belonging to another batch/Project.
- Manual/legacy Feedback keeps no guessed file origin.

IMP-01 API regression was included, covering NEW-only Undo, active/failed/completed
Analysis history, independent Validation evidence, snapshots/similarity dependencies,
rollback, authorization and duplicate Undo. The 59 concurrency/integration tests include
6 IMP-01 tests: distinct EDITOR users, one successful concurrent Undo with correct actor,
rollback/retry, Analyze reservation conflicts, actual PostgreSQL blocking observations
with Events/Queue/pg_blocking_pids, and import trigger/FK SQLSTATE checks. Other existing
worker, matching, review, validation and Requirement-version PostgreSQL suites passed.

Review History integrity verified immutable events and protected provenance with
specific SQLSTATE/constraint assertions. The fixture uses rollback; no migrations
are run by integrity tests.

All AI calls were stub/mock. No browser E2E or real provider was run. Existing warnings:
Starlette TestClient deprecation and grouped_needs serialization; no new runtime or
migration failure was discovered.

## Limited test infrastructure changes

- `backend/tests/postgres_safety.py`: add only `reqforge_imp02_api_test` to disposable allowlist.
- `backend/tests/integration/test_validation_locking_postgres.py`: exact IMP-02 port 55436;
  preserve IMP-01 55434 and older TEST target mappings.
- `backend/tests/unit/test_postgres_test_safety.py`: assert new opt-in and target helper
  port mapping with mocks; explicitly deny the protected Manual database names.
- `docs/imp02_import_history.md` and this verification report.

No runtime, frontend, database schema or migration source was changed for verification.

## Cleanup authorization and protected environments

Only the newly created database was cleaned by the automated fixture. Before cleanup,
existing guards validated database name, explicit
`REQFORGE_ALLOW_TEST_DB_CLEANUP=YES_DISPOSABLE_API_TEST_DATABASE`, schema completeness
and revision. The external guarded runner additionally verified new container ID,
loopback binding, mounts and cluster ID before each suite. It stripped inherited PG/
TEST database variables and used only the new passwordless target URL. Main DATABASE_URL
was SQLite for app import; each fixture's actual engine explicitly used the new TEST URL.
No suite was run in parallel with another suite sharing cleanup.

No connection or change to production 5432, old Manual 55432/55433, IMP-01 verification
55434 or IMP-01 Manual 55435. No restart/cleanup of their containers or Manual backend/
frontend processes. No commit, push or deploy.

The new IMP-02 container/database remains available; tmpfs is disposable and is not
Manual E2E storage. It was not automatically stopped or deleted. Temporary local runner,
nonsecret identity state and logs:

- `/tmp/reqforge_imp02_pgverify.py`
- `/tmp/reqforge-imp02-pgverify-state.json`
- `/tmp/reqforge-imp02-pg-api.txt`
- `/tmp/reqforge-imp02-pg-concurrency.txt`
- `/tmp/reqforge-imp02-pg-integrity.txt`

Conclusion: **IMP-02 PostgreSQL Verification PASS**. Manual UI verification remains a
separate user-driven step; no Manual application was restarted by this task.
