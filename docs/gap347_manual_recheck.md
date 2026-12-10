# GAP3/4/7 — Audit và Manual recheck

Hoàn tất 2026-12-02. Không thay GAP1/2/5/6, không triển khai thêm Hybrid/OCR, không
gọi provider trả phí. Không ghi/migrate/reset/cleanup PostgreSQL5432,55445,55450 và
không restart các Manual services đang có.

## 1. Lỗi xác nhận và cách xử lý

### Gap3: scope UI bị trộn, còn dữ liệu OPEN cần đúng điều kiện

`Analysis.scopedIssues` trước đây trả cùng `issues` cho All, Requirement Validation và
Consistency Check. Vì vậy chọn Consistency Check vẫn thấy Validation Issues và có thể
nhầm action dismiss thông thường với dismiss Finding có lý do. Đã lọc theo `origin`:
Consistency chỉ có `consistency`, Validation không chứa `consistency`; All giữ đủ cả
hai. Khi chưa có Finding, UI giải thích cách tạo dữ liệu để thử.

Luồng backend tạo Finding đang hoạt động: POST Consistency → AnalysisWorker →
`AnalysisDispatcher._check_consistency` → capture evaluation → commit Finding OPEN.
Nó không phải semantic LLM check. Rule hiện tạo:

- `UNCOVERED_NEED`: Need CONFIRMED nhưng chưa có NeedRequirementLink.
- `REQUIREMENT_WITHOUT_EVIDENCE`: Requirement chưa ARCHIVED, không có Need link và
  `source_reference is None`.

Chỉ có Feedback hoặc Need CANDIDATE chưa đủ. Khi các Need đã có link hoặc Requirement
đã có Need/nguồn ngoài thì có thể không có Finding; đó không tự chứng minh detector lỗi.
Không sửa dữ liệu Manual để tạo điều kiện. Bài tái hiện tối thiểu dùng Requirement
thủ công không liên kết Need/nguồn ngoài, rồi chạy job Consistency thật qua API.

Dismiss reason/actor/time/history/fingerprint và Finding lặp lại đã hoạt động. Tests mới
đi qua API enqueue/worker, không INSERT Finding hoặc giả một run COMPLETED bằng SQL.
Các test legacy/unit có sẵn được giữ nguyên, không dùng chúng để seed Manual.

### Gap4: thiếu dây nối ở Edit và khó tìm phần Create

Create đã có editor nhưng `<details>` mặc định đóng. Edit NEW chỉ render
`FeedbackSourceMetadataView`; `onSave → onSaveFeedback → App.saveFeedback` chỉ chuyển
content/category/is_noise, không nhận hoặc gửi `source_metadata`. Vì thế hiển thị được
metadata không đồng nghĩa đã có luồng sửa.

Đã mở phần nhập mặc định, thêm editor/reference code vào Edit NEW, nối payload PATCH,
trim giá trị, hỗ trợ xóa hết metadata bằng null, giữ nguyên notes/source/file origin.
Hủy khôi phục giá trị nguồn; lỗi lưu giữ draft. Drawer có key theo Feedback ID để không
mang draft sang Feedback khác.

Backend trước đây chỉ kiểm tra NEW/excluded, chưa đủ để bảo vệ metadata đã dùng bởi AI:
Gap1 Validation có thể retrieve Feedback còn NEW. Đã thêm guard riêng cho **thay đổi
metadata thật sự**, tái sử dụng history/dependency manifest hiện có. Dưới khóa Feedback
và Project NOWAIT, thay đổi metadata bị409 nếu đã dùng hoặc chưa thể chứng minh unused.
PENDING/RUNNING hoặc legacy manifest không xác minh được cũng bị chặn thận trọng.
No-op metadata không tạo thay đổi giả; content edit không kèm metadata giữ nguyên chính
sách live-content/snapshot của Gap1, đã có regression riêng. Không viết lại Validation.

Response detail bổ sung `source_metadata_editable` và `source_metadata_edit_block_reason`.
Đây là eligibility hint tại thời điểm đọc; PATCH kiểm tra lại và quyền Editor/Owner vẫn
bắt buộc. List có thể trả null cho hint. Viewer/ANALYZED/ARCHIVED/excluded không được
ghi trái chính sách. Backend cũ thiếu hint thì editor metadata không được bật; nội dung
và các lịch sử vẫn đọc được, tránh tin nhầm chỉ vào status NEW.

