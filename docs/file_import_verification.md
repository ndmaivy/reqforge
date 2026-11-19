# FILE-01/02/03 verification — 2026-11-18

## Results

| Check | Result |
|---|---|
| FILE-01 DOCX + import regression | 48 PASS |
| FILE-02 PDF + import regression | 57 PASS |
| Final complete backend SQLite/stub | 526 PASS, 0 FAIL, 72 SKIPPED |
| Branch-aware backend coverage | 91.96%, minimum 90% passed |
| Final parser/preview targeted tests | 43 PASS |
| Frontend | 206 PASS, 0 FAIL |
| Typecheck | PASS |
| Production build (no deployment) | PASS |
| Ruff (`python3 -m ruff check .`) | PASS |
| `git diff --check` | PASS |
| PostgreSQL API | 280 PASS, 1 intentional SKIP + 1 new auth-token isolation PASS |
| PostgreSQL concurrency/integration | 69 PASS, 0 FAIL |
| PostgreSQL Gap 5 integrity | 3 PASS, 0 FAIL |
| Migration 0015 → 0016 | PASS; legacy batch/Feedback preserved, new columns NULL |
| Schema/JSONB/unique/FK/origin trigger checks | PASS |
| Repository-wide `alembic check` | FAIL: only two pre-existing constraints, detailed below |
| Browser E2E | Not run |
| Real AI provider | Not called |

SQLite skips are PostgreSQL-only tests, exercised separately. The PostgreSQL API skip
is the deliberate SQLite-only corruption injection in `test_excluded_feedback.py`;
PostgreSQL correctly prevents that direct historical event UPDATE.

## Fresh disposable identity

- Container: `reqforge-file-pgverify`.
- Image: `postgres:16-alpine`; PostgreSQL 16.15.
- Host binding: **127.0.0.1:55444 → 5432**.
- Database: **reqforge_file_api_test**; role: `file_test`.
- Cluster system identifier: `7709535138904862755`.
- Container ID: `942ef3a25453516cc3511b6405c0320949ca394b8d9d61ea668f6886aaf2682f`.
- Empty volume mounts; PGDATA is dedicated tmpfs.
- Revision after migration and every test suite: **20261118_0016**.
- Public tables after suites: **24**, including `alembic_version`.

The runner verified exact container ID/purpose/image/binding/mounts, actual SQLAlchemy
`current_database`, role, cluster ID, expected table/column set and Alembic head before
cleanup. Cleanup authorization was set only for this allowlisted disposable target.
No Manual or previous verification database was reused. The new test container was
left running; no container/volume removal was performed.

## Behavior verified

Actual DOCX/XML and PDF streams, not mocked extraction: paragraph/list/table order,
heading exclusion, line continuations, Vietnamese Unicode, PDF page positions, scan,
password, malformed/empty and active-content failures, bounded ZIP/XML/text/pages.

All four formats use preview → edit/drop → confirm → origin → Undo. Preview/cancel
write no Feedback/batch; tampered originals/locations, malformed edits, unauthorized or
cross-project/user tokens, expiry, role revocation and chunked oversized bodies fail
without persistence. A preview token fails when used as an auth bearer token.

Two independent PostgreSQL sessions are synchronized by Events/Queues; database lock
blocking is checked using PostgreSQL blocking metadata. Simultaneous confirms produce
one batch/receipt; an injected first-transaction failure rolls back and the waiter
succeeds. Unique-preview constraint is checked by exact SQLSTATE 23505/constraint name.
Source/nonce mutation is rejected by origin trigger with SQLSTATE 55000. Existing
worker leases/fencing, matching, human review, version history, evidence snapshots,
exclusions, import undo/filter/history regression suites pass.

## Known drift and limitations

`compare_metadata` and `alembic check` show exactly the same two unrelated drifts:

- ORM would add `uq_user_need_evidence_review` on `user_need_evidence_reviews`.
- ORM would remove `ck_requirement_version_json` on `requirement_versions`.

No FILE-related drift. These old constraints/migrations were not changed. Repository-wide
Alembic drift check is therefore not reported as PASS.

Earlier full regression found three date-filter fixtures mocking the old import
service's clock. Fixtures now set import time at confirm and keep preview expiry on
real time. The DOCX XML-entity fixture was also corrected to override a ZIP entry once,
so it tests defused-XML rejection rather than duplicate-entry rejection. No business
threshold or policy was changed to make tests pass.

## Durable local artifacts

These logs/reports are local `/tmp` artifacts, not committed files:

- `/tmp/file01-regression.log`, `/tmp/file02-regression.log`.
- `/tmp/file-final-complete.log`, `/tmp/file-final-complete.xml`.
- `/tmp/file-preview-final-targeted.log`, `/tmp/file-preview-final-targeted.xml`.
- `/tmp/file-frontend-final.log`, `/tmp/file-production-build.log`.
- `/tmp/file-schema-check.log`.
- `/tmp/reqforge-file-artifacts/api-1795016202629622000/`.
- `/tmp/reqforge-file-artifacts/auth-token-1795016541245518000/`.
- `/tmp/reqforge-file-artifacts/concurrency-1795016432210329000/`.
- `/tmp/reqforge-file-artifacts/integrity-1795016493539701000/`.

PostgreSQL artifact directories contain full pytest logs, JUnit XML and flushed per-test
JSONL evidence, so failures would remain inspectable if Docker disconnected. Credentials
are not printed or written to repository files.

## Protected environments

No connection/migration/cleanup was performed against production 5432, Manual 55432,
old Manual 55433, IMP-01 Manual 55435, integrated IMP+CON Manual 55443, or previous
verification ports 55434 and 55436–55442. Manual backends/frontends were not restarted;
no business accounts/projects/Feedback were created there. Shared Vite source can
receive HMR during frontend editing; a still-running old 0015 backend does not expose
the new preview API. Browser FILE E2E must use a separately approved 0016 environment.

See [implementation and Manual E2E checklist](file_import_preview.md).
