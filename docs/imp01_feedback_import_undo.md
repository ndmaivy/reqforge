# IMP-01 — Hoàn tác Import Feedback

## Audit trước thay đổi

Import CSV UTF-8/XLSX đã có parse, validate từng dòng, project authorization và transaction.
Response chỉ có `imported_count` và `feedback_ids`. Không có định danh lần nhập, tên file,
người nhập hoặc lịch sử batch; không thể xác định lại một file cũ một cách đáng tin cậy.

Feedback có NEW/ANALYZED/ARCHIVED. Need links, similarity links, matching proposals,
validation evidence và AI input/output JSON đều có thể tham chiếu Feedback. Đặc biệt
Independent Validation có thể dùng Feedback NEW. Vì vậy NEW không đủ để chứng minh
có thể xóa. Endpoint xóa từng Feedback cũ không được tái sử dụng để lặp xóa batch.

## Schema và migration

`20261116_0014_feedback_import_batches.py`, parent `20261110_0013`:

- Bảng `feedback_import_batches`: UUID, project, filename (basename, tối đa 255 ký tự),
  importer, UTC import time, imported count, immutable original feedback UUID list,
  ACTIVE/UNDONE, undone time/user.
- `feedback.import_batch_id` nullable. Composite FK với project bảo đảm batch cùng
  Project; index cho membership. FK RESTRICT, không cascade lịch sử.
- Batch origin được bảo vệ bằng ORM guard và PostgreSQL UPDATE/DELETE trigger.
  Chỉ ACTIVE → UNDONE một lần với actor/time đầy đủ. Không có API sửa/xóa batch.
- Không backfill hoặc gán batch cho Feedback cũ. Không lưu file binary.
- Downgrade từ chối khi có batch để tránh hủy nguồn gốc import.
- Không tuyên bố chống được superuser/TRUNCATE; đó thuộc phân quyền DB vận hành.

Import validate toàn bộ file trước, rồi ghi batch + Feedback trong cùng transaction.
Lỗi giữa chừng rollback cả hai. ImportResponse giữ fields cũ, thêm `import_batch_id`;
FeedbackResponse thêm nullable field này.

## API

Prefix `/api/v1/projects/{project_id}/feedback`:

| Method/path | Contract |
|---|---|
| POST `/import` | Multipart CSV/XLSX, thêm batch ID trong response cũ |
| GET `/import-batches?page=1&page_size=20` | `data[]`, `meta` (page, page_size, total); newest first, UUID tie-break |
| GET `/import-batches/{batch_id}` | Summary metadata + original `feedback_ids` |
| POST `/import-batches/{batch_id}/undo` | Không nhận danh sách IDs từ client; trả batch UNDONE |

Project VIEWER có thể đọc; chỉ EDITOR/OWNER trên Project active được undo. Kiểm tra
project scoping trước mọi thao tác. 401/403/404 giữ convention hiện có;
409 `IMPORT_UNDO_BLOCKED` có `details.reason` để frontend dịch.

## Quy tắc hoàn tác và locking

Toàn bộ batch phải đủ điều kiện; không xóa một phần:

1. Project auth; Project full row `FOR UPDATE NOWAIT`, reload project/auth.
2. Lock batch đúng project, chỉ cho ACTIVE.
3. Kiểm tra AI/dependency trước khi chờ Feedback lock.
4. Lock Feedback theo UUID xác định; membership phải trùng toàn bộ danh sách gốc,
   đủ imported_count và tất cả còn NEW.
5. Kiểm tra lại dependencies; DELETE đúng project + batch + original IDs;
   rowcount phải đúng. Đổi batch UNDONE/actor/time và commit cùng transaction.
6. Bất kỳ lỗi trước commit đều rollback. Batch metadata và UUID gốc vẫn được giữ.

Project full lock xung đột với AUD-002 Project NO KEY UPDATE khi enqueue và FK
KEY SHARE khi tạo AnalysisRun mới. NOWAIT trả project_busy thay vì chờ một thứ tự
Feedback → Project của Matching Resolve. AI runs/proposals hiện hữu được phát hiện
trước khi undo chờ Feedback lock. Không gọi AI, không giữ khóa qua network provider.

Các trường hợp từ chối:

- `active_analysis`: bất kỳ PENDING/RUNNING run trong Project (kể cả batch khác).
- `analysis_history`: UUID Feedback trong input/output/error của bất kỳ run, kể cả FAILED.
- `unverifiable_history`: lịch sử AI thiếu cấu trúc input cần thiết để xác minh an toàn.
- `dependent_data`: mọi FK đến Feedback (bao gồm similarity có CASCADE, không thực thi cascade).
- `historical_reference`: UUID trong JSON/text của artifact/snapshot project-scoped:
  Baseline, content versions, Review Decision snapshots, requirements/issues, v.v.
