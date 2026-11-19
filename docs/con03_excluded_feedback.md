# CON-03 — Quản lý Feedback bị loại trừ

Chính sách thống nhất và các giới hạn nhiều cặp: [CON-04 – Feedback contradiction policy](con04_feedback_contradiction_policy.md). Tài liệu này giữ nguyên kết quả triển khai/kiểm chứng của mốc tương ứng.

Implemented 2026-11-18. Read-only management of effective Option A exclusions.
No restoration, decision editing, downstream invalidation or Word/PDF import.

## Reused data and policy

- `feedback_exclusions`: authoritative effective exclusion membership (not Feedback status).
- `feedback_conflict_review_events`: exact exclusion event, reviewer ID, decision time,
  reason and saved pair/Feedback/origin snapshots.
- `feedback_conflict_cases`: canonical A/B pair and current case projection.
- Existing Feedback detail, IMP-03 origin projection, Import Batch detail and CON-02
  history APIs/UI are reused. No new table, migration, backfill or confidence score.
- Clarification and ordinary ARCHIVED Feedback do not appear unless an actual exclusion
  record exists. Excluded Feedback remains preserved, with its independent original status.
- No Analysis/Matching/Generation/Validation eligibility rule or historical record changed.

## API

Project-scoped, authenticated read access, including VIEWER:

- `GET /api/v1/projects/{project_id}/feedback/exclusions`
- `GET /api/v1/projects/{project_id}/feedback/exclusions/{feedback_id}`

Typed responses use the existing `data` and `meta` wrappers. Detail identifies the excluded
Feedback, not the conflict case. List parameters:

| Parameter | Meaning |
|---|---|
| page / page_size | 1-based; size 1–100, default 20 |
| decided_from | Inclusive, timezone-aware BA decision timestamp |
| decided_before | Exclusive, timezone-aware upper timestamp |
| reviewer_id | Optional exact saved reviewer UUID |

Filtering is SQL-side before count/pagination. Ordering: `event.decided_at DESC`, then
`exclusion.feedback_id DESC`. Naive or invalid/reversed dates and malformed UUIDs return
422. The frontend converts selected local calendar days into `[start, next midnight)`;
this includes both selected days and follows browser timezone/DST. SQLite comparisons
normalize server-default seconds and bound microseconds; PostgreSQL uses native timestamptz.

Each response includes project/Feedback/case/event IDs, KEEP resolution, saved reviewer ID,
current reviewer display name, original decided_at/reason, both **decision-time snapshots**
and separately named live `feedback` / `kept_feedback` representations. Current display
name is explicitly not presented as an immutable historical name. Saved origin absence
stays unknown; manual/import provenance is never inferred from missing batch data.

Outer joins preserve inconsistent projections for detection rather than silently hiding
broken references. Missing or foreign-project references, invalid pair/resolution or case
revision, missing required reason, malformed/foreign Feedback snapshots or foreign import
metadata produce `409 FEEDBACK_EXCLUSION_INCONSISTENT`. No repair/backfill is performed.
Foreign or non-excluded Feedback detail is 404. No PATCH/DELETE/POST exclusion endpoint.

## UI

Feedback inbox → **Feedback bị loại trừ**, available to all Project readers.

- Responsive two-column pair cards, BA reason, actual reviewer ID/current display name,
  decision time and “Đã loại khỏi xử lý”.
- Persistent date/reviewer filters, pagination, refresh, loading/empty/error/retry states.
- Detail explicitly separates “Nội dung tại thời điểm quyết định” from expandable live
  content. Origin uses saved metadata and links to the exact existing Import Batch detail.
- Links open preserved Feedback detail, or the reused CON-02 pair/history panel forced
  read-only even for Owner/Editor. No restore/edit-decision controls.
- Requests discard obsolete results after filter/Project/detail changes; errors clear old
  rows. All new strings use VI/EN localization.
- Explanation: “Feedback được giữ để truy vết nhưng không còn tham gia các luồng xử lý
  nghiệp vụ mới.”

No new route registration is required. URL state supports refresh, deep links and Back/Forward:

`/projects/{project_id}/feedback?fb_exclusions=1`

`/projects/{project_id}/feedback?fb_exclusions=1&fb_exclusion_id={feedback_id}`

Filters use `ex_from`, `ex_to`, `ex_reviewer`, `ex_page`; they contain no credentials.

## Files changed in this task

Backend:

- `app/modules/feedback/exclusions.py` (new read service and typed DTOs).
- `app/modules/feedback/router.py` (two thin GET routes before dynamic Feedback routes).
- `tests/api/test_excluded_feedback.py` (new).
- `tests/postgres_safety.py`, `tests/integration/test_validation_locking_postgres.py`,
  `tests/unit/test_postgres_test_safety.py`: exact new disposable DB/55442 guard and mock test.

Frontend:

- `src/app/components/ExcludedFeedback.tsx` (new).
- `src/services/excludedFeedback.ts`, `src/types/excludedFeedback.ts` (new).
- `src/app/i18n/exclusionTranslations.ts` (new), `translations.ts`.
- `src/app/components/FeedbackManagement.tsx` (entry and existing detail/import navigation).
- `src/app/components/FeedbackOrigin.tsx` (optional context-specific help; existing default unchanged).
- `tests/appRouting.test.ts` (14 CON-03 mocked UI cases).

