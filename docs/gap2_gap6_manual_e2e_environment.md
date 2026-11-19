# Gap 2 + Gap 6 — môi trường Manual E2E tích hợp

Chuẩn bị ngày **10/11/2026**. Môi trường đã provision, chưa seed dữ liệu, chưa chạy
backend/frontend server hoặc Browser E2E. Không dùng AI provider thật.

## 1. Kết quả đã xác minh

| Mục | Kết quả thực tế |
| --- | --- |
| Docker TEST | `reqforge-gap5a-pgtest`, `postgres:16-alpine`, running |
| PostgreSQL | 16.15; role `gap5a_test` đã xác thực bằng SQLAlchemy từ host |
| Bind / mounts | `127.0.0.1:55432 → 5432/tcp`; mounts rỗng |
| Quyền tạo DB | Role TEST đã có CREATEDB/SUPERUSER; không thay quyền hoặc mật khẩu |
| Alembic graph | `20261107_0011 → 20261109_0012 → 20261110_0013` |
| Migration trên automated TEST mới | 0011, tiếp 0012, tiếp 0013: PASS |
| PostgreSQL API regression | **140 PASS / 0 FAIL / 0 SKIP** |
| PostgreSQL concurrency/worker regression | **51 PASS / 0 FAIL / 0 SKIP** |
| PostgreSQL Gap 5 integrity | **3 PASS / 0 FAIL / 0 SKIP** |
| Offline tooling/fixture unit tests | **28 PASS** |
| Ruff `check .` / diff whitespace | PASS / PASS |
| Manual DB mới | `reqforge_gap2_gap6_manual_test`, revision `20261110_0013` |
| Manual schema | 20 bảng kể cả alembic_version; 19 bảng ứng dụng đều 0 dòng |
| Browser / provider thật | CHƯA CHẠY |

Các database đã tạo mới trong đúng container TEST, không xóa sau kiểm thử:

- `reqforge_gap6b_api_test`: disposable API/concurrency; chỉ DB này nhận opt-in
  `REQFORGE_ALLOW_TEST_DB_CLEANUP=YES_DISPOSABLE_API_TEST_DATABASE` trong subprocess
  test harness. Schema và alembic_version vẫn tồn tại sau tests.
- `reqforge_gap6b_integrity_test`: integrity riêng, tests rollback/savepoint,
  không sử dụng API cleanup harness.
- `reqforge_gap2_gap6_manual_test`: dữ liệu được giữ lại, KHÔNG cho cleanup/seed
  tự động. Chỉ được tạo sau khi cả ba nhóm PostgreSQL tests PASS.

Không kết nối production `reqforge:5432`, không đụng container/volume production,
Manual Gap 5 ở 55433 hoặc database Manual Gap 2 cũ. Không reset/drop database nào.
Container không có mounts: đừng xóa/recreate container nếu muốn giữ dữ liệu TEST;
backup TEST là công việc riêng, không tự thực hiện trong bước chuẩn bị này.

### Schema và giới hạn so sánh ORM

Đã xác minh JSONB, cột, unique constraints, CHECK constraints, indexes, FK/ON DELETE
của `feedback_matching_proposals` và `requirement_versions`. Bốn trigger được bật:

```text
trg_matching_proposal_immutable
trg_prevent_reviewed_user_need_delete
trg_requirement_versions_immutable
trg_review_decision_events_append_only
```

Kiểm thử thực tế có SQLSTATE/constraint checks, row locking độc lập, kiểm tra
blocking, rollback, lease/reclaim/fencing; không chỉ kiểm tra tên trigger.

**Không tuyên bố schema comparison / alembic check sạch.** Read-only Alembic
metadata comparison trả đúng hai khác biệt, không có khác biệt ngoài danh sách:

1. `add_constraint uq_user_need_evidence_review`: drift cũ giữa ORM và migration.
   Không sửa trong task này.
2. `remove_constraint ck_requirement_version_json`: migration 0013 có CHECK riêng
   cho PostgreSQL (`jsonb_typeof(content_snapshot)='object'` và
   `jsonb_typeof(changed_fields)='array'`); ORM metadata chưa khai báo CHECK đó.
   Constraint hiện có đúng biểu thức migration, tăng bảo vệ JSONB, không phải
   thiếu bảng hoặc lỗi apply migration. Không xóa constraint hay sửa model/migration.

