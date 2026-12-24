# SYSTEM DESIGN

---

# 1. Khóa phạm vi sản phẩm

## 1.1. Hệ thống

Hệ thống hỗ trợ **phân tích feedback của người dùng để xác định nhu cầu và hình thành bộ yêu cầu phần mềm phục vụ thiết kế UI/UX**.

Luồng nghiệp vụ cốt lõi:

```text
Feedback
   ↓
User Needs
   ↓
Requirements
   ↓
Validation and human approval
   ↓
Project Report (live state)
   ↓
Requirement Baseline (immutable snapshot)
   ↓
Printable report / CSV handoff
```

## 1.2. Input

- thông tin project;
- feedback người dùng;
- requirement ban đầu nếu có.

## 1.3. Processing

AI hỗ trợ:

- lọc feedback nhiễu;
- phân loại feedback;
- phát hiện feedback tương tự hoặc trùng lặp;
- nhóm feedback thành các nhu cầu chung;
- sinh Candidate Requirements;
- kiểm tra chất lượng và tính nhất quán của Requirement.

## 1.4. Output

- User Needs;
- Requirements;
- Source Evidence;
- AI Issues / Warnings.

### Final output and handoff

The final delivery flow is intentionally based on human-approved requirements rather than raw
AI output:

```text
Approved Requirements
   ↓
Requirement Baseline
   ↓
Project Report
   ↓
Printable Report / CSV
   ↓
Stakeholder / Development Team
```

- **Current Project Report** is a live aggregation of a project's feedback, confirmed user needs,
  approved requirements, traceability, and validation issues.
- **Requirement Baseline** is an immutable, versioned snapshot of that report. Later workflow
  changes do not change older baselines.
- **Printable Report / Save as PDF** is the management and stakeholder handoff view. It uses the
  browser print path so it remains reliable in the Render deployment and supports the configured
  Vietnamese-capable application font stack.
- **CSV** is the structured development/backlog handoff. It exports approved requirements from the
  selected baseline snapshot, never from later live project data.

## 1.5. Functional Scope

Các tính năng của hệ thống được xác định gồm:

### Feedback Management & Analysis

1. **Nhập và tiền xử lý Feedback**
   - Cho phép nhập Feedback trực tiếp hoặc import từ CSV/Excel.
   - Lưu nội dung, nguồn, thời gian và metadata liên quan.
   - Chuẩn hóa dữ liệu trước khi phân tích.

2. **Quản lý Feedback**
   - Xem danh sách, tìm kiếm, lọc và xem chi tiết Feedback.

3. **Phân loại Feedback bằng AI**
   - Phân loại Feedback thành các nhóm như feature request, bug,
     complaint, suggestion, non-functional requirement hoặc usability issue.

4. **Lọc Feedback nhiễu**
   - Phát hiện Feedback không liên quan, spam, quá ngắn
     hoặc không chứa thông tin hữu ích.

5. **Phát hiện Feedback trùng lặp hoặc tương tự**
   - Xác định các Feedback có nội dung gần giống nhau
     hoặc cùng phản ánh một nhu cầu.

6. **Nhóm Feedback theo chủ đề hoặc nhu cầu**
   - Gom nhiều Feedback liên quan thành các User Need chung.

### Requirement Generation & Management

7. **Sinh Candidate Requirements**
   - Sinh Requirement hoặc User Story có cấu trúc
     từ User Need và các Feedback liên quan.

8. **Kiểm duyệt và quản lý Requirements**
   - Cho phép người dùng xem, chỉnh sửa, xác nhận
     hoặc từ chối Requirement do AI đề xuất.

9. **Liên kết Requirement với Source Evidence**
   - Cho phép truy ngược Requirement về User Need
     và các Feedback tạo cơ sở cho Requirement đó.

### AI-assisted Requirement Analysis

10. **Kiểm tra bảo toàn nhu cầu**
    - So sánh Requirement với Feedback/User Need nguồn
      để phát hiện thông tin bị thêm, mất hoặc thay đổi ý nghĩa.

11. **Phát hiện thông tin còn thiếu**
    - Phát hiện Requirement còn thiếu actor, condition,
      constraint, exception hoặc expected behavior.

