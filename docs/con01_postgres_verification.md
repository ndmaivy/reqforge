# CON-01 — PostgreSQL verification

Verified 2026-11-17 using only a newly created disposable PostgreSQL cluster.
No CON-01 algorithm, runtime API, UI, migration or CON-02 functionality was changed.

## Identity and safety

| Property | Verified value |
|---|---|
| Container | reqforge-con01-pgverify |
| Container ID | 17db84bef0903a37086001565243620902a802de9bcc6521d32abeaa683c144c |
| Image | postgres:16-alpine |
| PostgreSQL | 16.15 (server_version_num 160015) |
| Host binding | 127.0.0.1:55439 → container 5432 |
| Database | reqforge_con01_api_test |
| Role | con01_test |
| Cluster system identifier | 7709065319622144034 |
| Mounts | No volume/bind mounts; /var/lib/postgresql/data uses tmpfs |
| Alembic revision before/after suites | 20261116_0014 |
| Tables before/after suites | 21, including alembic_version |

Before creation, Docker daemon/image availability, container-name absence and ability
to bind the new loopback port were checked. The new cluster contained only postgres
and the two template databases before creating the target. No existing database was
reused or overwritten. Password was randomly generated, passed privately and never
printed or embedded in source/command arguments/DSNs.

SQLAlchemy connections verified current_database, current_user, server version and
cluster identity. The cluster identifier and container ID are pinned in a temporary
state file and rechecked before/after each suite. The internal PostgreSQL port 5432
belongs to this new container; no host connection used production port 5432.

The fixture permits cleanup only for the exact allowlisted disposable target plus
REQFORGE_ALLOW_TEST_DB_CLEANUP=YES_DISPOSABLE_API_TEST_DATABASE. The same cleanup
connection verifies actual database, public schema, exact migration head and all ORM
tables/columns before TRUNCATE. Cleanup excludes alembic_version and does not use CASCADE.
The concurrency target helper separately pins CON-01 to loopback port 55439. Mock
safety tests reject missing opt-in, production/manual targets, wrong schema/revision,
unexpected/missing tables and incorrect verification ports before destructive work.

## Migration and schema

Fresh cluster/database upgraded with existing migrations through 0013 and then 0014.
A synthetic legacy Feedback created in this new DB at 0013 retained its content and
NULL import origin after 0014. No historical data was taken from other environments.

Verified complete schema/revision and existing import JSONB manifest, nullable batch
reference, composite project/batch FK, RESTRICT relationships, CHECK/unique constraints,
indexes and enabled import-history trigger. Integration/integrity tests exercise the
existing review/version/matching history constraints and trigger SQLSTATEs as well.
No migration file was added or edited. The known unrelated schema drift was not changed.

## Actual results

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| PostgreSQL API (all tests/api) | 224 | 0 | 0 |
| PostgreSQL concurrency/integration (excluding separate review integrity module) | 59 | 0 | 0 |
| PostgreSQL review integrity | 3 | 0 | 0 |
| **Total PostgreSQL** | **286** | **0** | **0** |
| Offline safety guards + contradiction rule unit cases (separate run) | 71 | 0 | 0 |

Ruff (app/tests/alembic), git diff --check and new documentation whitespace checks PASS.
Suites were sequential so one fixture's cleanup could not race another suite.
Identity, schema, enabled import trigger and revision remained valid after every suite.

There were no failing tests or CON-01 runtime defects found. Existing warnings remain:
Starlette/httpx TestClient deprecation and a Pydantic FeedbackNeedSummary serialization
warning in an existing import dependency test. No unrelated runtime change was made.

All application settings use stub/mock AI. No real provider or browser E2E was run.
Frontend was not changed or rerun in this PostgreSQL-only verification task.

## CON-01 evidence and regression

Eleven API cases run on PostgreSQL establish:

- Explicit Google login permission/prohibition is a single canonical suspected pair.
- Equivalent Google login requests are not flagged against one another.
- Different objects (Google/Facebook) and different actions (login/unlink) do not
  become conflicts merely from shared words.
- Enable/disable notification has the separate ENABLE_DISABLE reason.
- NEW and ANALYZED are included, ARCHIVED is excluded; no cross-project pair.
- VIEWER/EDITOR can read authorized results; nonmembers cannot enumerate the Project,
  VIEWER cannot record Feedback, and there is no warning-resolution POST endpoint.
- Repeated reads and pagination preserve data/order/count; reverse duplicates do not
  inflate the expected pair count. Invalid and very large page inputs are handled.
- Merely reading warnings preserves Feedback content/status/updated_at and does not
  create AnalysisRun, FeedbackNeedLink or ReviewDecisionEvent rows.
- Live edits change current warnings; eligible Import Undo removes its source Feedback
  and warnings without creating a new dependency or fabricated historical content.

Full API regression includes IMP-01–04 import/Undo/history/origin/filter scenarios,
independent validation/evidence snapshot, quantitative matching/review, confidence,
review provenance/statistics and Requirement content versioning. The 59 integration
cases cover duplicate guards, independent PostgreSQL sessions/row locks, transactional
rollback, worker leases/fencing/restart, matching, import Undo and version integrity.
The three separate integrity cases assert expected SQLSTATEs and constraints for
review history mutation/deletion and provenance protection, using rollback.

This does not establish calibrated heuristic accuracy, general natural-language
contradiction coverage, browser layout quality or absolute immutability against a
privileged TRUNCATE. CON-01 remains a heuristic warning requiring BA review.

## Files changed by this verification task

- backend/tests/postgres_safety.py: exact new disposable DB allowlist entry.
- backend/tests/integration/test_validation_locking_postgres.py: exact new DB/port mapping.
- backend/tests/unit/test_postgres_test_safety.py: new target acceptance and wrong-port guards.
- backend/tests/api/test_feedback_contradictions.py: five direct API example cases.
- docs/con01_feedback_contradictions.md: link to PostgreSQL evidence.
- docs/con01_postgres_verification.md: this report.

Ephemeral runner: /tmp/reqforge_con01_pgverify.py. Identity state:
/tmp/reqforge-con01-pgverify-state.json. Suite logs:
/tmp/reqforge-con01-pg-api.txt, /tmp/reqforge-con01-pg-concurrency.txt,
/tmp/reqforge-con01-pg-integrity.txt. These contain no password-bearing DSN.

The test container/database were retained, not automatically removed. tmpfs data is
disposable and not intended for Manual E2E or durable user data.

No PostgreSQL connection or modification targeted production 5432, old TEST 55432,
IMP-01 verification 55434, IMP-01 Manual 55435, IMP-02 verification 55436, IMP-03
verification 55437 or IMP-04 verification 55438. Old Manual 55433 was also untouched.
No production/Manual volumes were mounted or modified. Manual backend/frontend
18001/5175 were not restarted. No commit, push, deploy or real AI call was performed.
