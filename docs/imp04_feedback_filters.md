# IMP-04 — Feedback date and import-file filters

Implemented/tested 2026-11-17. Reuses schema 0014, import batches, Undo, history/detail
and saved origin semantics. No migration, model/table, AI prompt or lifecycle change.

## Audit and semantics

- Legacy Feedback List `date_from/date_to` filters **feedback_date**, not import time.
  This contract is preserved. Existing API source exact-match is preserved as well.
- Import batch has **created_at**, not a separate imported_at field. This immutable
  timestamp is the real import time; undone_at and Feedback.updated_at are not used.
- Previous table filtered/sorted only the first 100 loaded Feedback. IMP-04 queries
  database-filtered pages of 20 with accurate total; global caches for other screens
  are retained and are not the table's filtering source.
- New **recorded_at** is an API-only projection, not a stored column:
  valid file origin → same-project ACTIVE batch.created_at with exact original manifest
  membership; otherwise Feedback.created_at. Legacy without verified batch uses creation
  time and keeps UNKNOWN attribution, never a guessed file time/manual label.
- Manual/public/unknown classification matches IMP-03, including retained nonblank
  public submission markers and malformed/unlisted batch membership. Editable source
  text never decides ingestion origin.

The table labels its date column **Ngày nhập / tạo** and explains the meaning next to
inputs, with the browser's IANA timezone. History dates always use batch.created_at,
including for UNDONE records; Undo does not change original import metadata.

## APIs (additive; no schema migration)

`GET /api/v1/projects/{project_id}/feedback` adds:

| Parameter | Meaning |
|---|---|
| recorded_from | Inclusive timestamp; explicit offset required |
| recorded_before | Exclusive timestamp; explicit offset required |
| import_batch_id | Exact batch UUID; must exist in the authorized Project |
| origin_kind | FILE_IMPORT / MANUAL / PUBLIC_FORM / UNKNOWN; omitted means all |
| tab | ACTIVE (NEW+ANALYZED) / ARCHIVED; omitted preserves old all-status API |
| channel | Canonical collection channel e.g. SURVEY; optional, distinct from origin |

Legacy filters remain supported. Canonical channel handles case/underscores and the
UI's Other bucket; category filtering handles known UI normalized values and Unclassified.
Search remains database-side and supports content/channel/context/notes and UUID lookup.

Filters apply in SQL **before** LIMIT/OFFSET and COUNT uses the same conditions.
For tabbed UI queries, NEW precedes ANALYZED, then created_at DESC, id DESC. Default
legacy API ordering remains created_at DESC plus stable UUID tie-break. A batch filter
only returns verified original members; selecting an UNDONE batch yields zero Feedback.
Wrong-project/missing batch returns 404; malformed UUID/enums/naive timestamps return
422; reversed/equal instant boundaries return INVALID_DATE_RANGE. Batch plus a non-file
origin is rejected with INVALID_FEEDBACK_FILTER, not silently reinterpreted.

`GET .../feedback/import-batches` adds recorded_from/recorded_before (same timestamp
contract), filename (literal case-insensitive substring, SQL wildcard escaping) and
status ACTIVE/UNDONE. Its count is filtered before pagination; ordering unchanged.

Both list responses add `filter_version: "ingestion_v1"`. Feedback List also returns
nullable recorded_at in each Feedback DTO. Existing data/meta fields and other APIs
remain compatible. New table queries require the marker; filtered history queries
also require it. An older running backend must not silently return unfiltered data
when it does not recognize the new parameters. Default batch metadata reads remain
compatible for existing IMP-01/02 flows. UI shows a localized load error on unsupported
filtered responses instead of claiming that filtering succeeded.

## Calendar days/timezones

UI uses browser-local calendar days:

- Start = local midnight of From date, included.
- End = next local midnight after To date, excluded.
- Each boundary is converted to ISO UTC independently. Do not add fixed 86400000 ms.
- This includes both chosen days and supports 23/25-hour days and midnight DST shifts.
- Missing From/To yields an open-ended range; both empty means no date filter.
- Invalid calendar dates or From > To are rejected locally without a filtered request.
- Backend checks aware timestamps and normalizes both boundaries to UTC before SQL.
- SQLite's UTC storage loses timezone offsets; recorded_at output explicitly restores
  UTC. PostgreSQL timestamptz values retain their offsets naturally.

