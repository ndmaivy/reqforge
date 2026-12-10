# Source Documents Phase 1 — PDF Confirm numeric digest bug

2026-12-08. Scope: Import confirmation correctness and its error message only. No migration.

## Verified incident

Manual profile: frontend 5183, backend 18009, database `reqforge_sources_manual_test`
at 127.0.0.1:55453, revision 20261208_0019. Identity and transaction READ ONLY were
verified before reading Project `SOURCE CITATION MANUAL E2E`
(`0569ef87-99a4-4a94-b9c8-99bef368960f`).

Backend access log (UTC):
- 13:54:07: POST feedback/import/preview -> 200.
- 13:54:30 and 13:54:45: POST feedback/import/confirm -> 422.

Historical browser Network bodies were not available to this investigation. Backend
logs record status/request IDs but not response bodies. No unhandled exception/stack
trace was present: this was a handled DomainError. Exact response was reproduced in
an isolated test before changing code:

```json
{"error":{"code":"IMPORT_PREVIEW_INVALID","message":"Original preview rows were modified","details":{"request_id":"f0dc8282-7468-41b9-832d-b968da60fc34"}}}
```

The sample `01_text_vi.pdf` is a valid, unencrypted PDF 1.3, 36,640 bytes, two pages,
with three extracted candidates at pages [1,1,2]. SHA-256:
`94ed52e367eed8126b85b4652d36d7abd5bb51cb3aa1b2b604c6571d081d5388`.
The staged Manual document matches that filename/hash/size. Feedback, batch and anchor
counts were all zero. The failure occurred before promotion/Feedback/batch/anchor writes,
not from a later page, selection eligibility, authorization, storage or PostgreSQL FK.

## Root cause

`ImportPreviewService.preview` signed a raw `json.dumps` hash of Pydantic rows.
`ImportPreviewService.confirm` dumped the client-returned rows and compared that hash.
Python geometry contained `width:595.0, height:842.0`. JavaScript JSON.parse/stringify
serialized those same values as `width:595, height:842`. The backend's untyped geometry
preserved the returned integer types, yielding different JSON and hashes despite equal
coordinates. The browser did not maliciously edit the geometry.

Digest reproduced on the real candidate rows:
- Python rows: `c4565f5dc94cddc26962c9fd29bf9562381332a1ff7bd8bb6bbe2453ff843ae0`
- Actual Node JSON.stringify roundtrip: `7418cbf9edb4af90026d5575bacda0cfefd9ac883195224d494ad2b0bdd08c08`

The frontend then mapped any unrecognized HTTP422 to “Tài liệu bị lỗi, rỗng hoặc có
cấu trúc chưa hỗ trợ”, wrongly identifying a confirmation-integrity failure as a damaged
PDF. Earlier tests used Python-to-Python transport or mocked HTTP and missed this
cross-language numeric serialization boundary.

## Fix

- New preview tokens sign a recursive numeric-value-normalized hash with
  `rows_digest_version=json_numeric_values_v2`. Integral finite floats normalize to ints;
  strings, booleans, nonintegral numbers, fields and contents keep their meaning.
- Confirmation selects the signed digest version. Nonfinite geometry is rejected.
  Unknown digest versions are rejected; no digest mismatch is bypassed.
- The original `digest()` and persisted confirmation digests remain unchanged. Old
  signed tokens retain strict original hashing; historical snapshots/events are untouched.
  An old browser preview affected by this bug must be extracted again, not re-signed
  or silently accepted. Expired previews still return 410.
- Confirm HTTP422 and IMPORT_PREVIEW_INVALID now have distinct localized messages,
  retain drafts, and do not call the PDF corrupt. Actual extraction errors keep their
  existing file-specific mapping.

## Tests actually run

| Execution | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| Before fix, exact PDF roundtrip (numeric JSON + actual Node) | 0 | 2 | 0 |
| Same two cases immediately after fix | 2 | 0 | 0 |
| Related backend SQLite/API/unit regression | 119 | 0 | 0 |
| New PostgreSQL disposable API regression | 57 | 0 | 0 |
| New PostgreSQL integration/concurrency | 13 | 0 | 0 |
| Frontend regression | 257 | 0 | 0 |

Ruff, frontend typecheck, production build and git diff --check PASS. Full backend suite
was not rerun for this scoped fix. Regressions include actual JSON.stringify, edit/drop,
replay, original bytes/quote/highlight, geometry tampering, NaN/Infinity, old token policy,
snapshot preservation, rollback, cancellation/confirmation locking, CSV/XLSX/DOCX/OCR,
Undo and draft/error handling. No paid AI was used.

New test database: `reqforge_sources_import_bug_api_test`, role `sources_test`, port
55453, existing verified TEST container `reqforge-sources-20261208-pgtest`. It was created
empty and migrated independently to0019. Its cleanup is explicitly allowlisted and
pinned to host/port/role. No old API or Manual database was cleaned/migrated.

Logs/JUnit: `/private/tmp/reqforge-source-import-bug-20261208/{sqlite,postgres}.log/.xml`.
Before/after proof: `/private/tmp/reqforge-sources-20261208/import-bug-{before,after}.log/.xml`.
Manual access-log capture and READ-ONLY state snapshots are private files in the latter
directory; no password/DSN/JWT is exposed in this report.

## Files changed in this fix

- `backend/app/modules/feedback/import_preview.py`
- `backend/tests/api/test_source_documents.py`
- `backend/tests/unit/test_import_preview_digest.py` (new)
- `frontend/src/app/components/FeedbackImportPreview.tsx`
- `frontend/src/app/i18n/fileImportTranslations.ts`
- `frontend/tests/appRouting.test.ts`
- PostgreSQL test guards: `tests/postgres_safety.py`,
  `tests/integration/test_validation_locking_postgres.py`,
  `tests/integration/test_document_import_postgres.py`.
- This report and the Phase1 contract's token-policy note.

## Restart and Manual retest (NOT RUN)

The running Manual backend does not hot-reload Python. It was **not** restarted in this
investigation. The frontend uses Vite HMR; no frontend restart/rebuild is required to
use the source fix in dev mode. A browser refresh after backend restart is recommended.

1. Copy any unsaved BA edits you want to keep. The old preview uses the pre-fix
   digest policy and expires at 2026-12-08 14:09:07 UTC. Even if still within that
   deadline, extract a fresh preview after restart rather than replaying this affected token.
2. Restart only this backend (same container/volume/database; no migration/seed):
   `docker restart reqforge-sources-phase1-manual-api`.
3. Verify `/health`, `/ready`, `/manual-identity` on port18009.
4. Refresh http://127.0.0.1:5183, open the same existing Project and Import the same PDF.
5. In Network verify Preview200 and three candidates. Edit the first, deselect the second,
   then Confirm. Expected: Confirm201, one batch, two selected Feedback.
6. Open the edited Feedback -> Xem bằng chứng nguồn. Check original quote, correct page,
   highlight and downloaded original. Ensure the deselected item was not imported.
7. Check History before retrying if a network response is lost; do not start a second
   import blindly. Original confirmation remains idempotent.

READ-ONLY counts and staged-document metadata were identical before/after this work:
1 user,1 Project,0 Feedback,0 ImportBatch,1 STAGED document,0 anchors,0 AnalysisRuns.
No Manual data was edited/deleted; no production access or old demo5180/5181 restart;
no commit, push or deploy. Automated PASS does not establish Browser E2E PASS.
