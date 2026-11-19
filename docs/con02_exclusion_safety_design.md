# CON-02 — Audit an toàn và thiết kế cần duyệt

Ngày audit: 2026-11-17. Phương án A sau đó đã được người dùng duyệt và triển khai.
Xem [CON-02 Option A implementation](con02_option_a_implementation.md) để biết trạng thái
hiện hành. Các mục dưới giữ lại kết quả audit/thiết kế tại thời điểm trước triển khai.

Yêu cầu CON-02 quy định: nếu chưa bảo đảm Feedback bị loại không tiếp tục được dùng
như evidence có hiệu lực thì không triển khai loại trừ một phần. Audit đã xác minh
điều kiện này xảy ra với kiến trúc hiện tại. Tài liệu này là kết quả chuẩn bị an toàn,
không phải tuyên bố CON-02 đã PASS hoặc đã có chức năng review.

Không thêm cờ bị bỏ sót ở các reader, không dùng ARCHIVED/is_noise làm loại trừ,
không tạo quyết định KEEP_* rồi chỉ lưu ghi chú mà không thực sự ngăn sử dụng evidence.
Chưa thêm riêng một luồng NEEDS_CLARIFICATION vào schema/API vì cần thống nhất lifecycle
của case và quyết định sau làm rõ, tránh phải đổi contract ngay sau đó.

## 1. Những điều đã xác minh từ source

Các vị trí bên dưới phản ánh source lúc audit, không phải bằng chứng runtime PostgreSQL.

