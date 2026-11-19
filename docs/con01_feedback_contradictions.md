# CON-01 — Potentially contradictory Feedback

Chính sách thống nhất và các giới hạn nhiều cặp: [CON-04 – Feedback contradiction policy](con04_feedback_contradiction_policy.md). Tài liệu này giữ nguyên kết quả triển khai/kiểm chứng của mốc tương ứng.

## Audit and scope

Existing Feedback has current content, NEW/ANALYZED/ARCHIVED status, optional context
and user_segment, plus saved import/public/manual provenance. IMP-01–04 implement
import history/Undo/origin/date and source filters. None is a Feedback-pair conflict
decision model. Existing ProjectService.get enforces project membership for VIEWER
and above; the new read uses this same authorization before querying Feedback.

Gap 2's `need_matching/semantics.py` implements accent/Unicode normalization and a
bounded grounded concept vocabulary. Its scoring VETO prevents a Feedback-to-Need
match; a different action/context is **not** proof that two Feedback contradict.
CON-01 reuses only its public `normalize` and `extract_frame` functions unchanged.

Gap 1 `analysis/validation_evidence.py` retrieves requirement evidence and AI verifies
SUPPORTS/CONTRADICTS/IRRELEVANT per validation run. Those relations and snapshots are
not Feedback-pair warnings and are neither read as a conflict verdict nor modified.
No AnalysisRun, provider call, matching proposal, FeedbackNeedLink, review event or
validation evidence is created by CON-01. No import/Undo dependency is introduced.

## Detector: feedback_opposition_vi_en_v1

Read-only, on demand; considers **all non-archived Feedback in the authorized Project**,
including NEW and ANALYZED, irrespective of inbox filters, origin, or grouping links.
ARCHIVED items and Feedback removed by an eligible Import Undo are excluded.

1. Preserve original content in response. Normalize a separate copy using the existing
   Gap 2 NFKC/casefold/accent-folded token normalization, including Vietnamese `đ`.
2. Recognize a bounded directive prefix, e.g. `cho phép` versus `không cho phép`/`cấm`,
   `tôi muốn`/`tôi không muốn`, `allow`/`do not allow`. Strip optional directive/subject
   wrappers, then extract the grounded frame. Primary action must start the request.
3. Abstain on question/quotation/compound-sentence markers, conditional/alternative
   clauses, inability (`không thể`, `cannot`), unknown/unparsed terms or negation, or
   anything other than one recognized action and one recognized object.
4. Require identical object, action family, recognized goals and contexts. Require
   identical normalized Feedback.context and user_segment, including missing versus
   supplied values. Treat `enable`/`disable` (`bật`/`tắt`) as opposite stances in one
   toggle action family. Different actions such as create/delete or login/unlink do
   **not** automatically indicate a conflict.
5. Emit only opposite stances within an otherwise identical recognized scope.
   There is **no similarity threshold, AI confidence, matching or probability score**.
6. Canonical pair identity is (smaller UUID, larger UUID), ordered by both UUIDs ASC;
   no reverse duplicates, random sampling or arbitrary candidate limit.

Groups are built once per read; count is the sum of positive × negative group sizes.
Pagination yields only the selected pair page instead of storing the complete
quadratic pair result. All source rows are read for completeness; very large projects
and large/deep pair pages need separate performance evaluation. No broad semantic
coverage or calibrated precision/recall is claimed from the synthetic tests.

## Additive API (no migration)

`GET /api/v1/projects/{project_id}/feedback/potential-contradictions`

- Auth required; VIEWER/EDITOR/OWNER read. Nonmember project returns 404; invalid UUID
  or page/page_size returns 422. Page >= 1, page_size 1–100 (default 20).
- Standard `data` array and `meta {page,page_size,total}`.
- Each row: `feedback_a`, `feedback_b` (id/content/status), `reason_code`
  (OPPOSITE_REQUEST / ENABLE_DISABLE), `assessment=HEURISTIC_NEEDS_BA_REVIEW`,
  `evidence_a`, `evidence_b` with normalized content, grounded object/action/context/
  goal concepts, action/directive quotes, polarity, source context and segment.
- Metadata: `algorithm_version`, `scope=NON_ARCHIVED_PROJECT_FEEDBACK`,
  `scanned_feedback_count`, `recognized_feedback_count`.
- Content is **current Feedback content**, not an AI validation evidence snapshot.
  Identical database state yields identical order/results. An edit/archive/Undo may
  change the next result/page; there is no persistent warning/BA decision history.
- No resolve/update/delete endpoint. No secrets or public submission keys returned.

## UI

Feedback inbox → **Feedback có khả năng mâu thuẫn** opens a read-only modal.
Both Feedback are side by side on desktop and stacked on mobile. Each card shows
the original content, localized status, localized reason, **Cần BA xem xét**, expandable
grounded evidence, and an action opening the existing authorized Feedback Detail.
No keep/discard/confirm/resolve controls or automatic business state changes.