- `not_new`: đã phân tích/lưu trữ; `membership_changed`: đã xóa riêng/đổi membership.
- `already_undone`: không hoàn tác lần hai; `project_busy`: cạnh tranh project lock.

Không có soft-delete, tự archive hay sửa trạng thái lifecycle. Guard history quét
metadata FK và JSON/text vì snapshots cũ không có normalized reference index.
UUID quét cả dạng có/không dấu gạch, dict keys và nested values. Cách này bảo thủ:
UUID vô tình xuất hiện trong text có thể chặn, và dự án lớn có thể tốn thời gian quét.
History không đủ để chứng minh an toàn thì từ chối, không đoán. Luồng mới thêm nơi
lưu references trong tương lai phải được đánh giá lại guard.

## Frontend

Trang Feedback có “Lịch sử nhập phản hồi”, phân trang, loading/empty/error/retry;
người nhập/hoàn tác hiển thị ID thật, không đoán tên. Sau import thành công có shortcut
mở batch. Viewer xem được lịch sử nhưng không có action undo.

Confirmation overlay ghi filename + imported count, cảnh báo không khôi phục.
Ref chống double-submit, khóa controls khi gửi; thành công refresh Feedback và batch.
409 được giải thích bằng VI/EN. Nếu mất response, GET lại batch trước khi cho retry;
ếu không xác minh được, khóa action đến khi đọc lại thành công. Không client-side delete.

## Kiểm thử đã thực hiện (2026-11-16)

| Kiểm tra | Kết quả |
|---|---|
| Full backend SQLite/stub | 351 PASS, 62 SKIPPED; coverage 92,45% |
| IMP-01 targeted API/unit/PG collection | 33 PASS, 6 SKIPPED (PG) |
| Frontend jsdom/mock API | 119 PASS |
| Frontend typecheck/build | PASS/PASS |
| Ruff, git diff --check | PASS/PASS |
| Migration SQL offline PostgreSQL dialect | PASS; không phải chứng minh upgrade live |
| PostgreSQL migration/integration/concurrency | PASS trên container IMP-01 riêng; xem cập nhật verification bên dưới |
| Browser Manual E2E IMP-01 | Chưa chạy |

Tests mới: hai import 20+15, chỉ undo batch B; legacy/manual NULL; CSV/XLSX;
metadata/time/member list; pagination/auth/Viewer/cross-project; active/failed/completed
Analysis; archived; Need links; NEW Feedback dùng Independent Validation; snapshot
Baseline; similarity CASCADE protection; unknown legacy run; invalid row/import failure;
undo rollback; missing member; immutable batch origin; SQL rendering và UUID detection.

6 PostgreSQL tests ban đầu chưa chạy; nay đã PASS trên môi trường riêng (xem cập nhật bên dưới): double undo với commit/rollback,
reservation Analyze trước undo, enqueue chờ undo commit/rollback (quan sát
`pg_blocking_pids`, Events/Queue, không dùng sleep để kết luận), origin trigger SQLSTATE
55000 và composite FK SQLSTATE 23503. Kết quả verification PostgreSQL hiện tại được ghi ở phần cập nhật bên dưới.

## PostgreSQL verification — môi trường riêng IMP-01

Chỉ dùng database mới `reqforge_imp01_api_test`, đã thêm vào disposable API allowlist.
Trước khi provision: xác minh named TEST container mới `reqforge-imp01-pgverify`, image
PostgreSQL 16, duy nhất binding 127.0.0.1:55434, không có persistent/production mounts;
xác thực role TEST qua getpass hoặc credentials TEST trong bộ nhớ, không in mật khẩu.
Dừng nếu điều kiện không đạt. Không dùng cấu hình production hoặc Manual DB.

Chỉ tạo database nếu chưa tồn tại; không ghi đè. Xác minh SQLAlchemy current_database,
server metadata và schema rỗng trước migration. Upgrade 0013 → 0014 và kiểm tra
JSONB, FK, CHECK, indexes và trigger. Sau đó test harness phải xác minh actual database,
revision 0014, đủ tất cả bảng và explicit cleanup flag trước bất kỳ TRUNCATE nào.

Ví dụ các biến/lệnh sau chỉ dùng sau khi đã kiểm chứng target và migration; password
nhập bằng `read -s PGPASSWORD` rồi `export PGPASSWORD`, không đặt trong URL/history:

```sh
# backend/, chỉ automated disposable đã xác minh; tuyệt đối không Manual E2E
export DATABASE_URL='sqlite+pysqlite:///:memory:'
export LLM_PROVIDER=stub
export TEST_DATABASE_URL='postgresql+psycopg://imp01_test@127.0.0.1:55434/reqforge_imp01_api_test'
export REQFORGE_ALLOW_TEST_DB_CLEANUP=YES_DISPOSABLE_API_TEST_DATABASE
python3 -m pytest tests/api tests/integration/test_import_undo_postgres.py
# Chạy các integration regression khác tuần tự trên chính target đã guard.
```

