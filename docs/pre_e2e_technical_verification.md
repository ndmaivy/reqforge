# Pre-E2E technical verification và chuẩn bị evaluation

Thực hiện 2026-12-02 trên worktree hiện tại. Không commit/push/deploy. Không gọi AI
provider thật, không triển khai OCR và không đổi Matching Gap2/CON-02A.

## PostgreSQL và migration

Docker daemon không có socket hoạt động; không khởi động Docker để tránh kéo theo
container cũ tự chạy. Máy chưa có PostgreSQL server native. Đã tải source PostgreSQL
16.11 từ `https://ftp.postgresql.org/pub/source/v16.11/`, xác minh SHA256 bằng file
checksum chính thức, build/install **chỉ** dưới `/private/tmp/reqforge-pre-e2e-20261202`.
Đây là PostgreSQL native thật, **không phải container**; không có container/volume mới.
Không xác nhận tên container qua Docker khi daemon unavailable.

| Định danh disposable mới | Giá trị |
| --- | --- |
| Host/port | `127.0.0.1:55452` |
| Database | `reqforge_pre_e2e_api_test` |
| Role | `pre_e2e_test` |
| Data directory | `/private/tmp/reqforge-pre-e2e-20261202/pgdata` |
| Cluster system_identifier | `7714387262738095067` |
| Trạng thái cuối | Đã dừng riêng cluster này, giữ data/log |

Trước tạo: bind kiểm tra port trống, data directory/state/password chưa tồn tại. Cluster
initdb mới chỉ có postgres/template0/template1, xác minh database mới chưa tồn tại rồi
mới CREATE DATABASE. Password sinh mới, file600; private directory700. Không dùng
credentials từ Manual. Runner kiểm tra database/user/port/data_directory/system_identifier
trước migration, tests và stop. Tests cleanup chỉ được chấp nhận với đúng URL
loopback/55452/role/database và opt-in. Không dùng -O để bỏ các assertion của runner.

Migration từ schema rỗng tới0016, rồi từng bước0017 và0018 đều thành công:

| Revision thực đọc sau upgrade | Số bảng gồm alembic_version |
| --- | ---: |
| `20261118_0016` |24 |
| `20261123_0017` |24 |
| `20261130_0018` |25 |

Đây là upgrade trên DB rỗng mới, không phải rehearsal trên bản sao dữ liệu Manual thực.
[Receipt migration](verification/pre_e2e_20261202/migrations.json).

`alembic check` ban đầu FAIL do drift có sẵn, không phải migration0018 lỗi:

1. ORM RequirementVersion thiếu `ck_requirement_version_json` đã được0013 tạo trên
   PostgreSQL. Thêm cùng check vào metadata, `.ddl_if(dialect="postgresql")` để không
   gọi jsonb_typeof trên SQLite.
2. PostgreSQL coalesces PK/UNIQUE trùng cột trong0005 thành **primary key** mang tên
   `uq_user_need_evidence_review`. ORM vẫn khai báo unique riêng nên Alembic đòi thêm
   lại. Đổi metadata sang cùng named PrimaryKeyConstraint; vẫn bảo đảm uniqueness.

`alembic check` sau sửa và sau regression đều PASS: `No new upgrade operations detected`.
Không sửa migration lịch sử, không tạo migration mới, không đổi nghiệp vụ Gap5/6.

## Regression và accounting

| Lượt chạy cuối | Kết quả | Skip/deselect/timeout |
| --- | --- | --- |
| PostgreSQL API + concurrency,14 files được chọn | **139 PASS** trên140 collected |1 SKIP;0 deselected;0 timeout failure |
| Backend toàn bộ collection trong cấu hình SQLite/stub | **673 PASS**, coverage **92,62%** trên755 collected |82 SKIP yêu cầu PostgreSQL;0 deselected;0 timeout failure |
| Unit evaluation/provider/safety/workbook/version riêng | **106 PASS** |0 SKIP/deselect/timeout; là subset, không cộng vào full collection |
| Frontend | **244 PASS** |0 SKIP/fail |
| Ruff app/tests/alembic/evaluation + runner, diff check | PASS |Không thay frontend runtime ở lượt này |

Không gọi đây là full PostgreSQL suite PASS. Lượt PostgreSQL chọn các file:

```text
tests/api/test_gap347_workflows.py
tests/api/test_remaining_gaps.py
tests/api/test_validation_correctness.py
tests/api/test_hybrid_detection.py
tests/api/test_conflict_review.py
tests/api/test_excluded_feedback.py
tests/integration/test_remaining_gaps_postgres.py
tests/integration/test_pre_e2e_postgres.py
tests/integration/test_hybrid_detection_postgres.py
tests/integration/test_validation_locking_postgres.py
tests/integration/test_import_undo_postgres.py
tests/integration/test_conflict_reviews_postgres.py
tests/integration/test_requirement_versions_postgres.py
tests/integration/test_review_transitions_postgres.py
```

