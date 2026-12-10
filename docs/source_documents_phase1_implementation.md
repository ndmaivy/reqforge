# Phase 1 implementation — verifiable source documents

## What is implemented

The PDF Import flow now retains original bytes in private database storage, not just a
filename/hash. Preview stages bytes under uploader/Project/TTL/quota. Confirmation
promotes exactly that document and inserts batch, Feedback and immutable anchors in
one transaction. JWT row digests cover geometry. Replays reuse the existing batch;
changed confirmations conflict. Injected failures roll back file promotion and new rows.

Source location uses normalized top-left rectangles from PDFium character ranges, or
OCR TSV word boxes with raster dimensions and 300 DPI render metadata. The mapping
must be unique on the cited page. Duplicate text across pages is scoped correctly;
duplicates on the same page, partial/mismatching text, unverifiable page transforms or
low-quality OCR return explicit page-only fallback. No first-hit guessing.

The protected original download is an attachment, not a public path. The viewer uses
bounded raster rendering and overlays; JWT is sent in headers, not URLs. Zoom and
rotation transform image and rectangles together. Source can be opened from Feedback,
User Need, Requirement and Validation evidence. New validation run input captures
citation bindings without rewriting old AnalysisRun/snapshot/history rows. Feedback
edits before import remain distinct from extracted originals; later live content is
not substituted into validation source bindings.

Requirement creation offers real document upload/selection. `source_document_id` must
resolve to a same-Project unexpired/available file whose bytes/hash can be verified.
The service records a system `DOC:<uuid>` reference in the content version and appends
an immutable citation. Legacy `source_reference` strings remain compatible data, never
proof by themselves. REQUIREMENT_WITHOUT_EVIDENCE now tests a real citation or Need
link instead of trusting a string. Feedback source metadata remains descriptive and
unchanged. Existing approval rules, matching algorithm and human-review decisions
are unchanged.

## Schema and migration

New revision `20261208_0019`, parent `20261130_0018`; three additive tables:

- `source_documents`: identity, project/uploader, hash/MIME/size/name, private opaque
  storage key, actual BYTEA/BLOB bytes, stage/expiry timestamps and preview binding.
- `source_anchors`: document/project, retained feedback identifier, original quote,
  page, geometry/method/version and recording timestamp.
- `requirement_document_citations`: append-only same-Project requirement/document link,
  actor and timestamp.

Project-scoped composite FKs use RESTRICT. Available bytes and anchors/citations have
application guards and PostgreSQL UPDATE/DELETE triggers. `SourceAnchor.feedback_id`
is intentionally a retained identifier without a cascading FK: safe Undo may remove
unused Feedback while retaining original document/anchor history. Public citation
lookup still authorizes and verifies a live Feedback/Need/Requirement subject first.

No old source snapshot or event is backfilled. Downgrade refuses nonempty source tables.
TRUNCATE/admin capabilities are not covered by row triggers; runtime-role hardening
is separate. Storage/retention quota beyond per-file and staging limits remains an
operational follow-up.

Migration was tested only on NEW disposable databases at 127.0.0.1:55453:
`reqforge_sources_api_test`, `reqforge_sources_integrity_test`, and the separately
provisioned empty `reqforge_sources_manual_test`. Empty ->0018 ->0019 PASS, three source
triggers present, and Alembic model drift check PASS. No prior migration was edited.

## Source files added

- `backend/app/db/models/source_document.py`
- `backend/app/modules/documents/{__init__,schemas,service,router,rendering,janitor}.py`
- `backend/app/modules/feedback/source_geometry.py`
- `backend/alembic/versions/20261208_0019_source_documents.py`
- `backend/tests/api/test_source_documents.py`
- `backend/tests/unit/test_source_geometry.py`
- `backend/tests/integration/test_source_documents_postgres.py`
- `backend/manual_e2e/source_documents.py`
- `frontend/src/services/sourceDocuments.ts`
- `frontend/src/app/components/SourceEvidence.tsx`
- `frontend/src/app/components/SourceDocumentPicker.tsx`
- `frontend/tests/sourceDocuments.test.ts`
- `frontend/tests/sourceDocumentsHarness.tsx`
- `docs/contracts/source_documents_phase1.openapi.json`
- `docs/source_documents_phase1_contract.md`
- `docs/source_documents_phase1_manual_e2e.md`
- `docs/manual_e2e_samples/source_documents_phase1/*`