Không chạy runner Manual Gap 2/6 đang pin 0013 để migrate revision mới; không nới guard
của runner cũ. Known drift `uq_user_need_evidence_review` ngoài phạm vi IMP-01.

## Manual E2E — cần môi trường được duyệt ở 0014

**Manual DB hiện tại 0013 không được migrate/reset trong task.** Backend mới cần schema
0014, vì vậy chưa chạy bản mới lên Manual DB cũ. Chỉ thực hiện checklist dưới đây sau
khi có môi trường TEST riêng được provision/duyệt tại 0014, không có cleanup harness:

1. Đăng nhập Owner/Editor, tạo Project; ghi một Feedback thủ công.
2. Import `survey_A.xlsx` 20 dòng và `survey_B.xlsx` 15 dòng. Kiểm tra metadata lịch sử.
3. Chọn Hoàn tác B: dialog đúng tên và 15 phản hồi. Hủy thử: dữ liệu không đổi.
4. Xác nhận B: B UNDONE; còn đủ 20 dòng A và Feedback thủ công. Refresh vẫn đúng.
5. B không còn action; gửi lại API phải 409. Batch audit vẫn có IDs, importer/undoer/time.
6. Import C; Analyze ít nhất một Feedback rồi chờ hoàn tất; undo C phải từ chối toàn bộ.
7. Project mới: import một Feedback NEW, Validate Requirement để Independent Evidence
   dùng Feedback; undo phải bị từ chối, snapshot Validation vẫn đọc đúng.
8. Viewer: xem lịch sử được, không có nút; API POST undo trả 403.
9. Hai Editor cùng undo một batch an toàn: tối đa một commit; request còn lại nhận
   project_busy/already_undone, refetch không gửi tự động lại. Cần kiểm chứng live.
10. Refresh/pagination/loading/network failure; mất response phải GET lại trạng thái.

Ở lần triển khai offline ban đầu chưa tạo database hay chạy migration. Lần xác minh
PostgreSQL sau đó chỉ dùng tài nguyên IMP-01 mới bên dưới. Không kết nối/thay đổi
production hoặc Manual TEST; không gọi AI thật, commit/push/deploy.

## Files thuộc thay đổi IMP-01

Backend runtime / schema:

- `backend/app/core/exceptions.py`
- `backend/app/db/models/__init__.py`
- `backend/app/db/models/feedback.py`
- `backend/app/db/models/feedback_import_batch.py` (mới)
- `backend/app/modules/feedback/service.py`
- `backend/app/modules/feedback/schemas.py`
- `backend/app/modules/feedback/router.py`
- `backend/app/modules/feedback/import_batches.py` (mới)
- `backend/alembic/versions/20261116_0014_feedback_import_batches.py` (mới)

Backend tests / guard cập nhật head và thêm tên disposable riêng:

- `backend/tests/api/test_feedback_import_undo.py` (mới)
- `backend/tests/unit/test_feedback_import_batches.py` (mới)
- `backend/tests/integration/test_import_undo_postgres.py` (mới)
- `backend/tests/unit/test_requirement_version_contract.py`
- `backend/tests/unit/test_postgres_test_safety.py`
- `backend/tests/postgres_safety.py`
- `backend/tests/integration/test_validation_locking_postgres.py`

Frontend:

- `frontend/src/types/feedback.ts`
- `frontend/src/services/feedback.ts`
- `frontend/src/app/components/FeedbackManagement.tsx`
- `frontend/src/app/components/FeedbackImportHistory.tsx` (mới)
- `frontend/src/app/i18n/translations.ts`
- `frontend/src/app/i18n/importTranslations.ts` (mới)
- `frontend/tests/appRouting.test.ts`

Documentation:

- `docs/SYSTEM_DESIGN.md`
- `docs/diagrams/database.dbml`
- `docs/imp01_feedback_import_undo.md` (mới)

Coverage run cập nhật artifact `backend/.coverage` vốn đã có thay đổi trước task.
Các file đang dirty từ Gap 2/6 trước task được giữ nguyên ngoài tích hợp IMP-01 nêu trên.


## Cập nhật: IMP-01 PostgreSQL Verification — 2026-11-16

### Danh tính môi trường đã kiểm chứng

