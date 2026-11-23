# Manual E2E Tests 1–12 — IMP / CON / FILE fixes

2026-11-19. Code and automated verification only. No Manual service restart, Manual
migration, business-data mutation, real AI call or deployment.

## A1 — Exclusion visibility: confirmed cause and retained fix

The prior READ ONLY investigation found a live exclusion and an unfiltered backend
projection total of 1. The UI kept the Excluded tab mounted but did not invalidate its
initial empty response after BA review or tab reactivation. The existing `active` /
`refreshKey` fix is retained and covered by regression. Backend list queries begin with
`FeedbackExclusion.event_id`, not the latest decision of any pair.

Rechecked during this task in an explicitly READ ONLY transaction after pinning container,
volume, cluster, DB and revision: `reqforge_imp_con_file_manual_test`, loopback 55445,
cluster `7709540928285773858`, revision `20261118_0016`. Project FINAL:IMPORT now has two
active exclusions (data entered by the user during Manual tests):

- `806a9b6e-f6a5-40d7-8754-16a9b502179e`, event `504ae59e-6eb7-436e-b813-7ef801bfbbff`,
  KEEP_B_EXCLUDE_A, case RESOLVED revision 1.
- `8b741cfe-abba-4e5b-a6ca-670332c0d0cd`, event `2db3ac32-84dd-4de3-b768-d7e34cb746e0`,
  KEEP_A_EXCLUDE_B, case RESOLVED revision 2.

No repair/update SQL was issued. In the previously examined case, clarification was
sequence 1 and KEEP was sequence 2; DESC history displays KEEP first. Same RESOLVED case
still rejects clarification with 409. Clarification on another eligible pair never
restores an existing exclusion. All these cases have regression coverage.

## A2 / B1 — Warning, counts and stable priority

- Inbox has a red, explicitly heuristic warning and View contradictions button.
- Contradictions tab badge shows pending/clarification pair count. A 150-ms debounce
  coalesces data changes; no polling, provider call or request loop.
- Create/import/edit/BA review changes trigger refresh. Retained list revalidates when
  activated and after parent data changes; old-project/delayed responses are discarded.
- Additive API fields: `pending_pair_count`, `ordering=PENDING_THEN_RESOLVED_UUID`.
- Backend partitions pending/clarification before RESOLVED **before pagination**; UUID
  ascending orders each partition. It uses grouped indexes and the finite resolved-case
  set, not a materialized N² pair list. Out-of-range/huge pages safely return empty.
- Resolved cards are neutral; clarification remains highlighted. Details/history remain
  available. KEEP is disabled when current pair state already contains an exclusion;
  backend remains authoritative and handles races.

Old running backends may lack the count field: if the complete result fits the returned
page the UI can count exact pending rows; otherwise it shows an alert icon and a clearly
labelled total suspected-pair count, not a fabricated global pending count. Global priority
ordering requires a backend process that has loaded the new code.

## A3 — Structured dependency errors

Existing error code remains `CONFLICT_REVIEW_CONFLICT` with reason/current state. For
`not_new`, dependency/history failures and already-excluded records, backend now supplies
`feedback_id` and `feedback_status`. No message-string parsing is used.

| Reason group | UI behavior |
|---|---|
| not_new / analysis_history / dependent_data / historical_reference / unverifiable_history / active_analysis / already_excluded | Explain Option A restriction, identify blocked Feedback when available, show actual content/ID and suggest Needs clarification |
| stale / not_current / busy | Explain stale/concurrent/resolved state, refetch without automatically retrying POST |
| 403 / 404 / 422 / network | Existing localized handling; retain recoverable note/draft |

For old backend responses, existing `current.feedback` plus the selected resolution
identify the subject; an already-excluded row is selected from the structured state.
No authorization, transaction, locking or review lifecycle was weakened.

## B2 / B3 — Focused UX changes

- Shared button styles for primary, secondary, danger and destructive actions; consistent
  sizing, radius, hover, disabled and keyboard focus states.
- BA/Undo confirmations align Cancel left, Confirm right at the lower right; Cancel gets
  initial focus, Tab stays inside, Escape cancels. Undo has the same accessible confirmation
  component; busy state still blocks cancellation/resubmit.
