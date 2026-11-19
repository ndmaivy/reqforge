# IMP-02 — Lịch sử Import Feedback

## Audit và phạm vi

IMP-01 đã đáp ứng các phần sau, được giữ nguyên:

- Mỗi CSV/XLSX upload thành công là một UUID batch độc lập, kể cả cùng tên file.
- Filename gốc (basename), created_at, importer ID thật, imported_count, original feedback_ids.
- ACTIVE/UNDONE; undone_by_id/undone_at; metadata và manifest gốc không bị xóa sau Undo.
- List API paginated, created_at DESC rồi id DESC ổn định; Project-scoped VIEWER read.
- Editor/Owner Undo, authorization, locks, dependency checks và transaction/rollback.
- Legacy/manual Feedback giữ import_batch_id=NULL; không backfill hoặc giả nguồn file.

Phần thiếu: UI chưa có thao tác xem chi tiết, API detail chỉ trả manifest IDs mà không
có danh sách nội dung Feedback paginated. IMP-02 chỉ bổ sung read API và UI này.
Không tạo model/table/migration, không sửa logic Undo hoặc import persistence.

## API bổ sung

`GET /api/v1/projects/{project_id}/feedback/import-batches/{batch_id}/feedback?page=1&page_size=20`

```json
{
  "data": [
    {
      "feedback_id": "original UUID",
      "feedback": { "id": "original UUID", "content": "current content", "status": "NEW" }
    },
    { "feedback_id": "another original UUID", "feedback": null }
  ],
  "meta": { "page": 1, "page_size": 20, "total": 2 }
}
```

`feedback` khi có dữ liệu là FeedbackResponse đầy đủ hiện có, ví dụ trên rút gọn.
Service gọi lại project authorization và batch lookup trước khi đọc members. Danh sách
đi theo thứ tự manifest/file gốc, không phải thứ tự UUID ngẫu nhiên hoặc live created_at.
Pagination dùng số ID gốc. Query chỉ lấy tối đa page_size records, với cả ba điều kiện:
Feedback.id thuộc trang manifest, Feedback.project_id đúng, Feedback.import_batch_id đúng.
Không thay record thiếu bằng dữ liệu của batch hoặc Project khác.

Sau Undo hoặc khi Feedback được xóa riêng, entry vẫn có original feedback_id và
feedback=null. Không có content snapshot lúc import trong schema IMP-01; IMP-02 không
bịa hoặc dựng lại nội dung đã xóa. Nội dung/state của records còn tồn tại là giá trị
**hiện tại**, không được mô tả là snapshot nội dung lúc import.

API cũ và DTO cũ không đổi. API mới chỉ đọc, không commit, không lấy row lock hoặc gọi AI.
VIEWER đọc được, nonmember/cross-project batch nhận 404, unauthenticated nhận 401.
page>=1, 1<=page_size<=100 theo convention; trang vượt phạm vi trả data=[] với total gốc.

## Giao diện

Giữ modal FeedbackImportHistory, thêm action **Xem chi tiết lần nhập** cho cả Viewer.
Trang nội dung trong modal có back/retry, filename, thời gian, importer UUID, số nhập,
trạng thái, undo actor/time nếu có, và danh sách Feedback có content/source/status/date.
IDs đặt secondary. Các text và status labels dùng i18n VI/EN.

- ACTIVE hiển thị “Đang có hiệu lực”; UNDONE là “Đã hoàn tác”.
- Member list phân trang riêng; thứ tự trong file gốc; label rõ live content.
- UNDONE/missing record: giải thích nội dung không còn và giữ danh sách IDs.
- Empty/loading/error/retry, 403/404 được localized và không in raw backend errors.
- Sau Undo refresh detail và list, không mất metadata; không có nút Undo cho UNDONE.
- Viewer không có Undo; confirmation và double-submit guard IMP-01 giữ nguyên.
- Back giữ trang lịch sử; response trễ của batch cũ bị bỏ qua sau khi unmount.
- Đổi Project remount modal theo project.id, không giữ data Project trước.
- Khi mất quyền xem lịch sử, xóa cached metadata khỏi UI thay vì hiển thị sau lỗi.
- Shortcut sau import mở trực tiếp detail của batch vừa nhập.

Người import vẫn hiển thị **ID thật** đã lưu trong IMP-01; không suy đoán tên hoặc
thêm lịch sử tên không tồn tại. Không thêm bộ lọc ngày hoặc quản lý mâu thuẫn.

## Files thay đổi trong IMP-02

