# Gap 6C — Requirement Version History Frontend

> Cập nhật 10/11/2026: PostgreSQL TEST đã xác thực và môi trường tích hợp Gap 2 + Gap 6 mới đã provision tại revision 0013, với 194 PostgreSQL regression tests PASS. Xem [hướng dẫn tích hợp hiện tại](gap2_gap6_manual_e2e_environment.md). Các trạng thái BLOCKED/Paused bên dưới là kết quả tại thời điểm milestone cũ; database/runner Gap 2 cũ không bị thay đổi.


Ngày triển khai: 10/11/2026. Phạm vi: frontend, API client và kiểm thử offline.
Không sửa backend/migration, kết nối database, khởi động môi trường, gọi AI thật
hoặc triển khai production.

## Giao diện và dữ liệu

Requirement Detail giữ nguyên hai cột thông tin/AI Review. Section **Lịch sử
phiên bản** riêng nằm dưới hai cột, không ghép với Lịch sử kiểm duyệt.

- Danh sách dùng thứ tự backend (version_number giảm dần), 20 bản ghi/trang.
- Hiển thị số phiên bản, recorded_at theo VI/EN, tác nhân, nguồn thay đổi,
  các trường thay đổi, ID người thực hiện/người khởi tạo và hai loại AnalysisRun:
  run tạo thay đổi và run tạo đề xuất gốc. API chưa cung cấp tên người dùng, UI
  không suy ra tên từ ID hay người đang đăng nhập.
- Chỉ đánh dấu phiên bản nội dung hiện tại khi metadata backend là RECORDED và
  version_number trùng head được đọc. INCONSISTENT có cảnh báo và không gắn badge.
- Snapshot đầy đủ chỉ đọc: title, description, type, source_type,
  source_reference, additional_context và source_need_ids. Văn bản giữ nguyên dấu,
  xuống dòng và được React escape; không dùng HTML thô. Provenance trình bày riêng.
- Confidence snapshot là confidence của đề xuất gốc, không phải chất lượng lần
  sửa. Null hiển thị N/A; không dùng retrieval/matching score thay confidence.
- LEGACY_CAPTURE ghi rõ là nội dung hiện có được ghi nhận về sau, chưa xác định
  tác giả/thời điểm sửa trước đó và không khẳng định là bản gốc. Lịch sử rỗng không
  đồng nghĩa Requirement chưa từng được sửa.
- So sánh dùng `differences` backend trả về: Before/After theo trường, tô màu phần
  trường thay đổi. Không gọi AI, không tính lại provenance, không tự ghép diff hay
  sửa snapshot. Có thể nhập số phiên bản ngoài trang danh sách đang xem.
- Loading, error/retry, 403/404, empty state và phân trang được xử lý riêng cho
  list/detail/compare. Phản hồi cũ không thay nội dung được chọn mới hơn.
- Khi mở một snapshot, focus/scroll đến tiêu đề snapshot sau khi tải xong.

### API contract được sử dụng

Dưới `/api/v1/projects/{project_id}/requirements/{requirement_id}`:

| API | Sử dụng |
| --- | --- |
| GET `/versions?page=1&page_size=20` | ListResponse đầy đủ snapshot, meta.total |
| GET `/versions/{version_number}` | DataResponse một RequirementVersionResponse |
| GET `/versions/compare?from_version=1&to_version=3` | DataResponse với differences `{field,before,after}` |
| GET Requirement detail | Metadata current_version_number/version_history_status và nội dung mới nhất |
| PATCH Requirement + If-Match | Cơ chế Save hiện có, không tạo API mới |

Không đổi API backend hoặc schema database. Không có action sửa/xóa version.

### URL và phân biệt lịch sử

Giữ route `/projects/:projectId/requirements/:requirementId`, thêm các selector
không nhạy cảm trên query:

```text
?version=2
?from_version=1&to_version=3
?versions_page=2&version=1&from_version=1&to_version=3
```

Số được kiểm tra là nguyên dương/safe integer trước khi gọi API. Truy cập trực tiếp,
refresh, Back/Forward phục hồi selector khi đã đăng nhập. Không nới auth return
policy: khi phải đăng nhập lại, ứng dụng giữ pathname an toàn, không giữ các query
selector; người dùng có thể mở lại link gốc sau khi đăng nhập.

Bốn cơ chế khác nhau:

1. Version History: nội dung đã lưu; Approve/Reopen không phải content edit.
2. Review History: quyết định review, confidence snapshot và provenance tại lúc
   quyết định. Binding `requirement_version` mới hiển thị thành số phiên bản dễ đọc;
   không lấy head hiện tại để gán lại event cũ. Binding không tồn tại không được bịa.
3. AI Review: kết quả Validation của run đang được hiển thị và trạng thái currency
   backend; không lấy issue hiện tại làm kết quả một run lịch sử khác.