- Batch detail groups Back / Reload detail / Undo in its action row. List refresh and list
  filters are hidden while batch detail is open; Undo is not detached below metadata.
- Date/filename/source/status filters use bounded grid widths, shrinkable inputs/selects,
  filename truncation with title, short helper text and expandable policy information.
- Collection channel (including localized Other/Khác) is distinct from Imported file
  provenance. Stored `Feedback.source` values and API source filters are not rewritten.
- Four workspace tabs, deep links, Back/Forward, Preview workflow and role guards remain.

No original UX-01–UX-21 catalogue was found in repository Markdown or supplied in the task.
This report maps changes to A1–C above instead of inventing a correspondence to those IDs.

## C — PDF extraction v2 and warnings

Algorithm label: `feedback_document_v2`; no LLM, OCR or external document service.

- Numbered/bullet single-column candidates retain wrapped continuation lines and page/line
  positions. Simple tables still require a recognizable content header and consistent cells.
- Layout text alone cannot prove multi-column reading order. Wide-gap pages retain text for
  inspection but all their candidates default to unchecked. No invented column reconstruction.
- Unnumbered paragraphs may be headings/narrative: default unchecked. Possible heading
  warnings stay on the affected candidate; no text is silently deleted.
- General PDF boundary/reading-order warnings appear once at Preview top. Page-specific
  column warnings explain why that page is unchecked; duplicate general column warnings
  are suppressed when page warnings exist. Old-parser repeated row warnings are also lifted
  once to the top, preserving compatible UI behavior.
- CSV/XLSX/DOCX extraction behavior, limits, confirmation validation, origin and Undo remain.

Actual sample-file offline results:

| File | v1 candidates / default selected | v2 candidates / default selected |
|---|---:|---:|
| 23_text_multi_page_vi.pdf | 4 / 4 | **4 / 4** |
| 24_ambiguous_columns_vi.pdf | 2 / 1 | **2 / 0** |

File 23 remains pages [1,1,2,2], including continuation text. File 24 stays uncertain;
this is a safer selection policy, **not evidence of correct complex-column parsing**.
[Machine-readable offline report](manual_e2e/imp_con_file/tests12_pdf_readiness.json).

### Existing server / spawned parser compatibility

A running server can spawn the current on-disk parser module without reloading its own
imports. New parents pass their extraction version explicitly to the child. A missing
marker means a legacy v1 parent, for which the child preserves v1 parsing/selection/warnings
and reports v1. Thus the old Manual server does not silently stamp v2 results as v1.
Actual spawned-process tests cover both paths. Existing snapshots are never reprocessed.

Newly loaded servers use v2. Version-labelled preview tokens are not silently restamped;
finish/cancel old previews before an approved backend restart and create a new preview
for v2. No restart was performed here. Do not expect new backend ordering/error fields/
PDF policy to be live on the still-running old Manual backend yet.

## Files in scope

Backend runtime:
- `backend/app/modules/feedback/contradictions.py`
- `backend/app/modules/feedback/conflict_reviews.py`
- `backend/app/modules/feedback/file_extraction.py`

Frontend:
- `FeedbackManagement.tsx`, `FeedbackContradictions.tsx`, `ConflictReviewPanel.tsx`,
  `ExcludedFeedback.tsx`, `FeedbackConfirmation.tsx`, `FeedbackImportPreview.tsx`,
  `FeedbackImportHistory.tsx`, `FeedbackImportBatchDetail.tsx`, `ImportBatchFilter.tsx`.
- New `frontend/src/app/components/feedbackActions.ts` and
  `frontend/src/app/hooks/useContradictionWarning.ts`.
- `conflictReviewTranslations.ts`, `feedbackWorkspaceTranslations.ts`,
  `fileImportTranslations.ts`, `frontend/src/types/feedbackContradictions.ts`.

Tests/infrastructure:
- `backend/tests/unit/test_contradiction_rules.py`, `test_document_extraction.py`.
- `backend/tests/api/test_feedback_contradictions.py`, `test_conflict_review.py`.
- Existing CON-03 tests in `test_excluded_feedback.py` retained from the previous fix.
- `backend/tests/postgres_safety.py`, `tests/unit/test_postgres_test_safety.py`,
  `tests/integration/test_validation_locking_postgres.py`, `test_document_import_postgres.py`
  add the explicit new disposable target without allowing Manual cleanup.
