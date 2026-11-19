# Gap 2C — Matching Review UI

> Cập nhật UX 10/11/2026: proposal detail nay mở bằng drawer/dialog, form BA đặt trước phân tích và bộ chọn Need dùng danh sách radio với hai nhóm trạng thái. Xem [Matching Review UX](gap2_matching_review_ux.md) cho audit, contract eligibility và checklist kiểm thử lại.


## Scope and entry points

Frontend-only integration of the existing Gap 2B API. No scoring, thresholds,
worker fencing, authorization or lifecycle changes. No migration or dependency.

- `/projects/:projectId/matching-review`: pending queue by default.
- `/projects/:projectId/matching-review/:proposalId`: independently fetched detail.
- Query parameters: `status=PENDING_REVIEW|APPLIED|NO_NEED|ALL`, `page`,
  `analysis_run_id`, `feedback_id`. Page size is 20; order comes from the API.
- Entry points: sidebar, Feedback header/detail, analysis completion and Analysis
  run history, User Needs header. Invalid route UUIDs use existing route errors.
- Authentication, project membership checks and lazy/error boundaries are reused.

## Contract used

All endpoints are under `/api/v1/projects/{project_id}/matching-proposals`:

| Method/path | Request | Response |
| --- | --- | --- |
| GET `/` | `page`, `page_size`, optional `status`, `analysis_run_id`, `feedback_id` | `{data: MatchingProposalResponse[], meta: {page, page_size, total}}` |
| GET `/{proposal_id}` | — | `{data: MatchingProposalResponse}` |
| POST `/{proposal_id}/resolve` | Payload below | `{data: MatchingProposalResponse}` |

The actual status values are PENDING_REVIEW/APPLIED/NO_NEED, displayed through VI/EN
translations. There is no fabricated RESOLVED enum. Resolved proposals show their
recorded resolution, final Need link, note, reviewer ID and time.

Payloads (mutually exclusive fields):

```json
{"resolution":"LINK_EXISTING","need_id":"<uuid>","review_note":null}
{"resolution":"CREATE_NEW","title":"<title>","description":"<description>","review_note":null}
{"resolution":"NO_NEED","review_note":"<nonblank note>"}
```

The Need selector reuses server-side Need search/status filters and pagination,
with Candidate/Confirmed choices only. It fetches the selected Need independently,
including when the Need is outside the visible page. Backend rechecks remain
necessary: a displayed choice can become invalid or fail a hard veto before POST.

## Explanation and human decision

The detail displays immutable `matching_snapshot`: source Feedback, AI-proposed
content, backend decision/reason, LLM and backend proposed IDs, candidate ranking,
object/action/goal/context/lexical components, vetoes, uncertainty and query quotes.
Policy details expose exact stored thresholds, version, algorithm and reporting
limit. Thresholds are explicitly experimental, not calibrated on real BA labels.

Matching score is formatted from the backend value only, e.g. 0.7857143 → 78.6%
(EN); it is not a probability or AI confidence. AI confidence is separately labelled
and uses existing confidence display helpers. Missing historical scores/confidence
remain N/A. Candidate names come from snapshot text; live Need content is not
substituted for the analysis snapshot. Need links open the existing detail route.

Only editors/owners of active projects see the resolution form. A nonblank note
is required for NO_NEED; LINK_EXISTING/CREATE_NEW accept omitted/null/blank notes
and store null after normalization. Users inspect a confirmation dialog, then explicitly save. CREATE_NEW
title/description are editable and remain a Candidate; matching resolution never
calls Need Confirm/Reject, Requirement Approve or ReviewDecisionEvent endpoints.

After save: reload proposal, queue, Feedback, Needs and Analysis history. On 409 or
an uncertain network result, read back the current proposal before allowing retry;
if that read fails, resolution stays blocked until a successful refresh. Final
states have no form. 403 removes write controls; 404 is localized unavailable.
Submission refs and disabled controls prevent duplicate in-tab writes; backend
locking/single-resolution guards protect concurrent tabs and members.

Feedback ANALYZED means AI processing completed, not that all grouping decisions
are finished. Completion counts come from persisted `matching_summary`; pending
proposals have exact-ID links. Historical runs without a summary show unavailable
counts rather than `candidate_needs.length`. Run completion snapshots are not live
counters after later BA resolution; the queue is authoritative for current state.

## Automated verification

Run from `frontend/`: `npm test`, `npm run typecheck`, `npm run build`.
There is no lint script. React/router/API-client tests use jsdom and mocked HTTP at
`http://reqforge.test`; no backend, database or provider is contacted. Coverage
includes three resolution payloads, explicit confirmation, read-only permissions,
409 reconciliation, lost network responses, repeat-submit prevention, loading/
error/retry, paging/filter/deep links, snapshots, legacy N/A, summary counts and
existing Gap 1/Gap 5/routing regression. This is not real-browser/backend E2E proof.

