# Gap 2B — Quantitative Matching Pipeline Integration

## Phạm vi

Backend tích hợp Gap 2A vào Feedback Analysis; không thay thuật toán/trọng số/threshold để ép test.
Không đổi AI provider/model, prompt `feedback_analysis_v3` hoặc output schema LLM.
`matched_existing_need_id` chỉ là đề xuất LLM, không còn là lệnh tạo link.
Gap 2C chưa triển khai; cần hoàn thiện UI trước khi triển khai workflow cho người dùng cuối.

## Before → After

```text
BEFORE
Feedback NEW → LLM → matched_existing_need_id → kiểm tra Project/eligibility
  → link existing Need hoặc tạo Candidate → ANALYZED → BA Confirm/Reject Need

AFTER
Enqueue: authorization + reservation + khóa input
  → cố định Feedback/Project/eligible Need snapshots + policy/version trong AnalysisRun
Worker: atomic claim/lease → recheck Feedback NEW và chưa thay đổi so với snapshot
  → LLM đọc snapshot cố định, trả classification + CandidateNeed proposals
  → kiểm tra IDs/coverage/noise consistency → backend scoring + LLM/policy agreement
  → publication gate, recheck live candidate set và Project
    MATCH đồng thuận: link existing Need
    NO_MATCH + AI new-Need proposal: tạo Candidate Need
    NEEDS_REVIEW/disagreement: lưu proposal, KHÔNG link hoặc tạo Need
    NO_NEED đủ điều kiện: lưu disposition riêng, không giả lập Need
  → proposals + artifacts + output cùng transaction có fencing → COMPLETED/ANALYZED

BA grouping review (API riêng)
  → LINK_EXISTING / CREATE_NEW / NO_NEED → resolution audit trên proposal
  → nếu đã có Candidate Need, BA Confirm/Reject là thao tác nghiệp vụ khác (Gap 5)
```

## Policy quyết định

| Backend trên snapshot | Đề xuất LLM | Hành động |
| --- | --- | --- |
| MATCH | Đúng cùng top-1 | Link nếu Project/candidate set vẫn hợp lệ |
| MATCH | Khác top-1 hoặc không chọn existing Need | PENDING_REVIEW; không tự đổi ý LLM thành MATCH |
| NEEDS_REVIEW | Bất kỳ proposal hợp lệ | PENDING_REVIEW, không link/create |
| NO_MATCH | Đề xuất Need mới, không chọn existing ID | Tạo CANDIDATE; đây không phải NO_NEED |
| NO_MATCH/veto | LLM vẫn chọn existing ID | PENDING_REVIEW; LLM không vượt veto |
| Bất kỳ | Feedback không nằm trong candidate_needs, không phải noise | PENDING_REVIEW, không bỏ Feedback |
| NO_MATCH | Không có Need proposal và classification.is_noise=true | NO_NEED |
| MATCH/NEEDS_REVIEW | LLM nói noise và không có Need proposal | PENDING_REVIEW vì có disagreement |

ID ngoài snapshot eligible làm run FAILED; ID ngoài Project là cross-project reference error.
Không hồi sinh/ghép vào REJECTED Need. Candidate reference tới Feedback lạ, classification trùng,
hoặc vừa noise vừa là nguồn Need làm run FAILED và rollback toàn bộ.

Sau AI, thay đổi membership của candidate set, title/description hay eligibility gây review
thay vì tự áp dụng kết quả cũ. CANDIDATE → CONFIRMED với nội dung giữ nguyên vẫn hợp lệ; không
đổi CONFIRMED về CANDIDATE. Các nhóm mới trong cùng run được kiểm tra với các nhóm vừa tạo để
không mù quáng tạo gần trùng; một group nhiều Feedback dùng chung Need mới.

Feedback được đánh dấu ANALYZED vì AI Analysis đã hoàn tất, kể cả khi việc grouping chờ BA.
Không Analyze lại để giải quyết proposal; dùng API review bên dưới. Feedback đã archive không
được gắn evidence mới, nhưng BA vẫn có thể đóng proposal bằng NO_NEED.

## Snapshot, score và cấu hình

Settings mới, mặc định thử nghiệm từ Gap 2A:

```text
FEEDBACK_NEED_MATCH_THRESHOLD=0.7625000
FEEDBACK_NEED_REVIEW_THRESHOLD=0.6388889
FEEDBACK_NEED_MINIMUM_MARGIN=0.0285714
FEEDBACK_NEED_CANDIDATE_LIMIT=10
```

