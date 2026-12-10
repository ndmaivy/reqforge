# Phase 2 — Hướng dẫn chỉnh sửa Requirement sau Validation

Ngày xác minh: 2026-12-09. Chỉ triển khai hướng dẫn và đọc lịch sử; không thay đổi
Approval Gate, Matching, Hybrid Retrieval, fingerprint hoặc snapshot đã lưu.

## Những vấn đề xác nhận từ source

- Analysis chuyển Issue sang UI bằng fallback `suggestion ?? evidence`: đoạn có vấn đề
  có thể xuất hiện như một gợi ý, dù AI không đưa ra gợi ý nào.
- Các trường problematic text/reason/suggested change/suggested requirement đã tồn tại;
  không cần thêm cột hoặc gọi AI khác để dựng hướng dẫn.
- Nút Review ở nhóm Unsupported của Coverage chưa có điều hướng/thao tác.
- Analysis chưa nối đầy đủ Requirement/Issue/AnalysisRun đến màn hình sửa.
- Đã có AnalysisRun input/output snapshots và API detail/list, nhưng chưa có lịch sử
  Validation theo Requirement, với bộ lọc ở database trước pagination.
- UI completion state cục bộ có thể che trạng thái OUTDATED trả về sau chạy; giờ badge
  dựa vào Requirement từ backend, không suy luận CURRENT từ một GET AnalysisRun.
- Mock frontend từng làm GET AnalysisRun xóa `validation_outdated`; đã sửa mock để GET
  không tạo hiệu ứng ghi giả, giúp regression phản ánh đúng hành vi ứng dụng.

## Thay đổi

### Hướng dẫn và điều hướng

Hiển thị đoạn có vấn đề, lý do, severity, hướng sửa thực sự được lưu và bước tiếp theo.
Nếu thiếu suggestion/suggested change/suggested requirement, hiển thị rõ chưa có gợi ý.
Nội dung AI đề xuất vẫn là tham khảo, chưa được xác nhận/lưu. Không tự đóng Issue,
Reopen, sửa nội dung, chạy Validation hoặc Approve khi mở hướng dẫn.

Analysis mở cùng Project qua
`/projects/{project_id}/requirements/{requirement_id}?validation_issue={uuid}&validation_run={uuid}`.
Requirement Detail mở đúng Issue hiện tại khi binding run phù hợp; run cũ được xem qua
snapshot lịch sử. Finding chỉ gắn User Need không được biến thành link Requirement giả.
Unsupported Review là link đến Requirement để BA xem xét, không phải một quyết định BA.

Banner trong Detail hướng dẫn BA sửa → lưu → Validation lại → xem Issue. Giữ nguyên
captured ETag, HTTP 412/428 và bản nháp; không lấy token mới để tự ghi đè. CURRENT/OUTDATED
đọc từ backend. Approve/Reopen vẫn theo lifecycle cũ, không tăng content version nếu chỉ
thay đổi metadata. HIGH OPEN vẫn cần acknowledgement và lý do; outdated không có override.

### Lịch sử từ snapshot

API bổ sung query `requirement_id` vào GET AnalysisRun list (không đổi envelope/DTO).
Xem [contract](phase2_validation_guidance_contract.md). Lọc Project, type, subject trước
count/limit/offset; fallback JSON chỉ khi subject FK null. Sắp xếp
`created_at DESC, id DESC`, kể cả các bản ghi trùng timestamp.

UI phân trang 10 lần/trang, đọc chi tiết từ GET AnalysisRun có sẵn. Hiển thị version/time/
model/nội dung input/Issue output; có thể giữ một lần rồi chọn lần khác để đối chiếu.
Run trong URL hỗ trợ refresh và Back/Forward. Kiểm tra type, Project và subject trước
khi render detail. Không dùng Issue hiện tại để tái dựng lịch sử. Legacy thiếu nội dung,
version hoặc output được ghi rõ thiếu; FAILED/PENDING không bị coi như kết quả sạch.

