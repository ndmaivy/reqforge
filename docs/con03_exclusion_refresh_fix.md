# CON-03 — Exclusion list missing after BA review

Ngày: 2026-11-19. Phạm vi: sửa refresh của tab CON-03; không thay policy/DB/API.

## Chẩn đoán trên dữ liệu Manual (READ ONLY)

Trước khi đọc đã xác minh container ID/volume, loopback 55445, SQLAlchemy
`current_database() = reqforge_imp_con_file_manual_test`, role, cluster ID
`7709540928285773858`, revision `20261118_0016`. Mỗi transaction chẩn đoán dùng
`SET TRANSACTION READ ONLY` và rollback. Không tạo token đăng nhập, không cập nhật dữ liệu.

Tên Project thực tế là **FINAL:IMPORT**, ID `378f14cd-82db-4aa8-8ffe-b30f8a2ad46c`.
Dấu ngoặc trong mô tả ban đầu không thuộc tên lưu trong DB.

- Exclusion đang hiệu lực: Feedback `8b741cfe-abba-4e5b-a6ca-670332c0d0cd`.
- Event exclusion: `2db3ac32-84dd-4de3-b768-d7e34cb746e0`.
- Case: `1d0bd09a-bc14-4618-9526-b923a807c380`, RESOLVED, revision 2.
- Sequence 1: NEEDS_CLARIFICATION, 2026-11-19 02:57:00.772880 UTC.
- Sequence 2: KEEP_A_EXCLUDE_B, 2026-11-19 02:58:36.987086 UTC.
- Feedback bị loại vẫn NEW; bản ghi Feedback/exclusion/event còn nguyên.
- Read service backend không filter trả total **1**, đúng Feedback/event trên, trong
  READ ONLY transaction với membership OWNER hiện có. Đây là kiểm chứng service/projection,
  không phải giả lập một authenticated HTTP request bằng JWT tạo mới.

History hiển thị sequence DESC nên nhìn thấy KEEP trước rồi clarification. Dữ liệu này
là **clarification trước KEEP**, không phải một thao tác clarification sau KEEP.

## Root cause

Backend GET `/feedback/exclusions` gọi `ExcludedFeedbackService.list`; query xuất phát từ
`FeedbackExclusion` và join chính `event_id` đã tạo exclusion, không lấy latest event để
thay thế. Không có filter ARCHIVED ngầm tạo exclusion. Pagination/count/project scoping
không gây mất record đang chẩn đoán. Không có bằng chứng dữ liệu bị khôi phục/xóa.

Sau UI redesign, tab `ExcludedFeedback` được giữ mounted để bảo toàn draft. Fetch effect
chỉ phụ thuộc Project/page/filter/detail/local refresh; không biết tab vừa được mở lại và
không nhận refresh counter từ BA Review. Nếu đã tải 0 trước KEEP, component tiếp tục hiển
thị response cũ khi quay lại tab. Đây là lỗi frontend invalidation, tái hiện được bằng hai
test FAIL trước sửa và PASS sau sửa.

## Bản sửa

- `FeedbackManagement.tsx`: truyền `active` và `refreshKey` hiện có vào ExcludedFeedback.
- `ExcludedFeedback.tsx`: invalidate response khi tab bị ẩn; tải mới khi tab được kích hoạt
  hoặc refreshKey thay đổi. Cleanup bỏ qua response của request cũ; không fetch lúc hidden.
- Giữ nguyên filter URL/date/reviewer/page/detail, draft và các hành động read-only.
- Không đổi endpoint/DTO/query backend, không thay lifecycle/CON policy, không sửa dữ liệu.

Clarification cùng case đã RESOLVED vẫn bị 409 theo policy hiện hành. Clarification trên
một cặp khác chứa Feedback đã loại được phép ghi mà không xóa exclusion cũ. Tests xác minh
cả hai trường hợp; không nới lifecycle để cho một thao tác không hợp lệ thành công.

## Files trong phạm vi sửa này

- `frontend/src/app/components/FeedbackManagement.tsx`
- `frontend/src/app/components/ExcludedFeedback.tsx`
- `frontend/tests/appRouting.test.ts`: thêm 2 regression tests cho cache rỗng sau KEEP,
  cập nhật từ reviewer khác, tab activation/refresh/clear filter.
- `backend/tests/api/test_excluded_feedback.py`: thêm 3 test cases cho clarification → KEEP
  cả hai hướng và KEEP → clarification ở cùng/khác case, snapshots/events không đổi.
- `backend/tests/postgres_safety.py`, `backend/tests/integration/test_validation_locking_postgres.py`,
  `backend/tests/unit/test_postgres_test_safety.py`: chỉ allowlist/mapping cho disposable mới
  và xác minh Manual mới vẫn bị từ chối cleanup.
- Tài liệu này. Không migration, không backend runtime change.

## PostgreSQL verification riêng

