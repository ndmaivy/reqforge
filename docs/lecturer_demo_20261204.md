# ReqForge demo giảng viên ngày 4 tháng 12 năm 2026

Hai môi trường Manual đã truy cập được với dữ liệu cũ. Backend OCR được khôi phục bằng container cũ; Gap347 backend/frontend và OCR frontend được giữ nguyên PID. Chỉ smoke HTTP và một OCR Preview chưa Confirm, không click Browser E2E thay người dùng.

**Gap3, Gap4 và OCR READY. Gap7 READY một phần; Hybrid BLOCKED demo kết quả semantic.** Hai Requirement HIGH đã được người dùng Approve và không còn trường hợp đã Validate rồi OUTDATED; không tự Reopen/edit để dựng lại. Các Project demo không có run/cặp Hybrid, featureflag LLM tắt; không tạo dữ liệu hoặc dùng fake classifier để giả kết quả LLM thật.

## Bảng demo và tài khoản

| Chức năng | Frontend URL | Backend | Fixture | Trạng thái |
| --- | --- | --- | --- | --- |
| Gap3 | [Analysis](http://127.0.0.1:5180/projects/8b28b684-45eb-482c-ac7b-ea7573730719/analysis) | http://127.0.0.1:18006 | 1 Finding OPEN, 1 DISMISSED, related dismissal có lý do/reviewer/time | READY |
| Gap4 tạo/sửa | [Feedback NEW chưa dùng](http://127.0.0.1:5180/projects/443d2a95-1c0c-4b7b-9a2a-e781c37d2783/feedback) | http://127.0.0.1:18006 | Q-NEW, ID1b0d81ca-42b2-4ac9-ad40-b0cf7e41c4c4 | READY |
| Gap4 bảo vệ | [Feedback NEW đã dùng](http://127.0.0.1:5180/projects/0e3b1ec5-86dd-4e19-bae5-81b77d3b2b81/feedback) | http://127.0.0.1:18006 | Q-USED, ID70e1b4d8-4ba5-4be6-9ccf-fb03951e9665 | READY, metadata read-only vì analysis_history |
| Gap7 | [Requirements](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements) | http://127.0.0.1:18006 | 2 APPROVED/HIGH OPEN/CURRENT; 1 chưa Validate | READY history/chưa Validate; BLOCKED demo trước Approve và OUTDATED sau Validate |
| OCR | [Project OCR](http://127.0.0.1:5181/projects/53775508-e57e-4e95-8029-a24c1dbde187/feedback) | http://127.0.0.1:18007 | Test6: 1 Feedback chỉnh sửa, 1 batch; Test8 riêng vẫn giữ | READY |
| Hybrid | [Tab Mâu thuẫn đang rỗng](http://127.0.0.1:5180/projects/0e3b1ec5-86dd-4e19-bae5-81b77d3b2b81/feedback?fb_view=contradictions) | http://127.0.0.1:18006 | Không cặp/run, llm_detection_enabled=false | BLOCKED demo kết quả Hybrid/LLM; chỉ xem giao diện/chính sách rule |

Đăng nhập Gap347 tại **http://127.0.0.1:5180/login**, email **gap347-owner@example.test**. OCR tại **http://127.0.0.1:5181/login**, email **ocr-manual-owner@example.test**. Mật khẩu TEST chỉ giữ trong file mode600:

- `/private/tmp/reqforge-gap347-20261201/login.json`
- `/private/tmp/reqforge-ocr-manual-20261203/login.json`

Không có mật khẩu/token trong báo cáo. Mở file riêng trên máy nếu cần, không cat/chia sẻ màn hình hay ảnh DevTools chứa token. Dùng đúng127.0.0.1 và origin tương ứng; không tạo tài khoản thay thế. Login thực tế của cả hai đã trả200, bearer token chỉ dùng trong bộ nhớ.

## Tiến trình và database

| Thành phần | Danh tính hiện tại |
| --- | --- |
| Gap347 frontend | Node PID32616, port5180, started Dec1 23:59:03; giữ nguyên |
| Gap347 backend | Python PID32614, port18006, started Dec1 23:59:02; giữ nguyên |
| OCR frontend | Node PID61787, port5181, started Dec3 23:58:33; giữ nguyên |
| OCR backend | Container `reqforge-ocr-manual-20261203`, IDa396b4f7652151365b4be0288a1dbd52216db757ff8a807a8590cbd669361c21; khởi động lại từ trạng thái Exited |
| OCR image | `reqforge-ocr-manual:20261203`, command python /app/serve.py; giữ image cũ, không rebuild |
| Gap347 SQLite | `/private/tmp/reqforge-gap347-20261201/gap347.sqlite3`, inode30555041 |
| OCR SQLite host | `/private/tmp/reqforge-ocr-manual-20261203/state/ocr-manual.sqlite3`, inode31504623 |
| OCR SQLite trong container | `/ocr-test/ocr-manual.sqlite3`; đúng một bind mount thư mục state cũ, port18007→8000 chỉ loopback |

Cả hai SQLite `quick_check=ok`, quyền file0644, schema đủ bảng/cột ORM hiện tại. **Không có bảng alembic_version**: đây là fixture đã được tạo từ ORM, không gán revision0017/0018 theo source. Source head hiện0018; không migration hoặc create_all trên file đã có. Không có job PENDING/RUNNING trước khôi phục nên worker không tự xử lý fixture tồn đọng.

Gap347 dùng **Gap347FixtureClient**, subclass StubAIClient, model gap347-deterministic-fixture-v1. HIGH theo prefix là controlled fixture, không phải LLM thật. OCR dùng đúng **StubAIClient**, OCR bật và contradiction external/LLM tắt. Không có paid-provider key trong cấu hình OCR đã xác minh. Không đọc/in secrets từ .env.

Tesseract **5.5.0** trong container Linux có `vie`, `eng`, `osd`; PDFium/Pillow có trong image cũ. Host macOS không có tesseract trên PATH, nhưng không ảnh hưởng backend OCR chạy Docker. Không cài lại dependency hoặc thay Python của dịch vụ đang chạy.

## Các bước demo không làm đổi fixture

### Gap3

1. Mở Analysis → scope Consistency Check.
2. Xem Finding OPEN c74163f5-3394-4994-b68b-ca33378deb6a và lịch sử tương đương.
3. Xem Finding DISMISSED27290247-df1c-45a5-9734-9c31d71a0d89: giữ nguyên lý do người dùng đã nhập `s`, reviewer và thời điểm; không sửa thành lý do đẹp hơn.
4. Có thể mở dialog Bỏ qua trên OPEN, chỉ ra lý do bắt buộc rồi Hủy. Không Xác nhận hoặc chạy Consistency mới nếu muốn giữ nguyên dữ liệu demo.

Giải thích: Consistency hiện tại tạo các rule Finding thiếu coverage/evidence, không phải semantic LLM check tổng quát. Finding mới không tự dismiss chỉ vì trước đây từng bị bỏ qua.

### Gap4

Q-NEW ở Project443d2a95... trả source_metadata_editable=true. Mở Chỉnh sửa hoặc Thêm phản hồi để trình diễn metadata, rồi Hủy/đóng. Q-USED ở Project0e3b1ec5... vẫn NEW nhưng đã dùng trong Validation: metadata read-only, reason analysis_history. Giải thích source/channel, structured metadata, notes và file provenance là các phần độc lập. Không bấm Lưu hay replay PATCH trong buổi chỉ xem lại fixture.

### Gap7

- [Approved có High và acknowledgement](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements/cea327d4-5a95-453a-9691-a45a98c2f6ea): APPROVED/CURRENT, một High OPEN, acknowledged=true, có review_note và1 event.
- [Requirement trước đây OUTDATED](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements/385cf5f7-9a8d-4cce-9765-1d3d250db5b7): hiện **APPROVED/CURRENT** sau revalidate, một High OPEN và1 event. Không gọi nó đang OUTDATED.
- [Chưa Validation](http://127.0.0.1:5180/projects/3d174623-acd9-4f4c-8c35-71899a5010e4/requirements/feffe497-3fc6-49ca-9ce2-b069d5f44dda): NEEDS_REVIEW, latest_validation_run_id=null, chưa đủ điều kiện Approve. API validation_outdated=true bao gồm trường hợp chưa chạy, không chứng minh đã chạy rồi stale.

Xem Review History, reason, Validation provenance của các APPROVED. Không Reopen/Edit/Revalidate/Approve tự động. Muốn demo trực tiếp dialog acknowledge+reason trước Approve và OUTDATED sau edit cần người dùng phê duyệt chuẩn bị fixture riêng; lượt này không dựng lại. Automated tests có kiểm tra gate nhưng không thay thế Browser E2E cho trạng thái fixture không còn.

### OCR

[Batch Test6](http://127.0.0.1:5181/projects/53775508-e57e-4e95-8029-a24c1dbde187/feedback?fb_view=imports&fb_import_id=24e65304-8410-40ae-b34a-c1c8ab45c879).

1. History → scan-one.pdf → Feedback445c591c-0ef2-4784-8868-e1aa22dd6cf9. Nguồn giữ page1, bản OCR gốc “Tôi muốn nhận thông báo khi có cập nhật.” và nội dung đã sửa “Tôi muốn nhận thông báo khi có cập nhật mới.”; was_edited=true.
2. Import file `/private/tmp/reqforge-ocr-manual-20261203/samples/scan-one.pdf`, bật OCR, Preview. Hai ứng viên mặc định bỏ chọn; có thể chọn/sửa draft rồi **Hủy**, không Confirm để bảo toàn dữ liệu.
3. Các mẫu scan-multiple.pdf, scan-low-quality.pdf, scan-blank.pdf cùng thư mục dùng tùy thời gian. Scan mờ/cột phức tạp vẫn cần BA rà soát; không khẳng định OCR đọc đúng mọi file.

Smoke mới với Tesseract thật trả200, extraction_version feedback_pdf_tesseract_v1,2 rows,selected0. Không lưu/công bố preview token. Không chạy lại ghi dữ liệu Test8 idempotency; hai batch/Feedback lịch sử của Test6/Test8 đều còn nguyên.

### Hybrid

Các4 Project của tài khoản Gap347 đều trả0 cặp và llm_detection_enabled=false. Hai Project OCR không có detection run; không có fixture semantic thật để bàn giao URL kết quả. Project bổ sung “Test 02/12” ở Gap347 thuộc user khác, tài khoản fixture nhận404 đúng cách ly; không đổi membership hoặc credentials.

Có thể mở tab Mâu thuẫn để trình bày giao diện/rule policy đang có, nhưng trạng thái rỗng không phải demo phát hiện. Rule Google/notification có regression; không tự tạo cặp mới trên Manual. Fake classifier trong tests chỉ chứng minh contract/plumbing. Không bật paid provider hoặc gọi detection ghi run để làm demo có kết quả.

**42/56** là retrieval experiment offline trên proposed positives tổng hợp, không phải độ chính xác LLM hoặc kết quả Hybrid live. Phần semantic LLM thật và fixture live phù hợp còn BLOCKED, cần chuẩn bị riêng sau khi được duyệt.

## Smoke và bảo toàn dữ liệu

GET health/readiness18006/18007 đều200; identity đúng SQLite/provider. Login TEST và GET Project/Finding/Requirement/Feedback/ImportHistory/provenance đạt. Frontend/deep links trả200; JavaScript5180→18006,5181→18007 và CORS đúng origin. Không tự click UI/Approve/Dismiss/Confirm hoặc tạo AI job.

So sánh hash từng row của mọi bảng, count và inode trước/sau smoke giống hệt. Login không ghi User/session row. Chỉ OCR Preview không Confirm, không tạo batch.

| Bảng quan trọng | Gap347 trước/sau | OCR trước/sau |
| --- | --- | --- |
| users / projects |2/5 →2/5 |1/2 →1/2 |
| feedback / import batches |3/0 →3/0 |2/2 →2/2 |
| requirements / versions |5/6 →5/6 |0/0 →0/0 |
| requirement issues |2 →2 |0 →0 |
| consistency findings |2 →2 |0 →0 |
| analysis runs |6 →6 |0 →0 |
| review decision events |2 →2 |0 →0 |
| feedback detection runs |0 →0 |0 →0 |

## Automated tests mới chạy

| Nhóm | Kết quả ngày4/12 |
| --- | --- |
| Backend SQLite riêng, stub/mock, không dùng Manual |**684 PASS,82 SKIPPED** |
| Frontend unit/jsdom |**245 PASS,0 FAIL** |
| Typecheck, production build, Ruff app/tests/alembic/evaluation |PASS |
| git diff --check |PASS |
| Saved Postman health/identity GETs |6 requests,**12 assertions PASS**; lint0 errors/warnings |
| OCR Preview thật |200,2 rows,0 selected,không Confirm |
| PostgreSQL regression |SKIPPED: không có disposable mới đã xác minh cho lượt này; không dùng PostgreSQL cũ/được bảo vệ |

Đây là kết quả mới, không lấy lại số680 PASS hay PostgreSQL của các lượt trước. Backend runner bỏ env PostgreSQL/cleanup/paid-provider, tắt đọc .env, dùng SQLite tmp_path riêng. Build không deploy/restart Vite. Có3 warning trong log backend, không có failure. Không đo lại coverage ở lượt khôi phục này.

Postman --output yêu cầu đăng nhập; đã bỏ tùy chọn đó và dùng --no-report-events với collection cục bộ, không đăng nhập/publish workspace. Saved requests/logs tại `/private/tmp/reqforge-lecturer-demo-20261204/health-requests/`, postman-health-local.log. Auth smoke Python chỉ xử lý mật khẩu/token trong bộ nhớ, không ghi chúng vào log/report.

## Mở lại và dừng an toàn

Docker Desktop cần chạy cho OCR. Không chạy prepare/seed/provision.py/Alembic hoặc Docker Compose để khôi phục fixture cũ.

Script riêng `/private/tmp/reqforge-lecturer-demo-20261204/manage.py` pin file/inode SQLite, container/image/mount/port, PID và start time. Trước restart/stop nó kiểm tra schema và không có AI jobs đang chờ/chạy; mismatch dừng thay vì reset/migrate. Nó chỉ gọi runner Gap347 launch hoặc dừng đúng PID và container OCR.

```sh
# Read-only check
python3 /private/tmp/reqforge-lecturer-demo-20261204/manage.py check

# Khi dịch vụ đã tắt: phục hồi đúng môi trường cũ, không seed
python3 /private/tmp/reqforge-lecturer-demo-20261204/manage.py start

# Người dùng tự chạy sau buổi demo, đợi jobs kết thúc trước
python3 /private/tmp/reqforge-lecturer-demo-20261204/manage.py stop
```

Lệnh stop chưa được thực hiện trong lượt này; hai môi trường được để chạy. Không killall/pkill/force-kill. Nó dừng Gap347 theo state/PID gốc, OCR frontend theo PID/start-time/listener và đúng container OCR; không xóa container/SQLite. Nếu process khởi động foreground thủ công, dùng Ctrl+C đúng Terminal thay vì kill process khác.

OCR riêng có thể khởi động bằng `docker start reqforge-ocr-manual-20261203` sau khi pin mount/file và port18007 không bị chiếm. Backend chạy trong Docker nên không có PID Python host ở18007; không đoán PID để kill. OCR frontend khi phục hồi dùng Vite config cũ, envFile:false, API18007, --host127.0.0.1 --port5181 --strictPort, subprocess detach có log/PID quản lý. Không nohup mù.

Log và thông tin:

- Gap347: `/private/tmp/reqforge-gap347-20261201/serve.log`, web.log, state.json.
- OCR backend: `docker logs --tail 50 reqforge-ocr-manual-20261203`.
- OCR frontend đang chạy: `/private/tmp/reqforge-ocr-manual-20261203/frontend.log`; process phục hồi nếu có: `/private/tmp/reqforge-lecturer-demo-20261204/ocr-frontend.log`.
- Smoke/test/PID manifest: `/private/tmp/reqforge-lecturer-demo-20261204/`, gồm smoke-result.json, backend-junit.xml, frontend-tests.log, typecheck.log, frontend-build.log.

Các file/data/secrets trong /private/tmp không có bảo đảm tồn tại sau khi hệ điều hành dọn tmp. Nếu bị mất sau reboot, ghi BLOCKED và khôi phục từ backup được duyệt; không seed lại hoặc tạo DB thay thế. Script kiểm tra inode sẽ dừng khi file khác dù trùng tên. Không copy mật khẩu/token/dữ liệu cá nhân sang môi trường mới trong lượt này.

## Phạm vi bàn giao

Không sửa code nghiệp vụ; không reset/xóa/migrate, không ghi đè fixture/history; không tự Approve/Dismiss/Import/Hybrid detect; không gọi LLM thật, không kết nối PostgreSQL production hoặc được bảo vệ. Các thay đổi Git từ mốc trước được giữ nguyên. Chỉ thêm báo cáo và tooling kiểm tra/phục hồi cục bộ. Không commit/push/deploy.

Tiêu chí tất cả5 phần demo đầy đủ ngay chưa đạt vì trạng thái Gap7 đã tiêu thụ và thiếu fixture Hybrid. Người dùng có thể trình bày ngay phần READY và lịch sử, rồi quyết định riêng việc chuẩn bị thêm fixture an toàn. Những số liệu automated/HTTP không được đổi thành Browser E2E PASS.