### Gap7: policy đúng, stock stub không tạo High Issue

Stub mặc định chỉ tạo MISSING_INFORMATION severity MEDIUM cho mô tả ngắn. Dù
`review_priority` của output có thể HIGH, đó **khác** `RequirementIssue.severity=HIGH`.
Không có High OPEN để bấm acknowledgement trong Manual là thiếu fixture, không phải
bằng chứng UI approve sai. Không nâng severity của stub chung để làm bài test PASS.

`Gap347FixtureClient` là subclass TEST riêng, chỉ được runner disposable cài vào lifespan.
Nó trả structured ValidationIssue HIGH/confidence null cho title bắt đầu `GAP7-HIGH:`.
Issue được dispatcher tạo từ Validation output qua pipeline bình thường, có run/version
binding; không chèn RequirementIssue bằng SQL. Không dùng fixture đánh giá chất lượng AI.

Backend Gap7 không thay đổi: CURRENT + High OPEN cần ack; ack thiếu reason422; OUTDATED
luôn409 kể cả ack outdated; stale If-Match412; approve lưu event/note/reviewer/issue IDs
và không tăng content version. Tests mới kiểm tra các điều kiện trên bằng job thật.

## 2. Môi trường disposable đã chuẩn bị

| Thành phần | Giá trị |
| --- | --- |
| Frontend | **http://127.0.0.1:5180/login** |
| Backend / Swagger | http://127.0.0.1:18006/docs |
| Health/readiness | http://127.0.0.1:18006/health ; /ready —200 |
| Identity chỉ đọc | http://127.0.0.1:18006/__gap347__/identity |
| Database | `/private/tmp/reqforge-gap347-20261201/gap347.sqlite3` |
| Provider | `Gap347FixtureClient`, model `gap347-deterministic-fixture-v1`; không external AI |
| Schema | SQLite từ ORM của worktree hiện tại; **không** Alembic migration hoặc xác minh migration0017 |
| Credentials TEST mới | `/private/tmp/reqforge-gap347-20261201/login.json`, mode600 |
| Receipt IDs | `/private/tmp/reqforge-gap347-20261201/scenarios.json` |
| Logs | Cùng thư mục: `serve.log`, `web.log` |

Runner tự chọn port trống trong dải riêng trước provision và pin database inode/instance.
State hiện tại dùng5180/18006. Vite envFile:false, cache riêng, explicit API18006,
`--host 127.0.0.1 --strictPort`. Backend Settings(_env_file=None), secret TEST riêng,
không đọc credentials production. Parser dependencies cài riêng tại
`/private/tmp/reqforge-gap347-deps`, không cài đè môi trường Manual.

Các parser dependency trong thư mục tạm cũ đã bị hệ điều hành dọn; không sửa thư mục
cũ trong lượt này. Môi trường mới dùng dependency riêng. Không từ đó suy ra đã kiểm tra
hoặc sửa readiness của các Manual cũ.

Tài khoản/project/Feedback/Requirement mới hoàn toàn synthetic TEST, được tạo qua API.
Không copy user/password/token/dữ liệu từ DB Manual. Không lưu bearer token vào file.
Finding còn OPEN, Requirement High chưa được approve; các quyết định BA trong test
tự động chỉ xảy ra trên DB temp của từng test, không tiêu thụ bài Manual đã chuẩn bị.

Không dùng environment này như production hoặc Postgres concurrency verification.
SQLite không chứng minh các khóa/trigger PostgreSQL. Không thêm migration trong lượt này.
Source code đang có cả thay đổi0018 từ các lượt trước, được giữ nguyên; việc fixture
chạy trên current ORM không có nghĩa Manual0017 đang chạy đã nạp được bản sửa mới.

## 3. Manual E2E ngắn theo thứ tự

Đăng nhập5180 bằng tài khoản TEST trong file `login.json`. Dùng127.0.0.1 nhất quán.
Không thực hiện những bài này trên5177/5178. Mỗi bài ghi PASS/FAIL/SKIP, IDs và bằng chứng
UI/Network; không đưa password/bearer token vào ảnh/log chia sẻ.

### Bài1 — Gap4 tạo mới, sửa và xem lại

