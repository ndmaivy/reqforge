# ReqForge Gaps 3 4 7 và giải thích các thuật toán hiện tại

Audit bổ sung và bài tái hiện an toàn: [Gap3/4/7 Manual recheck](gap347_manual_recheck.md).
Đã nối editor metadata cho NEW, bổ sung unused-history guard riêng cho metadata và
tách scope Consistency/Validation. HIGH được kiểm thử bằng provider fixture TEST qua
Validation pipeline; không nâng severity của stub chung hoặc ghi DB Manual trực tiếp.

Gap 3 lưu quyết định dismiss có lý do; Gap 4 bổ sung metadata nguồn có cấu trúc; Gap 7 bắt buộc lý do khi phê duyệt với High Issues đang mở. Migration `20261123_0017` kế thừa `20261118_0016`, chỉ thêm các cột nullable và một index. Không backfill hoặc sửa lịch sử cũ. Môi trường Manual revision 0016 phải được nâng cấp theo quy trình được duyệt trước khi kiểm thử đầy đủ các chức năng mới; lượt triển khai này không nâng cấp hoặc restart Manual.

## Gap 3 Dismiss Consistency Finding

`POST /api/v1/projects/{project_id}/consistency-findings/{finding_id}/dismiss` nhận `{ "reason": "Lý do có nội dung" }`. Chuỗi được trim, dài tối đa 2000 ký tự. Body thiếu, null, trống hoặc chỉ whitespace trả 422. Chỉ EDITOR/OWNER trong Project được xử lý; VIEWER được đọc.

Service lấy `FOR UPDATE` trên đúng Finding trong Project, reload trạng thái, chỉ cho phép `OPEN → DISMISSED` hoặc `OPEN → RESOLVED`. Quyết định dismiss lưu `resolution_note`, `resolved_by_id`, `resolved_at` cùng transaction. Request đến sau kiểm tra lại trạng thái và nhận 409 nếu Finding đã đóng. Lỗi commit rollback cả status và metadata quyết định.

API danh sách hiện có và API chi tiết mới `GET /api/v1/projects/{project_id}/consistency-findings/{finding_id}` trả thêm các trường trên, `evaluation_snapshot`, `evaluation_fingerprint`, `related_dismissals`. Giao diện Analysis yêu cầu lý do trong dialog, giữ draft khi lỗi và cho xem chi tiết/lịch sử ở cả Finding mở và đã đóng. Backend cũ không trả contract lý do thì nút dismiss bị vô hiệu hóa, tránh tưởng đã lưu lý do.

### Finding tương đương qua nhiều lần kiểm tra

Mỗi Finding mới lưu snapshot riêng và SHA-256 của JSON được canonical hóa. Snapshot chứa phiên bản policy `consistency_equivalence_v1`, Project, loại Finding, ID/nội dung/trạng thái đối tượng, thời gian cập nhật, liên kết Need–Requirement và nội dung/metadata/status/exclusion của Feedback nguồn nếu Finding thuộc Need.

Chỉ liên kết dismiss trước đó khi cùng Project, cùng đối tượng, cùng loại Finding và cùng fingerprint. Requirement hoặc evidence thay đổi tạo fingerprint khác. `updated_at` cũng là điều kiện bảo thủ: metadata thay đổi có thể làm mất liên kết tương đương dù nội dung giống nhau. Finding cũ thiếu snapshot không được suy đoán tương đương.

**Không tự động ẩn hoặc dismiss Finding mới**, kể cả fingerprint trùng. Lịch sử tương đương chỉ giúp BA xem lý do trước. Giữ cơ chế cũ: lần Consistency Check mới thay các Finding OPEN cũ bằng RESOLVED và tạo Finding OPEN mới; nó không sửa các Finding đã được người dùng dismiss/resolve. Finding được thay thế bởi hệ thống có reviewer null; UI không suy đoán người đã quyết định hoặc dùng `updated_at` làm thời điểm lịch sử chưa biết.

Không thêm API sửa/xóa lịch sử. Gap 3 hiện bảo vệ terminal transition ở application layer; không tuyên bố bảng Consistency Finding có bảo vệ append-only PostgreSQL giống Review Decision Events. Chính sách FK/xóa đối tượng cũ không được thay đổi trong mốc này.