| Luồng | Bằng chứng | Hành vi hiện tại và tác động CON-02 |
|---|---|---|
| CON-01 | `backend/app/modules/feedback/contradictions.py:149,205`; `frontend/src/app/components/FeedbackContradictions.tsx:8` | Cặp tính khi đọc, UUID tăng dần; không có conflict ID, review revision hoặc decision history. Cặp có thể biến mất sau sửa/archive. UI chỉ đọc. |
| Feedback | `backend/app/db/models/feedback.py:51`; `backend/app/db/models/enums.py:17` | Chỉ NEW/ANALYZED/ARCHIVED và is_noise; chưa có exclusion độc lập. Nguồn IMP-01–04 không phải trạng thái hiệu lực evidence. |
| Enqueue Analysis | `backend/app/modules/analysis/service.py:85` | NEW_ONLY chọn NEW; SELECTED kiểm tra Project, NEW và reservation. Chưa có exclusion predicate. |
| Worker Analysis | `backend/app/modules/analysis/dispatcher.py:174` | Khóa/reload Feedback, so snapshot và NEW; sau AI mới publish Matching. Cần recheck eligibility mới, không chỉ enqueue. |
| Matching candidate | `backend/app/modules/analysis/need_matching/policy.py:55`; `pipeline.py:86` | Candidate pool lấy Need CANDIDATE/CONFIRMED theo title/description; loại Feedback khỏi query không tự thay đổi Need đã sinh từ Feedback đó. |
| Matching BA resolve | `backend/app/modules/analysis/need_matching/service.py:67` | Khóa Feedback → Project → Need → proposal; LINK_EXISTING/CREATE_NEW kiểm tra ANALYZED, snapshot, VETO. Không có exclusion guard. VETO không phải quyết định loại Feedback toàn cục. |
| Tạo/link Need nội bộ | `backend/app/modules/needs/service.py:267,300` | Kiểm tra tồn tại và cùng Project; thêm FeedbackNeedLink, chưa có chính sách exclusion. |
| Generation | `backend/app/modules/analysis/service.py:182`; `dispatcher.py:275,680` | Kiểm tra Need CONFIRMED/chưa có Requirement; `_need_data(include_feedback=True)` truyền tất cả linked Feedback, kể cả ARCHIVED. |
| Validation grouping | `backend/app/modules/analysis/dispatcher.py:338` | Lấy toàn bộ FeedbackNeedLink của source Needs; không lọc theo ARCHIVED hoặc exclusion. Archive không giải quyết đường này. |
| Independent retrieval | `backend/app/modules/analysis/validation_evidence.py:48` | Lấy cùng Project, loại ARCHIVED, có NEW; chưa có exclusion độc lập. Phải giữ retrieval độc lập với grouping và thuật toán Gap 1. |
| Validation publication | `backend/app/modules/analysis/dispatcher.py:456` | Sau AI khóa Requirement để publish; không có khóa/epoch exclusion evidence. Worker fencing bảo vệ quyền sở hữu run, không chứng minh eligibility của evidence chưa thay đổi. |
| Validation CURRENT / Approve | `backend/app/modules/requirements/validation_snapshot.py:13,33`; `requirements/service.py:269,409` | CURRENT kiểm tra nội dung title/description/type, run binding và Reopen. Chưa xét hiệu lực Feedback. Loại evidence sau Validation không tự làm CURRENT đổi. |
| Revision suggestion | `backend/app/modules/requirements/router.py:174,211` | Đồng bộ gọi AI với toàn bộ FeedbackNeedLink; không có reservation AnalysisRun cho lời gọi này. Chỉ chặn RUNNING AnalysisRun không bao phủ đường revision. |
| Need detail/count/trends | `backend/app/modules/needs/router.py:31`; `needs/service.py:102,343` | Supporting feedback và evidence count lấy tất cả links. Phải phân biệt lịch sử liên kết và evidence đang hiệu lực. |
| Requirement evidence | `backend/app/modules/requirements/router.py:396` | Trả tất cả Feedback từ linked Needs. Không thể âm thầm tiếp tục gọi các Feedback bị loại là hỗ trợ hiện hành. |
| Feedback detail/similarity | `backend/app/modules/feedback/router.py:265`; `feedback/service.py:310` | Giữ thông tin link/similarity lịch sử; nếu thêm exclusion phải gắn nhãn, không xóa lịch sử hoặc coi similarity là quyết định BA. |
| Report/Baseline/Export | `backend/app/modules/reports/repository.py:26,34,43`; `reports/service.py:349,61` | Live report đếm linked Feedback; baseline mới snapshot live report. Baseline cũ phải giữ nguyên, live report cần tách historical/eligible counts. |
| Xóa/Undo | `backend/app/modules/feedback/service.py:285`; `feedback/import_batches.py:141,199` | Hard-delete NEW kiểm tra một số dependency; Undo quét FK và historical references, gate Project rồi khóa Feedback. Thêm review history phải chặn xóa/Undo có liên quan bằng lỗi nghiệp vụ rõ ràng. |
| Gap 5 review | `backend/app/db/models/enums.py:94`; `db/models/review_decision_event.py:30`; `modules/review_decisions/statistics_service.py:71` | Chỉ User Need/Requirement và CONFIRMED/REJECTED/APPROVED/REOPENED. Không nhét CON-02 vào bảng này hoặc làm sai thống kê confidence. |
| Authorization | `backend/app/modules/projects/service.py:39` | Tái sử dụng VIEWER để đọc, EDITOR/OWNER để xử lý; Project archived chỉ đọc. Không chỉ ẩn nút frontend. |

Public form/import/manual creation vẫn tạo Feedback qua các đường hiện có; không cần
tự gán exclusion. Các màn hình lịch sử import, origin và bộ lọc phải tiếp tục đọc được
bản gốc, không được xóa Feedback hoặc thay nguồn để thực hiện CON-02.

Consistency check hiện xét Need CONFIRMED và Requirement chưa ARCHIVED, không trực tiếp
đọc Feedback (`analysis/dispatcher.py:597`). Nếu Need bị ảnh hưởng bởi exclusion vẫn
CONFIRMED, quyết định eligibility của Need cũng ảnh hưởng đến kết quả này.

## 2. Vì sao chưa thể bật KEEP_* an toàn ngay

1. **Archive không tương đương loại trừ.** Chặn independent retrieval nhưng Generation,
   grouping evidence và revision vẫn dùng link cũ. is_noise cũng không phải exclusion.
2. **Feedback đã có hậu duệ.** Ngay cả khi lọc raw Feedback khỏi mọi context, title/
   description Need đã tạo từ Feedback vẫn có thể được Matching/Generation sử dụng.
   Khi chỉ còn evidence bị loại, chưa có chính sách cho Need đã CONFIRMED hoặc
   Requirement đã APPROVED. Tự Reject/Reopen/đổi nội dung chúng sẽ là thay đổi nghiệp vụ.
