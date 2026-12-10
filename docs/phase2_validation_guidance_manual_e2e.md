# Phase 2 — Manual E2E Validation guidance

Tất cả bài dưới đây **CHƯA CHẠY trên trình duyệt**. Người dùng tự ghi PASS/FAIL và bằng
chứng. Không dùng database Source Documents hoặc demo cũ để chạy automated tests.

**Cập nhật 2026-12-10:** runtime v2 đã được xác minh sau lần restart được người dùng cho
phép ngày 09/12. Lượt pre-Manual hardening mới sửa bug fixture thiếu phân loại evidence
khi Project có Feedback được retrieval chọn. Cần restart riêng backend để nhận bản sửa
đó; lượt hardening **không tự restart hoặc kiểm tra database Manual**. Không chạy
`prepare`/migration/seed. Frontend 5184 nhận bản sửa hiển thị suggestion trắng qua HMR/
refresh, không cần restart frontend. Snapshot/run cũ được giữ nguyên; người dùng tự
chạy Validation mới sau khi chủ động cho phép restart.

## Môi trường riêng đã sẵn sàng

| Thành phần | Giá trị |
|---|---|
| Frontend / đăng nhập | <http://127.0.0.1:5184/login> |
| Backend | <http://127.0.0.1:18010> |
| Health / readiness | <http://127.0.0.1:18010/health>, <http://127.0.0.1:18010/ready> |
| Identity chỉ profile TEST này | <http://127.0.0.1:18010/__phase2__/identity> |
| SQLite mới | `/private/tmp/reqforge-phase2-validation-20261209/manual.sqlite3` |
| Schema | ORM hiện hành; không chạy migration, không khẳng định revision PostgreSQL |
| AI | `Phase2ValidationFixtureClient`, kế thừa StubAIClient |
| Model nhãn TEST | `phase2-validation-controlled-fixture-v2`; cần restart để nhận bugfix evidence ngày 10/12 |
| Log/PID | `/private/tmp/reqforge-phase2-validation-20261209/{api.log,web.log,processes.json}` |

GET health/ready/frontend trả 200; CORS cho origin 5184; Vite API origin là 18010.
Đã xác minh database mới có 0 user/project/Feedback/Requirement/AnalysisRun/source document
trước bàn giao. Không có tài khoản hoặc Project được tự tạo; vì vậy chưa có UUID fixture
hay URL Project cố định. Đăng ký tài khoản TEST của bạn, tạo Project mới và dùng ID thực
từ URL. Không sao chép tài khoản/token/dữ liệu demo cũ.

## Dữ liệu do người dùng tự tạo

Vào Requirements của Project mới, tạo các Requirement thủ công sau. Các tiền tố chỉ
được xử lý bởi runner TEST riêng, không cài vào provider sản phẩm.

| Tiêu đề | Mô tả lúc tạo | Kết quả fixture khi Validate |
|---|---|---|
| `[PHASE2:GUIDANCE] Thông báo` | `Hệ thống phải gửi thông báo nhanh chóng cho người dùng.` | HIGH, problematic text `nhanh chóng`, lý do thiếu tiêu chí thời gian gửi/điều kiện kích hoạt |
| `[PHASE2:NO-SUGGESTION] Thiếu thông tin` | `Hệ thống phải gửi thông báo nhanh chóng cho người dùng.` | MEDIUM, không có suggestion |
| `[PHASE2:HIGH] Chấp nhận rủi ro TEST` | `Hệ thống phải gửi thông báo nhanh chóng cho người dùng.` | Luôn có HIGH để kiểm tra acknowledgement + note |
| `PHASE2 Chưa Validation` | `Người dùng xem thông báo.` | Không bấm Validate, dùng kiểm tra chặn Approve |

Đề xuất cho GUIDANCE giữ đúng chức năng GỬI thông báo, không tự đặt thời gian:

> Khi [sự kiện kích hoạt], hệ thống phải gửi thông báo đến [đối tượng nhận] trong tối đa [X giây theo nguồn].

BA phải đối chiếu nguồn để xác nhận sự kiện kích hoạt, đối tượng nhận và thời gian tối
đa. **Lưu nguyên mẫu này không chứng minh đã sửa xong**: khi Validation lại mà còn một
trong ba placeholder hoặc `nhanh chóng`, fixture vẫn trả Issue. Có thể CURRENT nhưng
vẫn có Issue; CURRENT chỉ nói kết quả ứng với nội dung hiện tại.

