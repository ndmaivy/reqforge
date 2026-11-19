# Manual E2E tích hợp IMP-01–04 và CON-01–04

Chuẩn bị ngày 2026-11-18. **Môi trường đã chạy, chưa thực hiện các workflow Manual E2E.**
Chưa tạo tài khoản, Project, Feedback, Import Batch, Requirement, AnalysisRun hoặc quyết định.
Không tự seed khi backend khởi động, không dùng test cleanup harness.

## 1. URL và danh tính đã xác minh

| Thành phần | Địa chỉ / danh tính |
|---|---|
| Frontend | **http://127.0.0.1:5176/login** |
| Đăng ký | http://127.0.0.1:5176/register |
| Backend / Swagger | http://127.0.0.1:18002/docs |
| Health / readiness | http://127.0.0.1:18002/health ; http://127.0.0.1:18002/ready |
| Identity chỉ có trong runner Manual này | http://127.0.0.1:18002/__manual-e2e/identity |
| PostgreSQL | **127.0.0.1:55443** → container 5432 |
| Container | `reqforge-imp-con-manual-pgtest` |
| Container ID | `2d8b65b2d61e7354cc6a971e0ff15b2f4d7d485d82a99bb1deae6f1b3d8bf8f9` |
| Database / role | `reqforge_imp_con_manual_test` / `imp_con_manual_test` |
| PostgreSQL version / cluster ID | 16.15 / `7709433007997145121` |
| Alembic revision | **20261117_0015** |
| Schema | 24 bảng gồm alembic_version; 8 trigger được bật |
| Volume mới, lưu bền | `reqforge_imp_con_manual_pgdata` |
| AI thực tế | **StubAIClient**, provider `stub`, model adapter `stub-v1` |

Container/volume/database/ba port đều được kiểm tra không trùng trước khi tạo. Chỉ database
mới, trống được migrate; không reuse storage cũ. Mọi bảng nghiệp vụ (23 bảng) có count = 0
sau provision và sau startup/readiness. Thông tin này là trạng thái bàn giao, không phải
lệnh yêu cầu database phải trống sau khi người dùng bắt đầu nhập dữ liệu.

Đã xác minh bằng SQLAlchemy của **backend đang chạy**: current_database/current_user,
version, cluster ID, revision, schema/triggers. AI client được kiểm tra đúng lớp StubAIClient.
HTTP /health và /ready trả 200. Vite served JavaScript chứa API base 18002. CORS preflight
cho origin 5176 trả 200 và allow-origin đúng; origin Manual cũ 5175 bị từ chối (400).
Đây là kiểm tra hạ tầng/read-only HTTP, **không phải Browser E2E PASS**.
Snapshot bàn giao không chứa secrets: [environment_readiness.json](manual_e2e/imp_con/environment_readiness.json).

Dùng thống nhất `127.0.0.1`, không đổi sang localhost/port cũ. Frontend origin mới tách
localStorage/token khỏi 5175. Backend dùng `_env_file=None`, cấu hình đích tường minh;
frontend `envFile:false`, VITE_API_BASE_URL tường minh. Không sửa bất kỳ `.env` nào.

## 2. Tài khoản và Project: người dùng tự tạo

1. Mở URL đăng ký mới. Tự nhập họ tên, email TEST (ví dụ `owner.impcon@example.test`) và
   mật khẩu TEST riêng 8–128 ký tự. Không có tài khoản/mật khẩu mặc định được tạo sẵn.
2. Tài khoản tạo Project trở thành OWNER của Project đó. Tự tạo Project `IMP-UNDO` để
   thử A/B; không bấm Analyze hoặc review trước bài Undo an toàn.
3. Tạo thêm tài khoản TEST trong profile/browser khác, ví dụ `editor.impcon@example.test`
   và `viewer.impcon@example.test`. Owner vào Cài đặt → Thành viên của từng Project để
   thêm đúng email với role EDITOR hoặc VIEWER. Quyền là theo Project, không phải toàn hệ thống.
4. Dùng profile trình duyệt riêng: nhiều tab cùng origin chia sẻ token/localStorage;
   hai cửa sổ Incognito cùng profile cũng có thể chia sẻ. Không dùng hai tab chung session
   để giả lập hai reviewer khác nhau. Giữ tài khoản Owner ở cửa sổ thường, Editor ở
   profile riêng hoặc browser khác; Viewer ở session thứ ba.
5. Đăng nhập tại http://127.0.0.1:5176/login. Nếu gặp rate-limit đăng ký/đăng nhập,
   chờ theo giới hạn ứng dụng, không đổi policy hoặc tạo tài khoản bằng SQL.

## 3. CSV đã có trên máy, CHƯA được import