Skip duy nhất của lượt PostgreSQL:
`tests.api.test_excluded_feedback.test_corrupt_snapshot_reports_conflict_without_repairing_history`:
bài cố ý corrupt event bằng UPDATE trên SQLite;
PostgreSQL đúng là chặn UPDATE bằng trigger nên bài test không áp dụng. Nó đã được
chạy trong lượt SQLite. Các module PostgreSQL khác không nằm trong14 file trên là
**không chọn/không thu thập**, không ngầm coi là PASS hoặc là pytest deselected.

[Accounting đầy đủ mọi skipped testcase và lý do](verification/pre_e2e_20261202/test-accounting.json)
ghi82 skip của lượt SQLite, gồm các module yêu cầu TEST_DATABASE_URL và3 integrity
checks yêu cầu REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL. Các trigger/locking theo
phạm vi được kiểm tra bằng các14 files PostgreSQL ở trên, không giả định mọi skip đã
được phủ. Warnings hiện có: Starlette/httpx deprecation, FeedbackNeedSummary serializer.

Lượt thử harness concurrency mới đầu có1FAIL/4PASS: test dừng feedback enqueue trước
commit/flush và chờ cùng Feedback lock nên không đo được Project NOWAIT như dự định;
event đợi release chạm giới hạn8s. Không coi đó là bằng chứng runtime bug. Đã sửa
harness dùng Validation enqueue, flush AnalysisRun thật rồi mới báo ready. Cả5 bài mới
PASS trong lượt riêng và nằm trong139 PASS cuối. Log ban đầu vẫn được giữ.

Các kiểm tra quan trọng đã chạy trên PostgreSQL:

- Gap3: Finding từ API/job thật, reason rỗng bị422, đúng actor/time, dismiss lại409,
  rerun tạo OPEN ID mới có related dismissal; tranh chấp giữa hai reviewer và rollback.
- Gap4: source_metadata create/edit/null-clear; NEW đã bị Validation dùng chỉ đọc409;
  request bị chặn không lưu một phần content; content-only giữ contract Gap1. Metadata
  commit/rollback serialize với enqueue; Project FK reservation chặn NOWAIT, không
  deadlock; chưa chạy worker thì active run đã đủ khóa sửa metadata.
- Gap7: CURRENT HIGH OPEN thiếu ack409/thiếu reason422; đúng actor/note/issue IDs và
  validation version trong history; OUTDATED không thể override; concurrency/rollback
  giữ đúng quyết định đã commit, immutable versions không đổi theo approve.
- Hybrid: detection persisted, Editor/Viewer/nonmember/cross-project permissions,
  same-key idempotency và overlap, release DB locks trước provider, không tự sửa Feedback
  hoặc tạo BA event/exclusion. Inject failure trước reservation commit không để row;
  failure publication commit giữ reservation RUNNING/results rỗng, cùng key không gọi
  provider lại. Run gián đoạn cần recovery/deadline, không suy ra NO_CONFLICT.

Logs/JUnit nằm trong `/private/tmp/reqforge-pre-e2e-20261202/`:
`migration.log`, `alembic-check-final.log`, `alembic-check-after-tests.log`,
`postgres-final.log/.xml`, `backend-final.log/.xml`, `offline.log/.xml`, `frontend.log`,
`concurrency-new.log` (lượt harness lỗi), `concurrency-corrected.log`, `stop.log`.
Các thư mục tạm có thể bị OS dọn; receipt JSON trong repo lưu kết quả và skip IDs.

## Hybrid readiness audit

Runtime `contradiction_llm_enabled=False`, `contradiction_allow_external=False` mặc định.
API detection còn yêu cầu quyền Editor và explicit opt-in cả server/request nếu external.
Frontend đọc capabilities/list bằng GET; chỉ button gọi POST. Tests GET/refresh khẳng
định provider call count bằng0. Không thay flag hoặc restart backend Manual.

Retrieval gọi `retrieve_pairs` trên pool cùng project trước khi áp dụng `rule_opposes`,
không lọc theo recognize_intent hoặc ranked rule pairs; vẫn có thể bỏ sót paraphrase do
global topK. Reuse lexical_features/extract_frame của Gap2 theo hướng đọc, không sửa
Matching policy/dictionary/threshold. Runtime vẫn retrieval v1; không promote experiment.

