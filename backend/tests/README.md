# Test database safety

Local tests default to file-backed SQLite under pytest's temporary directory. They
use the stub AI provider. The schema is prepared before application startup.

```sh
env -u TEST_DATABASE_URL -u REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL pytest -q
```

## Disposable PostgreSQL API tests

`TEST_DATABASE_URL` enables destructive row cleanup before each API test. It must
never point to a database holding migration evidence or manual E2E data.

The fixed database-name allowlist is:

- `reqforge_test` (existing disposable CI service)
- `reqforge_api_test`
- `reqforge_gap5b_api_test`
- `reqforge_gap2b_api_test` (isolated Gap 2B regression)

There is no environment override for this allowlist. In particular,
`reqforge_gap5a_test` and `reqforge` are rejected before connecting. A database name
alone is not proof of isolation: an operator must also verify the server/container
and arrange a dedicated test role before opting in.

Before running API tests, an operator must have provisioned a disposable database
and applied migrations separately. Tests never run migrations or repair missing
PostgreSQL tables. With the dedicated test URL supplied securely:

```sh
export TEST_DATABASE_URL="$REQFORGE_API_TEST_DATABASE_URL"
export REQFORGE_ALLOW_TEST_DB_CLEANUP=YES_DISPOSABLE_API_TEST_DATABASE
env -u REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL pytest -q tests/api
```

Cleanup requires all of the following:

1. PostgreSQL URL names an explicitly allowed API test database.
2. The exact confirmation flag above is set.
3. `current_database()` matches the URL and allowlist, and is not `reqforge`.
4. `current_schema()` is `public`.
5. Public tables match ORM tables plus `alembic_version`; every ORM column exists.
6. The Alembic revision matches the repository's single migration head.

Validation and schema-qualified `TRUNCATE ... RESTART IDENTITY` run on the same
connection/transaction, before FastAPI lifespan starts its Analysis Worker. The
version table is excluded. No `CASCADE` is used: external dependencies fail cleanup.
Inspection errors fail setup without proceeding to TRUNCATE. These checks do not
prove every type, index, FK or trigger matches migrations; migration verification
remains a separate step. Concurrent migrations, shared API-test databases and
parallel workers using this fixture are not supported.

CI must set the confirmation flag explicitly on its pytest step, after provisioning
and migrating its disposable PostgreSQL service. Without it, PostgreSQL API tests
fail setup. The local `.github/` directory is currently ignored by Git, so changing
that local workflow alone would not publish this CI configuration change.

## Keep test purposes separate

| Purpose | Suggested database | Cleanup policy |
| --- | --- | --- |
| API regression | `reqforge_gap5b_api_test` | Disposable; guarded TRUNCATE |
| Migration/integrity verification | `reqforge_gap5b_integrity_test` | Migrated separately; test DML rolled back |
| Manual E2E | `reqforge_gap5b_manual_test` | Preserve data; never use as `TEST_DATABASE_URL` |

The existing `reqforge_gap5a_test` remains outside the API cleanup allowlist. Do not
reuse it for API tests simply by adding it to the list. Use different credentials
with database-specific CONNECT permissions, and different containers when stronger
isolation is needed. Runtime-role/TRUNCATE hardening is a separate task.

## PostgreSQL integrity tests

These tests require an already migrated, independent test database at the repository's
current single migration head. They do not migrate or truncate it. Supply only the integrity URL:

```sh
env -u TEST_DATABASE_URL \
  REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL="$REQFORGE_INTEGRITY_TEST_DATABASE_URL" \
  pytest -q tests/integration/test_review_decision_integrity_postgres.py
```

The fixture checks the actual database name and revision and rolls back its DML
transaction when the module ends. Mutation tests verify SQLSTATE and FK constraint
or trigger error text. A missing table (`42P01`) cannot count as a successful guard.
Run integrity and API suites in separate processes against separate databases.

## Worker ownership and crash regression (AUD-004)

With the guarded API-test URL and cleanup opt-in above, run:

```sh
pytest -q tests/api/test_analysis_leases.py
pytest -q tests/integration/test_worker_leases_postgres.py
```

The PostgreSQL suite verifies claims from independent sessions, parallel runs,
subprocess crashes before/after publication, recovery, heartbeat and fencing.
Subprocesses inherit only the already verified test environment. Tests coordinate
using events/barriers and inspect PostgreSQL blockers for lock contention. Never
run API cleanup suites concurrently against the same database. No migration,
provider credentials or real AI calls are required.

## Gap 2B regression

Use separate `reqforge_gap2b_api_test` and `reqforge_gap2b_integrity_test` databases
on the verified TEST server; never reuse the manual E2E or production database.
Both must be migrated separately to `20261109_0012` before their respective suites.
The API database is explicitly disposable and requires the same cleanup opt-in above.
The integrity database uses rollback and must not be supplied as `TEST_DATABASE_URL`.

```sh
pytest -q tests/api/test_matching_pipeline.py
pytest -q tests/integration/test_matching_postgres.py
```

The concurrency tests use independent sessions, events/barriers and PostgreSQL's
blocking graph. API/worker/matching suites sharing one disposable database must run
sequentially. Matching review is a separate transaction from Need Confirm/Reject;
snapshot updates, deletion and a second resolution are rejected on PostgreSQL.
TRUNCATE remains possible for an authorized DB owner: runtime-role permissions are
a separate hardening concern. Never use the cleanup flag on a database to preserve.

## Gap 6B Requirement versions

SQLite/mock regression is safe with both PostgreSQL test variables unset. PATCH
content now requires the exact `content_etag` from the base Requirement GET as
`If-Match`; workflow helpers explicitly read a base token, never retry a failed save
with an automatically refreshed token. New tests cover snapshots, legacy anchors,
initial generation/fencing, stale editors, comparison and binding consistency.

`tests/integration/test_requirement_versions_postgres.py` adds real independent
session contention/rollback (including legacy capture), immutable trigger SQLSTATE
and composite project-FK tests. It reuses the guarded API fixture and must only run
against a migrated disposable API database. `reqforge_gap6b_api_test` is explicitly
allowlisted; the same cleanup confirmation/schema/current-database/head checks apply.
The latest source head is now `20261110_0013`. No Manual TEST database is allowlisted.
Do not use `reqforge_gap2c_manual_test` or any database on port 55433 for cleanup.
