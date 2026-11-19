# FILE-01 / FILE-02 / FILE-03 — Document import and explicit preview

Implementation date: 2026-11-18. Extractor: `feedback_document_v1`.

## Audit and scope

Before this change the public importer accepted CSV/XLSX and immediately wrote a batch
and Feedback. Import History, Undo, source identity, filtering and contradiction review
already existed and are reused. No DOCX/PDF extraction or shared editable preview was
present. The previous internal CSV/XLSX `FeedbackService.import_file` helper remains
for trusted internal compatibility tests; no HTTP route exposes its direct-write path.

FILE-01, FILE-02 and FILE-03 now use one flow:

```mermaid
flowchart LR
  A[CSV / XLSX / DOCX / PDF] --> B[Authorized bounded local extraction]
  B --> C[Preview in browser memory]
  C --> D[Edit content / deselect candidates]
  C --> E[Cancel: no database writes]
  D --> F[Explicit confirmation]
  F --> G[Verify signed originals and revalidate edits]
  G --> H[Project lock and unique preview ID]
  H --> I[One atomic batch + Feedback + immutable origin]
```

No LLM, OCR, external document service or real AI provider is invoked by import.

## Supported extraction and limitations

| Format | Supported | Limits / required review |
|---|---|---|
| CSV | UTF-8/BOM, quoted multiline values, `content` and existing metadata columns | Header required; malformed/oversized fields are rejected or flagged; invalid metadata must be corrected in the source or the row omitted |
| XLSX | Active worksheet, header and existing metadata columns; dates | First active worksheet only, up to 64 columns; formulas are not executed, only cached values read |
| DOCX | Body paragraphs, numbered/bullet paragraphs, line breaks within a paragraph, tables in body order, Vietnamese | Heading/Title/Subtitle/outline styles are skipped, including style inheritance. An ambiguous first unstyled short paragraph is unchecked by default with a warning. Unknown tables yield warned cell candidates. Nested tables, headers/footers, text boxes, tracked-change interpretation and complex Word layout are not reconstructed |
| PDF | Extractable text, page order, numbered/bullet lists with wrapped continuation lines, paragraph blocks, simple consistent tables with a recognizable content header | Every PDF warns about reading order/boundaries. Wide spacing warns of columns. Page breaks can split a continuing paragraph. Repeated page headings and complex/merged tables cannot be classified reliably: BA must remove/edit candidates. No promise of semantic reading order |

All-image PDFs return `PDF_OCR_REQUIRED`; encrypted PDFs return `PDF_ENCRYPTED` without
requesting a password. Empty, malformed, excessive-page and active-content documents
are rejected. Mixed text/image PDFs show page-specific warnings; image-only pages are
not silently interpreted as feedback. DOCX macros/embedded objects and obvious PDF
JavaScript/open actions/embedded files are rejected. Parsing never executes document
scripts or fetches linked content. These checks are not a general antivirus scanner.

## API contract

All paths below are under `/api/v1/projects/{project_id}/feedback` and require current
EDITOR/OWNER authorization on an active project. VIEWER cannot preview or confirm.

- `POST /import/preview`: multipart field `file`; HTTP 200, `data` contains
  `preview_token`, `filename`, `format`, `expires_at`, `extraction_version`,
  `warnings` and `rows`.
- Each row contains `id`, original `fields` (`content`, existing optional metadata),
  typed `location`, warnings and a default `selected` flag. Locations can include
  page, paragraph, table, row, column, sheet or line, depending on format.
- `POST /import/confirm`: JSON `{preview_token, original_rows, edits}`. Send original
  rows unchanged; `edits` contains only selected `{row_id, content}` values. Omitting
  a row from edits means do not import it. At least one valid row is required.
- HTTP 201 returns the existing `FeedbackImportResponse`: `imported_count`,
  `feedback_ids`, `import_batch_id`. Same token + same normalized selection/content
  returns the original receipt, without creating another batch. Changed edits,
  undone batch or missing previously created members return 409; no resurrection.
- Expiry: HTTP 410, invalid/tampered fields/token: 422; authorization: 403/404;
  oversized body: 413; parser/request capacity: 429.

**Intentional contract change:** `POST /import` is now a deprecated preview-only alias
(HTTP 200), not an immediate save endpoint. External clients must migrate to explicit
preview + confirm. The frontend and existing CSV/XLSX API regression tests use the new
contract. Do not retain an immediate-save fallback, which would bypass FILE-03.

## Security, expiry and cancellation

Preview writes no database rows. Original candidates live in browser memory, not
localStorage. A signed JWT contains only metadata/digests, no document text. It binds
user, project, purpose, audience, nonce, filename, file hash, rows digest and extractor
version, and expires after 15 minutes by default. It cannot be used as an access token.