12. **Theo dõi sự thay đổi của nhu cầu theo thời gian**
    - Sử dụng thời gian của Feedback để nhận biết nhu cầu
      mới xuất hiện, tăng, giảm hoặc thay đổi theo thời gian.

13. **Đánh giá độ tin cậy của kết quả AI**
    - Cung cấp confidence/risk indicator để hỗ trợ người dùng
      xác định những kết quả AI cần được ưu tiên kiểm tra.

14. **Kiểm tra tính nhất quán giữa Feedback và bộ Requirements**
    - Đối chiếu Feedback/User Needs với toàn bộ Requirements
      để phát hiện nhu cầu chưa được bao phủ, Requirement
      không có evidence, mâu thuẫn, trùng lặp hoặc intent mismatch.

---

# 2. Use Cases

| UC | Use Case |
|---|---|
| UC01 | Tạo dự án |
| UC02 | Nhập thông tin dự án |
| UC03 | Nhập feedback |
| UC04 | Xem và quản lý feedback |
| UC05 | Yêu cầu AI phân tích feedback |
| UC06 | Xem và xác nhận các nhu cầu được phát hiện |
| UC07 | Sinh Candidate Requirements |
| UC08 | Kiểm tra, chỉnh sửa và xác nhận Requirement |
| UC09 | Xem Source Evidence của Requirement |

---

# 3. Domain Model

## Project
- **Định nghĩa:** Không gian làm việc đại diện cho một sản phẩm hoặc bài toán cụ thể, chứa các feedback, nhu cầu, requirement và kết quả phân tích liên quan.
- **Ví dụ:** Website đặt phòng khách sạn.

## Feedback
- **Định nghĩa:** Một phản hồi cụ thể của người dùng, được sử dụng làm dữ liệu đầu vào để xác định nhu cầu.
- **Ví dụ:** “Tôi rất khó tìm khách sạn phù hợp với ngân sách.”

## User Need
- **Định nghĩa:** Nhu cầu hoặc vấn đề của người dùng được xác định từ một hoặc nhiều feedback, chưa chỉ định giải pháp cụ thể.
- **Ví dụ:** “Người dùng cần tìm khách sạn phù hợp với ngân sách dễ dàng hơn.”

## Requirement
- **Định nghĩa:** Yêu cầu phần mềm được hình thành từ nhu cầu người dùng, mô tả hệ thống cần cung cấp chức năng hoặc hành vi gì.
- **Ví dụ:** “Hệ thống phải cho phép người dùng lọc khách sạn theo khoảng giá.”

## Requirement Issue
- **Định nghĩa:** Vấn đề được AI phát hiện trong Requirement như thiếu thông tin, mâu thuẫn, không nhất quán với feedback hoặc làm sai lệch nhu cầu ban đầu.
- **Ví dụ:** Requirement quy định xuất Excel trong khi feedback nguồn chỉ yêu cầu tải báo cáo.

## Analysis Run

- **Định nghĩa:** Một lần hệ thống thực hiện tác vụ phân tích bằng AI và lưu lại thông tin về quá trình cũng như kết quả phân tích.
- **Ví dụ:** Phân tích 100 feedback và xác định được 8 User Needs.

### Validation currency and evidence snapshots

- Requirement Validation stores its exact input in `AnalysisRun.input_snapshot.context`.
  New runs also store a versioned SHA-256 `requirement_content_fingerprint` over
  `title`, `description`, and `type`, plus `validation_context_captured_at`.
- CURRENT means the latest completed run evaluated the current Requirement content.
  Status, reviewer, confidence, and `updated_at` do not change content identity.
  Reopen explicitly starts a new review cycle and requires a validation captured after Reopen.
- Legacy runs are checked against their complete Requirement context without rewriting them.
  Missing/incomplete context or an invalid fingerprint is treated conservatively as OUTDATED.
- Edit and Approve lock and reload the same Requirement row until transaction commit;
  approval checks currency while holding that lock. Validation publishes its issues and
  completed run under the same row lock, acquired only after the AI call finishes.
  SQLite tests cover stale-session ordering;
  actual PostgreSQL lock contention requires separate integration verification.
- Validation evidence content and historical status are read from the selected run's
  `grouping_evidence` / `validation_evidence_candidates` snapshots, never from live Feedback.
  Legacy missing content/status is exposed as unavailable/null. A run's two evidence origins
  remain separate, and existing Review Decision Events and Baseline snapshots are not rewritten.

