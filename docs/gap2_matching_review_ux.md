# Gap 2 — Matching Review drawer and target selection

Ngày 10/11/2026. Phạm vi: frontend UX và regression tests; không đổi API, thuật
 toán/threshold, lifecycle, migration hay dữ liệu Manual E2E.

## Nguyên nhân đã xác minh

1. `MatchingReview.tsx` trước đó đặt detail sau list trong cùng vùng scroll; chỉ có
   layout hai cột từ breakpoint 2xl. Bên trong detail, `MatchingProposalDetail`
   render toàn bộ ranking/semantic/policy trước `MatchingResolutionForm`. BA phải
   đi qua các phần phân tích dài để đến quyết định.
2. `MatchingResolutionForm` dùng select hành động, select trạng thái mặc định
   CANDIDATE và một dropdown đích khác. Need CONFIRMED bị ẩn ở trạng thái mặc định;
   empty message không phân biệt filter/search trống với không có Need hợp lệ.
   Thao tác chọn đích không đủ nổi bật, nhất là khi form còn nằm dưới analysis.

## Contract backend đã audit, không thay đổi

- `backend/app/modules/analysis/need_matching/pipeline.py`: `ELIGIBLE` là
  CANDIDATE và CONFIRMED.
- `backend/app/modules/analysis/need_matching/service.py`,
  `MatchingProposalService.resolve()`:
  - Role EDITOR/OWNER của Project còn hoạt động; VIEWER chỉ đọc.
  - Chọn Need trực tiếp theo need_id và project_id, khóa row và kiểm tra trạng thái
    hiện tại; **không giới hạn Need đích trong snapshot candidate ban đầu**.
  - Cùng AnalysisRun có thể tạo Need mới trước khi BA resolve proposal khác.
    Need mới đó được chọn nếu có lifecycle hợp lệ và không có hard veto.
  - Recheck Feedback chưa archived/thay đổi, run COMPLETED, proposal pending và
    `score_pair(...).exclusions`. Điểm ngưỡng hoặc AI confidence không tự vượt veto.
  - LINK_EXISTING không Confirm/Reject Need và không tạo ReviewDecisionEvent.
- GET `/api/v1/projects/{project_id}/needs` hiện nhận một `status` mỗi request;
  search backend hỗ trợ title, description và linked feedback. Không thêm API mới.

Hai API tests mới tạo hai AI signals trong cùng run, signal đầu tạo Need còn signal
sau chờ `new_group_requires_duplicate_review`. Need mới không có trong candidate
snapshot. Resolve signal sau vào Need đó thành công ở cả CANDIDATE và CONFIRMED;
run provenance/snapshot và Review History được giữ nguyên.

## UX mới

- `MatchingReviewPanel` portal ra document.body: desktop drawer bên phải, tối đa
  800px; mobile dialog toàn màn hình, chiều cao 100dvh và safe-area padding.
- Header và body scroll tách biệt; background inert/aria-hidden, khóa scroll nền,
  focus vào heading, trap Tab/Shift+Tab, Escape/close/backdrop và khôi phục focus.
  Confirmation sở hữu Escape/focus riêng; không đóng drawer cùng lúc.
- Panel mở tại đầu viewport, độc lập với vị trí scroll của queue. Đầu panel gồm
  Feedback snapshot (thu gọn/mở rộng), status, matching score, AI confidence,
  reason, suggested Need và **Quyết định ghép của BA**.
- Ranking, score components, veto/UNKNOWN, semantic representation, thuật toán,
  policy và thresholds nằm trong disclosure **Chi tiết phân tích**, đóng mặc định.
- Ba resolution là radio cards rõ ràng. CREATE_NEW có title/description/note;
  NO_NEED giải thích không tạo/ghép Need và vẫn giữ Feedback. Có confirmation.
- Không có footer cố định đè lên body/keyboard; CTA nằm trong form trước analysis.
  Danh sách Need có vùng scroll giới hạn, không kéo dài toàn panel theo 20 Need.