Documentation: this file, linked from SYSTEM_DESIGN.md. Generated `backend/.coverage` was
updated by regression tests. No runtime configuration/dependency/migration changes.

## Verification

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Full backend SQLite/stub | 467 | 0 | 69 |
| PostgreSQL API | 247 | 0 | 1 |
| PostgreSQL concurrency/integration | 66 | 0 | 0 |
| PostgreSQL integrity | 3 | 0 | 0 |
| **PostgreSQL total** | **316** | **0** | **1** |
| Frontend mock/jsdom | 185 | 0 | 0 |

Coverage **92.70%** with branches; >=90% gate PASS. Typecheck, production build, Ruff and
`git diff --check` PASS. No frontend lint script exists. No real browser/provider E2E.
The PostgreSQL skip deliberately corrupts history only in SQLite; PostgreSQL correctly
prevents that UPDATE via the append-only trigger. SQLite's 69 skips are optional PG tests.

Tests cover both exclusion directions, clarification/archive non-membership, exact IDs,
reasons/reviewer/time, retained Feedback edits without snapshot changes, original A/B file
metadata/positions, Undo refusal, VIEWER/nonmember/cross-Project access, no mutation routes,
SQL date bounds including offsets, pagination/count, corrupt history with no auto-repair,
UI deep links/Back/Forward, filtering/reset, 403/404/409/network/retry, loading and stale
Project responses, import/Feedback/history links and forced read-only controls.
Existing IMP-01–04, CON-01/02, Gap 1/2/5/6 and worker/review concurrency suites pass.

### New PostgreSQL automated identity

- Container `reqforge-con03-pgverify`, ID
  `22bffbc4440da049e78fd396f37942dc24d0fcdfad441d2a3125770acf288f31`.
- PostgreSQL **16.15**, `127.0.0.1:55442 → 5432`.
- Database **reqforge_con03_api_test**, role `con03_test`.
- Cluster identifier `7709413003196653603`.
- No volume/bind mounts; PGDATA tmpfs. Name/port collision checks preceded creation.
- New empty DB migrated through 0014 to **20261117_0015**, 24 tables, JSONB/FK/CHECK/unique
  constraints and enabled triggers checked before/after suites. Legacy test sentinel preserved.
- Only this newly created disposable DB received guarded automated cleanup. Container/data
  retained after tests; do not use this database for persistent Manual E2E.

Durable host logs, JUnit and per-phase fsynced JSONL are under `/tmp/reqforge-con03-artifacts/`:

- `api-1794987642047574000/`
- `concurrency-1794987724190198000/`
- `integrity-1794987773705992000/`

Additional logs: `/tmp/con03-backend-full.log`, `/tmp/con03-backend-full.xml`,
`/tmp/con03-frontend.log`, `/tmp/con03-frontend-build.log`, `/tmp/con03-pg-provision.log`,
`/tmp/con03-pg-schema.log`. Guarded temporary runner `/tmp/reqforge_con03_pgverify.py` and
state `/tmp/reqforge-con03-pgverify-state.json` contain no credential-bearing URL.

Existing full-repository Alembic drift remains: `uq_user_need_evidence_review` and
`ck_requirement_version_json`. No new CON-03 schema drift; **full alembic check is not PASS**.
Existing TestClient deprecation / IMP-01 serializer warnings remain outside scope.
Postman CLI lacks `status`; verification evidence is the local automated suites above,
with no Postman workspace initialization or publication.

## Manual E2E checklist

Use a separately approved Manual environment already at 0015. Do not upgrade/reset old
protected Manual databases or restart their services as part of this change.

1. Owner/Editor: create fresh opposite Google-login Feedback; before analysis, use CON-02
   KEEP A / EXCLUDE B with a real reason. Open CON-03: only B appears; inspect reason,
   reviewer/time, case/event IDs and original pair snapshots.
2. Repeat with the reverse choice on a fresh pair. Record NEEDS_CLARIFICATION on another
   pair and archive a normal Feedback: neither should appear as an exclusion.
3. Import opposite Feedback in files A/B, then safely exclude one. In detail check exact
   filename/import time/importer/position, and follow the batch link. Undo remains blocked.
4. Edit the kept NEW Feedback through its normal detail. CON-03 still shows the original
   decision snapshot, with the new text only in the explicitly labelled live view.
5. Test same-day/range/reviewer-ID filters, page 2, reset and refresh. Share a detail URL,
   refresh it, then use Back/Forward. Switch Project during loading; no old rows leak.
6. VIEWER reads list/detail/pair/history/origin but has no review/restore/edit controls.
   A nonmember or foreign Project URL must not expose this Feedback/history.
7. Confirm excluded originals still exist; NEW_ONLY/SELECTED and new Validation continue
   honoring existing CON-02 eligibility. Gap 5 review history and Gap 6 versions remain
   unchanged merely by viewing CON-03.

No connection/migration/cleanup targeted production 5432, old Manual/verification ports
55432–55441 or production/Manual volumes. No existing container or Manual backend/frontend
18001/5175 was restarted/changed. No real AI call, commit, push or deploy.