Runner phân loại riêng hai khác biệt trên theo đúng table/name/operation/expression;
khác biệt không khớp bị chặn. Không chạy autogenerate hoặc tự đồng bộ schema.
Role TEST đang có đặc quyền; trigger chống UPDATE/DELETE không chống được mọi
TRUNCATE/DDL từ superuser. Không tuyên bố bất biến tuyệt đối ở database.

## 2. Runner mới và credentials

Dùng **`manual_e2e.integrated`**, pin cứng Manual DB mới/revision 0013. Giữ nguyên
runner `manual_e2e.database` và `manual_e2e.server` cũ cho Gap 2/revision 0012;
không bỏ guard hoặc dùng runner cũ trên schema mới.

Runner mới kiểm tra container trước, rồi SQLAlchemy tới maintenance DB `postgres`
ở TEST 55432 trước khi dùng DB đích. Chỉ nhận ba tên database đã nêu; không nhận
URL tùy ý, không đọc `.env` production, không tự nâng quyền/reset password. Các URL
trong cấu hình/log không chứa password. Password TEST chỉ giữ trong memory/env của
process con, không đưa vào source, command arguments, file hay command history.

Có hai cách xác thực:

- `--container-credential`: đọc riêng POSTGRES_PASSWORD từ container TEST đã xác minh
  vào memory. Đã xác thực thành công với mật khẩu cấu hình hiện tại. Không in giá trị.
- Bỏ flag: `getpass` yêu cầu nhập mật khẩu TEST riêng trong Terminal Mac, input ẩn.
  Không gửi mật khẩu qua chat. Không dùng mật khẩu production.

`prepare` là thao tác provision lần đầu, đã chạy xong. **Không chạy lại** để thử
reset/re-migrate: nếu database tồn tại, runner chỉ kiểm tra đọc và dừng, không ghi
đè. Không có CLI cleanup. `verify-manual`, `auth`, `inspect`, `audit-automated` là
các kiểm tra đọc; `serve` chạy ứng dụng chỉ trên Manual DB đã xác minh.

## 3. Terminal chính xác

### Terminal 1 — kiểm tra PostgreSQL TEST (đang chạy)

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
unset DATABASE_URL TEST_DATABASE_URL REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL REQFORGE_ALLOW_TEST_DB_CLEANUP
python3 -m manual_e2e.integrated inspect
python3 -m manual_e2e.integrated auth --container-credential
python3 -m manual_e2e.integrated verify-manual --container-credential
```

Kết quả phải có `database=reqforge_gap2_gap6_manual_test`, role `gap5a_test`,
revision `20261110_0013`, table_count 20 và bốn trigger. row_counts có thể tăng sau
khi bạn tự tạo dữ liệu; tool không xóa chúng.

Nếu cần nhập mật khẩu TEST thay vì lấy từ container, dùng lệnh sau thay lệnh verify:

```sh
python3 -m manual_e2e.integrated verify-manual
```

Nếu Docker/port/role/credentials/schema sai: DỪNG, không chuyển sang database khác.
Không dùng Docker Compose production hoặc khởi động lại container khác để thử.

### Terminal 2 — Backend TEST ở 18000

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
unset DATABASE_URL TEST_DATABASE_URL REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL REQFORGE_ALLOW_TEST_DB_CLEANUP
python3 -m manual_e2e.integrated serve --container-credential
```

Hoặc dùng `python3 -m manual_e2e.integrated serve` để nhập TEST password bằng getpass.

Trước khi worker chạy, runner xác minh actual database/schema/revision lần nữa.
Backend chỉ bind `127.0.0.1:18000`, dùng TEST CORS 5174, controlled fixture, không
seed/cleanup. JWT secret sinh ngẫu nhiên trong memory, không in ra; sau restart
backend cần đăng nhập lại nhưng tài khoản/dữ liệu vẫn nằm trong Manual DB.

Sau khi backend đã chạy, tại Terminal 1 xác minh **kết nối thật của ứng dụng**:

