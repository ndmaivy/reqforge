# Final Manual E2E — IMP + CON + FILE

Chuẩn bị ngày 2026-11-18. Đây là môi trường mới, **chưa chạy các workflow Browser E2E**.
Chưa tạo tài khoản, Project, Feedback, batch hoặc quyết định BA. Không seed tự động.

## 1. Môi trường đang chạy

| Thành phần | Địa chỉ / danh tính |
|---|---|
| Frontend / đăng nhập | **http://127.0.0.1:5177/login** |
| Đăng ký | **http://127.0.0.1:5177/register** |
| Backend / Swagger | **http://127.0.0.1:18003/docs** |
| Health / readiness | http://127.0.0.1:18003/health ; http://127.0.0.1:18003/ready |
| Identity Manual read-only | http://127.0.0.1:18003/__manual-e2e/identity |
| PostgreSQL | **127.0.0.1:55445 → container 5432** |
| Container | `reqforge-imp-con-file-manual-pgtest` |
| Container ID | `f1e3553e219396609570ae3a2eeec6f1c33b9b56d68df1b0fa7d19eec1670d85` |
| Database / role | `reqforge_imp_con_file_manual_test` / `imp_con_file_manual_test` |
| Volume mới riêng | `reqforge_imp_con_file_manual_pgdata` |
| PostgreSQL / cluster ID | 16.15 / `7709540928285773858` |
| Alembic | **20261118_0016** |
| Schema | 24 bảng gồm alembic_version; 8 trigger bật |
| AI | **StubAIClient**, `LLM_PROVIDER=stub`, adapter `stub-v1` |

Tên container/volume và ba port được kiểm tra trống trước khi tạo. Database chỉ được tạo
trong cluster mới sau khi xác minh danh tính và danh sách database mặc định. Chỉ database
mới trống được migrate lên 0016. Không migrate/reset database Manual cũ.

Đã kiểm tra SQLAlchemy engine thực tế trong backend, revision, schema, triggers và
23 bảng nghiệp vụ đều có count 0 sau startup. `/health` và `/ready` trả 200. CORS chỉ
cho frontend 5177; origin Manual 5175/5176 bị từ chối. JavaScript Vite thực tế trỏ API
18003, không 18001/18002. Không gọi POST nghiệp vụ để kiểm tra readiness.

- [Snapshot readiness](manual_e2e/imp_con_file/environment_readiness.json).
- Backend `_env_file=None`, URL cố định; không lấy credentials production.
- Frontend `envFile:false`, API base tường minh, cache riêng tại
  `/private/tmp/reqforge-imp-con-file-manual/vite-cache`.
- Dependencies parser nằm riêng `/private/tmp/reqforge-final-manual-deps`, không cài đè
  packages của backend Manual cũ. Không thay đổi `.env`.
- Tất cả URL dùng `127.0.0.1`; đừng đổi sang localhost hoặc port cũ. Origin mới cũng
  tách localStorage/token khỏi 5175/5176. Source frontend vẫn dùng chung repository;
  HMR không phải cơ chế giữ code cũ. Dùng đúng tab **5177** cho đợt này.

Hiện các dịch vụ đã chạy, **không chạy lại provision/launch**. Kiểm tra read-only:

```sh
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.imp_con_file check
python3 -m manual_e2e.imp_con_file verify
```

Không dùng pytest, `TEST_DATABASE_URL` hoặc cleanup harness trên database Manual này.
Runner từ chối các biến môi trường test-cleanup, không có lệnh reset/drop/truncate.
Không đọc/in JWT secret hoặc password. Log riêng:
`/private/tmp/reqforge-imp-con-file-manual/backend.log` và `frontend.log`.

## 2. Tài khoản và các Project độc lập

1. Mở đăng ký 5177, tự tạo tài khoản TEST Owner (ví dụ `owner.final@example.test`) với
   mật khẩu TEST riêng. Không có tài khoản/password mặc định được seed.
2. Tạo Editor và Viewer bằng browser profile khác, ví dụ `editor.final@example.test`,
   `viewer.final@example.test`. Owner vào Cài đặt → Thành viên và thêm đúng email/role
   cho từng Project cần kiểm tra. Role theo Project, không phải role toàn hệ thống.