3. **Validation đã COMPLETED vẫn có thể CURRENT.** Không được sửa input_snapshot,
   ValidationEvidenceLink, ReviewDecisionEvent hoặc RequirementVersion để giả rằng
   Feedback chưa từng được dùng. Nhưng cũng không thể tiếp tục coi kết quả đó là xác
   nhận evidence hiện hành mà không có chính sách freshness mới.
4. **Đang có AI xử lý.** Cần bảo vệ enqueue, capture, publication và synchronous revision,
   không chỉ filter tại UI hoặc worker startup. Lease/fencing không thay thế eligibility.
5. **Một Feedback có nhiều cặp.** KEEP_A ở cặp thứ hai không được tự khôi phục A đã bị
   loại ở cặp trước. Cần chốt hiệu lực toàn Project hay chỉ trong một cặp. Đề xuất
   exclusion toàn Project theo Feedback ID và không tự khôi phục trong CON-02.

Đây là thiếu chính sách cho hiệu lực và dữ liệu hậu duệ, không phải lỗi của CON-01
read-only detector theo phạm vi cũ. Chưa sửa AUD-001 hoặc lifecycle để lách điểm chặn.

## 3. Hai phương án cần chọn

### A. Bản đầu giới hạn, đề xuất ưu tiên

- Cho KEEP_A_EXCLUDE_B / KEEP_B_EXCLUDE_A khi **Feedback bị loại là NEW và chưa từng
  có dependency hoặc được dùng trong snapshot AI có thể truy vết**.
- Nếu đã có AnalysisRun, MatchingProposal, similarity/link/evidence/history hoặc không
  kiểm chứng được legacy snapshot: trả 409 có reason/impact summary. Không xóa,
  không giả đánh dấu loại trừ; vẫn cho NEEDS_CLARIFICATION.
- Chưa cho loại Feedback ANALYZED hoặc Feedback đã được validation dùng, kể cả relation
  IRRELEVANT. Đây là giới hạn minh bạch của bản đầu, cần người dùng duyệt.
- Tất cả luồng mới vẫn dùng eligibility predicate và publication guard. Giới hạn này
  không có nghĩa chỉ sửa một query. Không có thay đổi hồi tố với Need/Requirement.
- Nếu có công việc AI/resolution cạnh tranh mà chưa xác minh an toàn: 409, BA thử lại
  sau; không giữ khóa trong khi chờ AI.

Ưu điểm: không cần tự quyết định trạng thái hậu duệ, giữ nguyên hiệu lực lịch sử.
Hạn chế: nhiều cặp đã phân tích chỉ có thể ghi nhận cần làm rõ, chưa loại ngay.

### B. Cho loại cả Feedback đã sử dụng

Cần duyệt thêm trước khi code:

- Need chỉ còn evidence bị loại: vẫn giữ snapshot/status nhưng phải được gắn hold
  nghiệp vụ và chặn Matching/Generation/Confirm, hay quy trình review mới nào?
- Requirement liên quan, nhất là APPROVED: chỉ cảnh báo, hold việc sử dụng trong baseline
  mới, hay bắt buộc human Reopen? Không tự Reopen theo suy đoán.
- Bổ sung evidence-eligibility freshness/epoch hoặc dependency binding cho Validation
  mới và current-state projection. Quy định rõ COMPLETED lịch sử khác CURRENT hiện tại.
- Khi exclusion thay đổi trong lúc AI chạy, publication phải bị chặn/đánh outdated
  bằng quy tắc đã chốt; giữ snapshot và run gốc, không thay bằng evidence live mới.
- Quy định run legacy thiếu dependency snapshot: fail closed, không backfill provenance.
- Live reports/baseline mới ghi rõ evidence bị loại và downstream hold; baseline cũ
  vẫn snapshot cũ, không rewrite.

Không triển khai B chỉ bằng thêm is_excluded vào Feedback và filter independent retrieval.