Thư mục trong repository: **`docs/manual_e2e/imp_con/`**.
CSV UTF-8 BOM, header thực tế được backend hỗ trợ:
`content,source,user_segment,context,notes,feedback_date`.

| File | Dòng Feedback | Dùng cho |
|---|---:|---|
| [01_import_A.csv](manual_e2e/imp_con/01_import_A.csv) | 3 | Import A, history/source, lọc |
| [02_import_B.csv](manual_e2e/imp_con/02_import_B.csv) | 2 | Import B, Undo B độc lập với A |
| [03_con_KEEP_A.csv](manual_e2e/imp_con/03_con_KEEP_A.csv) | 2 | Giữ A / loại B |
| [04_con_KEEP_B.csv](manual_e2e/imp_con/04_con_KEEP_B.csv) | 2 | Giữ B / loại A |
| [05_con_CLARIFICATION.csv](manual_e2e/imp_con/05_con_CLARIFICATION.csv) | 2 | Cần làm rõ, review-only history |
| [06_con_DEPENDENCY.csv](manual_e2e/imp_con/06_con_DEPENDENCY.csv) | 2 | Feedback NEW đã được Validation dùng |
| [07_con_CONCURRENT.csv](manual_e2e/imp_con/07_con_CONCURRENT.csv) | 2 | Hai reviewer, stale token |
| [08_con_MULTI_PAIR.csv](manual_e2e/imp_con/08_con_MULTI_PAIR.csv) | 3 | Hành vi nhiều cặp, tùy chọn mở rộng |

Files 03–07 đều chứa “Cho phép đăng nhập bằng Google.” và “Không cho phép đăng nhập bằng
Google.”, có context giống nhau trong từng cặp nhưng khác giữa các bài để tránh ghép chéo.
Dữ liệu là **giả lập TEST**, không phải Feedback người dùng thật hay dữ liệu đánh giá semantic.
A/B trong panel theo UUID, **không bảo đảm trùng dòng 1/2 của CSV hoặc bên cho phép/phản đối**.
Vị trí nguồn là thứ tự thành viên batch (1..N), không phải số dòng vật lý bao gồm header.

A/B có feedback_date tháng 01/2026 cố ý khác ngày import. Bộ lọc ngày nhập dùng thời gian
Import Batch thực tế hôm nay theo múi giờ trình duyệt, không dùng feedback_date cũ.
Không chỉnh sửa clock hoặc timestamp database để tạo dữ liệu demo.

## 4. IMP — Import A/B → History → Origin → Date/Source Filter → Undo B

Tại Project `IMP-UNDO`, khi còn trống:

1. Import `01_import_A.csv`, đợi hoàn tất 3 Feedback; import `02_import_B.csv`, đợi 2.
   Tổng 5. Hai lần import phải có batch ID riêng, tên file/người/thời gian/số lượng đúng.
2. Mở Lịch sử nhập phản hồi: B mới hơn đứng trước A; mở từng batch, nội dung và thứ tự
   tương ứng 3/2 dòng. Mở Feedback Detail → Nguồn phản hồi → đúng batch/file/vị trí.
3. Lọc file A → 3, B → 2. Kết hợp hôm nay + file; xóa bộ lọc về 5. Đổi khoảng ngày sai
   thứ tự phải có thông báo. Lọc ngày tháng 01/2026 không được nhầm feedback_date là ngày nhập.
4. Giữ tất cả Feedback chưa Analyze/chưa review/dependency. Undo B, xác nhận đúng tên
   file và 2 Feedback. Còn đúng 3 của A; A giữ nguyên. B vẫn có metadata UNDONE, các
   Feedback B không còn truy cập được; detail batch không dựng nội dung giả cho ID đã xóa.
5. Undo B lần hai phải bị chặn/không còn hành động; không ảnh hưởng A. Không xem Undo này
   là cơ chế restore và không áp dụng Undo lên batch có history chỉ để làm demo.
6. Tùy chọn: tự ghi 1 Feedback thủ công, tự tạo Public Feedback Form và gửi 1 phản hồi qua
   URL local mới. Kiểm tra nguồn manual/public và các bộ lọc. Database mới không có legacy;
   bài nguồn legacy là SKIP nếu không có fixture được phê duyệt, không tạo nguồn giả.

## 5. CON — cảnh báo, KEEP, clarification, exclusion history và quyền

Tạo Project `CON-REVIEW`, thêm Editor/Viewer vào Project. Import files 03/04/05 theo từng bài;
không Analyze các Feedback dự định loại. Context TEST tách ba cặp.

- File 03: mở Feedback có khả năng mâu thuẫn → Xem xét mâu thuẫn. Quan sát A/B thực tế.
  Chọn KEEP_A_EXCLUDE_B; note trống/whitespace phải bị chặn. Nhập lý do rõ ràng, xác nhận.
  Feedback B gốc vẫn được giữ/status không tự ARCHIVED; có exclusion riêng.