Confirmation checks current authorization again after acquiring the Project lock,
verifies original rows including locations/metadata, and validates all selected edits
using `FeedbackCreate` and content normalization. Client-provided locations or originals
cannot be substituted. AI confidence is not generated by import.

Cancel/close/unmount discards the draft without any saved preview to clean up. Cancel
does not revoke a copied token: it remains user/project-bound until expiry and can only
be used by an authorized explicit confirmation request. An expired draft remains
visible after failure; no automatic re-extraction or resubmission occurs. After an
ambiguous network response, retry the same request while valid or check Import History;
do not start another import blindly.

Uploaded multipart data may be temporarily spooled by the HTTP stack within the request;
the upload is closed in `finally`. No document file or server-side preview staging
record is retained after the request. Only confirmed selected source text is persisted.

## Bounds and resource isolation

Default config:

| Setting | Default |
|---|---:|
| `MAX_IMPORT_BYTES` | 5,000,000 bytes |
| `IMPORT_MAX_ROWS` | 500 |
| `IMPORT_MAX_TEXT_CHARS` | 300,000 total characters across fields |
| `IMPORT_PDF_MAX_PAGES` | 50 |
| `IMPORT_PREVIEW_TTL_SECONDS` | 900 |
| `IMPORT_PREVIEW_BODY_BYTES` | 4,194,304 confirm JSON bytes |

Content length remains at most 20,000 characters per Feedback. Request-body bounds
apply before multipart/JSON parsing, including chunked requests. Office ZIPs are bounded
by entry count and expanded size (30 MiB), reject traversal/duplicate entries/encryption,
and use defused XML. PDF decoded streams/containers/work are bounded before text extraction.

Each extraction runs in a spawned disposable child with a 20-second wall deadline,
15-second CPU limit and 512-MiB memory budget. Linux enforces address-space rlimit;
macOS uses RSS sampling by the parent when its memory rlimit is unavailable. Sampling
is not an absolute instantaneous memory cap. There are two parser slots per backend
process and four import-body slots per app instance; deployments with many workers must
also enforce infrastructure-level memory and request limits.

## Persistence, transaction and migration

New migration `20261118_0016_document_import_preview.py`, parent `20261117_0015`:

- `feedback_import_batches.preview_id`: nullable UUID, unique constraint
  `uq_feedback_import_preview`.
- `feedback_import_batches.source_snapshot`: nullable JSONB on PostgreSQL.
- No new table, historical backfill or changes to migrations 0014/0015.

Snapshot stores file hash, format, extractor version, normalized confirmation digest,
extracted count and selected Feedback IDs with locations, original extracted content,
imported normalized content and whether BA edited the original. `Feedback Detail.origin`
exposes optional `location`, `extracted_content`, `was_edited`; legacy values stay null.
Current Feedback content is separate from the immutable extracted text.

Project row lock serializes confirmations with existing project-gated operations.
Authorization is reloaded under lock. Batch and Feedback commit together; errors roll
back both. Concurrent equal confirms return one batch/receipt. Existing origin trigger
from 0014 dynamically protects the new columns, and the ORM guard includes them.
Undo retains batch/source history and uses the existing dependency policy; it never
resurrects deleted Feedback on confirm replay. Matching/Validation/review readers and
CON-02A eligibility rules are unchanged.

Downgrade refuses if either new field contains data; this prevents silent provenance
loss. Downgrade is not a cleanup procedure. Never run it on Manual/production data.

## Files changed for this task

Backend implementation:

- `app/modules/feedback/file_extraction.py`, `import_preview.py` (new).
- `app/core/import_limits.py` (new), `config.py`, `app/main.py`.
- `app/modules/feedback/router.py`, `schemas.py`, `service.py`.
- `app/db/models/feedback_import_batch.py`.
- `alembic/versions/20261118_0016_document_import_preview.py` (new).
- `pyproject.toml`, `.env.example` (`pypdf>=7.1.1,<8`, `defusedxml>=0.7.1,<0.8`).

Frontend:

- `src/app/components/FeedbackImportPreview.tsx` (new), `FeedbackManagement.tsx`,
  `FeedbackOrigin.tsx`, `src/app/App.tsx`.
- `src/app/i18n/fileImportTranslations.ts` (new), `translations.ts` (VI/EN).
- `src/types/importPreview.ts` (new), `feedback.ts`, `src/services/feedback.ts`.
- `tests/appRouting.test.ts`.

Backend tests:

- New `tests/api/test_document_import_preview.py`, `tests/api/import_helpers.py`,
  `tests/unit/test_document_extraction.py`, `tests/fixtures/document_builders.py`,
  `tests/integration/test_document_import_postgres.py`.