Sau khi BA thay hết placeholder và không còn `nhanh chóng`, GUIDANCE dùng lại kiểm tra
độ dài đơn giản của StubAIClient; summary ghi rõ fallback TEST chỉ kiểm tra độ dài.
Không dùng kết quả rỗng đó làm bằng chứng đã xác minh tiêu chí hoặc nguồn thật.

Bản sửa ngày 10/12 giữ lại `evidence_assessments` của StubAIClient cho cả grouping và
independent candidates, mỗi Feedback ID đúng một lần. Relation `IRRELEVANT` kèm rationale
ghi rõ stub không đánh giá semantic evidence; không trình bày như kết luận AI thật về
độ hỗ trợ nguồn. Có thể kiểm tra giao diện với Project có Feedback thay vì bắt buộc
Project trống. Nội dung placeholder và Approval Gate vẫn giữ nguyên.

Đây là dữ liệu giả lập có kiểm soát để xác minh workflow, không phải kết luận AI hay yêu
cầu đã được BA xác nhận. Fixture không gọi AI thật, confidence null; các loại Analysis
khác tiếp tục dùng StubAIClient. Không dùng fixture để tuyên bố chất lượng provider.

## Checklist từng bài

| Bài | Thao tác | Kỳ vọng | PASS/FAIL |
|---|---|---|---|
| 01 | Tạo GUIDANCE, chạy Validation | Issue có đoạn có vấn đề, lý do, HIGH, hướng sửa và nội dung AI tham khảo; không tự sửa Requirement | Chưa chạy |
| 02 | Mở Analysis → Issue → “Xem lý do và gợi ý” | Cùng dữ liệu, hướng dẫn BA lưu rồi Validation lại; gợi ý chưa được coi là yêu cầu chấp thuận | Chưa chạy |
| 03 | Bấm Requirement ID hoặc “Mở Requirement để chỉnh sửa” | Đúng Project/Requirement, query Issue/run; focus đúng Issue hiện tại | Chưa chạy |
| 04 | Analysis → Coverage/“Khoảng trống phủ sóng” → Unsupported → Review | Mở Requirement; không gửi Resolve/Approve/POST từ thao tác Review | Chưa chạy |
| 05 | Validate NO-SUGGESTION | Hiển thị chưa có gợi ý cụ thể, không lấy problematic text giả làm suggestion | Chưa chạy |
| 06 | Ở GUIDANCE, “Áp dụng gợi ý”, chỉnh bản nháp rồi lưu mẫu có placeholder | Xem/sửa được trước khi lưu; V2, Validation cũ OUTDATED, Issue vẫn OPEN, không tự Validate/Approve | Chưa chạy |
| 07 | Bấm “Chạy Validation lại” khi còn placeholder | Kết quả mới CURRENT nhưng vẫn có Issue về phần chưa xác nhận; số content version không tăng vì chỉ Validate | Chưa chạy |
| 08 | Lịch sử → chọn V1, “Giữ lần này để đối chiếu”, chọn V2 | V1 giữ input/Issue cũ (`nhanh chóng`); V2 hiển thị input mới/placeholder; không lấy Issue live làm lịch sử | Chưa chạy |
| 09 | Refresh URL đang chọn run; Back/Forward | Giữ/khôi phục đúng `validation_run`; lịch sử không bị gán CURRENT chỉ vì đang mở | Chưa chạy |
| 10 | Hai tab cùng mở editor ở V2; tab A lưu, tab B lưu draft khác | Tab B nhận 412, giữ draft; xem mới nhất chỉ đọc, không tự lấy ETag mới rồi ghi đè | Chưa chạy |
| 11 | Requirement chưa Validate → Approve | Bị chặn; không tạo quyết định thành công | Chưa chạy |
| 12 | HIGH CURRENT → thử Approve thiếu acknowledgement/lý do; sau đó nhập đủ | Thiếu bị chặn; chỉ quyết định có xác nhận + lý do được chấp nhận theo chính sách hiện hành | Chưa chạy |
| 13 | Sửa HIGH → OUTDATED rồi thử Approve | Vẫn bị chặn dù có lý do; phải Validation lại, không có override outdated | Chưa chạy |
| 14 | Xem Review History, Version History sau các bài | Quyết định/actor/run đúng; Approve không tạo content version hoặc làm Validation cũ OUTDATED | Chưa chạy |
| 15 | Tài khoản TEST thứ hai được cấp VIEWER | Xem hướng dẫn/lịch sử; không có quyền sửa, Validate hoặc Approve | Chưa chạy |
| 16 | Chọn run của Requirement khác qua query hoặc URL Requirement khác Project | Không hiển thị snapshot sai đối tượng/không có quyền; lỗi rõ ràng | Chưa chạy |
| 17 | Thêm >10 lần Validation bằng thao tác người dùng nếu muốn kiểm tra phân trang | Tổng đúng, trang sau đúng Requirement, refresh không đổi snapshot | Chưa chạy |
| 18 | Trên Requirement đã có Issue v1 RESOLVED và Issue v2 CURRENT, refresh Detail | V2 ở nhóm hiện tại; v1 nằm trong nhóm lịch sử mặc định thu gọn; summary không cộng Issue run cũ | Chưa chạy |
| 19 | Mở nhóm lịch sử, xem Issue v1 và link AnalysisRun; thử deep link Issue v1 | Có trạng thái/run nguồn và nhãn chỉ để truy vết, không Apply/Resolve/Dismiss đề xuất cũ; mở đúng snapshot/nhóm, không biến v1 thành CURRENT | Chưa chạy |
| 20 | Sau khi cho phép restart backend nhận bugfix, tạo Feedback cùng câu GUIDANCE rồi Validate Requirement GUIDANCE trong cùng Project | Retrieval có candidate nhưng run vẫn COMPLETED, Issue `nhanh chóng` hiện đúng; evidence không bị tuyên bố SUPPORTS bởi fixture | Chưa chạy |

