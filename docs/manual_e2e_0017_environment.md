# Manual E2E toàn hệ thống ReqForge revision 0017

Môi trường riêng đã khởi động ngày 2026-11-26 với source hiện tại, gồm các thay đổi chưa commit của những mốc trước. Chỉ xác minh hạ tầng và API contract; chưa thao tác Browser E2E, chưa đăng ký tài khoản hoặc tạo Project/Feedback/Import Batch/AI job/quyết định BA.

## Địa chỉ và danh tính

| Thành phần | Giá trị |
| --- | --- |
| Frontend | **http://127.0.0.1:5178/login** |
| Đăng ký | **http://127.0.0.1:5178/register** |
| Backend / Swagger | **http://127.0.0.1:18004/docs** |
| Health | http://127.0.0.1:18004/health → 200, status ok |
| Readiness | http://127.0.0.1:18004/ready → 200, status ready |
| Identity chỉ đọc | http://127.0.0.1:18004/__manual-e2e/identity |
| PostgreSQL | **127.0.0.1:55450 → container5432** |
| Database | `reqforge_manual_e2e_0017` |
| Container | `reqforge-manual-e2e-0017-pgtest` |
| Container ID | `e0dc24b4a2a6a72aa400b8862abbcf46cea7b066c3ac72ccbb2a9e5ab8f9228e` |
| Volume riêng | `reqforge_manual_e2e_0017_pgdata` |
| PostgreSQL / cluster | 16.15 / `7712408788863471650` |
| Role TEST | `manual_e2e_0017_test` |
| Revision thực tế | **20261123_0017** |
| Schema | 24 bảng, 8 trigger lịch sử đang bật |
| AI | **StubAIClient**, `LLM_PROVIDER=stub`; không API key/provider thật |
| Backend PID lúc bàn giao | `68744` |
| Frontend PID lúc bàn giao | `69395` |

[Readiness snapshot không chứa secrets](manual_e2e/system_0017/environment_readiness.json).

Tên container/volume và các port đã được kiểm tra chưa tồn tại/trống trước khi tạo. Container và volume mới có label riêng. Database chỉ được CREATE khi cluster mới chỉ có postgres/template0/template1, sau đó chỉ database mới trống này được migrate. Database mới không nằm trong allowlist disposable API-test cleanup.

Engine FastAPI thực tế đã được xác minh bằng current_database/current_user/cluster/revision. Kiểm tra sau startup cho thấy cả 23 bảng nghiệp vụ có count0. StubAIClient được kiểm tra bằng đúng class, không chỉ đọc tên biến môi trường. Bản sửa CON-01 nhận diện hai câu thông báo được assert từ module đang được backend mới import. OpenAPI đăng ký Import/Preview, Feedback, potential-contradictions, Exclusions, Matching, Requirements/Versions và Consistency dismiss; các contract Gap3/4/7 mới hiện diện.

Backend dùng Settings(_env_file=None), URL cố định và secret TEST riêng; không đọc credentials production. Vite dùng `--host 127.0.0.1 --port 5178 --strictPort`, envFile:false, cache riêng; JavaScript thực tế trỏ API18004. CORS chấp nhận5178, từ chối5175/5176/5177. Không thay `.env` hoặc cấu hình Vite chung của các frontend cũ.

## Kiểm tra và vận hành

Các dịch vụ đang chạy, chưa cần launch lại. Chạy từ Terminal Mac:

```sh
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.system_0017 check
```

Chỉ kiểm tra PostgreSQL/schema/count bằng READ-ONLY:

```sh
python3 -m manual_e2e.system_0017 verify
```

Khi cần dừng frontend/backend **mới**, đợi các AI jobs đang chạy đạt trạng thái cuối rồi dùng:

```sh
python3 -m manual_e2e.system_0017 stop-services
```

Runner xác minh container/volume, PID, thời điểm tiến trình khởi động và chủ sở hữu listener trước SIGTERM. Không force-kill, không cleanup dữ liệu. Lệnh này để PostgreSQL và volume chạy nguyên trạng.

Nếu muốn dừng cả PostgreSQL mới, sau stop-services có thể dùng đúng tên mới:

```sh
docker stop reqforge-manual-e2e-0017-pgtest
```

Khởi động lại đúng môi trường, không provision/migration lại:

```sh
python3 -m manual_e2e.system_0017 launch
```

Launch chỉ khởi động container mới nếu đang tắt và identity/volume/port hợp lệ; xác minh database/revision trước backend. Dịch vụ mới đã khỏe được tái sử dụng, không restart ngầm. Muốn nạp source backend thay đổi về sau: stop-services rồi launch. Nếu revision không còn phù hợp, dừng và báo lỗi thay vì tự migrate database Manual có dữ liệu.

Các lệnh Terminal foreground thay thế cho launch, chỉ dùng khi dịch vụ tương ứng đang tắt:

```sh
# Terminal Backend
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.system_0017 serve

# Terminal Frontend khác, sau khi backend sẵn sàng
cd "/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend"
python3 -m manual_e2e.system_0017 web
```

Không gọi provision-new lần nữa: runner sẽ từ chối khi tài nguyên đã tồn tại. Không dùng pytest, TEST_DATABASE_URL, cleanup harness, DROP/TRUNCATE/reset trên database này.

