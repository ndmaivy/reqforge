# Gap 2 — Review note theo từng resolution

Ngày 10/11/2026. Chỉ thay contract request và UX ghi chú; không sửa database,
matching policy, snapshot, transaction, authorization hoặc lifecycle.

## Audit và nguyên nhân

- `backend/app/modules/analysis/need_matching/schemas.py`, `MatchingResolution`:
  trước đó review_note là str bắt buộc, min_length=1; validator dùng chung với
  title/description từ chối whitespace cho mọi action.
- `MatchingProposalService.resolve()` trong `service.py` không có rule ghi chú khác:
  lưu `payload.review_note` vào resolution fields trong transaction hiện có.
- `need_matching/router.py` nhận đúng MatchingResolution; lỗi request trả HTTP 422
  trước khi service thay đổi dữ liệu.
- `feedback_matching_proposals.review_note` là TEXT nullable trong model/migration
  0012. CHECK resolution không yêu cầu note; PostgreSQL trigger cho phép ghi note
  trong transition pending→final và chặn sửa lại sau đó. Schema TEST disposable
  revision 0013 đã được kiểm tra thực tế, nullable=true.
- Frontend form trước đó dùng required và `!note.trim()` cho mọi action. DTO cũng
  khai báo note bắt buộc ở cả ba nhánh. Panel chỉ quản lý layout/focus, không có
  rule bắt buộc note và không cần sửa.
- `matching_snapshot` và AnalysisRun input/output snapshots không chứa bản nháp
  review note. Không cần sửa/ghi lại các snapshot này.

## Contract mới

| Resolution | Field thiếu / null / "" / whitespace | Note có nội dung |
| --- | --- | --- |
| LINK_EXISTING | Chấp nhận, lưu SQL NULL | Trim, lưu chuỗi |
| CREATE_NEW | Chấp nhận, lưu SQL NULL | Trim, lưu chuỗi |
| NO_NEED | HTTP 422 | Trim, lưu chuỗi |

Giữ giới hạn raw input 2000 ký tự và kiểu str/null; không ép bool/number/list thành
note. Các rule need_id, title, description và extra=forbid giữ nguyên. Không tạo
note mặc định như Approved, N/A hay No comment.

API path và response không đổi:

```text
POST /api/v1/projects/{project_id}/matching-proposals/{proposal_id}/resolve
```

Payload ví dụ:

```json
{"resolution":"LINK_EXISTING","need_id":"<uuid>","review_note":null}
{"resolution":"CREATE_NEW","title":"<title>","description":"<description>"}
{"resolution":"NO_NEED","review_note":"Phản hồi chưa thể hiện một nhu cầu cụ thể."}
```

Frontend luôn gửi null cho note không có nội dung ở hai action đầu. NO_NEED chỉ
được mở confirmation nếu có lý do thực sau trim. Đọc proposal cũ vẫn dùng response
schema nullable, không áp rule mới vào dữ liệu đã lưu. Đặc biệt auto-NO_NEED hoặc
legacy row không có note vẫn đọc bình thường; không thêm DB CHECK làm hỏng chúng.

**Không cần migration.** Không sửa ORM, service/router, API client hoặc migration
0011/0012/0013. Không backfill dữ liệu đã xử lý.

## Frontend

- Label động: “Ghi chú (không bắt buộc)” cho LINK_EXISTING/CREATE_NEW;
  “Ghi chú (bắt buộc)” cho NO_NEED, với required/aria-required tương ứng.
- Form dùng validation có điều kiện và lỗi VI/EN rõ cho NO_NEED trống/whitespace;
  vẫn chặn thiếu Need đích hoặc title/description không hợp lệ.
- Giữ draft note khi đổi action, confirmation trước Save, submitting guard,
  403/404/409/readback, phân quyền và toàn bộ drawer/target picker/deep link.
- Confirmation và kết quả resolved hiển thị “Không có ghi chú” khi note trống.
  Đây chỉ là label trình bày; không đưa chuỗi đó vào payload/database.
- Note lịch sử có nội dung được hiển thị nguyên văn; không cập nhật row đã resolve.

## Kiểm thử thực tế

| Nhóm | Kết quả |
| --- | --- |
| Backend regression SQLite/stub | **318 PASS, 56 SKIPPED**, 0 FAIL |
| Branch coverage backend | **92,31%** |
| PostgreSQL API | **157 PASS**, 0 FAIL/SKIP |
| PostgreSQL concurrency/worker | **53 PASS**, 0 FAIL/SKIP |
| PostgreSQL integrity | **3 PASS**, 0 FAIL/SKIP |
| Frontend HTTP-mock/jsdom tests | **113 PASS**, 0 FAIL/SKIP |
| Typecheck / production build | PASS / PASS |
| Ruff `check .` / `git diff --check` | PASS / PASS |

56 SKIPPED của lượt SQLite là các PostgreSQL-only scenarios; cả 53 concurrency và
3 integrity scenarios đã chạy riêng trên PostgreSQL và PASS. Không gọi AI thật.