- Container mới: `reqforge-imp01-pgverify`.
- Container ID: `a9c2865d6736489bae6bbd568584211bdc8d2eb257dbb3321badaa7fe96a8435`.
- Image: `postgres:16-alpine`; PostgreSQL thực tế 16.15.
- Binding duy nhất: `127.0.0.1:55434 → 5432`.
- `Mounts=[]`; `HostConfig.Tmpfs={"/var/lib/postgresql/data":"rw"}`. Không có volume/bind mount.
- Database mới: `reqforge_imp01_api_test`; role riêng `imp01_test`.
- Cluster identifier: `7708707070129033251`, đối chiếu trước/sau mỗi suite.
- Role/password TEST mới sinh riêng trong bộ nhớ, không dùng credentials cũ/production,
  không ghi password vào source, URL, command arguments, report hoặc log.

Trước tạo đã kiểm tra Docker daemon, tên container không trùng, port bind được.
Container mới ban đầu chỉ có postgres/template0/template1; tạo database sau khi xác minh
maintenance SQLAlchemy connection. Không đọc hoặc ghi database trong container cũ.
Docker báo tmpfs ở `HostConfig.Tmpfs` thay vì mảng `Mounts`; preflight tạm dừng tại
điểm này, được kiểm tra lại rồi tiếp tục chỉ với đúng ID container vừa tạo.

### Migration và schema

- Upgrade database trống đến `20261110_0013`: PASS.
- Tạo legacy sentinel Project + Feedback trong database mới tại 0013.
- Upgrade `20261110_0013 → 20261116_0014`: PASS.
- `alembic current`: `20261116_0014 (head)`.
- Legacy Feedback còn đúng ID/project/content/status NEW; `import_batch_id=NULL`.
  Không backfill, chưa có batch phát sinh trong migration.
- 21 bảng gồm `alembic_version`; đủ các bảng/cột theo metadata.
- `feedback_ids JSONB`, nullable Feedback batch ID, composite same-project FK,
  3 batch FKs RESTRICT, count/state CHECK, UNIQUE(id, project_id), indexes: PASS.
- Trigger `trg_feedback_import_batch_history` enabled. Tests xác nhận UPDATE origin/
  DELETE bị chặn với SQLSTATE 55000, FK cross-project bị chặn đúng constraint/23503.
- Schema/revision/cluster ID được kiểm tra lại sau từng suite. Không chạy downgrade.

### Kết quả kiểm thử thực tế

| Suite | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| Toàn bộ PostgreSQL API (`tests/api`) | 175 | 0 | 0 |
| PostgreSQL concurrency/integration, gồm 6 IMP-01 | 59 | 0 | 0 |
| PostgreSQL Review History integrity | 3 | 0 | 0 |
| Tổng | 237 | 0 | 0 |

API đã bao phủ import độc lập, NEW-only undo, Analysis/Validation evidence protection,
failed history, rollback, Viewer/cross-project, double undo, baseline/similarity history.
Concurrency/integration chạy các suite AUD-001–004, Matching, Requirement versions và IMP-01.

Ca IMP-01 cạnh tranh đã dùng **hai user khác nhau, cùng role EDITOR**: một bên giữ
transaction trước commit; bên kia fail-fast project_busy. Khi commit, chỉ một undo
được lưu và undone_by_id đúng Editor. Khi rollback, Feedback/batch được khôi phục và
lần retry hợp lệ thành công. Enqueue đợi Project lock được quan sát bằng
pg_blocking_pids; sau undo commit thì FeedbackNotFound, sau rollback thì Analyze hợp lệ.
Không kết luận concurrency bằng sleep đơn thuần. AI chỉ stub/mock.

Ruff và `git diff --check`: PASS. Không có lỗi runtime/migration mới được phát hiện.
Còn warnings đã tồn tại: Starlette TestClient deprecation và serializer grouped_needs.
Không chạy browser E2E hoặc provider thật trong lần verification này.

### Files thay đổi trong lần verification

- `backend/tests/integration/test_validation_locking_postgres.py`: map chính xác database
  IMP-01 sang port 55434; giữ nguyên địa chỉ 55432 cho các suite TEST cũ.
- `backend/tests/integration/test_import_undo_postgres.py`: hai Editor độc lập và assert
  actor của undo thành công; giữ nguyên số lượng 6 tests.
- `docs/imp01_feedback_import_undo.md`: cập nhật bằng chứng verification.

Không sửa application runtime, migration hoặc frontend. Runner kiểm thử tạm và log nằm
ở `/tmp/reqforge_imp01_pgverify.py`, `/tmp/reqforge-imp01-pgverify-state.json`,
`/tmp/reqforge-imp01-pg-{api,concurrency,integrity}.txt`. State không chứa mật khẩu.

Cleanup chỉ diễn ra trong test harness trên database vừa tạo, sau name/revision/schema/
explicit-confirmation guards và kiểm tra container/cluster identity. Container/database
IMP-01 vẫn được giữ; tmpfs là dữ liệu disposable, không dùng cho Manual E2E cần lưu lâu.
Không thay đổi production `reqforge:5432`, các container/volumes cũ, Manual 55432 hoặc
Manual 55433. Không commit, push hoặc deploy.