### Exclusive Feedback Analysis and Requirement Generation inputs

- Enqueue transactions serialize on a Project row with PostgreSQL `FOR NO KEY UPDATE`.
  This lock is compatible with foreign-key inserts performed by analysis workers.
- PENDING/RUNNING run input IDs are durable reservations. A different request cannot
  reserve overlapping inputs. Same-key replays return the original run, including FAILED runs.
  Automatic retries retain their reservation; a new key may retry after terminal failure.
- Enqueue and execution lock input rows in UUID order and recheck eligibility.
  Only NEW Feedback and CONFIRMED Needs without any Requirement link are eligible.
  An archived Project or invalidated input fails before calling the provider.
- Worker input locks remain held through provider execution and artifact commit/rollback.
  Feedback edit/archive/delete and Requirement source-link creation coordinate on these rows.
  These operations may wait for an in-flight analysis. No new lifecycle status or table is added.
- A single generation can still produce multiple Requirements from a Need; the guard prevents
  repeated generation across requests/runs rather than imposing a one-to-one relationship.

### Sequential Human Review transactions

- Confirm/Reject Need and Approve/Reject/Reopen Requirement acquire `FOR UPDATE` on
  their subject and use `populate_existing` before checking eligibility or taking snapshots.
  Competing writes (Need Edit/Delete, Requirement Edit/Archive) use the same subject lock.
- Each successful transition inserts exactly one ReviewDecisionEvent and commits it with
  the entity update. Invalid transitions write no event; failures roll back both changes.
  Review snapshots and validation provenance are read while the subject lock is held.
- Review transactions lock one subject only. Related Project, Need, Feedback, AnalysisRun,
  and history reads do not add parent/child row locks; event foreign keys take normal key-share
  locks. Review makes no AI/network calls. This avoids reversing the existing Analysis/
  Generation input lock order; AUD-002's worker input locks remain unchanged.
- After waiting, a transition may succeed only if legal for the freshly loaded state.
  For example Approve followed by Reopen is valid, while a second Approve or Confirm conflicts.
  Reopen still requires revalidation before the next Approve. No lifecycle rules are relaxed.
- PostgreSQL concurrency tests use separate reviewers/sessions, Events/Queue and
  `pg_blocking_pids()` to verify contention and release on commit/rollback. SQLite covers stale
  identity-map reloads but does not provide PostgreSQL row-lock guarantees.


---

# 4. Database Design

Database chính của hệ thống sử dụng **PostgreSQL**.

Các bảng MVP:

```text
projects
feedback
user_needs
feedback_need_links
requirements
need_requirement_links
requirement_issues
analysis_runs
```

Chi tiết ERD được lưu tại:

```text
docs/diagrams/database.dbml
```

---

# 5. Main User Flow

Luồng sử dụng chính của hệ thống:

```text
Tạo Project
    ↓
Nhập thông tin Project
    ↓
Nhập Feedback
    ↓
Xem / quản lý Feedback
    ↓
AI phân tích Feedback
    ↓
Tạo Candidate User Needs
    ↓
Người dùng review User Needs
    ↓
Xác nhận User Needs
    ↓
AI sinh Candidate Requirements
    ↓
AI kiểm tra Requirements
    ↓
Người dùng xem Issues + Source Evidence
    ↓
Chỉnh sửa / xác nhận Requirement
    ↓
Approved Requirements
```

User Flow chi tiết được lưu tại:

```text
docs/diagrams/user-flow.mmd
```

---

# 6. System Architecture

## 6.1. Architecture Overview

```text
Frontend
Next.js + TypeScript

        ↓ REST API

Backend
FastAPI + Python

        ↓
   ┌────┴────┐
   ↓         ↓
PostgreSQL  External LLM API
```

Backend được tổ chức theo hướng **Modular Monolith**.

Architecture Diagram được lưu tại:

```text
docs/diagrams/architecture.mmd
```

## 6.2. Main Components

### 1. Frontend / Web UI

- hiển thị và quản lý Project;
- nhập và quản lý Feedback;
- review User Needs;
- review và chỉnh sửa Requirements;
- hiển thị AI Issues;
- hiển thị Source Evidence;
- gửi request tới Backend API.