3. Nhiều tab cùng profile dùng chung token. Dùng browser/profile riêng để giả lập reviewer
   khác nhau; hai cửa sổ Incognito có thể vẫn chia sẻ session. Nếu bị rate limit,
   chờ theo chính sách, không tạo user bằng SQL hoặc sửa cấu hình.
4. Mỗi dòng dưới đây nên là **Project riêng**. Không Analyze/review dữ liệu dành cho Undo
   hoặc exclusion trước khi đến đúng bài. Một AI job đang chạy có thể chặn exclusion
   toàn Project; tách Project giúp các bài không gây dependency cho nhau.

| Project gợi ý | Dữ liệu | Mục đích |
|---|---|---|
| FINAL-IMP | 01 + 02 | Import A/B, History/Origin/filter, Undo B |
| FINAL-FILE | 03, 20–29 | Preview và các định dạng/lỗi |
| FINAL-KEEP-A | 10 | Giữ A / loại B |
| FINAL-KEEP-B | 11 | Giữ B / loại A |
| FINAL-CLARIFY | 12 | Cần làm rõ, không exclusion |
| FINAL-CONCURRENT | 13 | Hai BA cùng quyết định |
| FINAL-DEPENDENCY | 14 | Analysis → dependency 409 |
| FINAL-VALIDATION-NEW | 15 | NEW nhưng đã có evidence/snapshot → 409 |
| FINAL-STALE | 16 | Feedback đổi sau khi BA mở panel |
| FINAL-PRIVATE | Tự tạo Project rỗng | Không thêm Viewer/Editor để thử isolation |

## 3. Files mẫu đã có trên máy, chưa import

Thư mục: **[docs/manual_e2e/imp_con_file/](manual_e2e/imp_con_file/)**.
Toàn bộ dữ liệu là giả lập TEST, không phải dữ liệu người dùng thật.
[Manifest SHA-256 và mục đích từng file](manual_e2e/imp_con_file/samples_manifest.json).

| File | Preview kỳ vọng | Dùng cho |
|---|---:|---|
| `01_import_A.csv` | 3 | A không đổi; History/Origin/filter |
| `02_import_B_undo.csv` | 2 | Undo độc lập với A |
| `03_preview_edit_drop.csv` | 3 → lưu 2 | Sửa dòng 2, bỏ dòng 3 |
| `10_con_keep_A.csv` | 2 | KEEP_A_EXCLUDE_B |
| `11_con_keep_B.csv` | 2 | KEEP_B_EXCLUDE_A |
| `12_con_clarification.csv` | 2 | NEEDS_CLARIFICATION |
| `13_con_concurrent.csv` | 2 | Hai reviewer |
| `14_dependency_analysis.csv` | 2 | Analyze trước rồi thử Undo/exclusion |
| `15_dependency_validation_NEW.csv` | 2 | Validate dùng Feedback vẫn NEW |
| `16_con_stale_edit.csv` | 2 | Stale expected token |
| `20_feedback.xlsx` | 3 | Worksheet có header, tiếng Việt |
| `21_structured_vi.docx` | 6 | Title/Heading bị bỏ; 2 numbered + 2 bullet + 2 hàng bảng |
| `22_ambiguous_vi.docx` | 5, mặc định chọn 4 | Heading không style mặc định bỏ chọn; bảng không header |
| `23_text_multi_page_vi.pdf` | 4 trên 2 trang | Mục số 2 trang 1 có dòng tiếp nối; tiếng Việt |
| `24_ambiguous_columns_vi.pdf` | 2, mặc định chọn 1 | Nhiều cột/ranh giới mơ hồ; BA phải đọc lại |
| `25_scan_no_text.pdf` | Lỗi OCR | Ảnh thật trong PDF, không text layer |
| `26_encrypted.pdf` | Lỗi password-protected | Ứng dụng từ chối, không cần mở khóa |
| `27_corrupt.pdf` | Lỗi sai định dạng | File hỏng có chủ đích |
| `28_empty.pdf` | Lỗi rỗng | 0 byte |
| `29_too_many_pages.pdf` | Lỗi giới hạn trang | 51 trang, giới hạn mặc định 50 |

