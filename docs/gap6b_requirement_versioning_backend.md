# Gap 6B — Requirement Version History Backend

Implementation date: 2026-11-10. Backend/API implementation plus the minimal editor
If-Match compatibility changes; **not** the Gap 6C history/compare UI.

## Persistence and content policy

Migration `20261110_0013_requirement_versions.py` follows `20261109_0012`. Source
graph and PostgreSQL DDL are checked offline. It has **not** been applied to any
PostgreSQL database in this task. No previous migration was modified.

`requirement_versions` stores full JSONB snapshots (JSON on SQLite), positive
sequential version_number, content/validation hashes, schema version, change_kind,
actor_type, actor_user_id, initiated_by_user_id, change_analysis_run_id,
proposal_source_analysis_run_id, changed_fields, optional change_note and recorded_at.

- Tracked editable fields: title, description, type, source_type, source_reference,
  additional_context. Source Need IDs are frozen in sorted order too; the existing
  API does not edit these links. Full snapshots also retain original generated_by,
  confidence and source_analysis_run_id as provenance, not edit-quality confidence.
- Status, reviewer, review timestamps/notes, acknowledgment flags, issues and live
  evidence counts are not content and do not increment versions.
- UNIQUE(requirement_id, version_number); composite subject/project FK, parent unique
  key and project/user/run FKs protect scope and retention with RESTRICT.
- ORM before-update/delete guards and PostgreSQL UPDATE/DELETE trigger protect whole
  version rows. Trigger SQLSTATE is 55000. This does not protect against privileged
  TRUNCATE/DDL/disabled triggers or guarantee capture of arbitrary direct live SQL.
- No version mutation endpoints. Invalid live/head drift is reported as INCONSISTENT
  and writes fail closed rather than rewriting or inventing missing history.
- A nonempty downgrade is refused. No automatic destructive rollback/reset path.

Manual creation writes V1/HUMAN with the authenticated actor in the same transaction.
AI Generation writes V1/AI with the verified Generation run and the requesting user
separately, inside the existing fenced artifact transaction. A missing/wrong-project
or non-generation change run cannot be used to invent AI creation provenance.
Human edits, including saved AI suggestions, write HUMAN_EDIT; no Revision run is
invented. There is no new AI call, prompt, confidence calculation or matching policy.

Changed content writes Vn+1. A no-op PATCH creates nothing. Returning to earlier
content still creates a new number; no old row is replaced. recorded_at is captured
at append time with UTC application time, not backdated to entity creation or
confused with provider-call/transaction-start time. Ordering uses version_number.

## Legacy and transaction boundaries

Migration does not insert/update old Requirements, events, runs or Baselines.
Untracked legacy GET returns current_version_number/id and recorded_edit_count null,
version_history_status=NOT_RECORDED, and an empty history. It is not evidence of no
previous edits. `recorded_edit_count` counts saved edits **on record**, never unknown
legacy edits; for a recorded chain it is version_number minus its initial record.

The first real legacy edit appends V1 LEGACY_CAPTURE/SYSTEM of the observed before
content and V2 HUMAN_EDIT after content in the same transaction. It does not invent
the original author/time. A first successful legacy review can create just the
LEGACY_CAPTURE anchor for its new event binding; later status-only decisions do not
increase content versions. Failed review/edit or rollback leaves no anchor/artifact.
GET, no-op PATCH, export and Validation do not create legacy anchors.

All edit paths lock Requirement first and reload before evaluating lifecycle and
preconditions. The head is read in a **fresh statement after that lock wait**:
joining a head lookup into the waiting FOR UPDATE query itself can keep a pre-wait
MVCC view of an inserted version. Number allocation is under that parent lock,
with UNIQUE as the final guard. Helpers flush but never commit. Status/events,
Requirement/versions and worker artifacts all remain in their owning transaction.

## APIs and optimistic locking

New read endpoints under `/api/v1/projects/{project_id}/requirements/{requirement_id}`:

| Method/path | Contract |
| --- | --- |
| GET `/versions?page=1&page_size=20` | ListResponse; full snapshots; version_number DESC; page_size <=100 |
| GET `/versions/{version_number}` | DataResponse; positive number scoped to this Requirement |
| GET `/versions/compare?from_version=1&to_version=3` | DataResponse with differences `{field,before,after}` for content/source IDs |

Project membership and subject scope are checked for every endpoint; VIEWER can
read but cannot edit. Compare is deterministic field-level Before/After, not AI
semantic diff. A separate word/line diff or history UI is not implemented.

Requirement list/detail/create/update responses add compatible metadata fields:
`current_version_id`, `current_version_number`, `recorded_edit_count`,
`version_history_status`, `content_etag`. Detail GET also returns ETag header.

**PATCH content requires If-Match.** Use the exact quoted `content_etag` returned
by the Requirement GET corresponding to the draft being edited. The token includes
entity ID, head number (or legacy marker) and tracked-content hash.