Frontend không truy cập trực tiếp Database và không gọi trực tiếp LLM API.

### 2. Backend / Application

- nhận request từ Frontend;
- validate request;
- thực thi business rules;
- đọc và ghi dữ liệu;
- điều phối các module;
- gọi AI Service;
- validate kết quả AI trước khi lưu;
- trả response cho Frontend.

### 3. Project Module

Quản lý Project và context của Project.

### 4. Feedback Module

- nhập Feedback;
- tìm kiếm/lọc;
- quản lý trạng thái Feedback;
- lưu kết quả phân loại;
- noise detection;
- quản lý quan hệ Feedback → User Need.

### 5. User Need Module

- quản lý Candidate User Needs;
- hiển thị Feedback hỗ trợ từng need;
- chỉnh sửa;
- confirm;
- reject.

### 6. Requirement Module

- quản lý Candidate Requirements;
- chỉnh sửa và xác nhận Requirement;
- Requirement Issues;
- Source Evidence;
- quan hệ User Need → Requirement.

### 7. Analysis Module

- phân tích Feedback;
- phân loại và lọc noise;
- phát hiện Feedback tương tự;
- nhóm Feedback thành User Needs;
- sinh Candidate Requirements;
- kiểm tra Requirement;
- kiểm tra bảo toàn nhu cầu;
- kiểm tra tính nhất quán Feedback ↔ Requirements.

## 6.3. Architectural Decisions

### AD01 — Tách Frontend và Backend
- Frontend: Next.js + TypeScript.
- Backend: FastAPI + Python.

### AD02 — Modular Monolith Backend
Backend được chia module theo nghiệp vụ nhưng vẫn chạy trong một Backend Application.

### AD03 — PostgreSQL
Sử dụng PostgreSQL vì dữ liệu có nhiều quan hệ rõ ràng và nhiều quan hệ many-to-many.

### AD04 — AI thông qua Backend
Frontend không gọi trực tiếp LLM API nhằm bảo vệ API key, quản lý prompt và validate AI output tập trung.

### AD05 — Human-in-the-loop
AI chỉ tạo candidate/recommendation. Human quyết định Confirmed / Rejected / Approved.

### AD06 — Structured AI Output
Các AI task phục vụ downstream processing ưu tiên Structured JSON Output thay vì plain text.

### AD07 — Iterative Development
`SYSTEM_DESIGN.md` là living documentation và được cập nhật cùng quá trình phát triển sản phẩm.

## 6.4. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js + TypeScript |
| Backend | Python + FastAPI |
| API | REST API |
| Validation | Pydantic |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migration | Alembic |
| AI | External LLM API |
| Containerization | Docker |
| Reverse Proxy | Nginx |
| Deployment | VPS / Server riêng |

---

# 7. API Design

API cung cấp giao tiếp giữa Frontend và Backend.

```text
Frontend
   ↓
REST API
   ↓
Application Module
   ↓
Database / AI Service
```

Core API groups:

```text
/projects
/feedback
/needs
/requirements
/analysis
```

Các API cụ thể được bổ sung theo từng vertical slice của hệ thống.

---

# Development Approach

Hệ thống được phát triển theo hướng **iterative / incremental development**.

```text
Scope
 ↓
Core Use Case
 ↓
Domain Model
 ↓
MVP Database
 ↓
MVP Architecture
 ↓
Implement Vertical Slice
 ↓
Test
 ↓
Update System Design
 ↓
Next Iteration
```

## AUD-004 — Durable multi-process AI workers

Each FastAPI process starts one analysis worker. Workers may poll the same run IDs;
ownership is acquired by a conditional PostgreSQL `UPDATE ... RETURNING` from
`PENDING` to `RUNNING`, committed before calling the provider. Only eligible,
due runs below `max_attempts` can be claimed. The existing incrementing
`attempt_count` acts as a fencing token; no additional table or migration is needed.

`ANALYSIS_STALE_SECONDS` is the lease duration (default 300 seconds). Heartbeats use
independent short transactions every `min(lease / 3, 30)` seconds. PostgreSQL server
time determines expiry. An expired owner cannot renew, publish or record failure.
Loss of ownership cancels the active attempt and rolls back its tentative changes.

