# IMP-03 — Nguồn gốc từng Feedback

Implemented and verified offline 2026-11-17. No schema/migration or existing environment changes.

## Audit: saved data already available in schema 0014

- Feedback has `import_batch_id`, `submitted_by_id`, `public_form_id`, private
  `public_submission_key`, source/channel and created_at/feedback_date.
- IMP-01 batch has immutable filename, created_at (actual import time), importer ID,
  imported count and ordered original feedback UUID manifest; ACTIVE/UNDONE metadata.
- IMP-02 provides existing project-scoped metadata/detail/member APIs and reusable UI.
- Manual `FeedbackService.create` writes submitted_by_id. Current file import writes
  both submitted_by_id and import_batch_id; pre-batch import did not write submitted_by_id.
- PublicFeedbackService.submit writes form/key and does not write submitted_by_id.
- Migration 0004 added nullable creator/form fields without reconstructing old origin;
  migration 0014 added nullable import_batch_id without guessing legacy batches.

The editable source/channel is not proof of ingestion mechanism. created_at and
feedback_date are not used as import time. There is no physical CSV/worksheet row
number or import-time content snapshot. Original manifest order can safely supply
an accepted-feedback ordinal only.

## API/read projection

`FeedbackResponse` gains nullable, optional `origin`. Existing contracts remain valid.
`GET /api/v1/projects/{project_id}/feedback/{feedback_id}` populates this field after
FeedbackService.get has checked actual Feedback existence, project and membership.
Single-record create/edit/archive responses populate the same projection, preserving
origin in the current editor after Save. Inbox/list/similarity/batch-member DTOs may
leave origin null to avoid per-row extra queries; opening detail fetches it normally.
No new endpoint or table, no changes to import/Undo locks or lifecycle.

```json
{
  "origin": {
    "kind": "FILE_IMPORT",
    "import_batch": {
      "id": "batch UUID",
      "project_id": "authorized project UUID",
      "filename": "survey_A.csv",
      "created_at": "actual batch import timestamp",
      "imported_by_id": "actual importer UUID",
      "imported_count": 3,
      "status": "ACTIVE",
      "undone_at": null,
      "undone_by_id": null
    },
    "batch_position": 2
  }
}
```

Origin kinds are backend DTO literals, localized on the frontend:

1. FILE_IMPORT: batch ID must resolve in the Feedback's project, batch must be ACTIVE,
   and original manifest must contain that Feedback ID exactly once. Reuse existing
   FeedbackImportBatchSummary; batch_position is 1-based position in the original
   **accepted import order**, not original file row. No entire manifest copied per detail.
2. PUBLIC_FORM: recorded public_form_id or retained nonblank submission marker proves
   public entry. Never return private form token or submission key in origin.
3. MANUAL: no batch/form marker, with recorded submitted_by_id, consistent with the
   audited application write paths. Source may still be Survey/Interview/etc.; that is
   collection channel, independent of manual entry.
4. UNKNOWN: otherwise, including old/manual records without saved attribution,
   blank legacy markers or inconsistent/missing/undone batch metadata. Missing batch
   alone, a filename-like source label or a “Manual” source string never proves manual entry.
   If creator/form metadata was lost (e.g. nullable FK after deletion), keep uncertainty.

No confidence/default source is invented. This reads saved provenance; unknown past
external/direct database writes cannot be reconstructed from current free text.

## Frontend

Feedback Detail has **Nguồn phản hồi**:

- File origin: original filename, actual batch import datetime (localized), real
  importer UUID, batch UUID and **Xem lần nhập này** button opening existing IMP-02 detail.
- Shows **Thứ tự trong lần nhập** with explicit text that physical file row was not saved.
- Explains that current Feedback content is not an original import content snapshot.
- Manual/unknown/public form have distinct VI/EN labels. No frontend guessing from
  source, creator or missing batch if the authoritative origin projection is absent.
- Viewer can open source and batch detail, with existing read-only/Undo permissions.
- Existing detail request/mapping is reused; no duplicate provenance request or AI call.
- Manual edit retains origin because PATCH returns the read projection.
- Detail is hidden if selected Feedback belongs to another active Project; opening an
  import uses the active project's existing scoped API. Changing focused batch remounts
  the history modal to prevent stale selection.
- Successful local Undo clears the selected Feedback detail through IMP-01's callback.
  Backend returns 404 for deleted Feedback; batch history keeps only IDs/null content.
  No push invalidation of already viewed browser data on another user's session is added;
  refetch/reopen is required to observe changes from another session.

## Files changed