Bằng chứng: `backend/app/modules/analysis/{service,dispatcher,finding_history,router,schemas}.py`, `frontend/src/app/components/{Analysis,FindingDismissDialog}.tsx`.

## Gap 4 Metadata riêng của nguồn Feedback

| Thành phần | Ý nghĩa và cách lưu |
| --- | --- |
| `Feedback.source` | Kênh thu thập hiện có, ví dụ Interview/Survey/Support. Không đổi ý nghĩa hoặc chuẩn hóa ngầm giá trị cũ. |
| `context`, `notes` | Văn bản ngữ cảnh/ghi chú hiện có. Không suy đoán cấu trúc từ dữ liệu cũ. |
| `Feedback.source_metadata` | JSONB nullable mới, mô tả có cấu trúc do người dùng chủ động cung cấp. |
| `import_batch_id`, `origin`, `source_snapshot` | Provenance của file và snapshot lúc xác nhận Import: tên file, batch, ordinal/trang/vị trí, nội dung trích xuất. Độc lập với metadata nguồn và không bị ghi đè. |

Schema metadata phiên bản 1 chỉ nhận các trường:

- `reference_code`: tối đa 120 ký tự mã tham chiếu; không nhận email hoặc URL chứa query/token.
- `survey_name`: tối đa 160 ký tự tên khảo sát không nhạy cảm.
- `question_code`, `session_code`: tối đa 80 ký tự mã câu hỏi/phiên, không phải danh tính người tham gia.
- `product_version`: tối đa 80 ký tự.
- `platform`: WEB/MOBILE/DESKTOP/OTHER hoặc null.
- `rating`: số nguyên strict từ 1 đến 5; boolean và chuỗi số bị từ chối.

Object chỉ nhận các khóa cho phép, không nhận cấu trúc lồng tùy ý. JSON sau validation giới hạn 2048 byte UTF-8. Không tự thu thập danh tính, email, mật khẩu, token hoặc nội dung cuộc phỏng vấn. Các trường tên vẫn là văn bản do người dùng nhập: giao diện hướng dẫn không nhập PII; đây không phải một cơ chế DLP tổng quát.

POST/PATCH Feedback hiện có nhận thêm `source_metadata`; GET/list trả lại. Quyền ghi giữ nguyên EDITOR/OWNER, chỉ sửa Feedback NEW chưa bị loại. PATCH bỏ qua metadata giữ nguyên; `source_metadata: null` xóa metadata hiện tại mà không đụng provenance Import. Legacy không có metadata trả null. Không tự suy ra nguồn manual từ cột này.

Form tạo Feedback bổ sung các trường tùy chọn, chi tiết Feedback hiển thị metadata riêng khỏi Nguồn phản hồi. Mã tham chiếu của lần nhập thủ công mới được lưu trong metadata thay vì trộn vào notes; notes cũ không bị chuyển đổi. CSV/XLSX/DOCX/PDF tiếp tục quy trình preview, Import Batch, Undo và filtering hiện có; không tự trích xuất metadata nguồn đặc thù từ tài liệu. Metadata mới được snapshot trong context AI tương ứng, không tham gia công thức matching. Snapshot Feedback legacy/PENDING không có metadata vẫn giữ shape cũ khi giá trị null.

Bằng chứng: `backend/app/db/models/feedback.py`, `backend/app/modules/feedback/schemas.py`, `backend/app/modules/analysis/need_matching/policy.py`, `dispatcher._feedback_data`, `frontend/src/app/components/FeedbackSourceMetadata.tsx`.

## Gap 7 Phê duyệt Requirement

| Điều kiện tại thời điểm lấy khóa Requirement | Kết quả |
| --- | --- |
| Validation thiếu/OUTDATED | 409, bắt buộc revalidate. |
| Validation CURRENT, còn High Issues OPEN, chưa acknowledge | 409. |
| Có acknowledge High Issues nhưng note null/trống/whitespace | 422 `APPROVAL_REASON_REQUIRED`. |
| Validation CURRENT, acknowledge High Issues và note có nội dung | Được approve nếu lifecycle, quyền và If-Match hợp lệ. |
| Validation CURRENT, không còn High Issues OPEN | Không bắt buộc note hoặc acknowledgement. |