- `backend/app/modules/feedback/import_batches.py` — thêm list_feedback read method.
- `backend/app/modules/feedback/schemas.py` — thêm FeedbackImportBatchMember DTO.
- `backend/app/modules/feedback/router.py` — route GET members.
- `backend/tests/api/test_feedback_import_history.py` — 7 API tests mới.
- `frontend/src/types/feedback.ts` — member DTO.
- `frontend/src/services/feedback.ts` — member API client.
- `frontend/src/app/components/FeedbackImportBatchDetail.tsx` — UI detail mới.
- `frontend/src/app/components/FeedbackImportHistory.tsx` — view/back/refresh và scope.
- `frontend/src/app/components/FeedbackManagement.tsx` — key modal theo Project.
- `frontend/src/app/i18n/importTranslations.ts` — VI/EN labels.
- `frontend/tests/appRouting.test.ts` — 10 tests mới và HTTP mocks.
- `docs/SYSTEM_DESIGN.md` và tài liệu này.

Coverage run cập nhật `backend/.coverage`; các thay đổi đã có từ task trước được giữ nguyên.

## Kiểm thử offline khi triển khai IMP-02

Ở mốc triển khai ban đầu, tests dùng SQLite/mock và không có kết nối PostgreSQL:

| Check | Kết quả |
|---|---|
| Targeted IMP-01/IMP-02 API | 25 PASS |
| Full backend SQLite/stub | 358 PASS, 62 SKIPPED |
| Coverage | 92,46% |
| Frontend mock/jsdom | 129 PASS |
| Typecheck / production build | PASS / PASS |
| Ruff / git diff --check | PASS / PASS |
| PostgreSQL IMP-02 | Mốc xác minh tiếp theo: 244 PASS trên môi trường mới 55436; xem báo cáo liên kết bên dưới |
| Manual browser IMP-02 | Chưa chạy |

7 tests API mới bao phủ same-name uploads, chính xác metadata/members, Undo giữ audit
và batch khác, live edit/archive/missing records, stable pagination/UUID tie ordering,
Viewer/cross-project/nonmember/invalid auth, inconsistent manifests không lộ content,
manual/legacy không được giả nguồn.

10 tests UI mới bao phủ đúng batch/detail metadata/live labels, Undo/refetch và original
IDs, Viewer/member pagination, 403/404/500/retry, loading và stale-response discard,
empty members, project switching và permission loss cache clearing. IMP-01 regression
và routing/matching/version/review tests hiện có vẫn PASS. Không gọi AI thật.

## Manual E2E sau khi được phép nạp backend mới

**Trong task này không restart hoặc cleanup bất kỳ backend/frontend/container Manual
nào.** Backend đang chạy không tự nạp route Python mới. Trước khi test IMP-02 trên
Manual hiện có, người dùng cần chủ động phê duyệt/thực hiện restart backend để nạp
source mới. Không cần migration. Không gọi API hoặc ghi dữ liệu Manual từ task này.

1. Mở Project TEST, Phản hồi → Lịch sử nhập phản hồi.
2. Nếu đã có A/B từ IMP-01, dùng ngay dữ liệu đó; không cần reset. Nếu chưa có,
   tự import hai CSV nhỏ (có thể cùng filename để thử batch độc lập).
3. Kiểm tra newest first, filename, UTC-to-local time, importer ID và imported count.
4. Chọn Xem chi tiết từng batch: chỉ có Feedback của batch tương ứng; thử back/retry.
5. Batch còn dữ liệu: đọc content/source/status; nếu cần tự tạo batch >20 Feedback
   để thử pagination. Nội dung phản ánh giá trị hiện tại.
6. Chọn batch an toàn để Undo sau xác nhận: metadata giữ nguyên, status UNDONE,
   IDs vẫn xuất hiện với giải thích content đã xóa; batch khác còn nguyên.
7. Viewer đọc chi tiết được nhưng không Undo. Thử đổi Project để kiểm tra dữ liệu
   của Project trước không còn hiển thị. Không dùng automated cleanup trên Manual.

## Safety

Không kết nối, migrate, reset, xóa hay cập nhật production reqforge:5432, Manual Gap 2/6
55432, IMP-01 Manual 55435 hoặc PostgreSQL verification 55434. Không restart/cleanup
container/backend/frontend đang chạy. Không gọi provider thật, commit, push hoặc deploy.
Không có migration mới hay thay đổi schema.


## Cập nhật PostgreSQL Verification

Đã tạo môi trường mới `reqforge-imp02-pgverify` tại `127.0.0.1:55436`, database
`reqforge_imp02_api_test`, revision `20261116_0014`. API 182 PASS,
concurrency/integration 59 PASS, integrity 3 PASS; tổng 244 PASS, 0 FAIL, 0 SKIPPED.
Không dùng hoặc thay đổi database/container/tiến trình Manual hay IMP-01 verification
được bảo vệ. Không sửa runtime/schema/migration. Xem
[bằng chứng PostgreSQL IMP-02](imp02_postgres_verification.md).