## Existing files extended in this phase

- Backend API router/model registry; ImportBodyGuard also bounds direct document upload.
- `feedback/import_preview.py`: staging, bound document ID, transactional promotion/anchors.
- `feedback/file_extraction.py`, `feedback/local_ocr.py`: trusted geometry and TSV boxes.
- `requirements/schemas.py`, `requirements/service.py`: verified uploaded source input.
- `analysis/dispatcher.py`: new validation citation snapshot and real-source consistency rule.
- `backend/pyproject.toml`: PDFium/Pillow available to the PDF source viewer (Tesseract
  remains an optional system component for OCR).
- Test safety allowlist and migration-head contract tests; PostgreSQL regression target
  guards add the exact new database/port, never a Manual name.
- Frontend `api.ts`: authenticated binary fetch; Requirement/Need/Feedback screens,
  Import Preview cancellation, and relevant request/preview DTOs.
- `docs/SYSTEM_DESIGN.md`, architecture Mermaid and database DBML.

The repository already contained unrelated uncommitted work before this phase. The
entire working-tree diff must not be attributed to this feature.

## Verification artifacts

Actual full pytest logs, JUnit XML, coverage and frontend build logs are in
`/private/tmp/reqforge-sources-20261208/`. No tests used a Manual database. Rerun groups
overlap: do not add counts as unique tests. The final report lists exact executions.
The PostgreSQL intentional skip is the SQLite-only corruption-injection test; PG
correctly prevents UPDATE of the historical event used by that test.

Two isolated, network-disabled OCR container checks used Tesseract 5.5.0 on English
and Vietnamese scanned fixtures: two candidates, two trusted TSV anchors and zero
selected candidates in each. These are real OCR checks, not LLM calls or Browser E2E.

## Remaining limits

- See the Manual checklist for crop/rotation fallback, OCR ambiguity, document-level
  versus exact-span reference, retention and legacy limitations.
- No legacy file reattachment workflow or automatic inferred backfill is shipped.
- A direct Requirement document attachment does not assert that AI consumed its full
  PDF. Precise Validation provenance flows through captured imported Feedback input.
- No claim that source citation proves semantic correctness, that OCR is perfect, or
  that database history is absolutely immutable against privileged administration.
- No production/old Manual migration, no account seed, no real LLM and no deploy.

## Final recorded executions (2026-12-08)

| Execution | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Full backend SQLite/stub | 705 | 0 | 85 |
| Final source/geometry/legacy SQLite group | 22 | 0 | 0 |
| PostgreSQL API + selected integration/concurrency | 388 | 0 | 1 |
| Final PostgreSQL source/legacy/FK/locking group | 16 | 0 | 0 |
| PostgreSQL worker/review/duplicate/Approval Gate hardening | 40 | 0 | 0 |
| PostgreSQL Gap 5 integrity, separate database | 3 | 0 | 0 |
| Frontend | 255 | 0 | 0 |

Full SQLite run coverage: **91.65%** (branch-enabled), >=90% gate PASS. New source tests
added after full collection were run separately in the focused groups above; runs
overlap and must not be summed as unique test counts. Typecheck, production build,
Ruff and `git diff --check` PASS. Structured evidence: `docs/verification/source_documents_phase1_20261208.json`.

An initial new test assumed the wrong analysis response key (`id` versus
`analysis_run_id`), and old test assertions pinned the prior migration head/verification
port. These test contracts were corrected. The end-to-end trace test also incorrectly
expected editing ANALYZED Feedback to succeed; the existing lifecycle correctly returned
409. The regression now asserts that guard and uses Archive to check historical source
preservation. No business guard was weakened to obtain PASS.

Before handover, READ-ONLY checks confirmed the NEW Manual database's seven checked
business/source tables still had zero rows, identity/revision were correct, and frontend
/login, backend health/readiness, CORS and Vite API binding passed. Old SQLite/PostgreSQL
Manual data was not copied, migrated or changed; old services were not restarted.