Verification on 2026-11-09: **60 tests PASS, 0 FAIL, 0 SKIPPED**, typecheck PASS,
production build PASS and `git diff --check` PASS. Matching Review is a lazy chunk
of 24.52 kB (6.72 kB gzip); the largest JS chunk is 375.63 kB. No backend tests,
PostgreSQL tests, migration or real-provider call were run for this frontend-only
milestone. jsdom emits the existing zero-size chart warnings; these are not browser
layout verification. No frontend lint command is configured.

## Files changed in Gap 2C

The backend Gap 2A/2B files already present in the worktree were not changed by
this frontend milestone.

```text
frontend/src/app/App.tsx
frontend/src/app/routePages.ts
frontend/src/app/components/Analysis.tsx
frontend/src/app/components/FeedbackManagement.tsx
frontend/src/app/components/Sidebar.tsx
frontend/src/app/components/TopBar.tsx
frontend/src/app/components/UserNeeds.tsx
frontend/src/app/components/MatchingReview.tsx                 (new)
frontend/src/app/components/MatchingProposalDetail.tsx         (new)
frontend/src/app/components/MatchingResolutionForm.tsx         (new)
frontend/src/app/i18n/translations.ts
frontend/src/app/i18n/matchingTranslations.ts                 (new)
frontend/src/services/matching.ts                            (new)
frontend/src/types/matching.ts                               (new)
frontend/src/utils/matching.ts                               (new)
frontend/src/utils/routing.ts
frontend/tests/appRouting.test.ts
frontend/tests/routing.test.ts
frontend/tests/matching.test.ts                              (new)
frontend/tests/matchingFixtures.ts                           (new)
docs/SYSTEM_DESIGN.md
docs/frontend_routing.md
docs/gap2c_matching_review.md                                (new)
```

## Manual E2E checklist — not executed by this change

Proposed isolated environment: a new **preserved manual** database named
`reqforge_gap2c_manual_test` in the PostgreSQL TEST container on **127.0.0.1:55432**.
Do not reuse disposable API/integrity databases or old Manual TEST on 55433. Do not
put the proposed manual database in cleanup allowlists or set the API cleanup
confirmation flag for it. It has not been provisioned/migrated by Gap 2C.

Before provisioning/use, independently verify the TEST container, mounts, port,
SQLAlchemy target `current_database()`, and absence of the requested new database.
Use an approved manual-only configuration and verify revision `20261109_0012`
after a separately authorized TEST migration. The frontend TEST API origin must
point to that isolated backend; it must never use production `reqforge:5432`.

1. With stub/mock AI, create controlled data for MATCH, veto, near-tie and LLM/
   backend disagreement. Confirm score/ranking/reasons against the run snapshot.
   Do not change thresholds to force an outcome. Synthetic fixtures are not BA
   evaluation data or evidence of real-provider determinism.
2. Complete Feedback Analysis: compare `matching_summary` with persisted proposals
   and links. Pending Feedback remains ANALYZED and nonselectable for reanalysis.
3. Open a pending proposal directly, refresh, Back/Forward, open another tab and
   switch projects. Check detail, breadcrumb, source filters and correct Need link.
4. LINK_EXISTING: choose eligible Candidate/Confirmed Need (including another page),
   add note and confirm. Expect one link and final resolution; Need status unchanged.
5. CREATE_NEW: edit title/description and save. Candidate appears in User Needs and
   source evidence is visible. No automatic Confirm/Reject or fake history event.
6. NO_NEED: explicitly close the proposal. No new Need/link; Feedback stays analyzed.
7. Viewer can read but not resolve; verify server 403 with a direct write as well.
   Check project isolation with another member lacking access.
8. Two BA tabs resolve the same proposal: one succeeds, other shows 409 then final
   state. Refresh/retry must not produce duplicate artifacts.
9. Drop the resolve response after server commit: refresh reveals final state.
   Also fail the reconciliation read: form stays blocked until a successful read.
10. Check confidence null → N/A, matching score independent from confidence, exact
    source run, snapshots, later Need Confirm/Reject and Gap 5 Review History.
11. Regression: independent Validation evidence/snapshots, Requirement generation,
    Approve/Reject/Reopen, Review Statistics, Reports and navigation remain valid.
12. Inspect VI/EN and narrow/tablet/desktop layouts, long feedback text, keyboard
    navigation/confirmation focus and cold-route/chunk loading failure.

Only after approving a separate real-provider test should the same paths be tried
with paid AI. No real provider, manual database setup or deployment is performed
by the automated frontend verification.


Review-note policy and verification: [conditional note contract](gap2_matching_review_note_policy.md). Historical resolved notes are never rewritten.