- `frontend/tests/appRouting.test.ts`, this document and the PDF JSON report.

No schema changes, no migration file and no changes to already-applied migrations.
Pre-existing .DS_Store and unrelated worktree changes were not reset or cleaned.

## Verification and safety

Fresh isolated PostgreSQL container `reqforge-tests12-pgverify`, loopback **55447**,
database `reqforge_tests12_api_test`, role `tests12_test`, cluster `7709717592842551331`,
container ID `f0ca624da81e3e271dbd98a70b864452e424b18a0b0920dec513caf61d1ac103`.
PostgreSQL 16, tmpfs only, no volume mounts. Name/port absence, fixed container identity,
actual current_database, revision and schema verified before migrations/tests/cleanup.
Only this new database was migrated to unchanged 0016. Container is retained.

Final results are appended below after all suites finish. PostgreSQL full logs/JUnit/
per-test durable JSONL are in `/tmp/reqforge-tests12-artifacts/`. All tests use stub/mock AI.

## Manual recheck after user approval to load backend changes

Frontend 5177 may have HMR updates; no Browser E2E was performed. Do not reset data or rerun
KEEP just to make the old exclusion visible.

1. On current data, open FINAL:IMPORT → Excluded, clear filters, refresh, switch tabs and
   return. The two actual exclusion IDs above must remain accessible with original decisions.
2. After an **explicitly approved** backend restart (no migration required), add/import a
   fresh independent test pair. Inbox warning/badge must update without browser reload.
3. Verify global server paging: Pending/Clarification before Resolved, stable across pages;
   resolved neutral, clarification highlighted, history readable, no KEEP on existing exclusion.
4. Attempt exclusion on already analyzed feedback: dependency error names that Feedback and
   suggests clarification. Separately submit an old revision from another reviewer: stale
   error/refetch, one successful decision, no automatic POST retry and no lost note.
5. History/Batch: check grouped actions, Undo confirmation, original source/metadata and all
   date/source/file/status filters on desktop/mobile, long filenames and narrow viewports.
6. New preview of PDF 23: 4 selected, readable Vietnamese, no repeated per-row general warning.
   PDF 24: 2 unchecked; inspect original before choosing/editing any candidate. Do not count
   this as solved reading order for arbitrary PDFs. CSV/XLSX/DOCX, cancel/edit/drop/confirm
   and source snapshots remain correct. Old snapshots/batches are not updated to v2.
7. Check Viewer read-only and cross-Project access, History, Undo and existing decisions.
   Record PASS/FAIL/SKIP and Network responses without copying auth/preview tokens.

No writes, cleanup, reset or migration against Manual 55445, production 5432 or older TEST
databases. No restart of 5177/18003 or other Manual services, no Docker volume changes to
protected environments, no real AI, commit/push/deploy.

## Final automated results

| Check | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Backend full SQLite/stub | 543 | 0 | 72 |
| Focused CON/FILE/parser regression before final compatibility addition | 138 | 0 | 0 |
| Final parser + preview API incl. actual old/new spawned processes | 47 | 0 | 0 |
| Frontend mock/JSDOM regression | 231 | 0 | 0 |
| PostgreSQL API (new 55447) | 286 | 0 | 1 |
| PostgreSQL concurrency/integration | 69 | 0 | 0 |
| PostgreSQL append-only integrity | 3 | 0 | 0 |

Coverage **92.05%**. Typecheck, production build, Ruff and `git diff --check`: PASS.
72 SQLite skips are PostgreSQL-only tests. PostgreSQL API intentionally skips SQLite-only
corruption injection: its UPDATE of historical events is correctly forbidden on PostgreSQL.
The full concurrency suite includes worker recovery/fencing, input reservations, human
review locks, import undo/confirmation, matching and validation snapshot/currency regression.

Final logs: `/tmp/tests12-backend-final.log`, `/tmp/tests12-frontend-complete.log`,
`/tmp/tests12-build-complete.log`, `/tmp/tests12-pg-api-final.log`,
`/tmp/tests12-pg-concurrency-final.log`, `/tmp/tests12-pg-integrity-final.log`.
No Browser E2E is claimed by these results. No Manual data migration/backfill occurred.