Examples verified: Asia/Ho_Chi_Minh 17/11/2026 =
`[2026-11-16T17:00:00Z, 2026-11-17T17:00:00Z)`;
New York DST spring/fall and Sao Paulo midnight DST transition have calendar-correct ends.
The server does not need a new timezone package: it accepts explicit instant boundaries;
calendar/day interpretation happens in the displayed browser timezone.

## Frontend behavior

Feedback Management:

- From/To, origin kind, batch selector (filename/time/short ID, UNDONE label).
- Batch selector uses existing paginated history API and Load more, not just first page.
  An ID restored from URL can fetch its actual batch metadata; no guessed filename.
- Existing search/channel/category/status controls also query the server.
- Filter/page state lives in `fb_*` URL parameters, survives refresh/remount and resets
  page to 1 when filters change. Clear removes only these keys, preserving other actions.
- Read results are keyed by project/page/filter and generation; old responses cannot
  overwrite newer queries. Old rows are hidden while a different scope loads.
- Project-keyed remount avoids previous-project caches. Server authorization is retained.
- Empty/error/loading/refresh; clamp page after deletes/Undo if final page disappears.
- **Tổng kết quả** is the exact API total. Three status counters are explicitly labelled
  **Trong trang**; no first-100/global count is fabricated.
- Analysis uses the current server page plus existing known cache for selected records;
  page/filter changes clear selection. Backend Analyze-once/max-batch guards unchanged.
- Existing Import/Undo/Detail callbacks refresh query data. No content/history mutation
  is introduced by filtering; no automatic Analysis or review action.

Import History reuses its modal/detail/Undo and adds From/To, filename and batch status.
Changing filters resets history page and closes the previously focused detail. Cached
rows are keyed by complete filter scope and late responses discarded. History controls
are disabled during Undo. Its filters are modal-local; browser reload closes the modal
as before. The main Feedback table filters persist in URL.

## Verification results

| Check | Result |
|---|---|
| Full backend SQLite/stub | 394 PASS, 62 SKIPPED, 0 FAIL |
| Coverage | 92.56% |
| Frontend mock/jsdom | 151 PASS, 0 FAIL |
| Typecheck / production build | PASS / PASS |
| Ruff / git diff --check | PASS / PASS |
| PostgreSQL API | 213 PASS, 0 FAIL, 0 SKIPPED |
| PostgreSQL concurrency/integration | 59 PASS, 0 FAIL, 0 SKIPPED |
| PostgreSQL integrity | 3 PASS, 0 FAIL, 0 SKIPPED |
| **Total PostgreSQL** | **275 PASS, 0 FAIL, 0 SKIPPED** |

19 API cases cover exact UTC+7 start/end and last microsecond, multi-day ranges,
batch/date intersections, pagination/total, original-date compatibility, search by UUID,
all origin kinds vs IMP-03 (including legacy whitespace/unlisted entries), invalid
params, cross-project batch denial, history name/status/date/wildcard behavior, Undo
counts, active sorting/channel/Unclassified handling, and 23/25-hour DST windows.
6 new UI integration cases cover >100 records, page/reset/URL refresh, date+batch,
invalid range, late response/refresh, later batch pages/history filters and unsupported
backend fail-closed. 6 date-helper cases include UTC/Vietnam/NY DST/Sao Paulo and invalid
calendar values. Existing IMP-01–03, routing, matching, confidence/review and version
regressions pass. No real AI provider or Browser E2E was used.

## PostgreSQL disposable identity and safety

A wholly new environment was provisioned only after checking daemon, absent container
name/nonsecret state, free host port and cached PostgreSQL image:

- Container: `reqforge-imp04-pgverify`.
- ID: `04911092c82b8b47802ef0ad4cc1feba824116aa2002e3a0c68118f12c86d1fc`.
- Host: `127.0.0.1:55438`; database `reqforge_imp04_api_test`, role `imp04_test`.
- PostgreSQL 16.15; cluster ID `7708967731167367208`.
- Mounts=[], tmpfs `/var/lib/postgresql/data:rw`; no protected volume.
- Empty database migrated via existing migrations through `20261116_0014`. No new migration.
- Current database/role/version/cluster/revision/schema verified before and after suites.
  21 tables and import constraints/trigger remain intact after tests.