Log và state riêng nằm tại `/private/tmp/reqforge-manual-e2e-0017/`: backend.log, frontend.log, state.json, readiness.json. Thư mục private chứa JWT secret TEST ở file riêng mode600, không commit/chia sẻ hoặc đưa nội dung vào log. Giữ state/secret/dependency directory để restart bằng runner; nếu hệ điều hành dọn `/private/tmp`, không tạo lại/reset volume để khắc phục mà cần xác minh lại tài nguyên đã có. Dependency parser được cài riêng ở `/private/tmp/reqforge-manual-e2e-0017-deps`, không cài đè môi trường cũ.

## Bắt đầu Manual E2E

1. Mở **5178/register**, tự tạo tài khoản TEST với mật khẩu TEST riêng; không có tài khoản mặc định. Dùng đúng127.0.0.1 để giữ origin/localStorage nhất quán.
2. Tạo Project TEST mới, ví dụ `E2E0017-IMPORT`. Dữ liệu FINAL:IMPORT/FINAL:DEPENDENCY/FINAL:CLARIFICATION vẫn ở DB cũ55445; không được sao chép tự động sang đây.
3. Dùng file [01_import_A.csv](manual_e2e/imp_con_file/01_import_A.csv), [02_import_B_undo.csv](manual_e2e/imp_con_file/02_import_B_undo.csv) để Preview/Confirm, xem History/Origin/filter và Undo B **trước khi Analyze**. Không Analyze/review dữ liệu dự định dùng để thử Undo an toàn.
4. Tách Project để thử CON: cặp Google và cặp `Cho phép thông báo` / `Không cho phép thông báo`; kiểm tra cảnh báo, BA review và tab đã loại. Chưa Analyze các Feedback định thử exclusion; OptionA từ chối khi đã có dependency.
5. Thử DOCX/PDF trong [thư mục file mẫu](manual_e2e/imp_con_file/): sửa/bỏ dòng/Hủy/Confirm, PDF mơ hồ mặc định bỏ chọn và cần BA kiểm tra. Không coi đọc được PDF là đã khôi phục đúng bố cục phức tạp.
6. Project khác: Feedback → Analysis → BA Matching Review nếu có → Confirm Need → Generate Requirement → Edit V2/V3 → Validate → Human Review → Version/Review History/Baseline.
7. Gap3: Confirm một Need chưa có Requirement → Consistency Check → Dismiss thiếu/có reason → chạy lại cùng dữ liệu → đổi nội dung/evidence rồi chạy lại. Cảnh báo mới không tự bị bỏ qua.
8. Gap4: tạo Feedback với metadata khảo sát/mã câu hỏi; kiểm tra metadata tách biệt Source/Origin/notes và không bịa metadata cho các Feedback còn lại.
9. Gap7: kiểm tra CURRENT approve, sửa nội dung khiến OUTDATED và bị chặn. High-issue acknowledgement + reason cần thực sự có High Issues OPEN; không giả dữ liệu hoặc sửa DB để tạo tình huống.
10. Tự tạo thêm Editor/Viewer bằng browser profile riêng, cấp role theo Project; kiểm tra chỉ đọc, project isolation, hai reviewer và hai editor dùng revision cũ. Hai tab cùng profile có thể dùng chung token, không đại diện hai người độc lập.

Checklist chi tiết được tái sử dụng:

- [IMP/CON/FILE, mục A–D](final_imp_con_file_manual_e2e.md): dùng **URL/DB của tài liệu mới này**, không chạy lệnh hoặc click URL5177/18003/55445 trong hướng dẫn cũ.
- [Các lỗi Tests1–12 cần kiểm tra lại](manual_e2e_tests_01_12_fixes.md).
- [Gap3/4/7 và audit Gap1/2/5/6](remaining_gaps_3_4_7.md).
- [Gap2 và Gap6 checklist](gap2_gap6_manual_e2e_environment.md), [Gap6C](gap6c_requirement_versioning_frontend.md): không chạy provisioning cũ.

StubAIClient không phải AI semantic thật. Không bảo đảm nó tự sinh mọi tình huống MATCH/VETO/near-tie/High Issue mong muốn. Với case chưa tạo được bằng workflow hợp lệ, ghi SKIP/chờ controlled fixture được phê duyệt; không sửa threshold, fake history, gọi provider thật hoặc seed ngầm. Legacy cases cần dữ liệu phù hợp được phê duyệt riêng; database mới không có legacy.

## An toàn và kết quả hạ tầng

Không kết nối PostgreSQL production5432 hay SQL Manual55445, không migrate/reset/cleanup/copy dữ liệu từ môi trường cũ. So sánh container ID/state/ports trước–sau cho thấy các container cũ giữ nguyên; backend18003 PID2313 và frontend5177 PID3555 không đổi. Chỉ một container/volume/DB mới được tạo. Không restart các dịch vụ cũ.

Không tự đăng ký, import, Analyze, Validate hoặc review; không chạy automated tests ghi dữ liệu trên Manual DB. Không commit/push/deploy. Source frontend dùng chung repository nên có thể HMR khi sửa UI về sau; origin/cache/API của frontend mới vẫn tách biệt.

Endpoint cảnh báo thực tế `/feedback/potential-contradictions` đã được xác nhận trong OpenAPI. Không có lỗi migration hoặc startup còn tồn tại. Ruff và git diff --check cho tooling mới đạt; không chạy lại regression nghiệp vụ vì chỉ bổ sung runner/hướng dẫn môi trường.

Health/readiness/CORS/binding/schema PASS chỉ xác nhận khả năng truy cập hạ tầng, **không phải Browser E2E PASS**.