## File thuộc thay đổi Phase 2

| Nhóm | File |
|---|---|
| Backend read-only filter | `backend/app/modules/analysis/{repository,service,router}.py` |
| API client, adapter | `frontend/src/services/analysis.ts`, `frontend/src/app/App.tsx`, `frontend/src/app/data/mockData.ts` |
| UI | `frontend/src/app/components/{Analysis,Requirements,ValidationIssueGuidance,RequirementValidationHistory}.tsx` |
| Snapshot/route helpers | `frontend/src/utils/validationHistory.ts` |
| Backend tests | `backend/tests/api/test_validation_history.py`, `backend/tests/unit/test_validation_history_query.py`, `backend/tests/unit/test_phase2_validation_fixture.py` |
| Frontend tests | `frontend/tests/appRouting.test.ts` (11 trường hợp Phase 2 mới, sửa mock GET) |
| Chuẩn bị PG guard | `backend/tests/postgres_safety.py`, `backend/tests/integration/test_validation_locking_postgres.py` — thêm đúng tên API disposable riêng, chưa chạy PostgreSQL |
| Manual runner | `backend/manual_e2e/phase2_validation.py` |
| Tài liệu | tài liệu này, contract, Manual checklist và mục Phase 2 trong `SYSTEM_DESIGN.md` |

Repository đã có nhiều thay đổi chưa commit từ các task trước. Bảng này chỉ mô tả phần
Phase 2; không phải toàn bộ `git status`. Không có migration mới trong task này.

## Kết quả thực tế

| Kiểm tra | PASS | FAIL | SKIP | Ghi chú |
|---|---:|---:|---:|---|
| Backend liên quan, SQLite/stub | 84 | 0 | 0 | API history/correctness/remaining gaps/versions/workflow + unit query/fixture |
| Frontend toàn suite | 268 | 0 | 0 | Bao gồm ETag, routing, Gap 2, source evidence, Validation/Review regressions |
| Typecheck | PASS | — | — | `npm run typecheck` |
| Production build | PASS | — | — | Chỉ build; không deploy |
| Ruff | PASS | — | — | `app tests alembic manual_e2e/phase2_validation.py` |
| Diff whitespace | PASS | — | — | `git diff --check` |
| PostgreSQL runtime | — | — | BLOCKED | TEST server 55453/container `reqforge-sources-20261208-pgtest` đang dừng |
| Browser Manual E2E | — | — | Chưa chạy | Người dùng tự thực hiện checklist |

Không chạy toàn bộ backend suite/coverage trong lượt cuối: số 84 là nhóm liên quan,
không phải tuyên bố toàn backend PASS. PostgreSQL dialect query compilation là unit
test offline, không thay thế integration/concurrency trên PostgreSQL thật.

Logs/JUnit: `/private/tmp/reqforge-phase2-validation-20261209/`:
`backend-final.log`, `backend-final.xml`, `frontend-final.log`, `typecheck-final.log`,
`build-final.log`. Backend 84 tests có một deprecation warning của Starlette/httpx,
không có test failure. Assertion lịch sử đã dùng tie-break UUID khi SQLite timestamp
cùng giây, không giả định thứ tự thực thi tương đương thứ tự thời gian phân giải cao.

Lệnh backend đã chạy (từ `backend/`, Python env riêng):

```sh
env -u TEST_DATABASE_URL -u REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL \
  DATABASE_URL=sqlite+pysqlite:///:memory: LLM_PROVIDER=stub \
  /private/tmp/reqforge-sources-20261208-venv/bin/python -m pytest \
  tests/api/test_validation_history.py tests/api/test_validation_correctness.py \
  tests/api/test_remaining_gaps.py tests/api/test_requirement_versions.py \
  tests/api/test_analysis_workflow.py tests/unit/test_validation_history_query.py \
  tests/unit/test_phase2_validation_fixture.py --tb=short -q
```

## Môi trường và giới hạn