`structured_dice_vi_v1`, `grounded_phrase_vi_v1`, `conservative_match_v1` không đổi.
K là reporting top-k, không lọc trước candidate set hoặc bỏ qua top-2. Score tất cả eligible Need.
Toàn bộ `candidate_scores` được giữ trong proposal để audit, kể cả candidate không nằm top-k.

AnalysisRun.input_snapshot giữ `matching_context` (Project, Feedback, sorted existing Needs),
`matching_policy`, algorithm/extractor version và cờ experimental. Threshold mới không đổi run
đã enqueue. Config override được đánh dấu `uncalibrated_config_override`, không mượn nhãn hiệu chuẩn
của bộ synthetic cũ. Các giá trị này chưa được hiệu chuẩn trên dữ liệu BA thực tế.

Nếu Feedback content/source/date bị sửa sau enqueue, run FAILED bảo thủ; Feedback vẫn NEW để
người dùng tạo request mới. Provider nhận deep copy, không thể sửa snapshot trong bộ nhớ.

Snapshot scoring gồm Feedback content, canonical semantic components/quotes, full candidate
ranking, weighted score/veto/review reasons, policy và input fingerprint. LLM proposal (gồm
confidence) giữ riêng. `matching_score` là top-ranked backend score, không phải AI confidence;
pool rỗng cho null vì không có cặp để chấm, không tự gán 0 hoặc 100%.

## Persistence và migration

Migration mới: `20261109_0012_feedback_matching_proposals`, kế thừa `20261107_0011`.
Chỉ thêm bảng `feedback_matching_proposals`, indexes, CHECK constraints và PostgreSQL trigger;
không ALTER/UPDATE/backfill bảng dữ liệu hoặc lịch sử cũ.

Các cột gồm:

- Identity/provenance: id, project_id, analysis_run_id, feedback_id, signal_index, created_at.
- Đề xuất: llm_proposed_need_id, proposed_need_id, match_decision, matching_score, reason,
  matching_snapshot JSONB.
- Resolution một lần: status, resolution, final_need_id, reviewed_by_id, resolved_at,
  review_note, resolution_snapshot JSONB.

Unique `(analysis_run_id, feedback_id, signal_index)`; signal_index=-1 nghĩa là LLM không đưa Need
cho Feedback đó, không có nghĩa NO_MATCH. Một Feedback có thể thuộc nhiều AI intent/group như
contract cũ; mỗi signal có proposal riêng. APPLIED/NO_NEED và PENDING_REVIEW có CHECK riêng.

FK Project/Feedback/AnalysisRun/reviewer dùng RESTRICT. Các Need IDs là historical identifiers,
không FK/cascade, tương tự ReviewDecisionEvent.subject_id: snapshots vẫn đọc được nếu một Need
chưa review được xóa hợp lệ theo nghiệp vụ cũ. Không thay đổi chính sách xóa User Need.
Tên/nội dung lịch sử lấy từ snapshot, không âm thầm dùng live Need. Link thực tế vẫn có FK cũ.

ORM chặn sửa evidence; PostgreSQL trigger chặn UPDATE immutable fields, DELETE và resolution
lần hai. Chỉ PENDING_REVIEW → trạng thái cuối kèm reviewer được update. Snapshot gốc không đổi.
DB owner vẫn có thể TRUNCATE; cần runtime-role hardening riêng, không tuyên bố bất biến tuyệt đối.
Downgrade sẽ xóa bảng proposal mới; không dùng để rollback production khi đã có lịch sử cần giữ.

Legacy COMPLETED runs/links vẫn đọc nguyên trạng, không gán score giả hoặc backfill.
Legacy PENDING thiếu versioned snapshot không được âm thầm áp policy mới: run FAILED và người
dùng enqueue request mới. Dừng/drain worker cũ trước rollout để tránh mixed-version publication.

## API review grouping

Prefix: `/api/v1/projects/{project_id}/matching-proposals`.

| Method | URL | Quyền |
| --- | --- | --- |
| GET | prefix | VIEWER trở lên |
| GET | prefix/{proposal_id} | VIEWER trở lên |
| POST | prefix/{proposal_id}/resolve | EDITOR trở lên |

List hỗ trợ `page`, `page_size` (≤100), `status`, `analysis_run_id`, `feedback_id`.
Thứ tự `created_at DESC, id DESC`. Dùng DataResponse/ListResponse/PageMeta hiện có; sai Project
hoặc chưa có quyền đọc trả 404; VIEWER resolve trả 403; resolution lặp lại trả 409, cần refetch.
Không có PATCH/DELETE proposal API.

