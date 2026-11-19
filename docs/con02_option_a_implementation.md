# CON-02 — Safe BA Contradiction Review, Option A

Chính sách thống nhất và các giới hạn nhiều cặp: [CON-04 – Feedback contradiction policy](con04_feedback_contradiction_policy.md). Tài liệu này giữ nguyên kết quả triển khai/kiểm chứng của mốc tương ứng.

Final PostgreSQL re-verification completed on 2026-11-18: **310 PASS, 0 FAIL, 0 SKIPPED**.
See [CON-02A final verification](con02a_final_postgres_verification.md) for the fresh
container identity, durable reports and limits of the old interrupted log. The original
verification/interruption record below is retained; its BLOCKED status is historical.

Implemented 2026-11-17–18 after explicit approval of Option A. CON-01 detection remains
`feedback_opposition_vi_en_v1`; no AI prompts/provider/model/thresholds were changed.
CON-03, restoration and Option B downstream invalidation are outside this change.

## Policy and invariants

- KEEP_A_EXCLUDE_B / KEEP_B_EXCLUDE_A require a nonblank, trimmed reason. A/B use
  canonical ascending Feedback UUIDs, as labelled in the review panel.
- Only the **excluded** Feedback must be NEW and provably unused. NEW alone is not
  proof. The retained side is never automatically confirmed or restored.
- A separate exclusion row preserves Feedback content, origin, timestamps and status.
  Excluded NEW is not ARCHIVED, noise, rejected Need or a deleted Feedback.
- NEEDS_CLARIFICATION creates a decision event but excludes neither side and does not
  suspend AI processing. A later explicit decision uses the next revision, preserving
  prior events. A duplicate request with the old token returns 409.
- No auto Reject/Reopen/Approve, no FeedbackNeedLink deletion, no rewriting AnalysisRun,
  validation evidence, Requirement versions, Gap 5 events or saved baseline JSON.
- Only EDITOR/OWNER in an active Project can decide. VIEWER reads; nonmembers cannot
  enumerate a Project/case. An already excluded Feedback cannot be kept/restored by a
  second pair. An already resolved case is not resolved again.

Option A's important invariant: a legitimately excluded Feedback has no existing
business/AI consumers. Therefore there is no pre-existing linked Need, derived
Requirement or validation result to invalidate. Existing AUD-001 fingerprint/version
binding and Gap 5 provenance rules stay intact. Filtering a Need's title alone would
not solve Option B; Option B is not claimed here.

## Proof of non-use

The review service reuses IMP-01's fail-closed history/dependency scanner with a stricter
CON-02 manifest check:

1. Reject any PENDING/RUNNING AnalysisRun in the Project, regardless of selected IDs.
2. Scan all run statuses, including FAILED: input snapshot, output and error references.
3. Reject incomplete/unsupported manifests. CON-02 additionally verifies actual UUID
   entries, not just a list-shaped value. Validation grouping/candidate lists and
   Generation's nested Feedback manifest are checked when present.
4. Inspect all ORM-table foreign keys referencing Feedback (including similarity,
   matching proposals, Need links and validation evidence); reject any consumer.
5. Scan project/Requirement-scoped JSON and text snapshots/artifacts for Feedback UUIDs.
6. Import membership itself is origin metadata, not proof of consumption. CON-02's own
   cases/events are review records, not AI/Need/validation consumption: they are excluded
   from this **non-use** scan so clarification can be followed by a final decision.
   They still protect Feedback from hard-delete/Undo using FKs and explicit delete guard.

Unverifiable legacy data blocks exclusion rather than guessing. This is intentionally
conservative: unrelated active work or an incomplete legacy run may block an otherwise
unused Feedback. Clarification remains available when row locks allow it. No cleanup,
history erasure or fabricated provenance is offered to bypass the check.

## Atomicity and race safety

One transaction performs authorization recheck, full Project NOWAIT gate, both Feedback
row locks in UUID order with NOWAIT, exact snapshot/revision comparison, dependency
proof, event/exclusion inserts, case projection update and one commit. No network/AI
call occurs in this transaction. Exceptions roll back all new records.

NOWAIT avoids introducing a blocking Project→Feedback cycle against existing Matching's
Feedback→Project order. Busy is 409, not a delayed second contradictory decision.
Responses carry the latest committed review state when available; an uncommitted first
review is not falsely reported as committed. The UI refetches and never retries POST.

Existing enqueue gates and Project FK inserts cannot cross the full Project gate.
A run already PENDING/RUNNING is detected. Claim/recovery only move active runs between
PENDING/RUNNING (or to terminal status); terminal runs are not reclaimed for execution.
Retry via a new request creates a new run behind the same gate. Feedback Analysis holds
input row locks and rechecks exclusion after acquiring them. Normal publication still
uses AUD-004 fencing and the same transaction; no lease/attempt semantics were changed.