- Import callers adapted in `test_projects_feedback`, `test_backend_completion`,
  `test_feedback_contradictions`, `test_excluded_feedback`, `test_feedback_origin`,
  `test_feedback_import_undo`, `test_contradiction_policy`, `test_conflict_review`.
- `test_feedback_filters` sets import time at confirm, not at preview.
- Head/guard assertions updated in `tests/postgres_safety.py`,
  `tests/unit/test_postgres_test_safety.py`, `test_requirement_version_contract.py`,
  `tests/integration/test_validation_locking_postgres.py`.

Documentation: this file, `SYSTEM_DESIGN.md`, `diagrams/database.dbml`.
The worktree also contains earlier task changes; this list is not the entire git diff.

## Automated verification

Stage 1: DOCX + existing import regression: 48 PASS. Stage 2: PDF + previous regression:
57 PASS. All stages used local stub/mock AI.

Final results and PostgreSQL identities/log paths are recorded in
[FILE verification results](file_import_verification.md).

PostgreSQL migration 0015 → 0016 preserved a real synthetic pre-upgrade batch/Feedback,
leaving its new fields NULL. The confirmed-source JSONB type, unique preview constraint,
RESTRICT FKs, immutable origin trigger, concurrent confirm and rollback were checked.
Existing ORM drift remains limited to `uq_user_need_evidence_review` and
`ck_requirement_version_json`; no FILE drift was added. Therefore repository-wide
`alembic check` is still FAIL for those known unrelated constraints, not PASS.

## Manual E2E checklist (not run automatically)

Use a separately approved **new** Manual database at revision 0016. Do not upgrade/reset
existing Manual 0015 databases as part of this task. Install declared dependencies in
its own virtual environment; run `LLM_PROVIDER=stub`. Check exact database identity,
revision, backend URL, frontend API base and CORS before any business action.

1. Register/login as TEST owner; create a new Project. Prepare CSV A with header
   `content,source` and two rows: `Cho phép đăng nhập bằng Google.,survey A` and
   `Tôi cần xuất báo cáo PDF.,survey A`.
2. Import A → extract. Check no Feedback/history batch exists until confirmation.
   Edit the second row, confirm, then check one batch, filename/importer/time/count,
   imported content, original extracted text and source row position.
3. Prepare CSV B with `Không cho phép đăng nhập bằng Google.,survey B` and a second
   unrelated Feedback. Preview, deselect the second row, confirm: only one Feedback.
   Date/file filters and Import History must show A/B independently.
4. Undo unused B: only B Feedback disappear; metadata stays UNDONE, A unchanged.
   Refresh/retry confirm must not recreate B. Analyze one A Feedback with stub, then
   verify Undo A is refused by the existing dependency policy.
5. Word: create a Title-styled heading, two numbered items, a bullet, one paragraph
   with Shift+Enter continuation and a table with `content` header. Include Vietnamese.
   Preview must omit styled heading, preserve body order and keep continuation in one
   candidate. Review warnings for unstyled headings/ambiguous cells; edit/drop then save.
6. PDF: export a two-page text document containing numbered items and wrapped lines.
   Check page locations, warnings and candidates; edit/drop before saving. Try scanned,
   password-protected, malformed, blank and >50-page PDFs: clear errors, no batches.
7. For each format: preview → cancel → reopen/history: no saved batch or Feedback.
   Test empty/whitespace edits, all rows unchecked, overlong content and expired preview.
   Network errors must preserve draft. Double-click/retry must create one batch only.
8. Open imported Feedback Detail → source → correct batch detail. Edit current Feedback;
   extracted text/location must remain unchanged. Confirm file/date filtering and total
   counts after Undo. Legacy batch source location/text stays unavailable, never invented.
9. Invite VIEWER and EDITOR. VIEWER can read source/history/contradictions but cannot
   preview/confirm/undo. EDITOR can import. Another Project/user cannot reuse a token.
10. Create a fresh unused Google contradiction pair and inspect CON-01 warning. BA
    KEEP/EXCLUDE with reason retains original Feedback and exclusion history. Clarification
    excludes neither. Used Feedback exclusion returns dependency 409. Two BA decisions
    conflict/refetch, without duplicate decisions. Do not use analyzed data to bypass A.
11. Regression: Matching Review actions and scores, AI confidence, User Need Confirm,
    Generation/Validation with independent evidence snapshots, Requirement version
    history/412, Review History, reports/baseline and routing/deep links remain intact.

Record PASS/FAIL per step and exact TEST identity. Provider-real semantic evaluation and
browser E2E are **not** established by the automated parser/API tests.
