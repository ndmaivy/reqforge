# Feedback source file — implementation and Manual E2E

## Correct scope and root causes

The lecturer referred to `Mã tham chiếu nguồn (không chứa dữ liệu cá nhân)` in
`Ghi nhận phản hồi`. Its frontend state was named `sourceReference` but was saved into
Feedback `source_metadata.reference_code`. It is not Requirement `source_reference`.
The earlier Requirement upload therefore did not fulfil the Feedback form request.
Requirement citations are useful independently and remain supported.

The logged upload failure on Phase2 is not a size failure. The supplied
`01_text_vi.pdf` is 36,640 bytes, 2 pages, unencrypted; both strict PDF inspection and
the new actual upload endpoint regression accept it. At 23:38 on 2026-12-10 the log
`/private/tmp/reqforge-phase2-validation-20261209/api-evidence-fix-20261210.log` records:

1. `multiprocessing.spawn` imports `__mp_main__` from the startup wrapper.
2. The previous temporary wrapper calls `serve()` unconditionally at module scope.
3. The parser child attempts `free(18010)` and exits with EADDRINUSE.
4. Parent `file_extraction.py` catches child EOF and reports EXTRACTION_LIMIT /
   `Document exceeded parser resource limits` (HTTP 422).

That wrapper was created in the previous runtime verification task. It is corrected
to a guarded entry point, backed by repository `manual_e2e/phase2_runtime.py`. Import
under `__mp_main__` is tested to perform no server startup or database access. The
existing private wrapper was also checked with mocked startup/DB access, without
restarting or writing to the Manual environment.

## Changes

### Feedback

- Create modal replaces the free-reference text input with `Tài liệu nguồn`: upload
  PDF or select an available/own staged document from the same Project. Show filename,
  type, upload/retained state, expiry, view and clear unsaved selection.
- Metadata for survey/question/session/channel remains descriptive. Existing reference
  codes are displayed as `Mã tham chiếu mô tả (không phải bằng chứng file)` and retained
  when editing other fields; there is no new free-reference input in Create/Edit.
- Direct interviews can still be recorded without a file. They have no verified file
  citation; a metadata code does not change that. This is optional attachment, not a
  new universal file-required business rule.
- Optional UUID `source_document_id` is checked on POST/PATCH. Bare reference strings
  are rejected as UUIDs; metadata `DOC:...` never generates a binding.
- New attachment promotes the file and inserts Feedback/SourceAnchor in the same
  transaction. Project role/scope, staged uploader/TTL and file hash/size are checked.
  Attachment actor is recorded in the anchor's explicit attachment metadata.
- Initial file binding is immutable. Existing Import/OCR bindings and original quote/
  geometry are kept. Omitted ID on Edit preserves provenance; replacement/removal is
  409; same ID is a no-op. First attachment on existing Feedback is allowed only for
  unused NEW manual Feedback under Feedback + Project publication gates. Imported/public
  origins and Feedback already consumed by AI cannot be reassigned.
- Document-only anchors use an empty stored quote and expose quote=null/page=null,
  trusted=false/rects=[] and `DOCUMENT_LEVEL_REFERENCE`. No live Feedback content is
  presented as an original file quote. A viewer can open page 1 for inspection but
  explicitly says no source page/coordinates were verified; no false highlight.
- Detail responses add nullable `source_document` metadata and attachability hint. The
  hint is advisory; backend rechecks while writing. Legacy API clients still work.

### Requirement and upload

- Requirement Create uses the same compact picker, full width, with Vietnamese labels
  and one clear file selection. The business source type is labelled separately from
  the uploaded document. Existing citations/versions/Approval Gate remain unchanged.
- Upload is staged only; it does not create Feedback, Requirement or Import Batch.
  Pending/failed uploads prevent silent form save; errors keep the draft. The user can
  explicitly clear selection and continue without a file. Clear does not delete a
  retained document. Unused staged files retain the existing expiry/quota/purge policy.
- A separate PDF safety worker checks byte limits, signature, strict PDF structure,
  page count, password and active content. No text extraction, page content decoding,
  OCR, candidate splitting or LLM is run for simple attachment. Text and scan PDFs
  are attachable. Existing uploaded DOCX/CSV/XLSX originals can also be selected; new
  direct attachment upload remains PDF-only under the current contract.
- Safety worker uses `python -m` subprocess, CPU/memory/time limits and bounded slots;
  it does not re-import the API launcher's __main__. Service-unavailable and safety
  limit failures have distinct reason codes and Vietnamese UI messages, rather than
  assuming any failure means an oversized file.
- Import Preview/OCR keeps its original parser and signed rows. The new transport-only
  source ID is excluded when shared FeedbackCreate is converted to Import ORM values;
  this prevents an unexpected constructor argument without changing preview digests.

## Files

Backend: `app/modules/documents/{router,service,pdf_attachment}.py`,
`app/modules/feedback/{schemas,service,router,import_preview}.py`,
`manual_e2e/phase2_runtime.py`, API/unit tests for attachment/PDF/bootstrap.