- File 04: chọn KEEP_B_EXCLUDE_A với lý do, xác nhận. Kiểm tra loại đúng A theo UUID panel.
- CON-03 “Feedback bị loại trừ”: xem reason/reviewer/time/case/event, snapshot cặp, nguồn
  file và link batch. Lọc reviewer ID/ngày, refresh, deep link, Back/Forward. Không có restore.
- File 05: NEEDS_CLARIFICATION có thể không note, không loại bên nào. Không có bản ghi mới
  trong danh sách exclusion. History sequence tăng; có thể quyết định tiếp nếu còn đủ điều kiện.
  Clarification không tự tạm dừng AI; nếu sau đó Analyze, KEEP có thể không còn hợp lệ.
- Thử Undo batch file 05 sau clarification: phải 409 vì review history, dù không có exclusion.
- Viewer xem được cảnh báo/history/origin/exclusion nhưng không có quyền quyết định.
  Không có Project membership thì không được đọc lịch sử/data Project đó. API vẫn kiểm tra
  quyền; việc ẩn nút không phải bằng chứng duy nhất của authorization.
- Archive một Feedback bình thường bằng UI nếu muốn: không được tự biến thành exclusion.

Không chọn hoặc loại Feedback dựa trên “confidence đúng tuyệt đối”. CON-01 deterministic
warning không có xác suất đã hiệu chuẩn; CON-02 là quyết định BA.

## 6. Dependency 409: Feedback còn NEW nhưng đã được Validation dùng

Dùng **Project riêng `CON-DEPENDENCY`**, chỉ import file 06 gồm 2 Feedback; không Analyze.
Cách này giữ số candidate hợp lệ <=10 để independent retrieval không bỏ hai Feedback vì top-k.

1. Yêu cầu → tạo Requirement thủ công (source MANUAL/nhập thủ công, không cần User Need):
   - Title: `Đăng nhập bằng Google`.
   - Description: `Hệ thống cho phép người dùng đăng nhập bằng tài khoản Google.`
2. Bấm Kiểm tra yêu cầu, chờ run COMPLETED. Không cần Approve.
3. Trong Network/response GET Requirement detail hoặc AnalysisRun, kiểm tra
   `input_snapshot.context.validation_evidence_candidates` có hai feedback_id của file 06.
   Dùng run ID thực tế từ UI; không suy đoán rằng một mục trống trên UI nghĩa là không retrieve.
4. StubAIClient phân loại evidence **IRRELEVANT**, không đánh giá ngữ nghĩa. Section chỉ
   hiển thị SUPPORTS/CONTRADICTS có thể trống, đây là hành vi stub đã biết.
5. Feedback vẫn NEW nhưng đã có AI/Validation snapshot. Mở cặp, KEEP bất kỳ bên nào để loại:
   backend phải 409 `analysis_history`/dependency phù hợp; không tạo exclusion, không sửa run cũ.
6. NEEDS_CLARIFICATION vẫn có thể ghi nếu cặp và điều kiện chung còn hợp lệ. History cũ giữ nguyên.

Bài bổ sung đơn giản: tại Project khác, Analyze một cặp rồi thử loại Feedback ANALYZED:
409 `not_new` là hợp lệ. Phân biệt bài này với kiểm chứng lịch sử tiêu thụ của Feedback NEW.

## 7. Cạnh tranh và dữ liệu stale

Project `CON-CONCURRENT`, import file 07; Owner/Editor có session khác nhau và cùng được
thêm vào Project. Cả hai mở đúng cùng cặp trước khi người thứ nhất quyết định.

1. Người thứ nhất KEEP và xác nhận; người thứ hai gửi quyết định từ panel/token cũ.
   Chỉ một quyết định thành công; người thứ hai 409 stale/busy/not-current phù hợp, UI refetch,
   không tự retry POST. Kiểm tra đúng một exclusion và không có event quyết định đối nghịch.
2. Lặp trên cặp mới nếu muốn hai người bấm gần đồng thời. Điều này là smoke UI concurrency,
   không thay thế PostgreSQL synchronization/barrier tests để chứng minh row locking.
3. Stale edit: dùng cặp mới, BA mở panel; session khác sửa Feedback NEW/context trước khi BA
   áp dụng. Token cũ phải bị chặn; không ghi đè nội dung/khôi phục hay sửa history.
4. Stub chạy nhanh; có thể không quan sát được RUNNING/PENDING đủ lâu để bấm KEEP. Nếu không
   bắt được cửa sổ này, ghi **SKIP — stub quá nhanh**, không fake delay, sửa status bằng SQL
   hoặc tuyên bố test contention đã PASS. Các PostgreSQL tests trước đã có Events/locks.