Recovery runs at startup and periodically, independently of the provider call.
It locks at most 100 stale/exhausted runs in UUID order using
`FOR NO KEY UPDATE SKIP LOCKED`. This lock is compatible with artifact foreign-key
`KEY SHARE` locks. A stale run becomes `PENDING` for another attempt, or `FAILED`
at the attempt limit. Ordinary provider failures retain exponential retry backoff.
Terminal runs release AUD-002 input reservations without deleting the run.

Artifact creation, issue reconciliation, context/output snapshots and the final
ownership-checked `COMPLETED` update share one transaction. Run JSON is staged in
memory until publication so intermediate ORM flushes do not lock the run and block
heartbeats or reclaim. Failure of the final fence rolls back all tentative writes.
No run row lock spans network I/O. Existing sorted input locks from AUD-002 remain
necessary for eligibility; validation takes its Requirement publication lock after
the provider response. Recovery/heartbeat never take domain input locks, avoiding
a reverse lock order with Human Review.

This guarantees fenced database publication, not exactly-once external AI calls.
A crash after the provider responds but before database commit can require another
paid provider call. Database connection stalls, exhausted pools or event-loop stalls
can prevent timely renewal; fencing still rejects an expired owner's publication.

Deployment must stop all old worker processes before starting this version: older
binaries do not enforce fencing. Keep the same lease setting across processes and
allow pool capacity for active transactions plus heartbeat/recovery connections.
Verify crash/restart scenarios on disposable PostgreSQL before production rollout.
SQLite exercises conditional claim/fencing semantics; PostgreSQL tests establish
real row-lock contention, multi-session recovery and subprocess crash behavior.

## Gap 2A — Experimental Feedback → Need matching

An offline matching library and synthetic Vietnamese evaluation now live in
`backend/app/modules/analysis/need_matching/`. It compares grounded object/action/
goal/context concepts plus a small lexical component, with explicit contradiction
vetoes, review regions and stable UUID tie-breaking. It does not call the worker,
write links, change confidence or replace Human Review. Runtime grouping is unchanged.
See [Gap 2A design and evaluation](gap2a_matching_design.md) for the audited baseline,
exact formula, experimental thresholds, metrics and decisions required before Gap 2B.

## Gap 2B — Quantitative matching publication and BA grouping review

Feedback Analysis now freezes eligible candidates and policy at enqueue, verifies LLM grouping
against the Gap 2A engine and publishes links/new Candidates only when the policy permits it.
Uncertain/disagreeing results persist in `feedback_matching_proposals` for separately authorized
BA resolution, never masquerading as User Need Confirm/Reject or as NO_NEED. Publication remains
inside AUD-004 fencing; snapshots and terminal matching resolutions are protected on PostgreSQL.
Migration `20261109_0012` is additive and has no legacy backfill. The older Gap 2A paragraph above
records the offline milestone; runtime integration is now documented in
[Gap 2B contract and safety](gap2b_pipeline_integration.md).

## Gap 2C — Matching review workspace

The lazy-loaded matching review queue and proposal detail consume the Gap 2B API.
Feedback analysis results use persisted `matching_summary`, rather than raw LLM
candidate counts. Analysis history, Feedback and User Needs provide queue entry
points; proposal deep links retain the source run/feedback filters.

BA grouping review remains separate from lifecycle Confirm/Reject. Editors/owners
of active projects can preview and submit LINK_EXISTING, CREATE_NEW or NO_NEED
with a review note. Backend authorization, eligibility, vetoes and single-resolution
guards remain authoritative. Matching snapshots, scores, algorithm/policy versions
and AI confidence are displayed without recomputation. Uncertain network outcomes
are reconciled with reads before another write is allowed. No new backend schema,
threshold, migration or confidence semantics are introduced in this milestone.
See [Gap 2C UI and manual verification](gap2c_matching_review.md).

## Gap 6B — Requirement content versions

`requirement_versions` stores immutable full content snapshots, sequential numbers,
Human/AI/System attribution, original Generation provenance and legacy capture
metadata. A Requirement remains one mutable working entity; version append shares
its creation/edit transaction. Manual creates and fenced AI generation publish V1.
Legacy has no migration backfill; the first real edit captures an explicitly labelled
pre-edit anchor, then the edited version. Review capture can anchor legacy without
claiming a historical author or original creation time.