```sh
curl --fail --silent --show-error http://127.0.0.1:18000/manual-e2e/identity
curl --fail --silent --show-error http://127.0.0.1:18000/ready
```

Endpoint identity chỉ tồn tại trong runner TEST, dùng chính `app.state.session_factory`;
expected response:

```json
{
  "database": "reqforge_gap2_gap6_manual_test",
  "role": "gap5a_test",
  "revision": "20261110_0013",
  "fixture": "gap2-gap6-controlled-fixture-v1",
  "real_provider": false
}
```

Đây là giá trị mong đợi khi bạn khởi động; task chuẩn bị chưa chạy server/curl này.
`/ready` một mình không đủ chứng minh database identity.

### Terminal 3 — Frontend TEST ở 5174

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/frontend'
VITE_API_BASE_URL='http://127.0.0.1:18000' npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

- Đăng ký: `http://127.0.0.1:5174/register`.
- Đăng nhập: `http://127.0.0.1:5174/login`.
- Chưa có tài khoản seed. Tự đăng ký e.g. `gap26.owner@example.test`,
  `gap26.editor@example.test`, `gap26.viewer@example.test` với password riêng.
- Dùng browser profiles khác nhau, vào Settings/Members của Project để Owner thêm
  Editor/Viewer bằng chức năng thật. Không dùng token production.
- DevTools Network phải chỉ đến backend TEST `127.0.0.1:18000`.
- Port 18000/5174 chưa được khởi động trong task này; kiểm tra port trước khi chạy.

## 4. Dữ liệu Gap 2 — tạo bằng UI/API bình thường

Fixture kế thừa các kịch bản `gap2c-controlled-fixture-v1`, model run nay ghi
**`gap2-gap6-controlled-fixture-v1`**. Đây là phản hồi kịch bản cố định, không phải AI
semantic thật. Score/ranking/threshold/veto vẫn do backend thật tính; confidence
0.6/null là dữ liệu fixture được ghi provenance, không phải quan sát provider thật.

Với mỗi scenario, tạo một Project mới có **tên chính xác** ở bảng. Trước tiên thêm
Feedback `Đăng nhập Google.` rồi Analyze một lần để có Candidate title
`Đăng nhập Google.`, description `Người dùng cần đăng nhập Google.`. Sau đó thêm
Feedback thứ hai và Analyze riêng:

| Project name chính xác | Feedback thứ hai | Expected outcome |
| --- | --- | --- |
| `[GAP2C:MATCH]` | `Tôi muốn đăng nhập Google.` | MATCH, LLM fixture đồng ý, LINK_EXISTING/APPLIED |
| `[GAP2C:UNKNOWN]` | `Google` | UNKNOWN action, PENDING_REVIEW; confidence null |
| `[GAP2C:VETO]` | `Tôi muốn xóa liên kết Google.` | Different-action veto, PENDING_REVIEW, không link sai |
| `[GAP2C:DISAGREE]` | `Tôi muốn đăng nhập Google.` | Backend MATCH nhưng LLM không chọn ID, PENDING_REVIEW |
| `[GAP2C:NO_MATCH]` | `Xuất lịch sử uống thuốc.` | NO_MATCH và CREATE_NEW/APPLIED, Candidate mới |

Để tạo near-tie trong `[GAP2C:NEAR_TIE]`:

1. Bootstrap như trên.
2. Analyze `Cho phép đăng nhập Google.` → bất đồng/pending.
3. BA chọn CREATE_NEW với title/description login giống bản đầu và note rõ đây là
   deliberate duplicate TEST. Đây là thao tác BA được backend cho phép, không SQL
   insert hoặc tắt guard.
4. Analyze `Tôi muốn đăng nhập Google.` → hai candidate ngang điểm, near-tie/pending.

Pagination: `[GAP2C:PAGINATION]`, bootstrap, sau đó tạo 21 Feedback `Google` và
Analyze theo lô tối đa 10, chờ rate limit nếu có. Cần hơn 20 pending để sang trang 2.
Không giảm threshold hoặc tắt rate/eligibility guard để tạo demo.

## 5. Checklist Browser — Gap 2