Body ví dụ, gửi bằng session/JWT hiện có (không đặt token trong URL):

```json
{"resolution":"LINK_EXISTING","need_id":"<eligible-need-uuid>","review_note":"BA đã xem evidence."}
```

```json
{"resolution":"CREATE_NEW","title":"Nhu cầu BA xác định","description":"Mô tả nhu cầu","review_note":"BA chọn tạo Candidate riêng."}
```

```json
{"resolution":"NO_NEED","review_note":"Phản hồi không hình thành nhu cầu sau khi BA xem xét."}
```

LINK_EXISTING kiểm tra lại Project, CANDIDATE/CONFIRMED, nội dung Feedback và hard veto với Need
hiện tại. BA có thể chấp nhận UNKNOWN/score thấp bằng explicit resolution có note; không vượt
hard veto trong phiên bản này. Có thể chọn eligible Need mới xuất hiện sau snapshot; evaluation
hiện tại được lưu riêng trong resolution_snapshot, không ghi đè đánh giá ban đầu.

CREATE_NEW không Confirm Need. Có thể dùng nguyên AI proposal hoặc cung cấp title/description.
Nếu group đã có Need mới từ resolution trước, trả 409 và yêu cầu chọn LINK_EXISTING để tránh
tạo thêm cùng group. AI confidence chỉ giữ khi nội dung proposal nguyên bản; BA chỉnh nội dung
thì confidence=null. BA tự tạo Need sau LLM NO_NEED có confidence/source_analysis_run_id=null
để không bị đếm nhầm là AI proposal trong Gap 5; matching record vẫn giữ AnalysisRun phân loại.

Resolution lưu reviewer, timestamp, note, current target snapshot; không tạo ReviewDecisionEvent
CONFIRMED/REJECTED giả. BA Confirm/Reject Need sau đó mới ghi Gap 5 event theo flow hiện có.

## Transaction và concurrency

- Worker giữ input locks AUD-002; tất cả provider calls hoàn tất trước publication gate.
- Publication và resolution theo thứ tự Feedback → Project NO KEY UPDATE → Need UUID order →
  proposal (resolution). Claim/heartbeat/recovery chỉ khóa AnalysisRun, không đảo sang domain locks.
- Project publication gate serialize candidate creation sau AI. Hai run snapshot rỗng chạy song
  song: một tạo Candidate, run còn lại phát hiện drift và giữ proposal chờ review.
- Artifact/proposal/links/Feedback ANALYZED/output cùng transaction với final ownership fence.
  Lease mất, provider lỗi hoặc flush/commit lỗi rollback toàn bộ dữ liệu mới; input snapshot
  enqueue đã commit vẫn được bảo toàn. Không giữ run UPDATE lock trong network I/O.
- BA resolution khóa/reload trạng thái rồi commit link/new Need + resolution cùng transaction.
  Transaction thứ hai chờ, reload và trả 409 nếu proposal đã kết thúc; rollback không để lại link.
- Heartbeat, max attempts, idempotency key, reservation, fingerprint validation và Review History
  không đổi. Không bảo đảm exactly-once provider execution sau crash; retry có thể gọi AI lần nữa.

## API compatibility và yêu cầu bắt buộc cho Gap 2C

HTTP Analyze request và AI output schema giữ nguyên. Run output thêm `matching_proposals`,
`matching_review_required`, `matching_summary` (processed/pending Feedback, số Need thực tạo,
Feedback ghép existing, NO_NEED). `candidate_needs` vẫn là raw LLM output, không phải số entity
đã tạo. `feedback_mappings` chỉ chứa link thật/NO_NEED thật; không gắn nhãn NO_NEED cho proposal pending.

Run output là lịch sử tại lúc Analysis COMPLETED, không sửa sau BA resolution. UI phải refetch
proposal API để biết trạng thái hiện tại. Feedback/Need APIs cũ vẫn đọc links thực tế sau resolve.

Gap 2C bắt buộc có queue/filter PENDING_REVIEW, cảnh báo sau Analysis, detail score/components/
veto/source snapshot, ba resolution actions, loading/error/empty/retry và refresh lists sau resolve.
Phân biệt Độ khớp với Độ tin cậy AI; không render enum thô hoặc fake null score. UI legacy hiện
chưa có queue, còn đếm `candidate_needs.length` trong modal summary: phải thay bằng matching_summary.
Không triển khai backend mới cho người dùng cuối mà chưa bổ sung UI xử lý này.

## Verification và Manual E2E tiếp theo