`acknowledge_outdated_validation` vẫn được nhận để tương thích API, được đánh dấu deprecated trong OpenAPI và **không có quyền override**. Frontend không cung cấp lựa chọn override; payload mới luôn gửi false. High acknowledgement và Validation currency là hai điều kiện độc lập.

Requirement row lock được lấy trước khi đọc lại content/version, Validation và issues. Transition issue resolve/dismiss cũng lấy Requirement row lock để tuần tự với approval/publication Validation. Thứ tự khóa không thêm khóa AI/network; issue transition không chờ gọi provider. Version mismatch tiếp tục trả 412 theo If-Match. Không tăng content version chỉ vì Approve/Reject/Reopen.

ReviewDecisionEvent mới lưu note đã trim, reviewer, thời điểm và provenance như Gap 5. Proposal snapshot của APPROVED có thêm `approval_context`: acknowledgement High Issues, danh sách High Issue IDs đang OPEN tại quyết định và `validation_override_permitted=false`. Status và event commit/rollback cùng transaction. Không backfill hoặc sửa các event cũ.

Bằng chứng: `backend/app/modules/requirements/{service,schemas}.py`, `frontend/src/app/components/Requirements.tsx`.

## Gap 2 Công thức và điều kiện quyết định thực tế

Các thành phần D là **độ tương đồng**, không phải khoảng cách hoặc xác suất đúng. Với hai tập đặc trưng A và B:

```text
Dice(A,B) = 2 × |A ∩ B| / (|A| + |B|)
D = 0 nếu một trong hai tập rỗng.
S_raw = 0.35 D_object + 0.40 D_action + 0.10 D_goal
      + 0.10 D_context + 0.05 D_lexical
S = 0 nếu có hard veto; nếu không, S = S_raw.
```

Không tái phân bổ trọng số khi dữ liệu thiếu. Các phép tính dùng Fraction và làm tròn half-up xác định tới 7 chữ số thập phân; weighted score ban đầu vẫn được lưu kể cả khi veto đưa score về 0.

| Thành phần | Đặc trưng |
| --- | --- |
| D_object | Tập concept đối tượng từ từ điển alias có giới hạn, ví dụ Google account/notification. |
| D_action | Tập concept hành động được nhận diện, ví dụ authenticate/unlink/enable. |
| D_goal | Mục tiêu explicit như passwordless/save_time. Không bịa mục tiêu còn thiếu. |
| D_context | Các concept ngữ cảnh có chiều, như platform:web/mobile, connectivity:online/offline. |
| D_lexical | Tập unigram + bigram từ văn bản sau normalize và bỏ stop words có giới hạn; giữ từ phủ định. Đây là thành phần lexical. |

`grounded_phrase_vi_v1` dùng NFKC/casefold, tách dấu, chuẩn hóa đ→d và tokenization, longest phrase thắng khi span overlap. Đây là bộ nhận diện phrase có giới hạn, không phải mô hình hiểu mọi câu tiếng Việt. Candidate text là title + description trong snapshot.

Policy `conservative_match_v1` mặc định:

- MATCH threshold: **0.7625000**.
- REVIEW threshold: **0.6388889**.
- Minimum margin: **0.0285714**; nếu top-1 trừ top-2 **≤** margin thì NEEDS_REVIEW.
- Các giá trị này là thử nghiệm từ dữ liệu tổng hợp, chưa được hiệu chuẩn trên dữ liệu BA thật và không được gọi là tối ưu.

Backend xếp toàn bộ candidate theo score giảm dần, need_id tăng dần; loại candidate có veto khỏi tập viable. Hard veto gồm: đối tượng xác định nhưng không giao nhau; hai hành động đơn khác nhau; polarity đã biết đối lập; hoặc ngữ cảnh cùng chiều xác định nhưng mâu thuẫn. Unknown action/object/polarity, từ/ngữ cảnh chưa parse, scope đối tượng khác nhau một phần, compound context, missing context hoặc mục tiêu explicit khác nhau có thể buộc review.