PATCH requires the content `If-Match` token returned by Requirement GET (`content_etag`
in the response and ETag header). Missing/stale tokens return 428/412. Writers lock
Requirement first, then read its latest version in a fresh statement after any wait;
`MAX(version_number)+1` runs under that parent lock and a unique constraint. The
existing editor/suggestion Save sends its captured token and preserves drafts on
conflict. This is compatibility work, not the Gap 6C Version History UI.

Validation reads live content/head in one SQL snapshot and records the exact version
in new run input JSON. Currency still uses AUD-001's three-field fingerprint and
Reopen barrier, not a version-number comparison. New Review events and Baseline
snapshots record version bindings without rewriting their existing history. Gap 5
statistics retain entity-based proposal identity. Migration `20261110_0013` follows
`20261109_0012`; it is additive and guards nonempty history against downgrade.
See [Gap 6B implementation and verification](gap6b_requirement_versioning_backend.md).

### Gap 6C — Requirement content history frontend

Requirement Detail includes a read-only paginated version history, API-backed
field comparison and explicit legacy-capture labels. Query selectors preserve
version/compare/page within the existing Requirement route. Review History displays
its saved version binding independently of the current head. Editor and AI preview
retain their original If-Match and draft on 412/428; viewing latest saved content
is a separate read-only request and never silently rebases a draft. No backend,
database schema or history mutation is introduced by this frontend milestone.
See [Gap 6C implementation and integrated Manual E2E checklist](gap6c_requirement_versioning_frontend.md).


## IMP-01 — Undo feedback import

New CSV/XLSX imports create an immutable `feedback_import_batches` origin record and
nullable `feedback.import_batch_id` in one transaction. Legacy feedback remains
unassigned. The read API is project-scoped and paginated; Undo requires Editor/Owner
on an active Project and explicit frontend confirmation of filename/count.

Undo is all-or-nothing: a full Project `FOR UPDATE NOWAIT` gate precedes batch and
sorted Feedback locks. Active AI runs are checked before waiting on Feedback;
relational dependencies and saved JSON/text references across AI runs and downstream
artifacts are checked again before deleting only the batch's original NEW feedback.
Unknown historical inputs fail closed. The same transaction records UNDONE/actor/time;
original UUID membership and import metadata survive. No evidence cascade or history
rewrite is used. A PostgreSQL trigger protects batch origin and retained history.
Migration `20261116_0014` follows `20261110_0013` and has no legacy backfill.
See [IMP-01 contract, safety limitations and test checklist](imp01_feedback_import_undo.md).

### IMP-02 — Read-only import detail

Import history reuses IMP-01 batch metadata and Undo. A new Project-authorized,
paginated GET `/feedback/import-batches/{batch_id}/feedback` pages the immutable UUID
manifest in original file order, joining live Feedback only within that same batch and
Project. Deleted/undone members retain their UUID with null content rather than
fabricating an import-time snapshot. The frontend detail view distinguishes current
Feedback values from retained import metadata, refreshes after Undo and discards
stale responses/project caches. No schema, migration or Undo lifecycle change is used.
See [IMP-02 contract and verification](imp02_import_history.md).

### IMP-03 — Per-Feedback origin

Authorized Feedback detail and single-record mutation responses expose a nullable
read-only origin projection from existing schema 0014 fields. File attribution requires
same-project ACTIVE batch and original UUID membership; import time comes from batch,
not Feedback timestamps. Manifest ordinal is labelled accepted import order, not a
physical file row. Audited creator/form markers distinguish manual/public entries;
unknown legacy attribution remains unknown. The UI reuses IMP-02 batch detail and
never fabricates original content or performs AI/business state changes. No schema or
migration is added. See [IMP-03 provenance contract and tests](imp03_feedback_origin.md).

### IMP-04 — Database-side date/file filters