VI/EN use the existing translation layer. Empty state explicitly says that no warning
is not proof of consistency. Loading/error/retry, server-driven pagination, refresh,
page clamping after concurrent changes, and request-generation guards prevent stale
project/page responses. Raw SQL/network error messages are not displayed.

## Limitations

- Deliberately bounded rules, not a general natural-language contradiction model.
- Complex conditions, multi-clause text, unknown functions/paraphrases, differing goals,
  context or audience fields can suppress a real contradiction. Identical missing
  contexts do not establish that the real-world context is identical.
- Accent folding and vocabulary abstraction can conflate meanings; even emitted
  warnings require BA review. No heuristic output is a BA-confirmed conclusion.
- Recomputed current-state reads, not persisted conflict history; edit/archive can
  change warnings. Historical validation snapshots remain unchanged.
- PostgreSQL verification subsequently passed 286 tests; see the
  [PostgreSQL report](con01_postgres_verification.md). Real Browser E2E has not been
  executed for this feature. No live AI call is needed or made.

## Manual E2E (user-managed TEST only)

Use a TEST backend loaded with this code; existing Manual backend/frontend processes
were not restarted or operated by this task. No migration is necessary. Do not reset
existing databases or reuse a Manual database for automated cleanup.

1. In a test Project, record A `Cho phép đăng nhập bằng Google.` and B
   `Không cho phép đăng nhập bằng Google.` with identical/empty context and audience.
2. Open warnings: exactly one pair A/B, original content and translated statuses,
   opposite-request reason, expandable normalized/action/negation evidence, BA label.
3. Add C `Tôi muốn đăng nhập bằng tài khoản Google.`: C is compatible with A; only
   their opposite pairs with B are suspected. No A–C warning, no B–A duplicate.
4. Add `Không cho phép đăng nhập Facebook.` and `Không cho phép xóa liên kết Google.`:
   neither is paired with A by shared keywords alone.
5. Add `Bật thông báo.` / `Tắt thông báo.`: a separate toggle warning.
6. Check context separation: opposing requests on web/mobile or different saved
   context/audience should not be combined. Questions/inability/unknown terms may be
   skipped; empty state must not claim there are no contradictions.
7. Open both Feedback details; check origin and existing Import/Matching actions.
   Looking at a warning must not change status or create analysis/review events.
8. Refresh after a deliberate TEST edit/archive or eligible Undo via existing controls;
   warnings follow current content. Prior validation evidence stays its own snapshot.
9. VIEWER can read warnings/details but cannot edit Feedback or resolve anything here.
   Another Project's nonmember cannot GET this endpoint. Check pagination, retry after
   backend unavailability, close, project switch and mobile stacked layout.

## Files in this change

- backend/app/modules/feedback/contradictions.py (rules, DTOs, read service)
- backend/app/modules/feedback/router.py (read route before dynamic feedback routes)
- backend/tests/unit/test_contradiction_rules.py
- backend/tests/api/test_feedback_contradictions.py
- frontend/src/types/feedbackContradictions.ts
- frontend/src/services/feedback.ts
- frontend/src/app/components/FeedbackContradictions.tsx
- frontend/src/app/components/FeedbackManagement.tsx
- frontend/src/app/i18n/contradictionTranslations.ts
- frontend/src/app/i18n/translations.ts
- frontend/tests/appRouting.test.ts
- docs/con01_feedback_contradictions.md
- docs/SYSTEM_DESIGN.md

Repository already has unrelated pending changes from previous tasks; they are
preserved. Test coverage output updates backend/.coverage as a generated artifact.

## Initial offline verification (2026-11-17)

| Check | Actual result |
|---|---|
| New CON-01 unit/API cases | 40 PASS (34 rule cases, 6 API cases) |
| Full backend SQLite/stub | 434 PASS, 62 SKIPPED, 0 FAIL |
| Branch coverage | 92.72% (required >= 90%) |
| Full frontend mock/jsdom | 161 PASS, 0 SKIPPED, 0 FAIL |
| New CON-01 frontend cases | 10 PASS |
| Frontend typecheck / production build | PASS / PASS |
| Ruff app/tests/alembic / git diff --check | PASS / PASS |
| New untracked files whitespace check | PASS |
| PostgreSQL / Browser E2E for CON-01 | Not run |

Tests explicitly override DATABASE_URL to SQLite, unset PostgreSQL test/cleanup
environment variables and use LLM_PROVIDER=stub. No protected PostgreSQL connection,
Docker command, migration or Manual backend/frontend restart was performed.

Subsequent PostgreSQL verification used a new isolated cluster and existing migration
0014, with 286 PASS / 0 FAIL / 0 SKIPPED. It added five direct API example cases and
one disposable-target guard case; it did not change the detector. See
[CON-01 PostgreSQL verification](con01_postgres_verification.md) for identity and results.