## 4. Thiết kế persistence đề xuất — chưa tạo model/migration

Giữ nguyên FeedbackStatus và Feedback gốc. Dùng ba phần có mục đích khác nhau:

1. `feedback_conflict_cases`: project_id; feedback_a_id/feedback_b_id là UUID canonical
   tăng dần; unique(project_id,a,b); case revision; trạng thái UNREVIEWED /
   CLARIFICATION_REQUIRED / RESOLVED; current snapshot fingerprint; timestamps.
   Đây là current projection có optimistic concurrency, không phải event bất biến.
2. `feedback_conflict_review_events`: append-only; case_id, project_id, sequence,
   resolution, kept_feedback_id/excluded_feedback_id (nullable cho clarification),
   reviewer_id, decided_at, review_note, full pair snapshots, detector version, reason/
   analysis evidence và before/after case revision. Unique(case_id,sequence).
   Không giả gán AnalysisRun hay confidence: CON-01 detector không phải AI run.
3. `feedback_exclusions`: current exclusion theo Feedback, gắn event chính xác; một
   active exclusion cho mỗi Feedback. Chỉ ghi khi KEEP_* thực sự thành công, cùng
   transaction với event/case. Không dùng nhãn ARCHIVED để thay trạng thái này.

FK RESTRICT bảo vệ Project/Feedback/reviewer/history; composite FK bảo đảm cùng Project.
Nếu cần unique Feedback(id,project_id) để FK composite, migration mới bổ sung constraint
đó (id hiện đã unique), không sửa migration cũ. CHECK canonical pair a<b, khác ID;
resolution mapping đúng retained/excluded IDs; nonblank trimmed note bắt buộc KEEP_*;
clarification không ghi exclusion. Không tạo note giả. Đề xuất note clarification
không bắt buộc, cần chốt khi duyệt contract.

Event snapshots gồm nội dung raw, context, audience, status, nguồn đã xác minh và IDs
tại thời điểm review; không mượn content live khi mở lịch sử. PostgreSQL trigger chống
UPDATE/DELETE event như Gap 5; không tuyên bố chống TRUNCATE với owner/superuser.

Feedback có event phải được giữ khi hard-delete/Undo; không cascade lịch sử. Cần
business guard để trả 409 dễ hiểu thay vì để FK gây 500. Archive không xóa event.

Không tạo ReviewDecisionEvent Gap 5 hoặc gán AI confidence cho quyết định CON-02.

## 5. Transaction và concurrency đề xuất

- Resolve theo case ID và expected revision/fingerprint, không tin thứ tự A/B client.
- Fingerprint bao gồm raw content/context/segment/status/updated_at của hai Feedback,
  Project, detector version và review revision; recheck sau khi lấy khóa.
- Đầu tiên authorize EDITOR/OWNER và active Project; recheck khi đã lấy khóa.
- Lấy full Project gate NOWAIT rồi hai Feedback theo UUID với NOWAIT; không chờ Feedback
  đang bị Matching/worker giữ trong khi giữ Project. Matching hiện dùng thứ tự ngược
  Feedback → Project; không được chỉ thêm blocking Project → Feedback một cách ngây thơ.
- Recheck active reservations, dependencies, pair còn hợp lệ và exclusion của cả hai
  bên. Khi busy/stale/đã xử lý: 409, rollback không có event/exclusion một phần.
- Khóa hoặc tạo case có unique pair; so revision; insert event và exclusion, cập nhật
  case, commit một lần. Request BA thứ hai phải reload và 409 nếu revision cũ.
- NEEDS_CLARIFICATION không loại phản hồi, không đổi NEW/ANALYZED, không tự chặn pipeline.
  BA có thể quyết định tiếp sau làm rõ bằng revision mới; event cũ không bị ghi đè.
- KEEP_* không tự phục hồi Feedback đã bị loại bởi cặp khác. Chưa làm restoration CON-04.
- Không network I/O trong transaction review. Giữ AUD-004 claim/lease/fencing; bổ sung
  eligibility recheck, không coi worker token là token của eligibility evidence.