Chỉ stub/mock AI. Automated cases bao gồm MATCH agreement, veto, top-1 disagreement, near-tie,
UNKNOWN, NO_MATCH/NO_NEED, missing candidate, legacy, fixed policy/context, actual PostgreSQL
resolution contention/rollback, candidate drift, archive trong AI call, trigger/FK protection,
lease loss, process crash/restart, permissions và Gap 1/Gap 5 regressions.

TEST resources của lượt này: `reqforge_gap2b_api_test` (guarded disposable cleanup) và
`reqforge_gap2b_integrity_test` (DML rollback), container `reqforge-gap5a-pgtest`, port 55432,
PostgreSQL 16, không mount volume. Cả hai upgrade đến 0012. Không chạm các database TEST cũ,
Manual TEST 55433 hoặc production. Tài nguyên mới được giữ lại, không tự xóa.

`alembic check` chỉ còn drift cũ `uq_user_need_evidence_review`; không có diff matching schema.
Không sửa drift đó trong Gap 2B. Chưa gọi AI provider thật hoặc kiểm thử browser matching UI.

Kết quả verification: backend 252 PASS/49 PostgreSQL SKIPPED, branch coverage 91.71%,
PostgreSQL API 112 PASS, concurrency AUD-001–003 26 PASS, worker AUD-004 13 PASS,
matching concurrency/integrity 7 PASS, Gap 5 integrity 3 PASS; Ruff và diff whitespace check PASS.
Các lượt PostgreSQL chạy tuần tự trên API TEST riêng, không dùng database có dữ liệu cần giữ.

Manual E2E trên TEST sau Gap 2C:

Chọn database manual riêng đã được migrate sau khi được phép; không dùng chung database API
disposable đang có automated cleanup. Backend production ở 0011 chưa có bảng matching mới;
không chạy backend phiên bản này trên production trước rollout/migration đã được duyệt.

1. Google login paraphrase + LLM đồng thuận → existing link, không duplicate, confidence gốc giữ.
2. Login/unlink hoặc LLM chọn khác top-1 → pending, không link; BA xem và resolve đúng intent.
3. NO_NEED/non-noise và UNKNOWN → có queue, BA tạo Candidate/đóng rõ ràng, không Analyze lại.
4. Hai BA resolve đồng thời → một thành công, request sau refetch; Need Confirm là action riêng.
5. Đổi threshold/Need sau enqueue → snapshot cũ giữ nguyên; trường hợp stale chuyển review.
6. Crash/reclaim trong AI call → không proposal/link trùng; Review History/Validation/Reports giữ.

## Files thay đổi trong riêng Gap 2B

Runtime/config:

- `backend/.env.example`
- `backend/app/api/router.py`
- `backend/app/core/config.py`
- `backend/app/db/models/__init__.py`
- `backend/app/db/models/feedback_matching_proposal.py`
- `backend/app/modules/analysis/dispatcher.py`
- `backend/app/modules/analysis/router.py`
- `backend/app/modules/analysis/service.py`
- `backend/app/modules/analysis/need_matching/__init__.py`
- `backend/app/modules/analysis/need_matching/policy.py`
- `backend/app/modules/analysis/need_matching/pipeline.py`
- `backend/app/modules/analysis/need_matching/schemas.py`
- `backend/app/modules/analysis/need_matching/service.py`
- `backend/app/modules/analysis/need_matching/router.py`
- `backend/alembic/versions/20261109_0012_feedback_matching_proposals.py`

Tests/docs:

- `backend/tests/api/test_matching_pipeline.py`
- `backend/tests/api/test_analysis_workflow.py`
- `backend/tests/unit/test_matching_policy.py`
- `backend/tests/unit/test_postgres_test_safety.py`
- `backend/tests/integration/test_matching_postgres.py`
- `backend/tests/integration/test_analysis_duplicates_postgres.py`
- `backend/tests/integration/test_validation_locking_postgres.py`
- `backend/tests/integration/test_review_decision_integrity_postgres.py`
- `backend/tests/integration/test_worker_leases_postgres.py`
- `backend/tests/postgres_safety.py`
- `backend/tests/README.md`
- `docs/SYSTEM_DESIGN.md`
- `docs/gap2b_pipeline_integration.md`

Các file scoring/semantics/evaluation, dataset và unit tests Gap 2A giữ nguyên. Hai expectation cũ
được cập nhật theo contract mới: UNKNOWN phải qua BA trước khi link; test worker song song dùng
hai Project để candidate sets độc lập. Một test mới riêng chứng minh cùng Project phải phát hiện
candidate drift. Không thay threshold hay nới guard để pass regression.
