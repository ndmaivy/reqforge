# Feedback Management UI/UX — 2026-11-19

Chỉ thay đổi frontend và tài liệu. Không thay API, schema, policies hoặc dữ liệu.

## Bố cục

- Header Hộp thư phản hồi: Import là primary; Thêm phản hồi là secondary; Phân tích AI
  riêng biệt; public-link là thao tác phụ có nhãn truy cập. Matching Review vẫn ở sidebar.
- Bốn tab: Phản hồi / Lịch sử nhập / Mâu thuẫn / Đã loại trừ. Active state rõ; tab links
  copy/mở tab mới được, hỗ trợ Arrow Left/Right, Home/End và aria-controls.
- Danh sách, batch detail, BA review, decision history và exclusion detail nằm trong
  vùng nội dung đầy đủ, không còn list modal. Feedback Detail vẫn dùng drawer hiện có.
- Filter chỉ hiện ở tab tương ứng; filter/date/source/page hiện có được giữ. Mobile:
  action wrap, tab scroll ngang, cặp Feedback thành một cột, table scroll trong vùng riêng.
- Các tab đã ghé được giữ mounted nhưng hidden khi không active, nên note/filter draft
  không bị mất khi đổi tab. Khi đổi Project, child keys reset scope và các guard response
  hiện có vẫn ngăn kết quả trễ từ Project trước.
- Import Preview: max-height 90dvh; Modal header và summary nằm ngoài danh sách cuộn;
  footer riêng luôn hiển thị count + Hủy trước Xác nhận. Warnings tách nhóm có thể thu gọn;
  lỗi không xóa draft/token/selection. Không sửa payload hoặc tự retry confirm.
- BA confirmation là alertdialog có focus trap, Escape hủy và trả focus về thao tác mở.
  Không tự gửi quyết định khi mở/đổi tab. Viewer và archived Project vẫn read-only như cũ.

## URL

Dùng `/projects/:projectId/feedback` và query:

| Nội dung | Query |
|---|---|
| Phản hồi | `fb_view=inbox` hoặc không có view |
| Import History | `fb_view=imports` |
| Batch detail | `fb_view=imports&fb_import_id=:batchId` |
| Cảnh báo mâu thuẫn | `fb_view=contradictions` |
| BA pair review | `fb_view=contradictions&con_a=:idA&con_b=:idB` |
| Conflict decision history | `fb_view=contradictions&con_history=1` |
| Exclusion list/detail | `fb_view=excluded`, thêm `fb_exclusion_id=:feedbackId` khi mở detail |

Giữ `fb_tab=active/archived` cho bộ lọc cũ, không dùng lại nó làm workspace tab.
Giữ các URL legacy `fb_exclusions=1&fb_exclusion_id=...`; canonical tab được ưu tiên
khi có `fb_view` hợp lệ. Tab navigation giữ query của từng khu vực để quay lại đúng
context; Back/Forward và reload mở đúng tab/detail. Không đưa draft hoặc token vào URL.
Draft chỉ giữ trong phiên UI khi đổi tab, không hứa lưu draft qua reload/đóng trang.

## Files trong phạm vi lần này

- `frontend/src/app/components/FeedbackManagement.tsx`
- `FeedbackImportHistory.tsx`, `FeedbackContradictions.tsx`, `ExcludedFeedback.tsx`
- `ConflictReviewPanel.tsx`, `ConflictCaseHistory.tsx`
- `FeedbackImportPreview.tsx`, `Modal.tsx`
- Mới: `FeedbackSection.tsx`, `FeedbackConfirmation.tsx`
- `frontend/src/app/i18n/translations.ts`
- Mới: `frontend/src/app/i18n/feedbackWorkspaceTranslations.ts` (VI/EN)
- Mới: `frontend/src/utils/feedbackWorkspace.ts`
- `frontend/tests/appRouting.test.ts`
- Mới: `frontend/tests/feedbackWorkspace.test.ts`
- Tài liệu này.

Worktree đã có nhiều thay đổi từ các task trước; không coi toàn bộ git diff là thay đổi
của UI redesign này. Không chỉnh sửa backend hoặc migration.

## Verification

- Frontend regression: **217 PASS, 0 FAIL, 0 SKIPPED** (thêm 11 tests so với 206).
- `npm --prefix frontend run typecheck`: PASS.
- `npm --prefix frontend run build`: PASS; không deploy.
- `git diff --check`: PASS.
- Không có lint script frontend trong package hiện tại.
- Không chạy backend tests, PostgreSQL hoặc migration vì backend không đổi.

Tests dùng mock fetch/JSDOM, bao gồm navigation/deep link/refresh/Back/Forward, legacy URL,
Undo/Origin/filters, BA decisions/409/roles, giữ note khi đổi tab, preview edit/drop/cancel/
confirm/error, fixed-layout scroll structure, confirmation focus/Escape và routing regression.
Responsive tests chỉ kiểm tra cấu trúc/classes; chưa có bằng chứng pixel/layout Browser E2E.

Local logs: `/tmp/feedback-workspace-final-pass.log`,
`/tmp/feedback-workspace-final-build.log`.

## Kiểm tra lại trên trình duyệt

1. Sau khi kết thúc draft đang nhập trước HMR, mở frontend 5177 → Project → Feedback.
   Kiểm tra 4 tab active, header/actions, không còn bốn text-link quản lý rời rạc.
2. Chuyển tab, Back/Forward, copy URL/mở tab mới và refresh từng view. Mở lại legacy
   exclusion URL. Kiểm tra detail batch và URL cặp review.
3. Inbox: filter ngày/file/source/status, clear, pagination; thử table trên màn 375px.
   History: batch detail/Back/Undo confirm, feedback đã Undo không được dựng lại.
4. Mâu thuẫn: so sánh hai Feedback desktop/mobile, status/reason, Viewer read-only;
   KEEP/EXCLUDE/CLARIFICATION giữ policy; 409 refetch không tự POST lại. Gõ note rồi đổi
   tab/quay lại; note và choice còn nguyên. Escape trong confirmation không xóa note.
5. Đã loại trừ: filter, detail, snapshot vs live content, nguồn/batch; không có restore.
6. Import file dài: kéo danh sách, header/footer không trôi; count và Hủy/Xác nhận luôn
   dễ thấy. Sửa/bỏ dòng, cancel, confirm; lỗi khôi phục được không mất draft. Thử mobile
   khi bàn phím mở, zoom 200%, màn thấp và tên file dài.
7. Đối chiếu Review History, Matching Review, Analysis và quyền như trước. Không coi
   việc nút bị ẩn là bằng chứng thay thế cho backend authorization.

Không kết nối/chỉnh sửa database, không restart/reset backend/frontend Manual 5177/18003
hoặc PostgreSQL 55445 và các môi trường cũ. Source frontend dùng chung nên HMR có thể cập
nhật trang đang mở; đã cảnh báo trước khi sửa. Không gọi AI thật, commit/push/deploy.
