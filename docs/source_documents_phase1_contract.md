# Phase 1 — private documents and verifiable citations

Contract established before implementation. New revision: `20261208_0019`, parent
`20261130_0018`. No legacy backfill or migration of a Manual environment.

Storage is private database BYTEA/BLOB with an opaque storage key, not a static path.
It intentionally shares the confirmation transaction. Maximum file size follows the
existing import policy. Future object storage requires a separate transactional design.

All endpoints require JWT and project membership. Readers require VIEWER; uploads,
cancellation and requirement attachment require EDITOR. Staged documents are visible
only to their uploader. Available bytes and anchors are immutable, retained after safe
Import Undo; feedback lookup after Undo remains 404. No source document delete API.

* `POST /projects/{project_id}/documents`: multipart PDF, validated in a bounded safety
  subprocess (structure/pages/encryption/active content), without text extraction or OCR;
  creates a staged document (same TTL/quota as import). No feedback is created.
* `GET /projects/{project_id}/documents`: paginated available documents and own unexpired
  staged documents. Never includes storage keys/bytes. Stable newest-first ordering.
* `GET /projects/{project_id}/documents/{id}`: document metadata.
* `GET /projects/{project_id}/documents/{id}/content`: authenticated attachment download,
  private/no-store, nosniff. No bearer tokens in URLs.
* `GET /projects/{project_id}/documents/{id}/pages/{page}`: bounded isolated PDF raster
  at fixed scale; trusted UI overlays normalized anchors on the image. No PDF scripts run.
* `DELETE /projects/{project_id}/documents/{id}/staging`: owner-only cancellation;
  available documents cannot be deleted. Expired staging is removed opportunistically
  on new uploads, and by an explicit scoped janitor command; never remove retained bytes.
* `GET /projects/{project_id}/source-citations?feedback_id=...|need_id=...|requirement_id=...`:
  exactly one subject. Returns immutable original quote, document, page and geometry.
  Requirement trace includes grouping evidence; validation citations bind to the captured
  feedback input of the requested validation run, never substitute live feedback content.

Import Preview adds `document_id`; confirmation atomically promotes its staged bytes
and saves anchors alongside Feedback/ImportBatch. Existing JWT row digests bind geometry.
Cancellation calls staging delete; abandoned previews expire. No disk temp files.

Requirement create/update accept optional `source_document_id` instead of a free-form
verified reference. Backend verifies same-project bytes/hash and assigns `DOC:<uuid>`;
the citation and content version commit together. A legacy `source_reference` string
remains readable/writable for compatibility but never suppresses missing-evidence
warnings by itself. Feedback metadata reference codes retain their descriptive meaning.

Feedback Create/Edit now accept optional UUID `source_document_id` using the existing
document/anchor schema. First manual attachment creates an immutable document-level
anchor: no quote/page/rectangles, trusted=false, explicit attachment version and actor.
The old UI reference-code field is replaced by a file picker; legacy metadata remains
readable and never becomes a file citation. No-file interviews remain valid. Existing
Import/OCR anchors cannot be replaced, and used Feedback cannot silently acquire a new
source. See `feedback_source_attachment_contract.md` for guards and compatibility.

Geometry: top-left normalized rectangles in the rendered page orientation, immutable
page width/height/rotation and extraction method. Text mapping requires exactly one
match on that page, verified character mapping and valid nonempty rectangles. OCR
uses TSV word boxes and raster dimensions. Ambiguity/missing geometry returns an
explicit unhighlightable anchor; never select the first repeated quote.

Legacy: absent file is explicitly unverified; no inferred attachments, coordinates or
edits to old AnalysisRun/source_snapshot/review/version records. Reattachment workflow
is deferred, not silently implemented.

The optional `validation_feedback_id` filters captured bindings to a particular
Validation evidence item. Empty/missing legacy bindings remain empty. Direct
Requirement document citations are document-level references, not a claim that a
validator consumed that file's entire contents. See the implementation report and
Manual checklist for verified scope and operational limits.

Preview row integrity uses signed `rows_digest_version=json_numeric_values_v2` for new
tokens: integral floats and integers with the same value hash identically across
browser JSON serialization. Other field/value changes remain invalid. Legacy tokens
retain their original strict digest policy; no saved confirmation digest or historical
snapshot is rewritten. See `source_documents_phase1_import_numeric_digest_fix.md`.