- [ ] Analysis hoàn tất: matching_summary đúng persistence; ANALYZED vẫn có thể
  chờ BA resolve. Mở proposal từ kết quả analysis, sidebar và history.
- [ ] Độ khớp khác AI confidence; score/components object/action/goal/context/lexical,
  ranking, LLM ID, backend decision, algorithm/policy/thresholds và snapshots đúng.
- [ ] MATCH, UNKNOWN, veto, near-tie và LLM/backend disagreement đúng bảng.
- [ ] DISAGREE → LINK_EXISTING với note: đúng một link, không tự Confirm Need.
- [ ] VETO → thử link login Need nhận 409; refetch rồi CREATE_NEW title
  `Xóa liên kết tài khoản Google`, mô tả đúng Feedback. Candidate chưa Confirm.
- [ ] UNKNOWN → NO_NEED với note TEST xác nhận chưa đủ thông tin hình thành Need;
  không tạo Need/link và không nhầm NO_NEED với NO_MATCH.
- [ ] NO_MATCH mở dưới bộ lọc Applied/All vì đã tạo Candidate; không đợi nó trong
  Pending queue. Candidate được Human Confirm/Reject ở luồng riêng.
- [ ] Viewer chỉ đọc; kiểm tra write 403. Hai reviewer cùng resolve chỉ một bên
  thành công, bên kia nhận 409/refetch; không resolve lần hai.
- [ ] Queue/detail pagination, refresh, copied deep link, Back/Forward và đổi Project.
- [ ] Retry/network lỗi không tạo artifact trùng; matching resolve không tự tạo
  ReviewDecisionEvent của Need lifecycle.

## 6. Checklist Browser — Gap 6 và Gap 5

- [ ] Confirm Candidate ở `[GAP2C:MATCH]` → Generate Requirement → V1/AI và run
  Generation đúng. Stub generation bình thường trả nội dung mẫu tiếng Anh.
- [ ] Sửa title/description bằng editor thành V2, rồi V3; dùng mô tả >=8 từ để
  không gặp issue “too short” của stub khi kiểm tra currency.
- [ ] Xem từng full snapshot, actor ID/nguồn/time/changed_fields, source Need IDs.
  Confidence gốc và run gốc không biến thành đánh giá cho lần sửa của Human.
- [ ] So sánh V1/V3 bằng API: Before/After đúng, chỉ highlight trường đổi, Unicode
  và xuống dòng giữ nguyên. Không có sửa/xóa snapshot lịch sử.
- [ ] No-op Save không thêm version. Nhập lại nội dung V1 khi đang ở V3 tạo V4.
- [ ] Validate → Approve không tăng content version, Validation vẫn CURRENT.
- [ ] Reopen không tăng content version, cần Revalidate theo lifecycle; lịch sử
  Approve/Reopen/Approve và provenance cũ giữ nguyên.
- [ ] Edit sau Validation → OUTDATED; không Approve được. Edit khi AI đang chạy
  không được công bố CURRENT sai (concurrency này đã được automated test).
- [ ] Hai editor cùng mở base V3: bên 1 Save V4, bên 2 Save → 412; draft bên 2 giữ
  nguyên. Xem nội dung mới nhất chỉ đọc, không tự lấy token mới để ghi đè.
- [ ] Hủy editor, tải lại Requirement rồi mở lại mới lấy base/token mới. 428 thiếu
  token có thông báo riêng; dùng DevTools interception nếu muốn mô phỏng.
- [ ] Viewer xem history/compare nhưng không edit. Project khác không đọc được.
- [ ] Review History thể hiện binding version lúc quyết định, không gán theo head mới.
  Tạo Requirement thủ công để kiểm tra confidence null/N/A và V1 Human riêng.
- [ ] Tạo Baseline khi có Approved Requirement; edit sau đó rồi mở/export Baseline
  cũ: snapshot không đổi, không nhầm số Baseline với số content version.