Thứ tự quyết định trong `decide`:

1. Không có viable candidate: NEEDS_REVIEW nếu có candidate ghi nhận unknown action/object; nếu không thì NO_MATCH. Candidate set rỗng cho NO_MATCH.
2. Best viable còn review reasons: NEEDS_REVIEW trước khi xét threshold.
3. Best đạt MATCH threshold và không near-tie: MATCH; near-tie → NEEDS_REVIEW.
4. Best đạt REVIEW threshold: NEEDS_REVIEW.
5. Thấp hơn REVIEW threshold: NO_MATCH.

Không có early stop khi gặp candidate đầu tiên đủ điểm. Candidate set gồm tất cả Need CANDIDATE/CONFIRMED trong Project tại capture; default candidate_limit=10 chỉ giới hạn kết quả hiển thị, so sánh top-2 diễn ra trước giới hạn. Pipeline còn lưu candidate_scores để truy vết đầy đủ.

### LLM và backend không đồng ý

- Backend MATCH nhưng LLM chọn Need khác hoặc không chọn: NEEDS_REVIEW.
- Backend NO_MATCH nhưng LLM đề xuất ghép: NEEDS_REVIEW; LLM không vượt veto.
- LLM không đưa Need: chỉ NO_NEED nếu classification là noise và backend NO_MATCH; còn lại cần BA Review.
- Candidate snapshot drift: chuyển BA Review. Nhóm mới có nguy cơ trùng với Need mới tạo cùng run cũng chuyển review.
- NEEDS_REVIEW không tự tạo link hoặc Need. BA có LINK_EXISTING/CREATE_NEW/NO_NEED theo API đã có; Confirm/Reject User Need là một quyết định khác.

Với cùng Feedback snapshot, candidate texts/IDs, thuật toán và policy, **score và ranking deterministic**. Structured frame dùng bộ trích xuất backend deterministic; AI vẫn quyết định classification, candidate proposals, tiêu đề/mô tả Need mới và LLM proposed ID. Final grouping qua nhiều lần gọi AI không được bảo đảm giống hệt; snapshot/provenance và duplicate guards giúp truy vết, không biến provider thành deterministic.

Matching score độc lập với AI confidence và Human Review. SequenceMatcher **0.85** trong `_persist_similarity` chỉ dùng Feedback↔Feedback; không phải threshold Feedback→Need hay ngưỡng Independent Validation.

Bằng chứng: `backend/app/modules/analysis/need_matching/{semantics,scoring,policy,pipeline}.py`, `app/core/config.py`.

## Gap 1 5 6 được giữ nguyên

- **Gap 1:** `retrieve_validation_evidence` đọc pool Feedback đủ eligibility trong toàn Project, không giới hạn FeedbackNeedLink; loại ARCHIVED/excluded. Lexical Dice và character similarity xếp candidate, default top-10 được đưa vào Validation. Không khẳng định AI đã đọc mọi Feedback hoặc retrieval luôn tìm được evidence ngữ nghĩa. `GROUPING_EVIDENCE` giữ liên kết đã có; `VALIDATION_EVIDENCE` ghi candidate của retrieval độc lập, có thể trùng ID Feedback với grouping nhưng khác origin. Input context và evidence content snapshot giữ nội dung đã kiểm tra; không dùng live content thay lịch sử.
- **Gap 5:** ReviewDecisionService append event chứa confidence nullable, proposal snapshot, reviewer/time, Generation source và Validation provenance. PostgreSQL trigger migration0011 chặn UPDATE/DELETE từng row; FK RESTRICT giữ provenance. Không tuyên bố bất biến tuyệt đối: TRUNCATE và quyền owner/superuser cần hardening role riêng. Không viết lại các event cũ.
- **Gap 6:** Initial/AI generation/real content edits tạo RequirementVersion cùng transaction; no-op và review status không tạo content version. Unique Requirement/version, row lock và If-Match chống lost update; restore nội dung cũ tạo version tiếp theo. LEGACY_CAPTURE chỉ ghi nhận nội dung hiện có. Trigger0013 chặn UPDATE/DELETE snapshot. Project Baseline nằm trong RequirementBaseline: snapshot report toàn Project được BA ghi nhận, khác timeline content của một Requirement. Validation vẫn ràng buộc fingerprint/version tại thời điểm chạy.