- Synchronous revision không có reservation AnalysisRun: phải bind/recheck eligibility
  khi tạo suggestion nếu áp dụng chính sách B. Không khẳng định project active-run gate
  tự bao phủ được đường này.

Thứ tự khóa và NOWAIT phải được chứng minh bằng PostgreSQL sessions độc lập và
pg_blocking_pids/Events/Queue, không chỉ SQLite hoặc sleep.

## 6. Eligibility chung và các reader phải đổi đồng bộ

Đề xuất helper SQL/domain duy nhất: `not_exists(active_exclusion_for_feedback)`;
status predicates từng workflow hiện có vẫn giữ nguyên. Không biến score, VETO,
ARCHIVED hoặc is_noise thành exclusion.

- Analysis NEW_ONLY/SELECTED, input capture, worker trước AI và publication.
- Matching automatic publication và BA LINK_EXISTING/CREATE_NEW; internal create/link.
- Candidate Need pool và Generation context theo policy downstream đã duyệt.
- Validation grouping **và** independent retrieval; union allowlist lấy từ hai tập
  hiệu lực đã được backend capture, giữ thuật toán retrieval không đổi.
- Revision context và publication/current projection nếu policy B.
- Need evidence detail/count/trends và Requirement evidence: trả/label rõ historical
  versus eligible; lịch sử vẫn đọc được, không xóa FeedbackNeedLink.
- Live report, traceability và baseline mới: không gọi excluded IDs là supporting
  evidence đang hiệu lực; số historical/eligible phải phân biệt. Baseline cũ bất biến.
- Feedback detail/list/import detail/origin/similarity/CON-01: vẫn đọc bản gốc, hiển thị
  exclusion riêng và lịch sử quyết định. Chưa cần trang CON-03.
- Public form/manual/import creation: không tạo exclusion hoặc provenance giả;
  imported manifests và IMP-04 source/date semantics giữ nguyên.
- Delete/Undo: giữ nguyên bản gốc và event bằng business guard + FK RESTRICT.

## 7. API/UI dự kiến — chưa triển khai

Giữ GET potential-contradictions tương thích; bổ sung optional case/review metadata,
snapshot token và capability/reason khi không thể loại. Cặp không còn được detector
nhận diện không được làm mất lịch sử case đã lưu.

API project-scoped dự kiến:

- GET `/feedback/contradiction-reviews` — cases/history có pagination ổn định.
- GET `/feedback/contradiction-reviews/{case_id}` — pair snapshots, history, eligibility.
- POST `/feedback/contradiction-reviews/resolve` — pair IDs hoặc case ID, expected token,
  resolution và note; backend canonicalize/map IDs và tự xác định bên bị loại.

Contract cuối chốt sau khi chọn A/B. Không có API sửa/xóa event. VIEWER đọc;
EDITOR/OWNER resolve; foreign Project/missing case 404, không role 403, stale/busy/
dependency/already-resolved/keep-excluded 409, thiếu note hợp lệ 422.

UI trong CON-01: Xem xét mâu thuẫn; A/B có nhãn nhất quán với canonical server IDs;
lý do/evidence; ba lựa chọn, note, xác nhận; reviewer/time/status thật từ API.
Nếu policy A chặn KEEP_*: disable kèm lý do dependency, vẫn cho NEEDS_CLARIFICATION.
Không hiện thông báo “đã loại” khi chỉ ghi nhận ý định. 409 giữ draft, refetch trạng thái,
không tự submit lại. Viewer không có nút apply; backend vẫn bắt buộc authorize.

## 8. Migration và file dự kiến

Đã đọc graph từ file: head `20261116_0014`, chưa có revision `_0015`.
Có thể dùng revision mới 0015 sau khi được duyệt; **chưa tạo/chạy migration**.
Không sửa 0009/0010/0011/0012/0013/0014; không backfill event giả hoặc exclusion cũ.

Files dự kiến khi triển khai, không phải danh sách file đã sửa:

- `backend/app/db/models/feedback_conflict*.py`, registry; migration 0015 mới.
- Module conflict review schemas/service/repository/router trong `modules/feedback/`.
- `feedback/contradictions.py`, `feedback/service.py`, `feedback/import_batches.py`.
- Shared eligibility/dependency helper và các entry points ở mục 6: analysis service,
  dispatcher, need_matching policy/pipeline/service, validation_evidence, needs service/
  router, requirements service/router, reports repository/service theo A/B.