Môi trường Manual **mới, SQLite** tại frontend 5184/backend 18010 đã được kiểm tra
health/readiness/CORS/API binding. Không phải môi trường PostgreSQL và không có revision
Alembic giả: schema mới tạo từ ORM hiện hành. Không seed tài khoản/Project/Requirement.
Xem [hướng dẫn từng bài](phase2_validation_guidance_manual_e2e.md).

Fixture Validation kế thừa StubAIClient, có nhãn controlled TEST rõ ràng, không đo chất
lượng LLM thật. Nội dung sửa mẫu chỉ minh họa UI, không phải tiêu chí nghiệp vụ đã được
xác nhận. Legacy không đủ snapshot không thể tái dựng đáng tin; không backfill.

Không restart/migrate/ghi database Manual Source 5183/18009 hoặc demo 5180/5181; không
truy cập production. TEST PostgreSQL đang dừng được giữ nguyên. Không gọi provider thật,
commit, push hoặc deploy. Vite cũ dùng chung source có thể HMR frontend; điều đó không
đồng nghĩa Browser E2E đã PASS hoặc service cũ đã được restart.

## Sửa fixture Guidance v2 — giữ nguyên ý định GỬI thông báo

Fixture v1 đã gợi ý sai chức năng từ gửi thông báo thành xem danh sách. V2 vẫn kích hoạt
bằng `[PHASE2:GUIDANCE]`, đánh dấu `nhanh chóng` là phần có vấn đề, nêu thiếu tiêu chí
thời gian gửi và điều kiện kích hoạt. Gợi ý yêu cầu BA đối chiếu nguồn để xác nhận sự kiện,
người nhận, thời gian tối đa. Nội dung mẫu giữ GỬI với `[sự kiện kích hoạt]`,
`[đối tượng nhận]`, `[X giây theo nguồn]`, không tự bịa số liệu.

Không còn coi lưu mẫu là hoàn thành chỉnh sửa: còn placeholder vẫn có Issue khi chạy
lại. Với GUIDANCE ngoài tình huống `nhanh chóng`/placeholder, chỉ dùng lại kiểm tra độ dài
của Stub, có nhãn fallback TEST rõ ràng; không khẳng định đã xác minh nguồn/ngữ nghĩa.
Model được đổi thành `phase2-validation-controlled-fixture-v2`, confidence vẫn null.
Không sửa kết quả/snapshot v1 đã lưu.

Xác nhận UI trước đó lặp proposal/suggestion/suggested change trong phần mở rộng.
Nay nội dung chỉ ở khối hướng dẫn; phần mở rộng giữ confidence/copy/các thao tác BA.
Issue fixture có nhãn TEST rõ ràng; modal bản nháp nhắc lưu không tự đóng Issue,
Validate hoặc Approve. ETag và Approval Gate không thay đổi.

Các file của lượt sửa v2:

- `backend/manual_e2e/phase2_validation.py`
- `backend/tests/unit/test_phase2_validation_fixture.py`
- `backend/tests/api/test_validation_history.py`
- `frontend/src/app/components/ValidationIssueGuidance.tsx`
- `frontend/src/app/components/Requirements.tsx`
- `frontend/tests/appRouting.test.ts`
- Hai tài liệu implementation/Manual Phase 2 này.

Kiểm thử v2: backend liên quan **90 PASS / 0 FAIL / 0 SKIP**, frontend toàn suite
**271 PASS / 0 FAIL / 0 SKIP**. Bao gồm bảo toàn chức năng gửi/placeholder/không số liệu
giả, không đánh dấu hết Issue khi còn placeholder, snapshot cũ bất biến, chỉ PATCH khi
BA lưu, cancel không ghi, không tự resolve/Validate/Approve, không lặp proposal và các
regression 412/428/Approval Gate. Log/JUnit prefix `fixture-v2-*` trong thư mục log nêu
trên. Không chạy PostgreSQL hoặc gọi AI thật trong lượt sửa fixture/UI này.