- Missing token: 428 / REQUIREMENT_PRECONDITION_REQUIRED.
- Stale/incorrect token: 412 / REQUIREMENT_VERSION_CONFLICT.
- Uneditable lifecycle: existing 409 guard; insufficient role: existing 403/404.
- No wildcard/multiple-token bypass. Do not retry a failed save by silently fetching
  a newer token and overwriting the new editor's work.

The new user requirement makes mandatory content preconditions stronger than the
optional-PATCH transition described in 6A. Existing frontend editors and suggestion
previews now capture the token of their base content and send it on Save. A 412/428
keeps the draft and shows localized guidance. No-op Save no longer locally labels
validation outdated; server currency remains authoritative. External API clients
must adopt the header before rollout. Approve/Reject/Reopen accept an **optional**
If-Match check without changing the existing review lifecycle/API contract; their
row locking and validation guards always apply.

## Validation, Human Review and Baseline

Validation reads Requirement and head version in one SQL snapshot without holding
a new row lock during provider I/O. A completed run's input_snapshot now contains
`requirement_version: {id,version_number,content_hash,binding: EXACT_SNAPSHOT}`;
legacy without a head records UNVERSIONED_AT_CAPTURE and null references. Existing
publication locking and worker lease/fencing are retained. New binding consistency
is verified against the immutable version and context fingerprint, never trusted
from LLM output or a caller-supplied arbitrary ID.

Currency still uses title/description/type fingerprint plus Reopen barrier:
status/reviewer changes and metadata-only source/context versions do not make an
otherwise valid validation stale. Editing while AI runs leaves the run bound to
what it evaluated and makes different live content OUTDATED. A→B→A preserves all
versions; content-equivalent applicability remains AUD-001's policy. Do not relabel
a run on V1 as having actually evaluated V3. Complete legacy contexts retain the
existing conservative fallback; malformed bindings never become legacy fallback.

New review event proposal_snapshot contains the actual version binding. Generation
source run and Validation run/status retain their distinct Gap 5 meanings; Reopen
still references the previous Approve's validation provenance. Old events/runs are
not rewritten. Review Statistics still count unique entity IDs, not content versions.

New Baseline report snapshots add nullable Requirement version ID/number. Live
content/head reads use the same statement. Existing snapshots deserialize with null
version metadata and exports remain based on stored report data, not current live
entities. This does not redesign Baseline numbering or provide a whole-database
transaction-consistent snapshot.

## Verification and current limits

- Offline test infrastructure was inspected before execution. Regression explicitly
  unsets TEST_DATABASE_URL, REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL and cleanup
  opt-in, forces SQLite/stub, and uses per-test temporary databases.
- New API/unit tests cover creation/provenance, all editable fields, no-op/stale/
  missing/null input, legacy, rollback, review/baseline/validation binding, metadata
  currency, content roundtrip, paging/compare/permissions, immutable ORM, raw drift,
  corrupted bindings and worker fence/retry publication. Migration graph and DDL
  are rendered with an offline MigrationContext; that is not migration execution.
- PostgreSQL tests add independent sessions with Events/Queue and observed
  pg_blocking_pids for stale edits and rollback, including legacy capture; raw SQL
  immutability trigger and composite project-FK constraints use exact SQLSTATE.
- PostgreSQL verification is **BLOCKED**: the named TEST container/image/port/mounts
  passed, but host SQLAlchemy authentication requires a TEST password. Error type
  MISSING_PASSWORD; SQLSTATE absent. No database was created/migrated/cleaned and no
  test data was written to PostgreSQL. Source role/password were not changed.
- Existing drift `uq_user_need_evidence_review` is untouched. `alembic check` and
  PostgreSQL runtime behavior cannot be claimed PASS until separately verified.
- Gaps 1/2/5/AUD regression is verified by stub/SQLite and frontend mocks only in
  this milestone. No real provider or Browser E2E was called. No Gap 6C UI added.

### Results from this implementation

| Check | Result |
| --- | --- |
| Backend SQLite/stub regression with branch coverage | **285 PASS, 54 SKIPPED, 0 FAIL** |
| Dedicated version API/unit contracts | **33 PASS** |
| Gap 5 statistics regression rerun | **6 PASS** |
| Total backend coverage | **92.07%** (required >=90%) |
| Ruff `check .` | **PASS** |
| Frontend mocked React/router/API tests | **63 PASS**, including captured token, stale draft, no-op currency |
| Frontend typecheck / production build | **PASS / PASS** |
| `git diff --check` | **PASS** |
| PostgreSQL API/concurrency/integrity runtime | **BLOCKED** by missing TEST password; five new PostgreSQL scenarios skipped |
| PostgreSQL migration execution / `alembic check` | **NOT RUN**; graph/DDL offline tests only |
| Browser/real-provider E2E | **NOT RUN** |