## Migration và vận hành

`0016 → 0017` thêm `feedback.source_metadata`, `consistency_findings.resolution_note`, `resolved_at`, `evaluation_fingerprint`, `evaluation_snapshot`, cùng index Project/fingerprint. Cột nullable nên legacy trả null, không tạo tác giả, timestamp hay lý do giả. Downgrade từ chối nếu có bất kỳ giá trị mới cần giữ; chỉ downgrade schema rỗng của các cột mới khi đã được duyệt. Không chỉnh migration0011–0016.

Alembic check vẫn báo `uq_user_need_evidence_review` và chênh lệch `ck_requirement_version_json`: CHECK JSON tồn tại từ migration0013 nhưng chưa được khai báo tương ứng trong ORM. Cả hai nằm ngoài các cột mới của0017. Không sửa drift hoặc migration cũ trong mốc này; CHECK JSON thực tế vẫn được giữ nguyên. Không migrate Manual/production tự động. Metadata Source và Finding History không thay đổi lifecycle Import, Undo, matching, exclusion hay eligibility Validation.

## Checklist Manual E2E

Thực hiện trên môi trường đã được duyệt ở0017, StubAIClient; không dùng automated cleanup harness. Môi trường Manual0016 hiện tại chưa được nâng cấp trong task này.

| Bài kiểm tra | Kết quả mong đợi | PASS/FAIL |
| --- | --- | --- |
| Consistency Check có Need chưa được phủ | Finding OPEN có AnalysisRun và evaluation snapshot | |
| Dismiss thiếu/whitespace reason | UI chặn; API422; không đổi status/history | |
| Dismiss có reason | Lưu đúng lý do/reviewer/time, xem lại chi tiết được | |
| Chạy lại cùng nội dung/bằng chứng | Finding mới OPEN, lịch sử dismiss tương đương có thể xem; không tự ẩn | |
| Đổi Requirement/Need/Feedback evidence rồi chạy lại | Không tái sử dụng dismiss như một quyết định cho nội dung mới | |
| Hai BA dismiss cùng Finding | Một thành công; bên sau409; không mất lý do của người thắng | |
| Legacy Finding thiếu snapshot/reason/time | Không suy đoán lịch sử tương đương hoặc người/thời điểm cũ | |
| Tạo Feedback Survey với mã câu hỏi/tên khảo sát | Metadata hiển thị riêng; source/context/notes độc lập | |
| Import file rồi xem Origin | Batch/file/page/position và Undo vẫn đúng; không gán metadata giả | |
| Metadata sai kiểu/khóa ngoài schema/quá giới hạn | API422, draft không mất và không lưu một phần | |
| Viewer đọc/ghi metadata hoặc dismiss | Đọc được trong Project; ghi403; Project khác không được lộ | |
| CURRENT, không High OPEN | Approve bình thường, không tăng content version | |
| CURRENT, High OPEN, không ack |409, không event/status mới | |
| Ack High nhưng thiếu lý do |422 APPROVAL_REASON_REQUIRED, không event/status mới | |
| Ack High + lý do | Approve, event có reason/issue IDs/Validation provenance/version binding | |
| Edit sau Validation + ack outdated | Vẫn409; phải revalidate | |
| Hai editor hoặc stale If-Match |412 cho revision cũ, draft/history vẫn giữ | |
| Gap1/2/5/6 regression | Independent evidence, BA matching, confidence null, review history, versions và baseline vẫn đúng | |

Không gọi provider thật hoặc khẳng định Browser E2E PASS từ kết quả stub/API. Chưa bổ sung auto-suppression Finding, DLP tổng quát hoặc chính sách retention/delete mới.


## Kết quả automated verification