Backend đang chạy 18010 không có auto-reload nên cần restart riêng để nạp fixture v2;
**chưa tự restart**. Frontend 5184 dùng Vite HMR/refresh, không cần restart. Không tạo
migration, không truy cập/ghi database Manual hay thay đổi dịch vụ của môi trường khác.
Manual Browser E2E vẫn chưa xác minh.

## Phân biệt Issue hiện tại và Issue lịch sử trong Requirement Detail

Lỗi UI được xác nhận: trước đây `validationIssues.map` hiển thị chung Issue từ mọi
AnalysisRun, chỉ làm mờ Issue đã đóng; summary cũng cộng cả Issue cũ. Vì vậy đề xuất v1
đã RESOLVED vẫn có thể bị hiểu là đang có hiệu lực cạnh Issue v2 CURRENT.

Thay đổi chỉ ở frontend:

- Issue có `source_analysis_run_id` khớp `latestValidationRunId` được đưa vào nhóm mới
  nhất, ưu tiên OPEN trước các Issue đã đóng. Nếu nội dung OUTDATED thì nhãn nhóm/card
  cũng OUTDATED, không tuyên bố CURRENT.
- Issue khác run hoặc thiếu provenance được giữ trong nhóm lịch sử/chưa xác minh nguồn,
  mặc định thu gọn. Mỗi card có ID/link AnalysisRun hoặc nhãn không có nguồn, trạng thái
  hiện lưu và hướng dẫn chỉ dùng để truy vết. Không cho Apply/Resolve/Dismiss/checkbox
  từ nhóm lịch sử; không tự sửa trạng thái cũ.
- Summary/badge phần kết quả mới nhất không cộng Issue từ run cũ. Trường hợp latest run
  null không được dùng null-equality để tự nhận Issue legacy là CURRENT.
- Deep link Issue cũ mở và focus đúng nhóm lịch sử; người dùng vẫn thu gọn lại được.
  Link AnalysisRun mở snapshot trong Validation History. Card Issue là trạng thái live
  hiện lưu, không giả làm snapshot bất biến của lần chạy; snapshot vẫn đọc riêng từ run.
- Không thay đổi backend, API, schema, snapshot hay Approval Gate; biểu thức kiểm tra
  HIGH OPEN/acknowledgement và handlers Approve được giữ nguyên.

File: `Requirements.tsx`, `ValidationIssueGuidance.tsx`, `RequirementValidationHistory.tsx`,
`frontend/tests/appRouting.test.ts` và hai tài liệu Phase 2. Frontend có **277 PASS, 0 FAIL,
0 SKIP** (6 regression mới: mixed v1/v2, historical OPEN không có thao tác ghi, null
provenance, OUTDATED, deep link và Viewer/empty current). Typecheck/build/diff check PASS.
Không chạy backend/PostgreSQL tests vì không thay đổi backend. Log prefix
`issue-groups-*` trong thư mục log Phase 2. Không truy cập database Manual hoặc restart
dịch vụ trong lượt sửa UI này; frontend Vite nhận source qua HMR/refresh.

## Pre-Manual E2E hardening — 2026-12-10

Chỉ hai bug có regression tái hiện được được sửa trong lượt này:

1. **Fixture v2 thiếu phân loại evidence.** Với Project có Feedback được independent
   retrieval chọn, nhánh controlled fixture trả Issue nhưng không trả
   `evidence_assessments`. Dispatcher đúng thiết kế từ chối với
   `AI must classify every grouping and validation evidence feedback id`; run FAILED.
   Test API mới tái hiện FAILED trước sửa. Fixture giờ giữ nguyên assessments của
   StubAIClient cho grouping + independent candidate IDs, khử trùng theo cơ chế sẵn có.
   Không tự đánh dấu SUPPORTS/CONTRADICTS: relation IRRELEVANT kèm rationale stub không
   đánh giá semantic evidence. Prefix, nội dung gợi ý gửi thông báo, placeholders,
   confidence null và model nhãn v2 không thay đổi. Ba unit cases kiểm tra các prefix,
   đủ ID đúng một lần và input context không bị sửa; API test chứng minh pipeline thật
   với SQLite/stub hoàn tất mà không tạo quyết định BA.
