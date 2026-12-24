# Feedback source attachment — contract before implementation

The lecturer's field is Feedback `source_metadata.reference_code`, not Requirement
`source_reference`. Remove the free-reference input from Feedback Create/Edit. Preserve
legacy codes as descriptive metadata only, labelled unverified. Survey/question/session/
collection-channel metadata remains independent of actual uploaded files.

## Additive API changes, no migration

- Feedback POST/PATCH accept optional UUID `source_document_id`. Omitted/null on create
  means no file; this remains valid for direct interviews. No implicit document from
  a string, metadata code or `DOC:...`. Existing API clients remain compatible.
- Feedback detail/create/update responses add nullable `source_document` metadata and
  `source_document_attachable` hint. The hint is read-only; PATCH always rechecks.
- Reuse immutable SourceAnchor: document-only anchor with empty quote, no page, no
  rectangles, `trusted=false`, version `feedback_document_attachment_v1`. Explicit
  attachment metadata in the anchor JSON records the actor; created_at records the
  attachment time. Public citations expose this as DOCUMENT_LEVEL_REFERENCE, never
  IMMUTABLE_IMPORT_ORIGINAL. No new table/column or legacy snapshot mutation.
- EDITOR/OWNER may attach a same-Project, hash/size-verified file. STAGED must belong
  to the uploader and not be expired; AVAILABLE can be reused by authorized members.
  Promotion + Feedback + anchor commit atomically. Source_document_id is a real UUID,
  not a user-entered reference code.
- Existing source anchor (including Import PDF/OCR) is immutable. Same ID is a no-op;
  replacement/removal returns 409. Imported legacy records cannot be silently assigned
  a new original file. First attachment on Edit requires unused NEW Feedback, rechecked
  under existing Feedback/Project publication gates. Omitted ID preserves all provenance.
- Metadata `reference_code` stays API-compatible and descriptive; it never produces
  a source citation or a false highlight. UI displays a legacy code without editing it.

## File attachment vs content extraction

`POST /projects/{project_id}/documents` remains multipart PDF. A dedicated bounded
subprocess validates PDF container/header/page count/password/active-content/size;
it does not extract feedback text, run OCR or create candidates. Scan/text PDFs can
both be attached. Spawn the validator through `python -m` subprocess, independent of
the web launcher's multiprocessing bootstrap. Retain byte/hash/quota/TTL/private download
guards. Invalid files leave no staged document or Feedback.

The existing Import Preview endpoint still performs extraction/OCR and saves original
anchors/snapshots unchanged. Requirement citations continue to use uploaded documents.

## UI and Manual policy

One compact Vietnamese picker at the old Feedback reference field: optional PDF upload
or same-Project selection, selected name/MIME/status, authenticated view/download and
clear unsaved selection. Clear does not delete a retained document. Unused staging keeps
the existing expiry policy. Disable submit during upload; failed upload requires retry
or explicitly removing the selection before saving without a file.

Saved source is read-only in Edit. If missing and eligible, allow explicit first
attachment; if already consumed, explain why source attachment is read-only. Content
edits never substitute live content for an original quote. Requirement Create receives
the same compact picker with Vietnamese labels; attachment is not evidence that the
file's content supports the Requirement.

Runtime audit: 5184/18010 is Phase2 SQLite, not Source Documents PostgreSQL. Backend
18009 is not listening during this audit; frontend 5183 exists but its DB identity
cannot be confirmed without its backend. Do not restart any Manual service or touch
their DBs. Phase2 upload error is confirmed in its log: the temporary startup launcher
unconditionally calls serve() during multiprocessing __mp_main__ import, causing port
18010 EADDRINUSE -> child EOF -> misleading EXTRACTION_LIMIT. Guard launcher main;
test that import under __mp_main__ never launches a server.

Regression uses disposable SQLite/mock and real bounded local parser subprocesses only.
No Manual API writes, migration, seed, AI provider calls, commits or deployment.
