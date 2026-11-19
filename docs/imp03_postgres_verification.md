# IMP-03 — PostgreSQL Verification

Verified 2026-11-17. Existing IMP-03 implementation only; no IMP-04 or application feature added.

## Newly created disposable environment

- Container: `reqforge-imp03-pgverify`.
- ID: `88095a0879329139110886f04a38398d4a5691fc94b491904e44380fa593505f`.
- PostgreSQL image: `postgres:16-alpine`; actual version 16.15.
- Binding: `127.0.0.1:55437 → 5432` only.
- Database: `reqforge_imp03_api_test`; role: `imp03_test`.
- Cluster ID: `7708958739862675491`.
- Storage: `Mounts=[]`; tmpfs `/var/lib/postgresql/data:rw`, no production/Manual volume.
- Alembic current: `20261116_0014 (head)`; 21 tables including alembic_version.

Before creation: Docker daemon, absent container name, free port, absent nonsecret
verification state and cached image were checked. The newly initialized cluster had
only postgres/template0/template1 before CREATE DATABASE. SQLAlchemy verified actual
database/user/server version and cluster fingerprint before migrations/tests.

Random TEST credentials were supplied privately through Docker stdin and retrieved
only in memory from this new container after checking its ID/label/binding/mounts.
No credentials were taken from protected containers or databases; no password in
source, report, URL, command arguments or logs.

## Migration and schema

Empty database → 0013 → 0014: PASS using existing migration files, unmodified.
A legacy Feedback sentinel created only in this new DB at 0013 retained ID/project/
content/NEW status with NULL import_batch_id after upgrade. No guessed origin/backfill.

Verified JSONB, nullable import_batch_id, same-project composite FK, RESTRICT FKs,
CHECK/UNIQUE constraints, indexes and enabled import history trigger. All expected
tables/columns and revision were checked before/after every suite. No migration was
run on any database that existed before this task. No new migration was created.

## Results

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Full PostgreSQL API (`tests/api`) | 194 | 0 | 0 |
| PostgreSQL concurrency/integration | 59 | 0 | 0 |
| PostgreSQL Review History integrity | 3 | 0 | 0 |
| **Total PostgreSQL** | **256** | **0** | **0** |
| Mock-only safety unit tests | 35 | 0 | 0 |

Ruff on backend/app, backend/tests, backend/alembic: PASS.
`git diff --check`: PASS.

## IMP-03 assertions actually exercised on PostgreSQL

All 12 cases in `tests/api/test_feedback_origin.py` passed:

- Feedback from A/B contains precisely its own filename, batch ID, importer ID,
  count/status and actual import timestamp. Deliberately different Feedback created_at
  does not replace import time.
- Ordered UUID manifests provide accepted-feedback ordinal across blank CSV rows;
  no physical file row is invented.
- Manual creator attribution differs from legacy unknown origin, even with misleading
  Manual/filename-like source labels. Empty legacy submission markers remain UNKNOWN.
- Actual public-form submission is PUBLIC_FORM, not MANUAL; private token/submission
  marker does not appear in provenance responses. Retained valid marker still works
  when form FK is absent.
- Edit/archive preserve origin metadata and create no fake ReviewDecisionEvent.
- Viewer reads provenance and the exact linked batch API. Linked batch manifest
  includes the source Feedback and filename matches the origin projection.
- Viewer PATCH/archive/delete/Undo each returns 403; Feedback remains unchanged.
- Nonmember, wrong Project and invalid authentication cannot access provenance.
- After Undo, Feedback detail returns 404; batch history retains only original UUID
  with feedback=null. No deleted/original content is fabricated.
- A record not in the original batch manifest remains UNKNOWN instead of guessing manual.

The API suite also includes IMP-01 Undo and IMP-02 history/member regressions, plus
existing Analysis/Matching/Validation/Review coverage. The concurrency/integration
suite includes the 6 IMP-01 PostgreSQL locking/rollback/actor tests and existing
worker, review, matching, validation and Requirement-version suites. Integrity tests
assert specific SQLSTATE/constraints and rollback their test mutations.

The batch navigation check here is API-level binding/read authorization. The existing
frontend mock tests verified the actual modal callback in the implementation task;
this task did **not** execute a browser against PostgreSQL and does not claim UI E2E PASS.
AI was stub/mock throughout. No actual provider was called.

No runtime or migration defect was discovered. Existing warnings remain Starlette
TestClient deprecation and grouped_needs serialization.

## Verification-only changes

- `backend/tests/postgres_safety.py`: exact new disposable name in allowlist.
- `backend/tests/integration/test_validation_locking_postgres.py`: exact new target port 55437.
- `backend/tests/unit/test_postgres_test_safety.py`: opt-in/port guard mocks for IMP-02/03;
  protected port mismatches are rejected by target helper before connecting.
- `backend/tests/api/test_feedback_origin.py`: strengthen existing Viewer case to read
  the origin's batch and assert all forbidden mutation actions leave data unchanged.
- This report and the implementation report link update.

No runtime, frontend, schema or migration source changes were necessary.

## Safety and retained resources

The guarded runner revalidated new container ID, loopback binding, mounts, actual
cluster/database and schema/revision before each sequential suite. Cleanup confirmation
was set only for the new disposable target. Existing fixture guards checked actual DB,
allowed name, expected tables/columns/revision before TRUNCATE. Suites sharing the
cleanup target were never run in parallel. Inherited PG/TEST URL variables were
cleared; main app import used SQLite, while test fixtures explicitly used only port 55437.

Protected production 5432, old Manual 55432/55433, IMP-01 verification 55434, IMP-01
Manual 55435 and IMP-02 verification 55436 were not connected, migrated, reset or changed.
No protected container or Manual backend/frontend at 18001/5175 was restarted/cleaned.
No commit, push, deploy, AI provider call or IMP-04 work.

The new disposable container/database remains, backed by tmpfs; no automatic teardown.
Temporary local runner, nonsecret state and logs:

- `/tmp/reqforge_imp03_pgverify.py`
- `/tmp/reqforge-imp03-pgverify-state.json`
- `/tmp/reqforge-imp03-pg-api.txt`
- `/tmp/reqforge-imp03-pg-concurrency.txt`
- `/tmp/reqforge-imp03-pg-integrity.txt`

Conclusion: **IMP-03 PostgreSQL Verification PASS**.