CSV UTF-8 BOM có header thực tế: `content,source,user_segment,context,notes,feedback_date`.
`feedback_date` cố ý là tháng 01/2026; đó **không phải** ngày import. Filter ngày nhập dùng
thời điểm batch hiện tại theo múi giờ trình duyệt. Không sửa timestamp DB để demo.

Files 10–16 chứa đúng cặp “Cho phép đăng nhập bằng Google.” / “Không cho phép đăng nhập
bằng Google.”; mỗi bài có context riêng. A/B trên panel được sắp theo UUID, **không bảo đảm
trùng thứ tự dòng file**. Chọn theo nhãn/ID panel và kiểm tra kết quả, không suy từ nội dung.

Các file đã được trích xuất offline, không HTTP/database; kết quả ở
[extraction_readiness.json](manual_e2e/imp_con_file/extraction_readiness.json). Đây là
kiểm tra file mẫu, **không phải Browser E2E PASS**. PDF text có font DejaVu subset và
ToUnicode; file scan chỉ chứa ảnh. Không sửa mẫu lỗi thành file hợp lệ để đạt PASS.

## 4. Cách ghi kết quả

Điền **PASS / FAIL / SKIP**, ghi batch ID/feedback ID/case ID và bằng chứng UI/Network.
Các ô bên dưới để trống vì chưa có người thực hiện. Không chụp/chia sẻ bearer token,
preview token hoặc mật khẩu. Dữ liệu snapshot/history không được sửa bằng SQL.

## A. Import và Preview — FILE-01/02/03

| ID | Các bước ngắn gọn | Kỳ vọng | PASS/FAIL/SKIP | Bằng chứng/ghi chú |
|---|---|---|---|---|
| A01 | FINAL-FILE: chọn 03 → Trích xuất, chưa Confirm; xem inbox/history ở tab khác | Không có Feedback/batch mới khi chỉ preview | | |
| A02 | Sửa dòng 2, bỏ dòng 3, Confirm | Đúng 2 Feedback; nội dung đã sửa; dòng bỏ không tồn tại | | |
| A03 | Mở Detail Feedback vừa sửa → nguồn/batch | Tách nội dung hiện tại và bản trích xuất gốc; đúng file/người/thời gian/vị trí | | |
| A04 | Preview lại 03 rồi Hủy/đóng; refresh inbox/history | Không thêm batch/Feedback; không lưu draft qua refresh | | |
| A05 | Preview 20 XLSX, Confirm | Đúng 3; source worksheet/row đúng | | |
| A06 | Preview 21 DOCX | Đúng 6; Title/Heading không thành Feedback; numbered/bullet/bảng đúng thứ tự; dòng tiếp nối cùng Feedback | | |
| A07 | Sửa/bỏ một mục DOCX, Confirm | Count đúng lựa chọn; source paragraph/table giữ nguyên | | |
| A08 | Preview 22 DOCX | Heading nghi ngờ bỏ chọn, cảnh báo bảng/ranh giới; BA quyết định chỉnh/bỏ trước lưu | | |
| A09 | Preview 23 PDF | Đúng 4; tiếng Việt, thứ tự trang, vị trí page và continuation đúng; có cảnh báo đọc lại | | |
| A10 | Preview 24 PDF | Cảnh báo nhiều cột/ranh giới; không coi mỗi dòng là Feedback; BA chỉnh/bỏ hợp lý | | |
| A11 | Lần lượt chọn 25–29 rồi Trích xuất | OCR/password/invalid/empty/page-limit có thông báo phù hợp; không batch nào được tạo | | |
| A12 | Preview rồi để content whitespace / bỏ chọn tất cả | Confirm bị chặn; không tạo dòng rỗng | | |
| A13 | Preview file mới, Confirm; gửi lại chính request confirm bằng công cụ Network của trình duyệt | Cùng receipt/IDs, vẫn một batch; không duplicate | | |
| A14 | Preview chưa lưu, giữ tab quá thời điểm hết hạn hiển thị (mặc định 15 phút), sau đó Confirm | HTTP 410 + thông báo, draft giữ lại; không tự retry/tạo batch | | |