Validation running before review prevents exclusion; validation enqueued after the
decision retrieves only eligible Feedback. Synchronous revision/Generation consume
linked Need evidence: Option A rejects exclusion when such a link/history exists,
and new link creation locks/checks Feedback eligibility. This covers those readers
without inventing an unapproved downstream invalidation policy.

## Live readers and retained history

| Path | Handling |
|---|---|
| Analysis NEW_ONLY | SQL exclusion predicate before selection/limit |
| Analysis SELECTED | Lock/reload then exclusion guard; NEW status check retained |
| Feedback worker | Existing locking seam retained; exclusion guard before AI; locks held through fenced publication |
| Matching capture | Eligible Feedback only in frozen input |
| Automatic Matching | Locked worker inputs and guarded internal create/link; cannot introduce an excluded consumer |
| BA matching resolve | Guarded Feedback lock before resolution and existing status/snapshot/VETO checks |
| Internal create/link Need | Central lock/check, even outside worker callers |
| Existing Need pool | Lifecycle/score unchanged; Option A cannot exclude evidence already used to create those Needs |
| Generation | `_need_data` uses eligible links; CONFIRMED/duplicate guards unchanged |
| Validation grouping | Eligible links only; old links not removed |
| Independent retrieval | SQL excludes exclusions; still independent of grouping, NEW supported, ARCHIVED excluded, same ranking algorithm |
| Revision suggestion / Requirement evidence | Eligible linked Feedback only |
| Need detail/count/trends/search | Current evidence uses eligible Feedback |
| Live report / new baseline | Eligible support IDs/counts; inventory still includes preserved raw Feedback with an additive excluded count |
| Old baseline / AI evidence / Gap 5 / versions | Stored snapshots untouched; old baseline exclusion count is unknown/null, not invented as zero |
| Feedback detail/import detail/origin | Original retained data; exclusion projection is separate from status/origin |
| Active Feedback inbox | SQL excludes excluded Feedback; source/date filters and pagination/count remain database-side |
| UI Analysis selection / sidebar / dashboard | Excluded Feedback not counted as ready NEW input or selectable for analysis |
| CON-01 | Detection still shows raw contradictory content; case review status/exclusion labels distinguish resolved warnings |
| Similarity | Existing links remain traceability, not eligibility. Output IDs must belong to the eligible analysis snapshot |

Historical Feedback/AI data is not globally hidden using an ORM filter. Historical
validation input comes from its saved snapshot, never a substituted live record.

## Persistence and migration

Migration: `20261117_0015_feedback_conflict_reviews.py`, parent `20261116_0014`.
No old migration was edited; no backfill of decisions or exclusions.

- `feedback_conflict_cases`: canonical pair, Project, unique pair, revision, current
  status and creation time. This is a mutable current projection, not the event log.
- `feedback_conflict_review_events`: unique case/sequence, resolution, actual reviewer,
  database decision time, trimmed note, kept/excluded IDs and immutable JSONB snapshot.
  Snapshot captures both raw Feedback and relevant metadata, verified IMP-03 origin,
  CON-01 reason/evidence, algorithm version and previous revision. Public submission
  keys/tokens/passwords are not captured.
- `feedback_exclusions`: one per Feedback, points to the exact exclusion event and
  Project; no delete/update or restoration business API.
- Composite FKs enforce same Project; Feedback gains unique `(id, project_id)` solely
  to support these references. RESTRICT protects Feedback/Project/reviewer/history.
- CHECKs enforce canonical pair, revisions, resolutions and reason/ID consistency.
  PostgreSQL INSERT trigger validates kept/excluded IDs against the canonical case;
  UPDATE/DELETE triggers protect events and exclusions.
- Hard-delete Feedback with a case is rejected with 409. Import Undo's dependency
  scanner sees the new references and refuses whole-batch deletion atomically.
- Downgrade refuses nonempty case/event/exclusion history. The migration targets the
  deployed PostgreSQL backend; SQLite tests use ORM metadata rather than Alembic DDL.
- These triggers do not establish absolute immutability against privileged TRUNCATE,
  disabled triggers or direct administrative intervention. Runtime-role hardening
  remains a separate concern; automated cleanup is only for the new disposable DB.

## API contract

Prefix: `/api/v1/projects/{project_id}/feedback/contradiction-reviews`.

- GET `/preview?feedback_a_id=...&feedback_b_id=...`: canonical live pair, snapshot token,
  availability, revision/status, case ID and latest event. Read only; no case is created.