2. **Analysis hiển thị trống khi suggestion chỉ có whitespace.** Adapter cũ dùng `??`,
   nên chuỗi trắng là truthy và che thông báo thiếu gợi ý. Test frontend mới tái hiện
   thiếu thông báo trước sửa. Adapter chỉ trim bản sao để hiển thị và dùng chuỗi rỗng
   khi không có nội dung; không sửa DTO gốc/snapshot hoặc dựng suggestion mới. Kiểm tra
   thêm điều hướng sang Detail và không có request ghi từ thao tác xem.

File thay đổi trong lượt hardening:

- `backend/manual_e2e/phase2_validation.py` — giữ assessments của Stub, không sửa service
  Validation hoặc điều kiện Approval Gate.
- `backend/tests/api/test_validation_history.py` — regression Project có evidence.
- `backend/tests/unit/test_phase2_validation_fixture.py` — ba prefix/candidate allowlist.
- `frontend/src/app/App.tsx` — normalize suggestion để hiển thị.
- `frontend/tests/appRouting.test.ts` — whitespace + điều hướng chỉ đọc.
- Hai tài liệu Phase 2 implementation và Manual checklist này.

Đối chiếu phạm vi yêu cầu với automated coverage:

| Mục | Bằng chứng tests hiện có hoặc bổ sung |
|---|---|
| 1–2: current/old Issue | `Validation Detail prioritizes...`, `Older OPEN issues...`, `Missing issue/run provenance...`, `OUTDATED latest-run issues...` |
| 3: history/binding | `Phase2 history reads saved run issues...`, `Historical issue deep links...`, API `test_history_keeps_first_snapshot_after_edit_revalidate_and_approval` |
| 4–5: HIGH + missing suggestion | Unit `test_notification_guidance_preserves_sending_intent...`; frontend guidance/missing/whitespace cases |
| 6–7: Review/navigation | `Phase2 Unsupported Review...`, `Phase2 Analysis links preserve Project/Requirement/Issue/run...`; API project isolation/viewer checks |
| 8: explicit BA draft/save | `Phase2 apply sending suggestion...`, cancel test, `AI suggestion preview keeps its draft...`; API `test_sending_fixture_save_is_only_content_edit...` |
| 9: OUTDATED after edit | `test_edit_while_validation_is_running_never_accepts_old_content`, frontend `content edit marks validation outdated...` |
| 10: new run/history | API history/fingerprint/Review snapshot tests; frontend snapshot before/after comparison |
| 11: 412/428 | Frontend 412/latest-read-only/428/missing-token/revision-draft tests; API version precondition tests |
| 12: Approval Gate | `tests/api/test_remaining_gaps.py`, validation correctness/history tests, frontend HIGH acknowledgement/note and outdated tests |

Các assertion đo workflow và UI với mock/stub, không đo chất lượng LLM thật.
CURRENT là currency của nội dung; không đồng nghĩa hết HIGH Issue hoặc được Approve.
Không kiểm chứng PostgreSQL row locking bằng SQLite.

Log của lượt này: `/private/tmp/reqforge-phase2-pre-manual-20261210/`. Các log
`fixture-evidence-before.log` và `whitespace-before.log` là regression cố ý chạy trước
sửa để chứng minh hai bug, không cộng vào tổng suite cuối. Lượt sandbox ban đầu bị
chặn `/bin/ps` của parser isolation nên đã dừng; lượt full trước sửa cũng dừng để nạp
mã cuối/test mới. Không tính các lượt chưa hoàn tất là full-suite PASS.