A13: thao tác gửi lại là do **người kiểm thử** làm trên request của mình. Có thể dùng
Edit and Resend/Replay hoặc Copy as fetch trong DevTools riêng; không đưa token vào
file/script chia sẻ hoặc command history. Nếu UI chặn double click thì thử Network
replay để kiểm tra backend, không kết luận chỉ từ nút disable. Hủy không thu hồi token
đã sao chép; token vẫn ràng buộc user/Project đến lúc hết hạn. Sau lỗi network mơ hồ,
kiểm tra History trước khi tạo preview mới, tránh chủ động tạo hai lần import khác nhau.

## B. Import Management — IMP-01/02/03/04

Chỉ dùng FINAL-IMP, chưa Analyze/review/exclude. A/B đều Confirm toàn bộ, không sửa/bỏ dòng.

| ID | Các bước | Kỳ vọng | PASS/FAIL/SKIP | Bằng chứng/ghi chú |
|---|---|---|---|---|
| B01 | Import 01 rồi 02 qua preview/confirm | 5 Feedback; hai batch riêng 3/2, B mới nhất trước | | |
| B02 | History → mở từng batch | Tên file, ngày nhập, importer ID, count, danh sách/thứ tự đúng; active | | |
| B03 | Feedback Detail A/B → Nguồn → link batch | Không nhầm A/B; vị trí file đúng; ngày nhập không phải feedback_date | | |
| B04 | Filter file A/B, hôm nay + file, xóa filter | Count 3/2/5 chính xác; pagination về trang đầu | | |
| B05 | Đảo từ ngày > đến ngày; chọn ngày 01/2026 | Lỗi range rõ; ngày feedback_date cũ không giả là ngày nhập | | |
| B06 | History filter ngày/tên file/trạng thái, reset/refresh | Tên/total/order đúng; không kết quả cũ khi đổi Project | | |
| B07 | Undo B chưa có dependency, xác nhận tên file + 2 | Chỉ B bị xóa; còn 3 của A; B metadata UNDONE giữ nguyên | | |
| B08 | Mở lại B, thử Undo lần nữa; link Feedback B cũ | Không Undo lần hai; Detail Feedback 404; Batch không dựng Feedback giả | | |
| B09 | Tự tạo Feedback manual và public form local, gửi một phản hồi | Nguồn manual/public phân biệt; file/date filter đúng; UNKNOWN không bị giả là manual | | |
| B10 | Sửa content một Feedback A sau khi đã chụp nguồn | File/batch/source location/extracted text vẫn giữ nguyên | | |
| B11 | Khi tự tạo đủ dữ liệu để sang trang: đổi page/filter/Project nhanh rồi refresh | Total và thứ tự ổn định, reset filter đúng; không lẫn Project | | |

B11 có thể SKIP nếu chưa đủ dữ liệu. Mỗi lần chủ động preview/confirm mới là batch mới,
không phải duplicate của cùng token. Database mới không có legacy; kiểm tra UNKNOWN legacy
là **SKIP** nếu chưa có fixture được phê duyệt, không tự bịa legacy bằng SQL/backfill.

## C. Feedback Contradiction — CON-01/02A/03/04

Dùng Project riêng cho từng file. Chưa Analyze Feedback dự định loại.