4. Project Baseline: snapshot báo cáo Project trên trang Báo cáo. Không thay bằng
   content version của một Requirement; logic và export Baseline được giữ nguyên.

Không có API mới liệt kê toàn bộ Validation runs theo một content version trong
Gap 6C. UI không suy ra một version đã được duyệt/validate chỉ vì head hiện tại có
trạng thái đó. Không bổ sung UI restore tự động.

## Editor và preview AI

Editor và preview giữ token `content_etag` từ nội dung gốc lúc mở; PATCH gửi chính
xác If-Match đó. Save thành công tải lại đối tượng và danh sách phiên bản. No-op
không tự gắn OUTDATED hoặc tự tạo version ở frontend; server là nguồn quyết định.

- HTTP 428: thông báo riêng về thiếu precondition; thiếu token ở client chặn PATCH.
- HTTP 412: thông báo xung đột; giữ nguyên title/description/type và preview draft.
- **Xem nội dung mới nhất** là một GET chỉ đọc tách biệt. Không cập nhật token của
  draft, không tự thử lại PATCH, không ghi đè nội dung của người khác.
- Để bắt đầu từ bản mới, người dùng xem/sao chép draft, hủy, tải lại trang rồi mở
  editor lại. Đây là lựa chọn chủ động; không có silent rebase/merge/autosave.
- Làm mới lịch sử cũng không thay token hoặc draft của editor đang mở.
- Preview AI vẫn cần Human Save; không auto-resolve/revalidate/approve.

## Kiểm thử offline

Chạy trong `frontend/`:

```sh
npm test
npm run typecheck
npm run build
```

Từ root: `git diff --check`.

Node test runner + jsdom + Vite transform dùng API mock tại `http://reqforge.test`;
mock assert origin để không chạm backend thật. Các fixture mô tả contract API, không
phải kết quả PostgreSQL hoặc AI thật. Không có frontend lint script trong package.

Kết quả: **90 PASS / 0 FAIL / 0 SKIPPED**; typecheck, production build và
`git diff --check` PASS. Trong đó 27 test mới cho Gap 6C; 63 test trước đó vẫn PASS,
bao gồm Matching Review, routing, evidence snapshot và Gap 5. Không chạy backend
pytest vì backend không thay đổi. Không tuyên bố Browser/PostgreSQL E2E PASS.

Các test mới bao gồm list/order/current/provenance, snapshot/Unicode/escape,
legacy/null/empty, compare/no-diff, pagination, loading/late response, lỗi 403/404/
503 và retry, URL refresh/Back/Forward, Save/no-op/refetch, Approve/Reopen không
thêm content version, 412/428/missing-token, preview draft, Viewer, VI/EN,
Revalidate, INCONSISTENT, query không hợp lệ, version binding của review event cũ
và refresh lịch sử khi editor đang giữ draft.

## Checklist Manual E2E tích hợp Gap 2 + Gap 6

### Điều kiện trước khi chạy — chưa thực hiện trong task này

- [ ] Có mật khẩu TEST được cung cấp riêng bằng getpass/read -s; không đưa vào
  source, log hay command history. Hiện PostgreSQL verification vẫn BLOCKED bởi
  thiếu credentials; task frontend không giải quyết bằng cách đổi mật khẩu.
- [ ] Xác minh riêng container `reqforge-gap5a-pgtest`, PostgreSQL 16,
  127.0.0.1:55432, mounts và current_database/current_user. Không chạm production
  `reqforge:5432`, container/volume production hoặc Manual Gap 5 ở 55433.
- [ ] Đề xuất một DB mới được giữ dữ liệu: `reqforge_gap2_gap6_manual_test`, tách
  khỏi API disposable và `reqforge_gap2c_manual_test`. Chỉ provision/migrate sau
  khi được duyệt và xác minh không ghi đè DB đã tồn tại. Revision cần **0013**.
- [ ] Kiểm tra migration 0013 và concurrency/integrity trên DB automated disposable
  riêng trước. Không dùng cleanup harness trên bất kỳ Manual DB nào.
- [ ] Tool `manual_e2e` hiện pin Gap 2 database/revision 0012. Không bỏ guard để chạy
  code Gap 6 trên DB đó. Cần runner/fixture có guard riêng được duyệt cho môi trường
  tích hợp 0013; không tự đổi Manual Gap 2 hiện có.
- [ ] Backend TEST 18000 / frontend TEST 5174 được cấu hình tường minh và xác minh
  API origin/database trước khi thao tác. Không dựa vào `.env` production mặc định.