Feedback table filtering/paging now uses an authorized server query, with stable order
and exact count. New recorded_from/recorded_before are aware inclusive/exclusive instant
bounds derived from browser-local calendar days; valid imports use immutable batch
created_at, other origins use Feedback.created_at. Legacy feedback_date bounds remain
unchanged. Origin SQL matches IMP-03 including original JSON manifest membership.
Import history adds date/name/state filters while reusing metadata/Undo. API-only
recorded_at and ingestion_v1 filter marker avoid fake dates or unsupported old-server
results; no database model/migration is added. Main filters persist as fb_* URL params,
with request-generation/project-scope guards. See [IMP-04 implementation/tests](imp04_feedback_filters.md).

### CON-01 — Read-only Feedback contradiction warnings

A project-authorized read endpoint detects opposite requests within identical bounded
object/action/context/goal scopes. It reuses Gap 2 normalization and phrase vocabulary,
but has separate directive/polarity rules; matching VETO and Requirement Validation
relations are not Feedback-pair verdicts. NEW and ANALYZED feedback are eligible;
ARCHIVED feedback is excluded. Stable canonical UUID pairs are paginated without
storing warnings, invoking AI or changing any business state or historical evidence.
The inbox provides a VI/EN read-only modal, BA-review labels, side-by-side content,
grounded explanations and links opening existing Feedback Detail. Unknown/compound
language is deliberately skipped; absence of warnings is not evidence of consistency.
No migration is required. See [CON-01 contract and limitations](con01_feedback_contradictions.md).

### CON-02 — Safe BA review, Option A

Canonical conflict cases maintain a review revision; separate append-only decision events
snapshot both Feedback and verified origin. An explicit exclusion record does not change
FeedbackStatus or delete Feedback. Only a NEW Feedback proven unused by dependency/FK and
historical snapshot checks can be excluded; active AI or unverifiable history fails closed.
NEEDS_CLARIFICATION excludes neither side and can be followed by a new reviewed decision.
Project and Feedback NOWAIT locks, snapshot tokens and one transaction prevent conflicting
BA decisions; new AI input uses the shared exclusion predicate and existing worker fencing.
Historical AI inputs, evidence links, review decisions, versions and baselines are retained.
Migration 0015 adds three tables with RESTRICT FKs, uniqueness/CHECK constraints and immutable
event/exclusion triggers. No automatic downstream rejection/reopening, restoration, CON-03
page or Option B is included. See [implementation and verification](con02_option_a_implementation.md).

### CON-03: Read-only excluded Feedback management

See [CON-03 implementation and verification](con03_excluded_feedback.md). Project-scoped
GET list/detail APIs project existing CON-02 exclusions/events/cases without schema changes.
The UI distinguishes immutable decision snapshots from live Feedback and reuses read-only
pair history and Import Batch provenance. No restoration or eligibility policy changes.

### CON-04: Final Option A contradiction policy

[CON-04 policy](con04_feedback_contradiction_policy.md) documents pair-local decisions,
Feedback-wide exclusion, review-only history exceptions, clarification without an AI hold,
refusal rules and remaining multi-case UX limits. No runtime or schema changes.


### FILE-01/02/03 — Document extraction and explicit import confirmation

CSV/XLSX/DOCX/text-PDF use one preview → edit/drop → confirm flow. Preview performs
bounded local parsing in a disposable process and writes no database rows. A signed,
15-minute user/project-bound token binds the original candidate digest; confirmation
revalidates edits, locks Project and atomically creates one batch plus Feedback.
Unique preview IDs make retries return the original receipt, never recreate undone
Feedback. Nullable batch `source_snapshot` retains selected extracted/imported content
and locations; historical batches are not backfilled. The old `/feedback/import`
endpoint is now a deprecated **preview-only** alias, not a save endpoint.

See [FILE implementation, contract and Manual E2E checklist](file_import_preview.md).

Optional local OCR handles PDF pages without usable text inside the same isolated
preview worker. PDFium renders one page at a time for Tesseract `vie+eng`. OCR
candidates require explicit selection, and confirmation stores their page and
extraction method in the existing provenance snapshot. See [OCR setup and
verification](ocr_mvp_design.md).

## Gaps 3 4 7 traceability and structured source metadata

Revision `20261123_0017` adds nullable source metadata on Feedback and nullable
resolution note/time and evaluation snapshot/fingerprint on ConsistencyFinding.
No history is backfilled. Finding dismissals require a reason and a subject row lock;
equivalent prior dismissals are displayed as context, never automatic suppression.
Approval with open High issues requires acknowledgement plus a reason. Outdated
Validation remains a hard block; its old acknowledgement field is deprecated.
New approval events preserve the acknowledged issue IDs within their immutable
proposal snapshot. Detailed contracts, matching formula and Manual E2E checklist:
[remaining_gaps_3_4_7.md](remaining_gaps_3_4_7.md).