| ID | Các bước | Kỳ vọng | PASS/FAIL/SKIP | Bằng chứng/ghi chú |
|---|---|---|---|---|
| C01 | FINAL-KEEP-A: import 10, mở cảnh báo | Hai Feedback cạnh nhau; lý do/evidence heuristic, ghi rõ cần BA xem xét | | |
| C02 | Xem xét → KEEP_A_EXCLUDE_B; thử note trống rồi nhập lý do và xác nhận | Trống bị chặn; có lý do thành công, đúng B bị loại; không hard-delete/ARCHIVED | | |
| C03 | FINAL-KEEP-B: import 11; KEEP_B_EXCLUDE_A với lý do | Đúng A bị loại, B giữ; quyết định/case/sequence không lẫn C02 | | |
| C04 | Feedback bị loại trừ → detail/history/nguồn | Đúng reason/reviewer/time/case/event/snapshot/file; không restore/sửa decision | | |
| C05 | Thử chọn Feedback đã loại cho Analyze và xem pool nghiệp vụ mới | Không đủ eligibility/không vào pool mới; không tạo run sử dụng ID đã loại | | |
| C06 | FINAL-CLARIFY: import 12, NEEDS_CLARIFICATION | Ghi history; không exclusion, không tự archive; có thể review tiếp nếu vẫn hợp lệ | | |
| C07 | Thử Undo batch đã có clarification | 409 vì review history, dù không loại Feedback nào | | |
| C08 | Archive một Feedback bình thường ở Project khác | Không xuất hiện như exclusion; Undo Import, Archive, Exclusion là ba cơ chế riêng | | |
| C09 | FINAL-DEPENDENCY: import 14, Analyze cả hai, đợi terminal; sau đó thử Undo batch và KEEP | 409 dependency/not_new/unverifiable phù hợp; không xóa/sửa history, không exclusion mới | | |
| C10 | FINAL-VALIDATION-NEW: import 15, không Analyze; Validate Requirement thủ công theo hướng dẫn dưới; thử KEEP | Feedback còn NEW nhưng đã được dùng phải 409; không dựa riêng vào status NEW | | |
| C11 | Sau dependency bị từ chối: xem AnalysisRun/Validation/Review History ban đầu | Nội dung/snapshot/provenance cũ không đổi; không phát sinh BA quyết định thành công giả | | |

C05 mở rộng: trong Network/AnalysisRun của **các job do người dùng chủ động tạo sau exclusion**,
xác minh Feedback bị loại không nằm trong live grouping/retrieval input mới. Với Generation,
Feedback bị loại không được trở thành evidence mới; không suy từ việc UI không hiển thị
một item. Nếu không tạo đủ User Need/Requirement để quan sát, ghi SKIP phần này; không sửa
DB hoặc tự bỏ qua backend để tạo dependency. Option A chỉ loại NEW đã chứng minh chưa dùng;
Feedback đã sử dụng không được cascade loại khỏi các Need/Requirement lịch sử.

C09: stub Analysis có thể đưa đề xuất vào Matching Review tùy candidate/policy. Điều đó
không cản bài dependency: run/snapshot đã sử dụng Feedback là đủ. Không cần tự Confirm Need,
không thay threshold hoặc giả AnalysisRun. Nếu job FAILED vẫn có snapshot tiêu thụ, 409
là hợp lệ; ghi rõ terminal status thực tế.

C10 chi tiết, trên Project **chỉ có hai Feedback của file 15** để không bị top-k bỏ sót:

1. Tạo Requirement thủ công: title `Đăng nhập bằng Google`; description
   `Hệ thống cho phép người dùng đăng nhập bằng tài khoản Google và ghi nhận phiên đăng nhập.`
2. Bấm Validate, chờ COMPLETED. Trong GET AnalysisRun kiểm tra
   `input_snapshot.context.validation_evidence_candidates` có hai ID của file 15.
3. Stub đánh giá tất cả evidence `IRRELEVANT`; section chỉ hiện SUPPORTS/CONTRADICTS có
   thể trống. Trống section **không chứng minh** retrieval đã bỏ qua Feedback.
4. Xác minh Feedback vẫn NEW, thử KEEP để loại một bên: phải 409 `analysis_history` hoặc
   dependency liên quan; không thay đổi run, issue, evidence hoặc Review History cũ.

## D. Authorization, concurrency và isolation