- Frontend FeedbackContradictions, API client, DTO, i18n; exclusion badge tại Feedback
  Detail; thay đổi tối thiểu các current-evidence labels cần thiết, không trang CON-03.
- API/unit/concurrency/integrity/UI tests, test safety allowlist cho disposable mới.

## 9. Kiểm thử đã làm và kế hoạch nghiệm thu

Audit probes đã chạy trong SQLite `:memory:` với dữ liệu tổng hợp, không AI/provider:

1. `_need_data(include_feedback=True)` vẫn có Feedback ARCHIVED: xác minh PASS.
2. Independent retrieval cùng Project không lấy ARCHIVED nhưng có NEW: PASS.
3. `validation_is_current` có thể True khi snapshot trước đó chứa Feedback hiện đã
   ARCHIVED và nội dung Requirement không đổi: PASS.

Đây là **3 probe cho hành vi hiện trạng**, không phải 3 test tính năng CON-02 PASS.
Runner tạm `/tmp/reqforge_con02_safety_probe.py`; không ghi dữ liệu vào PostgreSQL.
Kiểm tra tĩnh `ruff check .`, `git diff --check` và whitespace tài liệu: PASS.
Chưa chạy backend/frontend regression, typecheck/build hoặc PostgreSQL cho CON-02 vì
chưa thay runtime. Không dùng kết quả 286 PASS cũ để tuyên bố CON-02 đã được kiểm chứng.

Sau khi duyệt A/B, phải có tests cho:

- KEEP_A/KEEP_B và mapping canonical; clarification không exclusion; note trim/Unicode.
- Cùng Project, nonmember, Viewer read-only, archived Project, IDs trùng/cross-project.
- Concurrent BA cùng revision chỉ một commit; rollback không event/exclusion/case lệch.
- Feedback edit/archive/delete/Undo cạnh tranh: stale/busy 409, không mất raw Feedback.
- Exclusion trong tất cả entry points; NEW_ONLY lẫn SELECTED; pending run/retry/fencing;
  candidate pool, existing matching proposal, grouping và independent evidence.
- Policy A: reject dependency kể cả historical/FAILED run/IRRELEVANT evidence, legacy
  không kiểm chứng được; vẫn cho clarification. Không xử lý hậu duệ bằng cách bịa trạng thái.
- Policy B: downstream hold/current projection, Validation đang chạy, synchronous
  revision và Approved Requirement theo chính sách được duyệt.
- Old AI input/output/evidence snapshot, Need links, Gap 5 events, Requirement versions
  và baselines không đổi; lịch sử mới append-only, xóa/Undo không cascade.
- Nhiều cặp dùng cùng Feedback; KEEP không tự phục hồi exclusion khác.
- UI confirmation, note validation, disable submit, role, 409 giữ draft/refetch,
  loading/empty/error/history và các regression CON-01/IMP-01–04/Gap 1/2/5/6.

PostgreSQL chỉ dùng container/port/database disposable **mới** (có thể xét 55440 nếu
vẫn trống lúc triển khai), không tái sử dụng CON-01 55439 hoặc bất kỳ TEST/Manual cũ.
Xác minh identity/revision/schema/mount/cleanup guard trước mỗi suite.

## 10. Điều kiện tiếp tục

Cần duyệt **A (chỉ Feedback NEW chưa từng sử dụng; có dependency trả 409)** hoặc **B
(loại cả Feedback đã dùng, cần chính sách downstream/evidence freshness)** trước khi
triển khai KEEP_* và schema/API chung. NEEDS_CLARIFICATION không tự tương đương loại trừ.

Trong lượt audit này chỉ thêm tài liệu; không sửa runtime, frontend, tests hay migration.
Không kết nối Docker/PostgreSQL, không đụng port 5432/55432/55433/55434–55439, không
restart Manual 18001/5175, không đọc secret, không gọi AI, commit, push hoặc deploy.