Output schema chỉ CONTRADICTS/NO_CONFLICT/UNCERTAIN, positive cần opposition + quotes A/B;
validate schema và exact substrings, không có BA action/confidence trong output. Input
được serialize thành untrusted_context, system instruction tách riêng. Tests fake/HTTP
MockTransport phủ injection, JSON sai, citations sai,401/503, retry, timeout và budget.
Không có bằng chứng thử prompt injection trên provider thật.

Retry có giới hạn transport/structured; pair/run deadline bao gồm retry. Lỗi trả
error_code/judgment null, **không fallback sang stub hoặc tự đoán negative**. Rule-based
vẫn chạy độc lập. Quan sát LLM hợp lệ cũ còn current có thể tiếp tục được hiển thị sau
một lượt provider lỗi; lượt lỗi không tự xóa cảnh báo cũ. BA workflow không đổi.

Offline runner có ba method độc lập `rule`, `llm_only`, `hybrid`; unit round-trip xác
minh cùng evaluation IDs. LLM-only phân loại mọi cặp của split; Hybrid theo retrieval
K và bỏ rule-positive trước gọi provider. Pool candidates không có sample label vẫn
có thể phát sinh token, phải được tính chi phí. Không xem reused cache là timing run
Hybrid độc lập. Chưa có semantic LLM/Hybrid result thật.

## Dataset và bước BA thực hiện

[Integrity receipt](verification/pre_e2e_20261202/dataset-integrity.json):240 synthetic,
168 development/72 test,0 real,0 human-confirmed. SHA256 giữ nguyên
`94a18db20020bd627a654ea3ea8a75433c4a2557d328d5f1f7bedb636984ca55`.
Kiểm tra toàn bộ240 rows của blind CSV khớp ID/A/B/context/segment/group/split;
không xem nhãn test để tuning hoặc sửa detector.

[Workbook BA trống](../backend/evaluation/annotation/con_v1_blind/ba_review_blank.xlsx)
có2 sheets, wrap/freeze/filter, dropdown label/certainty, text formatting chống formula
execution; không proposed_label, không hidden answer sheet, không review điền sẵn.
CSV blind cũ giữ nguyên. [Hướng dẫn BA](contradiction_annotation_guide.md):

1. R1/R2 tạo bản sao riêng, đánh giá độc lập trên development; điền label, rationale,
   reviewer, timestamp timezone và LOW/MEDIUM/HIGH. Không lấy nhãn đề xuất làm đáp án.
2. Giữ nguyên source fields, xử lý bất đồng/adjudication và ghi agreement; tooling không
   tự xác thực danh tính hoặc chứng nhận độc lập.
3. Export từng sheet thành CSV UTF-8; import vào dataset version mới. Import validate
   trước khi ghi, từ chối unknown/duplicate/source changes/invalid reason/time/certainty;
   không tự điền nhãn. Dữ liệu mock CONFIRMED trong unit tests chỉ ở tmp_path.
4. Chốt code/prompt/K/budget trên development; evaluator độc lập gán nhãn72 test và giữ
   kín cho tới khi freeze. Import test từ version đã có nhãn development; không đổi split.

Metrics đã kiểm chứng bằng tests, báo tử/mẫu số:

- Precision=TP/(TP+FP); Recall=TP/(TP+FN); F1=2TP/(2TP+FP+FN); denominator0 trả null.
- Operational warning: abstain/UNCERTAIN/error/no-retrieval là không cảnh báo, positive
  vẫn FN, negative có thể TN; selective metrics tách riêng, không giấu sample khó.
- Gold UNCERTAIN không có binary truth nên ngoài matrix2x2, còn trong accounting/CSV;
  không loại nó khỏi tổng sample count. Unknown label bị từ chối.
- Binary coverage=decided_binary/binary_eligible; all-sample coverage=decided_all/N.
  Recall@K=retrieved_gold_positive/all_gold_positive; report IDs missed before classifier.
  Model UNCERTAIN, ABSTAIN, skipped-budget, missing output, provider error tách trạng thái.

Re-run Rule-only trên development dùng nhãn **đề xuất**, chưa là số liệu khóa luận:
TP6/FP0/TN84/FN50, binary140, gold UNCERTAIN28, abstain162/168, coverage6/140;
Precision6/6=1; Recall6/56=0,107143; F1=12/62=0,193548; Recall@10=28/56=0,5.
Không đánh giá nhãn test hoặc điều chỉnh thuật toán. Workbook/import sẵn sàng;
ground truth/independent agreement/real-world validity còn thiếu.