## CON-01 optional Hybrid Rule + LLM

Explicit Editor/Owner POST retrieves bounded feedback pairs independently of rule
recognition, then classifies unrecognized candidates through the existing AIClient.
GET/refresh reads rules plus source-bound stored positive observations; it never calls
the provider. Structured relation/evidence validation, feature flags, external consent,
timeouts and idempotency precede publication. BA retains the existing OptionA decision,
locking, exclusion and immutable history workflow; AI observations never create decisions.

Revision0018 adds only `feedback_detection_runs`, separate from analysis consumption and
BA events. Gap1 Validation and Gap2 matching semantics/policies are unchanged. Versioned
synthetic evaluation data starts with pending human labels; final comparisons require
confirmed held-out labels. See [architecture, contracts, evaluation and safety](hybrid_contradiction_detection.md).

Offline evaluation additionally records complete cohort and metric denominators, explicit
abstention/exclusion reasons, blind annotation certainty and development-only retrieval
experiments. Independent Hybrid collection accounts for all retrieved provider calls,
including unlabelled candidates; it does not reuse a labelled-only cost estimate.
See [reliable evaluation protocol](reliable_hybrid_evaluation.md). Runtime and database
contracts are unchanged by this evaluation audit.

Gap3/4/7 Manual audit additionally separates Consistency and Validation UI scopes and
connects the NEW feedback source-metadata editor to PATCH. Detail responses expose
nullable metadata-edit eligibility hints; metadata changes recheck unused evidence/history
under Feedback/Project locks, while Gap1 live-content snapshot policy remains unchanged.
No new database columns or migration. A separately guarded SQLite fixture creates Finding
and High-validation scenarios through normal API/worker workflows; it never seeds protected
Manual databases. See [Manual recheck protocol](gap347_manual_recheck.md).

### Phase 1 — Verifiable source documents (revision 0019)

`source_documents` retains private BLOB/BYTEA bytes and an opaque storage key scoped to
Project. Preview staging is uploader-bound, expires, and is explicitly cancellable.
Confirm promotes bytes and inserts Feedback, ImportBatch and immutable `source_anchors`
in one transaction. No public static file route exists. An authorized raster-only PDF
viewer overlays verified normalized rectangles; ambiguity produces page-only fallback.
`requirement_document_citations` is append-only. A free `source_reference` never satisfies
missing-evidence checks alone. New validation input snapshots capture source anchor
bindings; old snapshots are not backfilled. See `source_documents_phase1_contract.md`
and `source_documents_phase1_manual_e2e.md` for boundaries and verification evidence.

Feedback Create/Edit distinguishes descriptive reference metadata from an actual source
document. Optional source_document_id binds only a same-Project, integrity-checked file,
reusing immutable SourceAnchor with document-only/untrusted geometry and no invented
quote. First attachment on Edit rechecks unused NEW eligibility under the existing
publication gates; Import/OCR and consumed source bindings stay unchanged. Attachment
upload validates PDF safety in a bounded subprocess without extracting candidates/OCR;
Import Preview retains its extraction workflow. No additional schema revision is needed.
See `feedback_source_attachment_contract.md` and its implementation/Manual checklist.

### Phase 2 — Validation guidance and per-Requirement run history

Analysis issue links bind Project/Requirement and optional Issue/run UUIDs to Requirement
Detail. Guidance remains advisory; editing uses the existing captured ETag and explicit
BA save/revalidate actions. CURRENT/OUTDATED is authoritative backend state, never a
client inference from opening a historical run. Approval Gate is unchanged.
AnalysisRun list accepts an optional `requirement_id` validation-only filter before
pagination/count, including conservative nullable-subject legacy fallback. The UI reads
immutable input/output snapshots for each run and can juxtapose two runs; it never
reconstructs history from current Issue rows. No schema change or snapshot backfill.
See `phase2_validation_guidance_contract.md` and `phase2_validation_guidance_manual_e2e.md`.