- POST `/resolve`: canonical IDs, expected_token, resolution and nullable review_note.
  `extra=forbid`; note required only for KEEP_* and whitespace-only is rejected (422).
- GET prefix: recorded cases, page/page_size, newest case first by creation time/UUID.
- GET `/{case_id}`: immutable event snapshots, sequence DESC, page/page_size.

Standard data/meta wrappers are retained. Current state includes `feedback`, `pair`,
`token`, `pair_available`, `case_id`, `revision`, `status`, `latest_event`. Events expose
reviewer ID rather than inventing a reviewer name. No PUT/PATCH/DELETE history endpoints.

409 reasons include stale snapshot/revision, not-current/resolved pair, already excluded,
not-NEW target, active_analysis, unverifiable_history, analysis_history, dependent_data,
historical_reference and busy transaction. Foreign/missing records are 404, insufficient
write role 403. Revalidation/Analyze is never started by resolving a conflict.

## UI and Manual E2E

Feedback → Feedback có khả năng mâu thuẫn → Xem xét mâu thuẫn. Review displays labelled
A/B content, original detection evidence, policy, three choices, note and confirmation.
Only authorized editors get decision controls. Errors are localized VI/EN; SQL/internal
messages are hidden. 409 preserves draft and refetches, without automatic POST retry.
Saved reviewer/time/note and original snapshots are paginated. The review history list
remains accessible even when edits/archive remove a pair from current detection.

Manual verification has **not** been run for CON-02. Use a separately approved new Manual
DB at 0015; do not point new backend code at an old protected 0014 Manual DB, do not use
the automated API database for user-created Manual data, and do not reset old environments.

1. Register/login Owner, create TEST Project; record opposite Google login Feedback with
   identical/empty context/audience. Do not analyze them first.
2. Review, observe which raw content is A/B; choose keep A/exclude B; blank/whitespace
   reason is blocked. Enter reason, confirm. Both originals remain NEW; only B has the
   separate exclusion label and disappears from active analysis input.
3. Fresh pair/project: reverse selection. Another fresh pair: record clarification,
   verify no exclusion; decide later and verify both events remain with original snapshots.
4. Analyze/validate a pair first (validation may use NEW evidence). KEEP_* must return
   409 with dependency/history reason. Clarification must not rewrite AI history.
5. After successful exclusion, run NEW_ONLY and attempt SELECTED for the excluded ID.
   NEW_ONLY omits it, SELECTED fails; new validation candidates omit it. No automatic
   Need/Requirement/review action should occur from the exclusion itself.
6. Viewer reads pair and recorded history, has no apply controls; direct POST is 403.
7. Two editor sessions on same token: first commits, second gets 409/refetch. Check one
   event/exclusion. Refresh/deep navigation/project switch must not leak another Project.
8. Open original Feedback/import detail. Attempt delete/Undo after review: 409, no data
   loss. Edit retained side and confirm old event snapshots remain original. Archive may
   remove current detection; review history still remains.
9. Check Gap 1 evidence, Gap 2 matching, Gap 5 stats/history and Gap 6 versions/baselines
   in their normal workflows. No new Requirement version or Gap 5 event is created by CON-02.

## Verification

All tests use stub/mock AI. Earlier temporary failures were a migration-head/report-response test
expectation and a worker test hook after moving locking into a helper; those were fixed
without reverting lifecycle, confidence, worker lease or eligibility behavior.

Known full-repository Alembic drift, verified on this fresh TEST only:

- ORM asks to add `uq_user_need_evidence_review` (old evidence-review schema/model).
- ORM asks to remove `ck_requirement_version_json` (0013 adds a PostgreSQL CHECK absent
  from ORM metadata). This constraint was not removed or weakened.

CON-02's tables/constraints/types have no new drift; all three new triggers are enabled.
Full `alembic check` is therefore **not PASS**; this unrelated drift is not repaired here.

| Latest completed verification suites | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Backend SQLite/stub regression | 458 | 0 | 68 |
| PostgreSQL API (17 CON-02 cases included) | 241 | 0 | 0 |
| PostgreSQL concurrency/integration (6 CON-02 cases included) | 65 | 0 | 0 |
| PostgreSQL review integrity | 3 | 0 | 0 |
| **PostgreSQL total** | **309** | **0** | **0** |
| Frontend mock/jsdom (10 CON-02 cases included) | 171 | 0 | 0 |

Coverage **92.78%**; frontend typecheck/production build, Ruff and git diff --check PASS.
The 68 SQLite skips are optional PostgreSQL checks, exercised separately above.
Browser/real-provider E2E has not been run. Existing TestClient deprecation and an IMP-01
serializer warning remain; neither failed the suites or was changed outside scope.