Nếu đã Approve, dùng Reopen theo nghiệp vụ trước khi sửa, không chỉnh database. Bài 10
chỉ là thao tác hai editor qua UI, không chạy automated cleanup trên database này.

HTTP 428 và legacy thiếu snapshot được automated mock/API tests bao phủ; UI bình thường
gửi ETag hợp lệ nên không tự tạo dữ liệu lỗi hoặc sửa database để ép hai trường hợp này.
PostgreSQL locking/concurrency chưa kiểm chứng ở lượt hardening ngày 10/12: Docker daemon
không khả dụng, socket Docker không tồn tại. Không thay bằng kết quả SQLite/mock.

Kiểm tra thêm v2: mở rộng phần thao tác Issue, đề xuất/hướng sửa chỉ xuất hiện một lần
trong card (không lặp ở khối thứ hai); Sao chép/Áp dụng vẫn dùng được. Hủy preview không
ghi nội dung. Sau lưu, Issue không tự đóng; lịch sử run cũ vẫn nguyên vẹn. Kiểm tra model
v2 qua identity sau khi người dùng chủ động restart backend.

## Khởi động lại/dừng đúng profile khi cần

Hiện dịch vụ mới đang chạy: API PID `20543`, npm supervisor `20544`, Vite listener `20565`.
PID có thể thay đổi/reuse; luôn kiểm tra command và port trước khi gửi tín hiệu:

```sh
ps -p 20543,20544,20565 -o pid=,ppid=,command=
lsof -nP -iTCP:18010 -iTCP:5184 -sTCP:LISTEN
```

Chỉ khi output khớp runner `manual_e2e.phase2_validation serve` và Vite config
`/private/tmp/reqforge-phase2-validation-20261209/vite.config.mts`, dừng đúng PID cần dừng.
Không kill toàn bộ Python/Node, không đụng 18009/5183/5180/5181.

Khi hai port của profile mới đã trống, chạy lại bằng hai Terminal (foreground, Ctrl+C
chỉ dừng service trong Terminal đó). **Không chạy `prepare` lần nữa**:

Terminal backend:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
env -u TEST_DATABASE_URL -u REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL \
  /private/tmp/reqforge-sources-20261208-venv/bin/python \
  -m manual_e2e.phase2_validation serve
```

Terminal frontend:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/frontend'
VITE_API_BASE_URL=http://127.0.0.1:18010 npm run dev -- \
  --config /private/tmp/reqforge-phase2-validation-20261209/vite.config.mts \
  --host 127.0.0.1 --port 5184 --strictPort
```

Runner kiểm tra path/inode/purpose/schema, không migration, seed hoặc xóa database.
Nếu file tạm/venv đã bị hệ điều hành xóa, dừng và kiểm tra; không tự khởi tạo lại dữ liệu
người dùng. Không tự chuyển DATABASE_URL sang PostgreSQL hoặc môi trường Manual khác.