| Nhóm kiểm thử | Kết quả |
| --- | --- |
| Full backend SQLite/stub | 600 PASS, 76 SKIPPED; coverage 92,30% |
| Frontend React/jsdom + các unit tests | 238 PASS |
| Typecheck, production build, Ruff, git diff --check | PASS |
| PostgreSQL API | 320 PASS, 1 SKIPPED, 1 DESELECTED |
| PostgreSQL concurrency/integration liên quan | 47 PASS |
| PostgreSQL Gap5 integrity | 3 PASS |
| Kiểm tra lại nhóm Gap3/4/7 sau chỉnh response cuối | 36 PASS (32 API + 4 concurrency; không cộng lại vào số lượng duy nhất trên) |
| Migration0016→0017/schema | PASS; 24 bảng, cột mới nullable, hai JSONB, index và trigger lịch sử còn hoạt động |
| Alembic check | Chưa PASS: hai drift đã nêu ở phần vận hành |

Database disposable mới: `reqforge_remaining_gaps_api_test`, container
`reqforge-remaining-gaps-pgverify`, PostgreSQL16.15, loopback55449, không mount volume
cũ; revision sau test vẫn `20261123_0017`. API cleanup chỉ được bật sau guard
identity/schema/head và opt-in disposable. PostgreSQL concurrency dùng session độc lập,
Queue/Event và `pg_blocking_pids`, có hai reviewer và kiểm tra rollback của lock holder.

API test `test_analysis_idempotency_consistency_and_need_trends` được deselect có chủ
đích vì lượt xác minh trước đã kẹt ở worker chờ transaction lock. Lượt này không tuyên
bố full PostgreSQL API suite PASS. Test inject corruption của CON03 được skip trên
PostgreSQL vì database chặn UPDATE event đúng thiết kế; trường hợp SQLite vẫn được chạy.
Full SQLite ban đầu thất bại một assertion head còn ghim0016; sau cập nhật graph contract
và bổ sung test migration, lượt full cuối đã đạt kết quả phía trên.

Không thực hiện Browser E2E hoặc gọi provider thật. Không kết nối production; không
migrate, cleanup hoặc thay đổi dữ liệu Manual và không restart dịch vụ Manual.
Frontend dùng chung source có thể HMR khi đang mở. Tài liệu này không xác nhận Browser
E2E từ kết quả mock, cũng không xác nhận schema0016 dùng được toàn bộ tính năng0017.

## File thay đổi trong mốc này

- `backend/alembic/versions/20261123_0017_remaining_gaps.py`
- `backend/app/core/exceptions.py`
- `backend/app/db/models/consistency_finding.py`
- `backend/app/db/models/feedback.py`
- `backend/app/modules/analysis/dispatcher.py`
- `backend/app/modules/analysis/finding_history.py`
- `backend/app/modules/analysis/need_matching/policy.py`
- `backend/app/modules/analysis/router.py`
- `backend/app/modules/analysis/schemas.py`
- `backend/app/modules/analysis/service.py`
- `backend/app/modules/feedback/schemas.py`
- `backend/app/modules/requirements/schemas.py`
- `backend/app/modules/requirements/service.py`
- `backend/tests/api/test_remaining_gaps.py`
- `backend/tests/integration/test_remaining_gaps_postgres.py`
- `backend/tests/integration/test_validation_locking_postgres.py`
- `backend/tests/postgres_safety.py`
- `backend/tests/unit/test_postgres_test_safety.py`
- `backend/tests/unit/test_requirement_version_contract.py`
- `docs/SYSTEM_DESIGN.md`
- `docs/diagrams/database.dbml`
- `docs/remaining_gaps_3_4_7.md`
- `frontend/src/app/App.tsx`
- `frontend/src/app/components/Analysis.tsx`
- `frontend/src/app/components/FeedbackManagement.tsx`
- `frontend/src/app/components/FeedbackSourceMetadata.tsx`
- `frontend/src/app/components/FindingDismissDialog.tsx`
- `frontend/src/app/components/Requirements.tsx`
- `frontend/src/app/data/mockData.ts`
- `frontend/src/services/analysis.ts`
- `frontend/src/types/analysis.ts`
- `frontend/src/types/feedback.ts`
- `frontend/tests/appRouting.test.ts`

Ba file detector/test notification của lượt CON-01 trước đã có thay đổi trong worktree và được giữ nguyên; không triển khai thêm UX CON trong mốc này. Các file safety guard dùng chung được bổ sung đúng tên/port disposable mới, không bỏ các guard cũ.