- Only this new DB was cleaned under explicit confirmation, exact allowlist, actual
  DB/schema/columns/revision checks; suites sharing cleanup were sequential.
- Credentials generated privately in memory for this new container; never printed,
  stored in source, URL, report or command arguments; inherited PG/TEST targets removed.
- Local runner/state/logs: `/tmp/reqforge_imp04_pgverify.py`,
  `/tmp/reqforge-imp04-pgverify-state.json`, `/tmp/reqforge-imp04-pg-{api,concurrency,integrity}.txt`.
  Container/database retained; tmpfs is disposable, not Manual storage.

No connection, migration, reset or cleanup on protected production 5432, old Manual
55432/55433, IMP-01 verification 55434, IMP-01 Manual 55435, IMP-02 verification 55436
or IMP-03 verification 55437. No restart of backend/frontend Manual 18001/5175.
No real AI, commit, push or deploy. No Conflict Detection or Word/PDF import work.

## Files in IMP-04

Backend:

- `backend/app/core/exceptions.py`
- `backend/app/modules/feedback/filtering.py` (new)
- `backend/app/modules/feedback/repository.py`
- `backend/app/modules/feedback/service.py`
- `backend/app/modules/feedback/router.py`
- `backend/app/modules/feedback/schemas.py`
- `backend/app/modules/feedback/import_batches.py`
- `backend/tests/api/test_feedback_filters.py` (new)
- `backend/tests/postgres_safety.py`
- `backend/tests/integration/test_validation_locking_postgres.py`
- `backend/tests/unit/test_postgres_test_safety.py`

Frontend:

- `frontend/src/types/feedback.ts`
- `frontend/src/services/feedback.ts`
- `frontend/src/utils/feedbackFilters.ts` (new)
- `frontend/src/app/App.tsx`
- `frontend/src/app/data/mockData.ts`
- `frontend/src/app/components/FeedbackManagement.tsx`
- `frontend/src/app/components/FeedbackImportHistory.tsx`
- `frontend/src/app/components/ImportBatchFilter.tsx` (new)
- `frontend/src/app/i18n/translations.ts`
- `frontend/src/app/i18n/feedbackFilterTranslations.ts` (new)
- `frontend/tests/appRouting.test.ts`
- `frontend/tests/feedbackFilters.test.ts` (new)

Documentation: this file and `docs/SYSTEM_DESIGN.md`. Coverage run updates the already
present backend/.coverage artifact. No ORM model, migration or dependency changes.

## Manual E2E (after separately approved backend code reload)

Existing Manual backend/frontend were not restarted; do not pretend the old process
has loaded the new filter contract. Schema 0014 is sufficient, no migration required.
Only after the user authorizes loading the backend source:

1. In approved Manual Project, use existing A/B imports or manually import two small
   files. Pick a day containing them, select identical From/To and check both are included.
2. Select A then B in File source; verify exact batch members and API total. Combine
   date/file; choosing a day without that batch returns zero. Check duplicate filenames
   are distinguished by time/ID; Load more for imports beyond the first 20.
3. Select manual/public/unknown origins where real test data exists; never edit DB
   timestamps or invent legacy source to prepare the demo. Unknown legacy uses creation.
4. Enter reversed From/To: inline error/no stale rows. Correct range and clear filters:
   returns page 1. Search beyond first 100, move pages, reload URL and refresh results.
5. Open history; filter import dates, literal filename and ACTIVE/UNDONE. Check count,
   order, paging reset and original timestamps after Undo.
6. On a safe batch, explicitly Undo; selected batch's Feedback filter becomes empty,
   history/metadata survives and other batch results remain. Detail/source behavior unchanged.
7. Change Project/filter quickly; inspect loading and no old-project/result flash.
   Viewer can filter/read but retains no edit/Undo privilege.

## Remaining limits

Browser/provider E2E is not claimed. Main table supports URL persistence; history
filter state remains modal-local. Status counts are page-scoped and labelled.
Manifest-aware SQL uses correlated JSON membership to remain consistent with IMP-03;
very large projects/batches may need profiling/index planning later, with no unmeasured
performance claim or migration added here. Known old schema drift is outside this task.