Project [GAP4: Metadata NEW chưa sử dụng](http://127.0.0.1:5180/projects/443d2a95-1c0c-4b7b-9a2a-e781c37d2783/feedback).

1. Thêm Feedback: phần Metadata mở sẵn. Nhập survey name, question code, platform/rating,
   lưu rồi mở detail: đúng metadata, Source/Notes/Origin riêng biệt.
2. Mở Feedback mẫu Q-NEW → Chỉnh sửa. Đổi tên khảo sát, Q-code và reference code → Lưu.
   Đóng/mở detail hoặc refresh: dữ liệu đúng; file provenance/notes không bị ghi đè.
3. Sửa thử rồi Hủy: giá trị cũ còn nguyên. Thử rating ngoài1–5 hoặc giá trị không hợp lệ:
   lỗi422 phù hợp, draft giữ lại. Không coi đổi DOM là bypass authorization.
4. Xóa hết các trường metadata → Lưu: source_metadata:null, UI báo chưa có metadata.

### Bài2 — Gap4 NEW đã được AI dùng

Project [GAP4: Metadata NEW đã dùng trong Validation](http://127.0.0.1:5180/projects/0e3b1ec5-86dd-4e19-bae5-81b77d3b2b81/feedback).

Feedback Q-USED vẫn NEW nhưng đã xuất hiện trong input snapshot của Validation run.
Mở Chỉnh sửa: metadata chỉ đọc. Nếu tự replay PATCH metadata bằng DevTools phải409
analysis_history và không đổi bất kỳ phần nào của request thất bại. Snapshot/run cũ
giữ nguyên. Content-only live edit vẫn theo contract Gap1 hiện có; bài này không khóa
toàn bộ live content bằng một chính sách mới.

### Bài3 — Gap3 Dismiss và Finding lặp lại

Project [GAP3: Dismiss qua Consistency Check](http://127.0.0.1:5180/projects/8b28b684-45eb-482c-ac7b-ea7573730719/analysis).

1. Chọn scope Consistency Check, thấy OPEN `REQUIREMENT_WITHOUT_EVIDENCE`. Finding đã có
   AnalysisRun/evaluation snapshot từ job; không phải dữ liệu chèn tay.
2. Bỏ qua → reason trống/whitespace bị chặn. Nhập lý do TEST rồi xác nhận; xem lịch sử
   có đúng reason trim, reviewer, thời điểm. Refresh vẫn còn quyết định.
3. Bấm Kiểm tra tính nhất quán lần nữa, giữ nguyên Requirement. Finding mới phải OPEN,
   ID mới, related dismissal cũ hiển thị nhưng không tự dismiss/ẩn.
4. Đổi nội dung Requirement qua màn hình sửa bình thường rồi chạy lại. Fingerprint mới,
   không áp dụng lý do cũ cho nội dung đã đổi. Finding/lịch sử cũ vẫn giữ.
5. Chuyển Requirement Validation: không lẫn Consistency Finding; All xem đủ cả hai.
   Viewer chỉ đọc, không có quyền dismiss. Có thể tạo account TEST Viewer riêng bằng UI
   và cấp role theo Project để kiểm tra, không sửa membership bằng SQL.

### Bài4 — Gap7 CURRENT + High OPEN

Project [GAP7: HIGH OPEN và OUTDATED](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements),
Requirement [CURRENT cần acknowledgement](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements/cea327d4-5a95-453a-9691-a45a98c2f6ea).

Validation CURRENT, một issue HIGH OPEN. Bấm Duyệt: dialog cảnh báo, nút Phê duyệt dù
sao vô hiệu nếu thiếu/whitespace reason. Lưu với lý do TEST: payload ack_open_high=true,
review_note trim, không override outdated. Status APPROVED, content version không tăng;
Review History có reviewer/time/note, Validation provenance và issue ID tại quyết định.
API bỏ ack phải409; ack nhưng không reason422, không tạo event/status thành công giả.

### Bài5 — Gap7 OUTDATED, revalidate và chưa Validation

[Requirement OUTDATED](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements/385cf5f7-9a8d-4cce-9765-1d3d250db5b7)
đã được Validate rồi sửa bằng PATCH/If-Match hợp lệ. Duyệt bị chặn; acknowledgement và
reason không vượt được OUTDATED. Revalidate qua UI → CURRENT; fixture tiếp tục trả High
để thử lại acknowledge/reason. Không sửa validation_outdated trực tiếp trong DB.

Requirement `GAP7: Chưa Validation` vẫn bị chặn như bài đã kiểm tra trước. Dùng fresh
If-Match nếu thử API; revision cũ trả412 là đúng, khác lỗi409 OUTDATED.

## 4. Vận hành môi trường mới

Chạy từ `backend/`:

```sh
python3 -m manual_e2e.gap347 check          # read-only readiness/identity/API binding
python3 -m manual_e2e.gap347 seed           # đã có receipt thì không tạo lại dữ liệu
python3 -m manual_e2e.gap347 stop-services  # chỉ PID/port của fixture mới, giữ SQLite
python3 -m manual_e2e.gap347 launch         # reuse data, không seed/reset/migrate
```

Không gọi prepare lại khi thư mục tồn tại. Partial seed giữ marker và từ chối tự replay;
kiểm tra state/log trước, không xóa DB để sửa. Thư mục `/private/tmp` là disposable,
không dành lưu dữ liệu thật hoặc thay các Manual PostgreSQL có sẵn.

## 5. Kết quả Manual UI và automated regression

### Manual UI do người dùng xác nhận

| Gap | Các bước đã PASS trên trình duyệt | Kết quả |
| --- | --- | --- |
| 4 | Tạo Feedback với Source Metadata; sửa và xóa metadata; bảo vệ metadata của Feedback đã được Validation sử dụng | **3/3 PASS** |
| 3 | Dismiss Finding có lý do và xem lịch sử; chạy lại Consistency Check và thấy Finding OPEN mới | **2/2 PASS** |
| 7 | HIGH acknowledgement; UI chặn Approval khi OUTDATED; Revalidation; HIGH sau Revalidation; chặn Approval khi chưa Validation | **5/5 PASS** |
| **Tổng** | **Manual UI trên môi trường Gap 3/4/7** | **10/10 PASS** |

Kết quả trong bảng do người dùng báo sau khi kiểm thử trên trình duyệt. Phạm vi PASS
gồm 10 bước được liệt kê. Các bước mở rộng trong checklist và kiểm tra API trực tiếp
có phạm vi bằng chứng riêng.

### Automated regression đã ghi nhận

| Nhóm | Kết quả |
| --- | --- |
| Full backend temp SQLite/stub + deterministic fake | **667 PASS,77 SKIP**, branch coverage **92,62%** |
| Focus Gap3/4/7 + Validation correctness | **46 PASS** (nằm trong full suite, không cộng lại) |
| Frontend gồm các regression mới | **244 PASS** |
| Typecheck, production build, Ruff, git diff --check | PASS |
| Disposable health/readiness Postman | HTTP200,2 assertions PASS |

77 skip là các test PostgreSQL. Lượt automated regression trong bảng dùng SQLite.
Lượt pre-E2E riêng ghi nhận **139 PASS, 1 SKIP** cho tập PostgreSQL được chọn.
Xem [phạm vi và skip accounting](pre_e2e_technical_verification.md#regression-và-accounting).
Warnings hiện có: Starlette/httpx deprecation và serializer FeedbackNeedSummary; không
che giấu failure. API workflows mới dùng worker thật: create → enqueue → poll → inspect;
không bypass persistence bằng INSERT Finding/Issue hoặc cập nhật status giả.

Các file chính: FeedbackSourceMetadata.tsx, FeedbackManagement.tsx, App.tsx,
Analysis.tsx, frontend feedback types/mockData và appRouting.test.ts;
backend feedback service/schemas/router; manual_e2e/gap347.py,
manual_e2e/gap347_scenarios.py và tests/api/test_gap347_workflows.py.

## 6. Trước khi đánh giá Hybrid LLM

Với 10 bài Manual UI đã được xác nhận, bước tiếp theo là gán nhãn BA độc lập trên
development và thống nhất các bất đồng. Xem [hướng dẫn gán nhãn](contradiction_annotation_guide.md).
Chốt split, prompt, retrieval và K trước khi mở kết quả held-out. Thực nghiệm provider
thật cần phê duyệt chi phí và dữ liệu gửi ra ngoài. Fixture HIGH phục vụ kiểm tra
workflow Approval. OCR vẫn ngoài phạm vi.