The backend emits the existing Starlette/httpx TestClient deprecation warning;
frontend jsdom retains existing zero-dimension chart warnings. Neither establishes
real browser layout or PostgreSQL concurrency correctness.

## Safe follow-up for PostgreSQL and integrated Manual E2E

1. Supply TEST credentials privately with getpass/read -s; never read production
   `.env`, print passwords or put them in source/command history.
2. Reverify ONLY `reqforge-gap5a-pgtest`, PostgreSQL 16, 127.0.0.1:55432, no persistent
   or production mounts. Verify SQLAlchemy current_database/current_user first.
3. Provision a **new** disposable `reqforge_gap6b_api_test` if absent; inspect an
   existing one before authorizing cleanup. Migrate that verified automated TEST to
   `20261110_0013`; never use either Manual database. It is the only new API cleanup
   allowlist entry; confirmation remains YES_DISPOSABLE_API_TEST_DATABASE.
4. Run API/regression/concurrency suites using that exact TEST_DATABASE_URL and
   explicit cleanup flag after schema/head guards pass. Integrity tests can use a
   separately verified disposable integrity DB at the same revision; do not point
   their write fixtures to Manual databases even though they roll back.
5. For browser integration, propose a separately preserved
   `reqforge_gap2_gap6_manual_test` on the verified TEST instance at 55432. Create/
   migrate only after explicit authorization and existence checks; no auto cleanup.
   Do **not** change `reqforge_gap2c_manual_test`, Manual Gap 5 at 55433 or production.
6. The existing `manual_e2e` tooling is deliberately pinned to Gap 2 Manual DB and
   revision 0012. Do not bypass/relax that guard to run this schema: prepare a
   separately guarded combined runner/environment after approval. Updated backend
   code requires table requirement_versions, so do not start it on the old schema.
7. Start a TEST backend at 18000 with explicit verified database settings/stub (or
   the controlled TEST fixture) and frontend 5174 pointed to that backend. Never
   run ordinary app startup with production fallback settings. No startup seed.
8. Register TEST users, test Gap 2 MATCH/review/resolve through normal APIs; confirm
   a Need, generate Requirement V1, edit with base token to V2, inspect history and
   compare via API. Validate→Approve keeps currency; Reopen does not increment
   version but requires new validation. Edit back to old content creates V3.
9. Use two browser profiles: one stale editor receives 412 and keeps its draft;
   check Viewer restrictions, Review History/run binding, Baseline old export and
   independent evidence snapshots. Do not infer LLM semantic quality from stub.
10. Stop for review. No production migration, deployment or Gap 6C rollout is
    authorized by this implementation.

## Files changed in Gap 6B

Existing Gap 2 worktree files are preserved; this list describes this milestone.

```text
backend/alembic/versions/20261110_0013_requirement_versions.py (new)
backend/app/db/models/requirement_version.py (new)
backend/app/db/models/requirement.py
backend/app/db/models/__init__.py
backend/app/core/exceptions.py
backend/app/modules/requirements/versions.py (new)
backend/app/modules/requirements/repository.py
backend/app/modules/requirements/service.py
backend/app/modules/requirements/router.py
backend/app/modules/requirements/schemas.py
backend/app/modules/analysis/dispatcher.py
backend/app/modules/review_decisions/service.py
backend/app/modules/review_decisions/statistics_service.py (limitation wording only; formulas unchanged)
backend/app/modules/reports/repository.py
backend/app/modules/reports/schemas.py
backend/app/modules/reports/service.py
backend/tests/api/requirement_helpers.py (new)
backend/tests/api/test_requirement_versions.py (new)
backend/tests/unit/test_requirement_version_contract.py (new)
backend/tests/integration/test_requirement_versions_postgres.py (new)
backend/tests/api/test_analysis_workflow.py
backend/tests/api/test_review_decision_history.py
backend/tests/api/test_validation_correctness.py
backend/tests/api/test_validation_evidence.py
backend/tests/integration/test_validation_locking_postgres.py
backend/tests/integration/test_review_transitions_postgres.py
backend/tests/integration/test_analysis_duplicates_postgres.py
backend/tests/integration/test_worker_leases_postgres.py
backend/tests/postgres_safety.py
backend/tests/unit/test_postgres_test_safety.py
backend/tests/unit/test_validation_snapshot.py
backend/tests/README.md
frontend/src/types/requirement.ts
frontend/src/services/requirements.ts
frontend/src/app/App.tsx
frontend/src/app/components/Requirements.tsx
frontend/src/app/i18n/translations.ts
frontend/tests/appRouting.test.ts
docs/SYSTEM_DESIGN.md
docs/diagrams/database.dbml
docs/gap6b_requirement_versioning_backend.md (new)
```