Tùy chọn file 08 trong Project `CON-MULTI`: có một bên cho phép và hai bên phản đối.
“Giữ” chỉ theo cặp/thời điểm; Feedback từng được giữ có thể bị loại ở case sau nếu vẫn NEW/
chưa dùng. Feedback đã loại không được KEEP trong cặp khác; clarification không restore.
Đọc [CON-04 policy](con04_feedback_contradiction_policy.md) trước khi đánh giá kết quả.

## 8. Stub và những gì chưa được chứng minh

- Chính xác **StubAIClient**, không ManualMatchingAI/controlled fixture, không HTTP provider.
- Stub Analysis trả proposal theo nội dung, Need/Requirement mẫu và confidence fixture;
  không có khả năng semantic như AI thật. Matching policy vẫn áp dụng, có thể NEEDS_REVIEW.
- Validation stub không xác nhận semantic support/conflict; tất cả assessment là IRRELEVANT.
  Đây vẫn là usage history thật trong Manual TEST sau khi **người dùng** bấm Validate.
- CON detector chạy deterministic riêng, không phụ thuộc StubAIClient.
- Chưa chạy Browser workflows, chưa upload CSV, không gọi bất kỳ POST nghiệp vụ nào khi chuẩn bị.
- Không dùng môi trường này làm bằng chứng độ chính xác provider, semantic precision/recall,
  calibrated confidence, exactly-once provider execution hoặc giải quyết mọi mâu thuẫn.
- Pagination chỉ có thể kiểm tra đầy đủ sau khi người dùng tự tạo đủ bản ghi. Có thể tự import
  lặp file để tạo batch mới nếu muốn, nhưng ghi nhận tổng thực tế và không nhầm các lần import.
- Bài khác ngày/midnight/DST cần dữ liệu/thời điểm phù hợp; không tự sửa ngày trong DB.

## 9. Lệnh an toàn và log

Hiện cả ba dịch vụ đã chạy. **Không chạy lại provision-new/launch khi đang hoạt động.**
Không có thao tác cleanup/reset/drop trong tooling này. Không dùng pytest hoặc test harness
với DATABASE_URL/TEST_DATABASE_URL trỏ vào Manual database.

Kiểm tra chỉ đọc:

```sh
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.imp_con check
python3 -m manual_e2e.imp_con verify
```

Nếu sau này người dùng đã dừng **chỉ dịch vụ mới** và port tương ứng trống, có thể tự chạy
hai terminal (PostgreSQL mới phải còn hoạt động). Không áp dụng lệnh này để restart dịch vụ cũ:

```sh
# Terminal Backend TEST, port 18002
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.imp_con serve
```

```sh
# Terminal Frontend TEST, port 5176; runner kiểm tra đúng backend trước khi chạy Vite
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.imp_con web
```

- Tooling: `backend/manual_e2e/imp_con.py`, chỉ import khi chạy explicit CLI này; không đổi app runtime.
- State/PIDs: `/private/tmp/reqforge-imp-con-manual/state.json`.
- Backend/frontend log: `backend.log` / `frontend.log` trong cùng thư mục private.
- JWT secret ngoài Git, file mode 0600, parent mode 0700; không in/chép giá trị. Password PG
  được sinh ngẫu nhiên, runner chỉ lấy riêng từ container mới sau kiểm tra danh tính, không
  đưa vào command line/URL/log. Không dùng password hoặc JWT của production.
- Provision/readiness log: `/tmp/reqforge-imp-con-manual-provision.log`,
  `/tmp/reqforge-imp-con-manual-launch.log`, `/tmp/reqforge-imp-con-manual-readiness.log`.
- Volume mới giữ data khi container stop/start; đừng xóa container/volume hoặc private state
  trong quá trình Manual E2E. Không tự provision lại/migrate database đã có dữ liệu.

## 10. Phiếu ghi kết quả và an toàn

Dùng [checklist PASS/FAIL](manual_e2e/imp_con/checklist.md). Tất cả bài nghiệp vụ hiện
**CHƯA CHẠY**, chỉ preflight hạ tầng đã PASS. Ghi rõ lý do SKIP, không đánh dấu PASS suy đoán.

Không kết nối/thay đổi production 5432, Manual 55432/55435, verification 55434/55436–55442.
Không dùng volume/container/database cũ; không restart Manual backend/frontend 18001/5175.
Không có migration mới hoặc app/API/schema change; chỉ chạy migration hiện có trên DB mới.
Không tự tạo/xóa dữ liệu Manual của người dùng, không gọi AI thật, commit, push hoặc deploy.