CON-02's six PostgreSQL cases cover two reviewers, rollback/retry,
actual enqueue blocking verified via pg_blocking_pids,
pending AI, running Validation controlled by Events, UPDATE/DELETE SQLSTATE checks and
Feedback preservation via FK RESTRICT. No timing-only sleep assertion substitutes for
lock synchronization. Existing 59 concurrency/integration cases continue to pass.

**Final repeat interrupted (2026-11-18):** after strengthening the two-reviewer test
to submit opposite choices, a further concurrency repeat recorded one `F` near the
end but never produced a traceback/summary. Docker identity inspection then failed
because `/Users/ndmaivy/.docker/run/docker.sock` no longer existed. Further PostgreSQL
verification was stopped. Only this task's stuck runner and pytest child were
terminated; Docker, containers and Manual services were not restarted or stopped.
The exact failed assertion is not established from the partial log. Do not count this
repeat as PASS, or silently replace it with the earlier completed 309-test result.
Current runtime code had already passed the completed suites; the final verification
of the strengthened test suite is **BLOCKED pending Docker recovery**. Resume only
after rechecking the pinned TEST identity/schema/cleanup guard; tmpfs data may not
survive a container restart. Never bypass a changed identity or reset an existing DB.

Disposable identity (created new, not reused):

- Container `reqforge-con02-pgverify`, ID
  `527582ee2a3156a0a975d5e70f109020cb6f28da20e6b09bb7fbe8c6c217b952`.
- PostgreSQL 16.15, loopback **127.0.0.1:55440**, DB `reqforge_con02_api_test`,
  role `con02_test`, cluster identifier `7709160289688809507`.
- No bind/volume mounts; PGDATA uses tmpfs. Existing containers/ports were checked
  for collisions before creation; credentials were generated/passed privately.
- Existing migration chain 0013 → 0014 → new 0015 PASS, legacy synthetic Feedback
  preserved, 24 tables, JSONB/composite FK/unique/CHECK checks and three CON-02 triggers
  verified. Revision/schema/cluster/container identity rechecked after suites.
- Container was retained, not removed. Its final running state could not be verified
  after Docker became unavailable. It is automated disposable TEST, not Manual E2E.

Temporary guarded runner `/tmp/reqforge_con02_pgverify.py`; read-only schema checker
`/tmp/reqforge_con02_schema_check.py`; state `/tmp/reqforge-con02-pgverify-state.json`.
Logs `/tmp/reqforge-con02-pg-api.txt`, `-concurrency.txt`, `-integrity.txt`,
`/tmp/con02-backend-full.log`, `/tmp/con02-frontend.log`. No credential-bearing DSN logged.

No connection, migration or cleanup targeted production 5432, old TEST 55432/55433,
IMP-01–04 ports 55434–55438, CON-01 55439, or any existing user database. No production
or Manual volume was mounted/changed. Manual backend/frontend 18001/5175 were not
restarted. No real AI, commit, push or deploy.

## File manifest for this task

Backend:

- app/db/models/feedback_conflict.py (new), feedback.py, __init__.py
- alembic/versions/20261117_0015_feedback_conflict_reviews.py (new)
- app/modules/feedback/conflict_reviews.py (new), eligibility.py (new), contradictions.py,
  import_batches.py, router.py, schemas.py, service.py, repository.py
- app/modules/analysis/service.py, dispatcher.py, validation_evidence.py,
  need_matching/policy.py, need_matching/service.py
- app/modules/needs/service.py, repository.py, router.py
- app/modules/requirements/router.py
- app/modules/reports/service.py, schemas.py
- tests/api/test_conflict_review.py (new), test_reports_baselines.py
- tests/integration/test_conflict_reviews_postgres.py (new), test_validation_locking_postgres.py
- tests/postgres_safety.py; tests/unit/test_postgres_test_safety.py,
  tests/unit/test_requirement_version_contract.py

Frontend:

- src/types/conflictReview.ts (new), feedback.ts, feedbackContradictions.ts
- src/services/conflictReviews.ts (new)
- src/app/components/ConflictReviewPanel.tsx (new), ConflictCaseHistory.tsx (new),
  FeedbackContradictions.tsx, FeedbackManagement.tsx, Dashboard.tsx, Analysis.tsx
- src/app/App.tsx, data/mockData.ts (FeedbackItem type only; no fake runtime seed)
- src/app/i18n/conflictReviewTranslations.ts (new), translations.ts
- tests/appRouting.test.ts

Documentation: this file, con02_exclusion_safety_design.md, SYSTEM_DESIGN.md,
diagrams/database.dbml. Existing unrelated pending work is preserved. backend/.coverage
is updated as a generated test artifact. No commit, push or deploy.