- [ ] Có Owner/Editor/Viewer TEST trong Project và hai browser profiles cho concurrency.
  Không chạy AI thật trước khi người dùng chủ động cho phép; stub thông thường
  không chứng minh chất lượng semantic. Near-tie/veto/disagreement cần controlled
  fixture hợp lệ; không đổi thuật toán/threshold để đạt demo.

### Gap 2

- [ ] Analyze Feedback đúng một lần; xem matching_summary và link đến Review Queue.
- [ ] MATCH: độ khớp và AI confidence hiển thị riêng, đúng backend policy/snapshot.
- [ ] NEEDS_REVIEW do UNKNOWN, veto hoặc near-tie; score/components/ranking, lý do,
  algorithm/policy và thresholds hiển thị đúng. Không tự link hoặc tạo Need chờ.
- [ ] LLM/backend bất đồng được chuyển review đúng policy.
- [ ] BA LINK_EXISTING: chỉ một link đúng; không tự Confirm Need.
- [ ] BA CREATE_NEW: Need Candidate mới, chưa Confirm.
- [ ] BA NO_NEED: không tạo link/Need; không nhầm với NO_MATCH.
- [ ] Viewer chỉ đọc; hai reviewer cùng resolve chỉ một quyết định thành công,
  request 409 tải lại trạng thái; retry/refresh không tạo artifact trùng.
- [ ] Deep link, filter, pagination và quay lại từ Queue vẫn đúng.

### Gap 6

- [ ] Confirm Need → Generate Requirement bằng pipeline hợp lệ: V1 AI, run nguồn
  Generation chính xác. Tạo thủ công: V1 Human, actor đúng.
- [ ] Edit lần 1 → V2; Edit lần 2 → V3; number/actor/time/changed_fields đúng.
- [ ] No-op Save không thêm version. Quay về nội dung V1 qua editor vẫn tạo V4,
  không ghi đè V1 hoặc ngầm restore history.
- [ ] Mở V1, V2, V3 và so sánh V1/V3: đầy đủ Before/After theo trường, Unicode,
  source Need IDs và null values. Nội dung chỉ đọc, đúng snapshot.
- [ ] Validate → Approve giữ validation CURRENT, không tăng content version.
- [ ] Reopen không tăng content version; giữ review/validation provenance cũ.
- [ ] Edit nội dung → OUTDATED; không Duyệt; Revalidate → Duyệt hợp lệ.
- [ ] Hai editor cùng mở base version: Save thứ nhất thành công; Save thứ hai 412.
  Draft giữ nguyên. Xem nội dung mới nhất không thay token hoặc auto-save. Chỉ
  hủy/tải lại/mở lại mới bắt đầu từ base mới.
- [ ] 428 hoặc token thiếu: thông báo riêng, không mất draft, không gửi PATCH thiếu
  token từ UI. Có thể mô phỏng bằng interception trên môi trường TEST.
- [ ] Làm mới lịch sử trong khi có draft không ghi đè draft/token.
- [ ] Legacy cần fixture hợp lệ có Requirement tồn tại trước 0013 được chuẩn bị
  riêng và duyệt trước. Không xóa version để giả legacy. GET rỗng giải thích đúng;
  edit thực tạo LEGACY_CAPTURE + HUMAN_EDIT; không gán tác giả/time lịch sử giả.
- [ ] Review History giữ đủ Approve/Reopen/Approve và binding version lúc quyết định;
  null confidence vẫn N/A, Generation run khác Validation run đúng nghĩa.
- [ ] Tạo Baseline mới, edit tiếp rồi mở/export Baseline cũ: nội dung snapshot giữ
  nguyên, không dùng live content. Không coi V1 của Baseline là V1 của Requirement.
- [ ] Gap 1: đổi/archive Feedback live sau Validation không đổi evidence snapshot.
- [ ] Viewer không edit; Project khác không truy cập history/version/compare.
- [ ] Refresh/deep link/Back/Forward, nhiều trang history, lỗi network/retry và hai
  locale VI/EN; thử desktop/mobile và keyboard focus trong trình duyệt thật.

Dừng sau báo cáo; chưa triển khai production hoặc bắt đầu công việc khác.

## File thay đổi của Gap 6C

```text
frontend/src/types/requirement.ts
frontend/src/services/requirements.ts
frontend/src/app/App.tsx
frontend/src/app/components/Requirements.tsx
frontend/src/app/components/ReviewHistory.tsx
frontend/src/app/components/RequirementVersionHistory.tsx (mới)
frontend/src/app/components/RequirementSaveConflict.tsx (mới)
frontend/src/app/i18n/translations.ts
frontend/src/app/i18n/versionTranslations.ts (mới)
frontend/tests/appRouting.test.ts
frontend/tests/requirementVersionFixtures.ts (mới)
docs/gap6c_requirement_versioning_frontend.md (mới)
docs/frontend_routing.md
docs/SYSTEM_DESIGN.md
```