Frontend: `App.tsx`, `FeedbackManagement.tsx`, `FeedbackSourceMetadata.tsx`,
`Requirements.tsx`, `SourceDocumentPicker.tsx`, `SourceEvidence.tsx`, Feedback DTO/view
models, `services/sourceDocuments.ts`, `tests/appRouting.test.ts`.

No model or migration file changes: reuse revision 0019 schema. No history backfill.

## Automated verification — current run

| Check | Actual result |
|---|---|
| Full backend SQLite/stub, branch coverage enabled | 767 PASS, 0 FAIL, 86 SKIPPED |
| Coverage | 91.48%, required 90% reached |
| Full frontend | 287 PASS, 0 FAIL, 0 SKIPPED |
| Typecheck / production build | PASS / PASS |
| Ruff / git diff --check | PASS / PASS |
| PostgreSQL integration | BLOCKED: Docker daemon/socket unavailable |

All 86 backend skips require explicitly guarded disposable PostgreSQL. No PostgreSQL
result is claimed. Focused attachment/import/bootstrap checks (32 PASS) and unit
checks (4 PASS) are subsets of the full backend run, not additional totals. Tests use
stub AI and temporary SQLite databases, never the Manual SQLite or PostgreSQL.

Logs, JUnit XML and coverage JSON:
`/private/tmp/reqforge-feedback-source-20261210/` (`backend-full.log`,
`backend-full.xml`, `coverage.json`, `frontend-final.log`, `typecheck-final.log`,
`build-final.log`, `verification.json`). Browser Manual E2E remains NOT RUN.

## Runtime separation and safety

Read-only identity verified 5184 -> 18010 ->
`/private/tmp/reqforge-phase2-validation-20261209/manual.sqlite3`, fixture v2 / no real AI.
Frontend 5183 points to 18009, but 18009 has no listener during this task, so the actual
Source Documents DB identity was not re-confirmed at runtime. Its runner expects
PostgreSQL 55453 / `reqforge_sources_manual_test`, revision0019; this is source config,
not evidence that its DB is online. Docker socket is unavailable.

Final listener check: frontend5183 PID20068, frontend5184 PID20565 and backend18010
PID87646 remain the same as the initial check; backend18009 remains absent. No
service was restarted to apply these changes.

No automated request writes to either Manual backend/database. No seed/reset/migration,
provider call, service restart, commit/push/deployment. Vite can HMR shared source;
frontend code presence is not Browser E2E proof. Backend18010 needs an explicitly approved
restart for the new Feedback fields/upload validator. Backend18009 must be restored and
identity-checked separately if the user chooses 5183; this task does not start it.

## Manual E2E — all NOT RUN

After an authorized backend reload, use 5184 for Phase2 or 5183 only after its own
backend/database identity is confirmed. No migration should be required; preserve data.

| Step | User action | Expected | Result |
|---|---|---|---|
| 1 | Feedback -> Thêm phản hồi | Old reference text input is replaced by Tài liệu nguồn; descriptive metadata is separate | NOT RUN |
| 2 | Enter a TEST interview Feedback and upload `docs/manual_e2e_samples/source_documents_phase1/01_text_vi.pdf` | Name/PDF/staged status shown; no Feedback before Save | NOT RUN |
| 3 | Xem tài liệu | Original file opens; no claimed source quote or trusted highlight for manual attachment | NOT RUN |
| 4 | Ghi nhận phản hồi; reopen Detail -> Xem bằng chứng nguồn | Same original bytes/file metadata accessible | NOT RUN |
| 5 | Edit Feedback content and Save | Source ID/file/quote provenance unchanged, no second binding or new Import Batch | NOT RUN |
| 6 | Create another Feedback, select the already uploaded same-Project document | Actual selected UUID is linked; file remains available | NOT RUN |
| 7 | Clear an unsaved selection / Cancel form | No new Feedback; retained file is not deleted; unused staging expires | NOT RUN |
| 8 | Record direct interview without a file | Allowed; source evidence explicitly unavailable rather than inferred from a code | NOT RUN |
| 9 | View legacy reference metadata and edit survey/question fields | Code remains descriptive and preserved; no fake file selection | NOT RUN |
| 10 | Existing unused NEW manual Feedback with no file -> Edit -> attach first source | Allowed; existing content/provenance retained | NOT RUN |
| 11 | NEW Feedback already captured by Validation or imported original -> Edit | Cannot silently reassign source; server returns 409 if stale client tries | NOT RUN |
| 12 | Try damaged/password/active PDF | Clear error; draft retained, no partial Feedback/Document binding | NOT RUN |
| 13 | VIEWER and another Project | Authorized readers can view retained original; no upload/edit or cross-Project access | NOT RUN |
| 14 | Existing PDF/OCR Import -> original anchor view | Existing trusted highlights and original quote remain unchanged | NOT RUN |
| 15 | Requirement Create -> select/upload PDF -> Save | Compact Vietnamese form, no unnecessary extraction, real citation retained | NOT RUN |
| 16 | Validation History and Approval Gate smoke | Snapshots unchanged; existing no-validation/outdated/HIGH policies unchanged | NOT RUN |

Attaching a file verifies that real bytes exist and can be opened; it does not assert
the file semantically supports the Feedback/Requirement. Highlight needs trustworthy
extraction anchors. Complex PDF rendering/OCR limitations remain those of Phase1.