PostgreSQL chỉ dùng TEST `reqforge-gap5a-pgtest`, 127.0.0.1:55432, không mounts.
SQLAlchemy/auth, current_database, role, revision 0013, schema, account data TEST và
cleanup guard được xác minh trước tests. API/concurrency chạy trên
`reqforge_gap6b_api_test` với opt-in cleanup; integrity chạy rollback trên
`reqforge_gap6b_integrity_test`. Cả hai database vẫn giữ schema/revision sau tests.
Không kết nối database Manual hoặc production; không migrate database nào.

Tests thêm/điều chỉnh:

- API: tám tổ hợp LINK/CREATE × omitted/null/empty/whitespace → persisted None;
  giữ score/decision/snapshot/run, reviewer/time, không tạo ReviewDecisionEvent;
  duplicate resolve 409 không làm thay đổi row.
- API: bốn tổ hợp note thiếu của NO_NEED → 422, proposal/link không đổi; ba action
  với note có nội dung → trim, đọc lại giữ nguyên nội dung đã lưu.
- Unit: bool/number/list/object/overlength bị từ chối; các rule resolution khác
  không bị nới lỏng.
- PostgreSQL concurrency: thêm LINK_EXISTING note null trong case commit và rollback,
  session khác chờ lock thật rồi recheck; đúng một final resolution/note/reviewer.
- Frontend: hai action optional × empty/whitespace → confirmation rồi payload null;
  NO_NEED empty/whitespace bị chặn với lỗi cụ thể, label/aria đổi theo action;
  giữ note khi đổi action; resolved thiếu note và note cũ đọc bình thường.

Logs chỉ chứa dữ liệu TEST, không password/DSN có password:

```text
/tmp/reqforge-matching-note-sqlite.txt (+ .xml)
/tmp/reqforge-matching-note-frontend.txt
/tmp/reqforge-matching-note-build.txt
/tmp/reqforge-matching-note-postgres.txt
/tmp/reqforge-gap2-gap6-note-api.txt (+ .xml)
/tmp/reqforge-gap2-gap6-note-concurrency.txt (+ .xml)
/tmp/reqforge-gap2-gap6-note-integrity.txt (+ .xml)
```

## Files thay đổi trong task

```text
backend/app/modules/analysis/need_matching/schemas.py
backend/tests/api/test_matching_pipeline.py
backend/tests/unit/test_matching_review_note.py (mới)
backend/tests/integration/test_matching_postgres.py
frontend/src/types/matching.ts
frontend/src/app/components/MatchingResolutionForm.tsx
frontend/src/app/components/MatchingProposalDetail.tsx
frontend/src/app/i18n/matchingTranslations.ts
frontend/tests/appRouting.test.ts
docs/gap2_matching_review_note_policy.md (mới)
docs/gap2c_matching_review.md
docs/gap2_matching_review_ux.md
```

## Manual E2E trên dữ liệu đang có

Không provision/reset/migrate lại Manual DB. Backend TEST đang chạy không có auto
reload thì cần dừng bằng Ctrl+C ở Terminal của bạn rồi khởi động lại để nạp schema:

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
unset DATABASE_URL TEST_DATABASE_URL REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL REQFORGE_ALLOW_TEST_DB_CLEANUP
python3 -m manual_e2e.integrated serve --container-credential
```

Đây là lệnh để người dùng tự chạy sau review; task không tự dừng/khởi động server.
Runner ghim `reqforge_gap2_gap6_manual_test`/0013, không seed/cleanup. JWT TEST của
runner sinh lại khi restart nên cần đăng nhập lại; tài khoản/dữ liệu cũ không mất.
Refresh frontend 5174 để nhận label/form mới, giữ API origin 18000. Không chạy
`prepare`, Alembic hoặc test harness trên Manual DB.

1. Mở một pending proposal có Need đích hợp lệ: LINK_EXISTING, để note trống,
   chọn đích → confirmation có “Không có ghi chú” → Save. API review_note=null.
2. Một proposal khác: CREATE_NEW với title/description hợp lệ, note trống → Save
   được; Need vẫn Candidate, không có Confirm/Reject hay event giả.
3. NO_NEED: bỏ trống và thử chỉ nhập dấu cách → không mở confirmation, hiện lỗi
   yêu cầu lý do. Nhập lý do thật → confirmation → Save được.
4. Thử ghi note ở LINK/CREATE: API lưu note sau trim, GET hiển thị đúng. Đổi action
   khi đang soạn phải giữ note và đổi label bắt buộc/không bắt buộc tương ứng.
5. Mở proposal đã xử lý trước đây: note có sẵn không đổi; thiếu note hiển thị
   “Không có ghi chú”. Không cho resolve lại để “bổ sung” note.
6. Viewer chỉ đọc; hai BA xử lý cùng proposal vẫn chỉ một bên thành công và bên
   còn lại conflict/refetch. Kiểm tra drawer, tìm đích, refresh và Back/Forward.

Browser E2E của policy mới chưa chạy trong task này. Không thay dữ liệu Manual,
production, role/password, AI provider; không commit/push/deploy. Dừng sau báo cáo.