- Sau resolve, status/list/caches được refetch như cũ; resolution, time, reviewer,
  note và link Need đích hiển thị trước phần kỹ thuật. Không resolve lần hai.

### Tìm và chọn nhu cầu người dùng đích

LINK_EXISTING mở một fieldset riêng có tiêu đề rõ, hướng dẫn, ô tìm kiếm, hai bộ
lọc trạng thái luôn hiện và danh sách **radio** để chọn đích:

- Query group hiện tại: page/page_size=20/status/search. Query group còn lại:
  page=1/page_size=1/status/search để lấy meta.total. Không trộn hai trang rồi suy
  ra total/pagination; không dùng candidate snapshot làm bộ lọc.
- Need được đề xuất đã CONFIRMED tự mở đúng group sau GET xác minh Need. Cả hai
  group hiển thị số kết quả backend; nếu group đang xem trống nhưng group kia có
  kết quả, có nút chuyển group rõ ràng.
- Need đích đã chọn có summary title/status riêng; giữ lựa chọn khi tìm kiếm hoặc
  sang trang. Có Bỏ chọn đích và Làm mới nhu cầu đích để tìm Need vừa được tạo.
- GET Need theo ID kiểm tra project/lifecycle hiện tại; trong lúc kiểm tra đích mới,
  không cho submit bằng đích cũ. Chưa chọn/không truy cập được đích → CTA disabled.
- “Không có ứng viên được chấm điểm tại thời điểm Analysis” là thông tin lịch sử.
  Nó không có nghĩa Project hiện không có Need để chọn.
- Empty state phân biệt: chưa có Candidate/Confirmed hiện tại; group hiện tại trống;
  search không có kết quả; lỗi đọc cần retry. Không hiển thị dropdown rỗng.
- Backend tiếp tục là source of truth cho role, veto, source feedback eligibility
  và concurrency; UI không hứa mọi lựa chọn được đọc đều chắc chắn POST thành công.

## URL và concurrency

Giữ nguyên:

```text
/projects/:projectId/matching-review
/projects/:projectId/matching-review/:proposalId
?status=...&page=...&analysis_run_id=...&feedback_id=...
```

Mở từ queue có navigation state để Close quay lại entry queue và filter trước đó.
Direct link/refresh không phụ thuộc state này: Close về queue cùng query. Browser
Back/Forward vẫn điều khiển drawer theo URL. Đổi Project không mang proposal cũ sang.

Giữ submitting ref, disabled state, confirmation, 403/404/409/network handling và
readback trước khi cho retry. Khi POST chưa xong, nút close/refresh và backdrop không
đóng panel; browser navigation vẫn có thể rời trang và committed write vẫn refresh
cache theo logic có sẵn. Không tự chuyển resolution khi gặp veto/conflict.

## Files thay đổi trong task

```text
frontend/src/app/components/MatchingReviewPanel.tsx (mới)
frontend/src/app/components/MatchingReview.tsx
frontend/src/app/components/MatchingProposalDetail.tsx
frontend/src/app/components/MatchingResolutionForm.tsx
frontend/src/app/i18n/matchingTranslations.ts
frontend/tests/appRouting.test.ts
backend/tests/api/test_matching_pipeline.py (chỉ thêm tests)
docs/gap2_matching_review_ux.md (mới)
docs/gap2c_matching_review.md
docs/frontend_routing.md
```

Không sửa backend runtime, schema/API hoặc migration. Không thêm dependency.

## Kiểm thử

| Check | Kết quả |
| --- | --- |
| Frontend Node/jsdom + HTTP mock | **105 PASS, 0 FAIL, 0 SKIP** |
| Typecheck | PASS |
| Production build, không deploy | PASS |
| API matching SQLite/stub | **26 PASS** |
| Ruff `check .` | PASS |
| `git diff --check` và whitespace files mới | PASS |
| Browser/mobile layout thực tế | Chờ người dùng kiểm thử lại |
| PostgreSQL test/runtime trong task này | KHÔNG CHẠY, không kết nối database |