Dry-run configured adapter **không tạo provider**: development LLM-only168 planned
calls; Hybrid134, gồm93 candidate chưa có nhãn. Usage/latency/cost provider thật chưa
có, không zero-fill. Chi tiết preflight và lệnh đã có ở
[reliable_hybrid_evaluation.md](reliable_hybrid_evaluation.md).

Sau khi đủ nhãn + phê duyệt chi phí/export, cấu hình key/model trong shell riêng,
dry-run trước và chọn max-pairs theo **mọi** planned call. Ví dụ chưa được thực hiện:

```sh
cd backend
# Chỉ sau khi split test đã CONFIRMED và có phê duyệt chạy provider thật:
python3 -m evaluation.contradictions collect --method llm_only --adapter configured \
  --dataset /tmp/con-reviewed-v3.jsonl --split test --max-pairs 300 \
  --allow-paid --allow-external --total-timeout 1200 --output /tmp/test-llm-v1.json
python3 -m evaluation.contradictions collect --method hybrid --adapter configured \
  --dataset /tmp/con-reviewed-v3.jsonl --split test --k 10 --max-pairs 300 \
  --allow-paid --allow-external --total-timeout 1200 --output /tmp/test-hybrid-v1.json
python3 -m evaluation.contradictions evaluate --method all \
  --dataset /tmp/con-reviewed-v3.jsonl --split test --k 10 \
  --predictions /tmp/test-llm-v1.json --hybrid-predictions /tmp/test-hybrid-v1.json \
  --output /tmp/test-comparison-v1.json
```

Freeze exact model/prompt/code, timeout/budget/retries/pricing; giá và usage chưa có thì
cost null. Có key không đồng nghĩa đã cho phép export/gọi provider. Không rerun paid
run bị ngắt một cách tự động. Báo latency/tokens/cost mọi call, kể cả distractor và error.

## OCR và tồn đọng

[Thiết kế OCR MVP](ocr_mvp_design.md) so sánh Tesseract/PaddleOCR/Docling/Cloud Vision,
đề xuất Tesseract vie+eng local + PDF renderer + preview review bắt buộc; xử lý nhiều
cột với phạm vi hạn chế. Có kế hoạch CER/WER/boundary/exact Feedback F1, resource bounds
và provenance versioning. Chưa cài/chạy/benchmark OCR; chưa có số chất lượng/tốc độ.

Chưa có Browser E2E evidence cho lượt này, toàn PostgreSQL suite chưa được chạy,
migration chưa thử với bản sao dữ liệu thực. Dataset chưa human-confirmed; synthetic
template tương quan; semantic/provider performance và export approval còn thiếu.
Đây là các giới hạn trước số liệu chính thức, không phải lý do tự mở rộng phạm vi.

## An toàn và checklist Manual

Không query/write/migrate/reset/drop/cleanup DB5432/55445/55450, không chạm DB GAP Manual,
không gọi API/business mutation trên5180/18006. Trước/sau, chỉ lsof/ps để đối chiếu:
GAP backend PID32614/frontend PID32616 và start time không đổi. Các port PostgreSQL được
bảo vệ không có listener ở baseline lượt này; không vì thế tự khởi động Docker/DB cũ.
[Safety receipt](verification/pre_e2e_20261202/safety-after.json).

1. Dùng **http://127.0.0.1:5180/login** và tài khoản TEST riêng trong hướng dẫn
   [Gap347 Manual](gap347_manual_recheck.md). Không đổi endpoint hoặc chạy seed lại.
2. Gap4 create/edit/save/reopen/cancel/clear; NEW đã dùng phải metadata read-only.
3. Gap3 OPEN → reason required → Dismiss → history/actor/time → rerun OPEN mới.
4. Gap7 HIGH CURRENT → ack+reason; OUTDATED phải revalidate; no-validation vẫn chặn.
5. Ghi PASS/FAIL/IDs/bằng chứng Browser; fixture HIGH không là semantic LLM test. Sau
   khi chốt các bài mới làm BA annotation/freeze và xin phép experiment provider thật.

Các bài Manual chưa bị tiêu thụ bởi automated tests; chúng chỉ chạy DB disposable55452
và SQLite temp. Lượt này không restart Manual hoặc tự nạp schema0018 vào Manual0017.

File thay đổi riêng lượt này:2 ORM models nêu trên; tests/postgres_safety.py,
tests/unit/test_postgres_test_safety.py, tests/integration/test_validation_locking_postgres.py,
test_pre_e2e_postgres.py, manual_e2e/pre_e2e_postgres.py; evaluation/review_workbook.py,
test_review_workbook.py và workbook; annotation guide, tài liệu này/OCR/receipts.
Những thay đổi Hybrid/Gap347 từ lượt trước được giữ nguyên.