Không tạo/migrate/seed/ghi database Manual, không gọi API Manual để Validate, không
restart 18010/5184 hay dịch vụ demo khác, không gọi LLM thật. Fixture chạy trong process
18010 đã nạp mã cũ cần restart riêng sau khi người dùng cho phép để nhận bugfix evidence;
model nhãn vẫn v2 nên chỉ nhìn tên model không phân biệt bản patch này. Frontend nhận
bản sửa hiển thị qua HMR/refresh. Không cần migration. Browser E2E chưa xác minh.

### Kết quả hoàn chỉnh của lượt hardening

| Kiểm tra mã cuối | PASS | FAIL | SKIP/BLOCKED |
|---|---:|---:|---|
| Full backend suite, SQLite/stub | 750 | 0 | 86 SKIP, tất cả yêu cầu PostgreSQL |
| Full frontend suite | 278 | 0 | 0 |
| Coverage backend line + branch | 91,65% | — | Đạt ngưỡng 90%; line riêng 93,71%, branch riêng 82,10% |
| Ruff toàn app/tests/alembic + runner Phase 2 | PASS | — | — |
| Typecheck | PASS | — | — |
| Production build | PASS | — | Không deploy |
| `git diff --check` | PASS | — | — |
| PostgreSQL runtime/integrity/concurrency | — | — | BLOCKED: Docker daemon/socket không hoạt động |
| Browser Manual E2E | — | — | Chưa thực hiện |

Backend có 836 cases tổng cộng (750 chạy PASS + 86 SKIP), thời gian 368,32 giây. Không
cộng thêm nhóm 17 tests fixture chạy chẩn đoán vì chúng đã có trong full suite. Tương
tự không cộng frontend baseline 277 với full frontend cuối 278. JUnit xác nhận zero
failure/error; mọi skip message là yêu cầu guarded disposable PostgreSQL.

Artifact cuối trong `/private/tmp/reqforge-phase2-pre-manual-20261210/`:
`backend-final.xml`, `backend-final.log`, `coverage.json`, `frontend-final.log`,
`typecheck-final.log`, `build-final.log`, `verification.json`.

Lệnh backend từ thư mục `backend/`:

```sh
env -u TEST_DATABASE_URL -u REVIEW_DECISION_INTEGRITY_TEST_DATABASE_URL \
  DATABASE_URL=sqlite+pysqlite:///:memory: LLM_PROVIDER=stub \
  CONTRADICTION_LLM_ENABLED=false CONTRADICTION_ALLOW_EXTERNAL=false \
  COVERAGE_FILE=/private/tmp/reqforge-phase2-pre-manual-20261210/.coverage \
  /private/tmp/reqforge-sources-20261208-venv/bin/python -m pytest tests \
  --cov=app --cov-branch --cov-fail-under=90 \
  --junitxml=/private/tmp/reqforge-phase2-pre-manual-20261210/backend-final.xml
```

Full run thực tế còn xuất coverage JSON và redirect log như artifacts nêu trên. Chạy
ngoài sandbox sau khi chứng minh parser isolation cần `/bin/ps`; không cần thay code
parser để né hạn chế công cụ. Database tests do `tmp_path` tạo mới, không dùng SQLite
Manual hoặc PostgreSQL. Không dùng automated cleanup trên database Manual.

Có 3 warning: Starlette/httpx deprecation; Pydantic `FeedbackNeedSummary` serialization
ở regression Import Undo; deprecated outdated acknowledgement được unit test kiểm tra
tương thích. Không có failure; cảnh báo Import Undo nằm ngoài Phase 2, chưa sửa mở rộng.

Các phần vẫn phải xác minh bằng trình duyệt: readability của guidance/provenance, focus
và cuộn khi deep link, mở/đóng lịch sử v1/v2, draft/suggestion modal, hai editor ở hai tab,
responsive và luồng BA thực tế. PostgreSQL locking/concurrency còn BLOCKED; không suy ra
PASS từ SQLite. Chất lượng phân tích của provider thật hoàn toàn chưa được đánh giá bởi
các fixture/stub này. Xem checklist Manual cập nhật; không đánh dấu bài nào Manual PASS.