**Legacy:** Manual DB mới chưa có dữ liệu trước migration nên không có authentic
legacy Requirement. Không xóa version hoặc bịa actor/time để giả lịch sử. Automated
PostgreSQL tests đã kiểm tra synthetic legacy capture và concurrent legacy edit.
Nếu muốn Browser E2E legacy, cần fixture lịch sử TEST riêng được duyệt (tạo ở schema
trước versioning rồi migrate trên DB mới), hoặc fixture synthetic có nhãn rõ; chưa
provision/seed trường hợp này trong task. Không tuyên bố legacy Browser PASS.

## 7. Gap 1 evidence và AUD-006 — controlled verification riêng

Tạo Project **`[GAP6:EVIDENCE]`**, theo đúng thứ tự:

1. Feedback A: `Tôi muốn đăng nhập bằng Google.` → Analyze → Confirm Need.
2. Generate Requirement: fixture tạo câu tiếng Việt, V1, synthetic confidence 0.6.
3. Tạo Feedback B (để NEW): `Tôi muốn đăng nhập bằng Google.`
4. Tạo Feedback C (để NEW): `Không cho phép đăng nhập bằng Google.`
5. Validate Requirement.

Fixture chỉ với đúng Project này: nội dung chính xác A/B → SUPPORTS, C → CONTRADICTS,
khác → IRRELEVANT. Một ID xuất hiện ở cả hai origin chỉ được assessment một lần;
backend vẫn tự retrieve, snapshot, guard IDs và persist hai origin khi phù hợp.
Fixture không thêm candidate, link hoặc thay Feedback status.

- [ ] Independent section hiển thị B/C theo relation, rank và raw retrieval score
  (không phải phần trăm phù hợp); B/C vẫn NEW, chưa được gắn vào Need.
- [ ] A có thể xuất hiện cả GROUPING_EVIDENCE và VALIDATION_EVIDENCE — hợp lệ.
- [ ] Sau Validate sửa/Archive B qua UI rồi tải lại result: evidence snapshot vẫn là
  nội dung/status lúc AI fixture được gọi, không bị live data thay thế âm thầm.
- [ ] Xem run input/output snapshot và validation_evidence_links qua API được cấp
  quyền nếu cần; không lấy empty UI làm bằng chứng rằng retrieval không chạy.

Đây chỉ chứng minh pipeline/UI bằng phản hồi có kiểm soát; không chứng minh semantic
quality, recall hoặc confidence calibration của AI thật. Với project khác, validator
stub mặc định đánh dấu evidence IRRELEVANT, section độc lập có thể rỗng đúng thiết kế.

## 8. Bằng chứng regression và file thay đổi

Log TEST (không có credentials):

```text
/tmp/reqforge-gap2-gap6-prepare.txt
/tmp/reqforge-gap2-gap6-api.txt (+ .xml)
/tmp/reqforge-gap2-gap6-concurrency.txt (+ .xml)
/tmp/reqforge-gap2-gap6-integrity.txt (+ .xml)
/tmp/reqforge-gap2-gap6-schema-audit.txt
/tmp/reqforge-gap2-gap6-manual-verified.txt
/tmp/reqforge-gap2-gap6-tooling-tests.txt
```

51 PostgreSQL concurrency tests: duplicate/reservations 4, matching 7, requirement
versioning 5, Human Review 19, validation locking 3, worker lease/recovery 13. Chúng
sử dụng session/process độc lập, đồng bộ Events/Queue và quan sát blocking, không gọi
AI provider thật. 140 API tests bao gồm Gap 1/2/5/6, Reports/Baseline và hardening.

Files thêm trong task:

```text
backend/manual_e2e/integrated.py
backend/manual_e2e/integrated_fixture.py
backend/manual_e2e/test_integrated.py
docs/gap2_gap6_manual_e2e_environment.md
```

Cập nhật liên kết trạng thái trong docs Gap 2/Gap 6C cũ. Không sửa runtime business
code, frontend hoặc migration; không đổi password/role. Không commit/push/deploy.

Offline kiểm tra tooling (không dùng pytest cleanup harness):

```sh
cd '/Users/ndmaivy/Documents/Mai Vy/KLTN/feedback-requirements/backend'
python3 -m unittest manual_e2e.test_fixture manual_e2e.test_integrated -q
ruff check .
```

Dừng ở trạng thái **Manual E2E environment ready; Browser E2E chưa chạy**.