15 frontend test cases mới: drawer/ordering/collapsed analysis, close/focus/scroll,
URL deep link/refresh/Back/Forward, nested Escape/Tab trap, live Need ngoài snapshot,
empty global vs historical, Confirmed group và clear target, search-empty, refresh
Need mới, lỗi 403/404/503, kiểm tra lại destination đang tải, Editor/Viewer. Các tests
có sẵn cho LINK_EXISTING/CREATE_NEW/NO_NEED, double-submit, veto/concurrent 409 và
Gap 1/5/6/routing tiếp tục PASS.

Backend tests được chạy với TEST_DATABASE_URL, integrity URL, cleanup opt-in và
PG* bị loại khỏi subprocess; DATABASE_URL ép SQLite và LLM_PROVIDER=stub. Fixture
sử dụng SQLite tmp_path riêng. Không có PostgreSQL cleanup hoặc gọi AI thật.

Logs: `/tmp/reqforge-matching-ux-tests.txt`,
`/tmp/reqforge-matching-ux-backend-tests.txt`, `/tmp/reqforge-matching-ux-build.txt`.

## Kiểm thử lại trên Manual TEST đang có

Không seed/reset/migrate dữ liệu `reqforge_gap2_gap6_manual_test` (55432/0013).
Backend không đổi nên không cần restart để lấy API mới. Với frontend dev đang chạy,
HMR nhận component mới; refresh browser ở 5174 nếu cần. Không đổi API origin sang
production, không dùng API cleanup harness.

1. Mở queue, scroll xuống giữa danh sách rồi nhấn Xem đề xuất: panel phải mở ở đầu
   viewport bên phải desktop, không kéo queue xuống phần form cuối trang.
2. Xác nhận Feedback/status/score/confidence/reason và radio quyết định xuất hiện
   trước Chi tiết phân tích; mở disclosure nếu muốn xem veto/ranking/threshold.
3. Chọn LINK_EXISTING: thấy rõ field tìm/chọn đích. Tìm tên, chọn group Candidate/
   Confirmed, click radio đích → summary đích. Bỏ chọn đích phải disable Apply.
4. Với proposal có candidate snapshot rỗng nhưng đã có Need mới trong cùng run:
   Làm mới nhu cầu đích → chọn Need hiện tại → note → confirmation → Apply.
   Backend vẫn có thể 409 nếu Need/Feedback không còn hợp lệ hoặc có veto.
5. Kiểm tra Candidate rỗng/Confirmed có dữ liệu, tìm không ra tên, xóa tìm kiếm,
   pagination và giữ đích đã chọn. Không nhầm empty historical snapshot với live list.
6. CREATE_NEW: đọc/chỉnh title, description, note rồi xác nhận. NO_NEED: đọc giải
   thích, ghi note rồi xác nhận. Không tự Confirm/Reject Need sau hai thao tác này.
7. Dùng Viewer: đọc panel, mở Chi tiết phân tích nhưng không có form submit. Với
   Owner/Editor cùng mở một pending proposal: chỉ một resolve thành công, bên kia
   nhận conflict và tải lại trạng thái. Không tạo event Need Review giả.
8. Copy URL, mở tab mới, refresh, Back/Forward, Close/Escape/backdrop và query filters.
   Esc trong confirmation chỉ đóng confirmation; Esc lần sau mới đóng drawer.
9. Test mobile thật với bàn phím mở, scroll form/note, CTA, X và safe-area; kiểm tra
   keyboard Tab không lọt ra background và focus trở về queue khi đóng.
10. Kiểm tra Feedback/Need mới, evidence count, Review History và Generate/Validate
    sau resolve. Không chạy lại Analyze trên Feedback đã ANALYZED.

Dừng sau báo cáo; không commit, push, deploy hoặc thao tác database.


## Cập nhật review note

LINK_EXISTING/CREATE_NEW không bắt buộc note; NO_NEED vẫn bắt buộc lý do sau trim.
Drawer, target picker và locking giữ nguyên. Xem [policy và regression mới](gap2_matching_review_note_policy.md).