Container mới `reqforge-con03-refresh-pgverify`, ID
`79eeaf62210cd156683d4e65ee01e2ddcbb822ab4fbc6d42f77c8484c97a4ee5`,
PostgreSQL 16.15, loopback **55446**, database `reqforge_con03_refresh_api_test`,
role `con03_refresh_test`, cluster `7709713027024306211`. Dedicated tmpfs, không volume mount.

Đã kiểm tra tên/port trống và danh tính DB trước khi migrate database mới tới head 0016.
Không có migration mới cho fix. Cleanup chỉ dùng allowlist disposable, expected schema/
revision và opt-in chính xác. Không reuse database Manual hoặc verification cũ.

Các lượt đầu có lỗi **test mới**: `latest_event` không có `case_id`; đã chỉnh assertions
lấy case ID từ exclusion DTO theo schema thực tế và chạy lại. Không sửa backend để phù hợp
test. Một kiểm tra schema đầu tiên dùng process đã import allowlist trước khi thêm tên DB
mới nên fail closed sau migration; process kiểm tra mới xác minh đúng 0016 trước tests.
Không reset/re-provision database hoặc nới guard.

Kết quả cuối được ghi ở phần bàn giao khi tất cả suite hoàn tất. Log đầy đủ/JUnit/JSONL:
`/tmp/reqforge-con03-refresh-artifacts/`; SQLite logs `/tmp/con03-refresh-backend-verified.log`;
frontend `/tmp/con03-refresh-final-frontend.log` và build `/tmp/con03-refresh-final-build.log`.

## Xác minh lại ngay trên dữ liệu hiện có

1. Giữ backend 18003/PostgreSQL 55445 đang chạy; không cần restart hay migration.
2. Frontend 5177 có thể đã nhận HMR. Mở FINAL:IMPORT → tab Đã loại trừ. Nếu cần reload
   browser một lần sau khi kết thúc draft đang nhập; không thực hiện KEEP lần nữa.
3. Bấm Xóa bộ lọc, kiểm tra URL không còn `ex_from/ex_to/ex_reviewer`, page trở về 1;
   chọn list, không giữ `fb_exclusion_id` nếu muốn xem danh sách.
4. Tab phải tải GET mới `/api/v1/projects/378f14cd-82db-4aa8-8ffe-b30f8a2ad46c/feedback/exclusions`
   (page=1,page_size=20) và hiển thị Feedback ID `8b741cfe-abba-4e5b-a6ca-670332c0d0cd`.
5. Đổi sang Mâu thuẫn rồi quay lại, bấm Làm mới, refresh browser: exclusion vẫn xuất hiện;
   metadata phải trỏ event KEEP sequence 2, không thay bằng clarification sequence 1.
6. Kiểm tra history giữ nguyên hai events theo thứ tự mới nhất trước. Không sửa note,
   không tạo thêm clarification để sửa dữ liệu. Không nhầm UUID A/B với thứ tự nội dung file.
7. Nếu Network trả 403/404/409 hoặc total khác, lưu URL/status/response không chứa token
   để đối chiếu tiếp, không tạo dữ liệu giả hoặc cập nhật SQL.

Không restart/reset/migrate/cleanup Manual 55445 hoặc services 5177/18003. Không chạm
production/TEST cũ, không gọi AI thật, không commit/push/deploy. Browser E2E do người dùng
thực hiện; các automated frontend tests dùng mock, không tuyên bố Browser E2E PASS.

## Kết quả bàn giao cuối

| Kiểm tra | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Frontend mock regression | 219 | 0 | 0 |
| Backend full SQLite/stub | 531 | 0 | 72 |
| Backend targeted exclusion/policy/safety | 85 | 0 | 0 |
| PostgreSQL API (disposable 55446) | 284 | 0 | 1 |
| PostgreSQL CON concurrency/integrity | 7 | 0 | 0 |
| PostgreSQL Gap 5 append-only integrity | 3 | 0 | 0 |

Coverage: **91,96%**. Typecheck, production build (không deploy), Ruff và diff check: PASS.
72 SQLite skips là PostgreSQL-only tests. Một PostgreSQL API skip là corruption injection
chỉ dùng SQLite; PostgreSQL đúng khi chặn UPDATE event lịch sử.

API artifacts: `/tmp/reqforge-con03-refresh-artifacts/api-1795057648572939000/`;
concurrency: `concurrency-1795057781738758000/`; integrity: `integrity-1795057825482673000/`.
Các thư mục có full log, JUnit XML và per-test JSONL. Không có migration mới; disposable
vẫn có revision 0016/24 bảng sau các suite và được giữ lại, không xóa container.

Đã đọc identity backend đang chạy và source JavaScript Vite 5177: đúng Manual 55445/0016,
StubAIClient và frontend đang phục vụ refresh fix qua HMR. Không restart dịch vụ. Đây là
readiness/code-serving check, không thay thế Browser E2E hoặc authenticated Network check
của người dùng trên tab thực tế.