- `backend/app/modules/feedback/service.py`: read-only describe_origin projection.
- `backend/app/modules/feedback/schemas.py`: FeedbackOriginResponse; reuse batch summary.
- `backend/app/modules/feedback/router.py`: authorized single-record serialization.
- `backend/tests/api/test_feedback_origin.py`: 12 API cases.
- `frontend/src/types/feedback.ts`: origin DTO and optional response field.
- `frontend/src/app/data/mockData.ts`: optional origin on the existing UI type only; no fake records.
- `frontend/src/app/App.tsx`: pass saved origin through toUiFeedback.
- `frontend/src/app/components/FeedbackOrigin.tsx`: new presentational section.
- `frontend/src/app/components/FeedbackManagement.tsx`: source/batch callback and project scope.
- `frontend/src/app/i18n/importTranslations.ts`: new VI/EN labels.
- `frontend/tests/appRouting.test.ts`: 10 new source/UI regression cases and scoped HTTP mocks.
- `docs/SYSTEM_DESIGN.md` and this document.

No model/migration, new dependency, prompt, Analysis/Matching/Validation/Review code changes.
Coverage run updates the already existing backend/.coverage artifact.

## Verification

| Check | Result |
|---|---|
| Backend full SQLite/stub | 373 PASS, 62 SKIPPED, 0 FAIL |
| Coverage | 92.47% |
| Frontend mock/jsdom | 139 PASS, 0 FAIL |
| Typecheck / production build | PASS / PASS |
| Ruff / git diff --check | PASS / PASS |
| PostgreSQL IMP-03 | Subsequent isolated verification: 256 PASS, 0 FAIL, 0 SKIPPED; see linked report below |
| Manual browser IMP-03 | Not run; existing Manual processes were not restarted |

API tests verify A/B source metadata, separate import vs creation time, skipped file
rows and truthful ordinal, manual vs legacy even with misleading source labels, actual
public-form attribution without token/key disclosure, edit/archive provenance,
Viewer/nonmember/cross-project authorization, Undo 404/null history, inconsistent
manifest fail-closed and blank legacy submission markers. Full regression includes
IMP-01/IMP-02 and existing Analysis/Matching/Validation/Review workflows.

UI tests verify A/B, actual import timestamp, manual/unknown/missing projection/public
labels, Viewer batch navigation, Save preserving source, local Undo clearing detail,
project navigation and defensive rejection of a stale UNDONE batch projection.
Warnings remain existing Starlette TestClient deprecation and grouped_needs serialization.

## Manual E2E (after user-authorized backend code reload)

Task did not restart backend 18001 or frontend 5175, did not call their APIs and did not
read/write their DB. Python backend without reload still has old routes/serialization;
it must load IMP-03 source before Browser E2E can verify the new field. Schema 0014 is
already sufficient: **no migration needed**. Any restart is a separate user action.

1. Use existing A/B test data if available; otherwise manually import two distinct CSV
   files in an approved TEST environment. Do not reset existing Manual data.
2. Open an A Feedback: Nguồn phản hồi must show file A/import time/importer/batch ID.
   Open B and verify corresponding B metadata.
3. Xem lần nhập này must open exactly that batch's IMP-02 detail and member list.
4. Compare import time with batch metadata. If the CSV contains blank rows, displayed
   ordinal counts accepted Feedback; it must not claim a physical row number.
5. Manually record Feedback via the UI: Nhập thủ công. For a genuine legacy row with
   no origin attribution: Không có thông tin nguồn. Do not modify existing DB records
   just to create legacy examples; these cases already have automated fixture coverage.
6. Edit a NEW Feedback: current content changes, origin metadata remains unchanged.
7. Viewer should read origin/open batch but not receive Undo/edit privileges.
8. On a safe test batch, explicitly Undo through its linked detail; deleted Feedback
   no longer opens and its batch member has ID/null content, not reconstructed content.

Protected production 5432, old Manual 55432/55433, IMP-01 verification 55434, IMP-01
Manual 55435 and IMP-02 verification 55436 were not connected, migrated, reset or modified.
No container/Manual service was restarted/cleaned. No AI provider, commit, push or deploy.


## Subsequent PostgreSQL verification

A new container `reqforge-imp03-pgverify` and database `reqforge_imp03_api_test` at
`127.0.0.1:55437`, revision `20261116_0014`, passed API 194, concurrency/integration 59
and integrity 3: **256 PASS, 0 FAIL, 0 SKIPPED**. No existing environment was modified.
No runtime/migration defect was found; no IMP-04 started. Browser E2E is still separate.
See [PostgreSQL verification evidence](imp03_postgres_verification.md).