| ID | Các bước | Kỳ vọng | PASS/FAIL/SKIP | Bằng chứng/ghi chú |
|---|---|---|---|---|
| D01 | Viewer mở Inbox/History/Origin/Contradiction/Exclusion | Đọc được trong Project đã thêm; không có quyền import/undo/review | | |
| D02 | Nếu kiểm tra API qua DevTools: Viewer gửi lại action của chính mình | 403, không dữ liệu mới; UI ẩn nút không thay thế authorization backend | | |
| D03 | Editor/Owner import/review trong Project được cấp quyền | Đúng quyền; không tự Confirm/Reject Need/Requirement hoặc tạo ReviewDecisionEvent giả | | |
| D04 | FINAL-CONCURRENT: import 13; Owner/Editor ở hai profile mở cùng cặp trước khi submit | Một KEEP thành công; request cũ còn lại 409 + refetch; chỉ một exclusion/quyết định terminal | | |
| D05 | FINAL-STALE: import 16; BA mở panel; người khác sửa Feedback/context trước khi BA áp dụng | 409 stale/refetch; không ghi đè nội dung mới hoặc history | | |
| D06 | Viewer/Editor mở URL hoặc GET UUID của FINAL-PRIVATE không được thêm quyền | 403/404 theo API; không lộ content/file/history/snapshot | | |
| D07 | Đổi Project nhanh, refresh/deep link/Back/Forward, mở batch/Feedback/exclusion URL trực tiếp | Đúng Project/data hoặc lỗi có nghĩa, không trang trắng/lộ dữ liệu | | |
| D08 | Sau KEEP/clarification/409/concurrent: đối chiếu lịch sử | Reviewer/time/reason/IDs/snapshot đúng; không event mâu thuẫn/duplicate | | |

Hai profile cùng lúc là smoke concurrency; không thay thế synchronized PostgreSQL tests.
Stub chạy nhanh nên cửa sổ RUNNING có thể không quan sát được. Nếu chưa bắt được race
AI job vs exclusion, ghi SKIP, không fake delay/status và không tự tuyên bố PASS.

## 5. Chính sách, giới hạn và tiêu chí chốt

- CON-01 là heuristic, không khẳng định chắc chắn đúng/sai. BA quyết định; KEEP chỉ có
  ý nghĩa theo cặp/thời điểm. Feedback khác từ khóa/không có cảnh báo không chứng minh
  không mâu thuẫn. Option A chưa giải quyết tất cả conflict khi đã có dependencies.
- NEEDS_CLARIFICATION không loại bên nào và không tự đình chỉ Analysis. Các hành động
  sau đó có thể khiến exclusion không còn hợp lệ. Không có restore trong CON-03.
- StubAIClient không đánh giá semantic như AI thật. Confidence của stub là fixture,
  không phải số đo độ chính xác. Không dùng kết quả đợt này làm provider-real E2E PASS.
- Word/PDF phức tạp vẫn cần BA sửa/bỏ: nhiều cột, text box, bảng lồng/merged, header/footer,
  paragraph chạy qua trang. Không OCR/LLM để suy đoán nội dung. Tách sai được ghi nhận
  để xem lại, không âm thầm đổi thuật toán hoặc threshold trong lúc demo.
- Import token mặc định 15 phút; expired/network error không tự xác nhận lại. Không lưu
  document staging trên server; origin snapshot chỉ tồn tại khi Confirm thành công.
- Cần đối chiếu tổng kết: không mất Feedback của batch khác, không sửa snapshot AI/
  Validation/Review History cũ, không quyết định tự động cho BA, không lộ dữ liệu Project.
- Có thể ghi "Manual E2E PASS" sau khi người dùng thực hiện và lưu bằng chứng. Những mục
  SKIP phải có lý do, không quy đổi thành PASS.

## 6. Những gì đã làm và không làm khi chuẩn bị

Đã provision container/volume/database **mới**, migrate 0016, khởi chạy backend/frontend
mới, xác minh read-only identity/readiness/CORS/API binding/StubAIClient, tạo 20 file
mẫu và kiểm tra trích xuất **offline**. Không gọi POST đăng ký, tạo Project, import,
Analyze, Validate hoặc review; không tự thực hiện các hàng checklist A–D.

Không kết nối/migrate/reset/cleanup production 5432, Manual 55432/55435/55443, Manual cũ
55433 hoặc verification 55434/55436–55442/55444. Không restart các dịch vụ Manual đã có
18001/5175 và 18002/5176. Chỉ frontend **mới** 5177 được hoàn tất cấu hình cache riêng
trong quá trình setup trước bàn giao. Không cleanup harness trên Manual mới, không AI
provider thật, không commit/push/deploy. Container/volume/dịch vụ mới được giữ lại.
