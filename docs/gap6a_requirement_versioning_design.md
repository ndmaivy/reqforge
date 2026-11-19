# Gap 6A — Requirement Version History: audit và thiết kế

Ngày: **10/11/2026**. Trạng thái: **ĐỀ XUẤT — CHƯA ĐƯỢC TRIỂN KHAI**.

Phạm vi: đọc source trong worktree hiện tại, gồm các thay đổi Gap 2 chưa commit.
Chỉ tạo tài liệu này. Không đọc dữ liệu PostgreSQL, chạy ứng dụng, tests, migration
hay AI provider. Các test bên dưới là test đã tìm thấy trong source hoặc kế hoạch
kiểm thử tương lai; không phải kết quả chạy lại trong Gap 6A.

## 1. Kết luận và phương án tối thiểu

Hiện `requirements` là trạng thái hiện tại của một Requirement. PATCH ghi đè bản
ghi đó; không có bảng hoặc API lịch sử từng lần sửa. Các snapshot ở Generation,
Validation, Review và Baseline chỉ lưu được những thời điểm riêng, không đủ để
khẳng định toàn bộ lịch sử edit.

Đề xuất:

1. Giữ `requirements` làm bản làm việc hiện tại; thêm **một bảng
   `requirement_versions` chứa full snapshot bất biến**.
2. Mỗi lần lưu có thay đổi thực sự trong các trường được theo dõi tạo một version.
   Không tạo version cho Approve/Reject/Reopen/Archive, validation, xem/copy gợi ý.
3. Version đầu tiên của Requirement mới được ghi cùng transaction tạo Requirement;
   các lần edit ghi version cùng transaction PATCH, dưới khóa Requirement đã có.
4. Gắn version vào **snapshot mới** của Validation/Review/Baseline; không sửa các
   snapshot lịch sử. Tận dụng JSON hiện có trước khi thêm FK/cột vào ba cơ chế này.
5. Giữ thuật toán CURRENT/OUTDATED của AUD-001: fingerprint nội dung thực sự được
   validate và quy tắc Reopen. Version ID dùng để chỉ ra chính xác nội dung đã đọc,
   không tự thay thế fingerprint hoặc tự thay đổi điều kiện Approve.
6. Requirement cũ chưa có version vẫn đọc được. Bắt đầu ghi nhận bằng
   `LEGACY_CAPTURE` tại một transaction ghi hợp lệ về sau; không dựng phiên bản
   quá khứ, không gán tác giả/thời điểm chỉnh sửa suy đoán.

Đây là append-only snapshot history, không phải event sourcing, branching, hệ thống
Git cho Requirement hoặc lịch sử phiên bản của Feedback/User Need. Không thay Gap 2.

## 2. Audit implementation hiện tại

### 2.1. Requirement và các thao tác ghi

| Thành phần đã xác minh | Code | Hành vi hiện tại và giới hạn |
| --- | --- | --- |
| Model `Requirement`, bảng `requirements` | [requirement.py:30](../backend/app/db/models/requirement.py#L30) | Lưu title, description, type, status, generated_by, source_type/reference, additional_context, source_analysis_run_id, confidence, reviewer/note/time, timestamps. Không có version number, tác giả mỗi edit hay old/new content. |
| Schema Create/Update | [schemas.py:29](../backend/app/modules/requirements/schemas.py#L29) | Create có `need_ids`; Update chỉ sửa title/description/type/source_type/source_reference/additional_context. PATCH chưa có API sửa source Need links. |
| Create thủ công | [service.py:47](../backend/app/modules/requirements/service.py#L47) | Qua `create_candidate()`, `generated_by=HUMAN`, confidence null; status tạo thực tế là NEEDS_REVIEW, dù model có default DRAFT. Commit tại `create()`. |
| Tạo Candidate chung | [service.py:65](../backend/app/modules/requirements/service.py#L65) | Tạo Requirement, flush ID, thêm `NeedRequirementLink`. Không commit tại helper; AI dispatcher có thể bao toàn bộ bằng transaction lớn hơn. |
| PATCH | [service.py:161](../backend/app/modules/requirements/service.py#L161) | EDITOR trở lên; khóa row, reload; chỉ DRAFT/NEEDS_REVIEW. Gán field trực tiếp, cập nhật `updated_at`, commit. Không lưu nội dung trước edit hay user đã edit. PATCH không đổi cũng chưa có version/no-op contract. |
| Approve | [service.py:228](../backend/app/modules/requirements/service.py#L228) | Khóa/reload Requirement; kiểm tra validation CURRENT và acknowledgment issue HIGH; `_transition()` chỉ chấp nhận NEEDS_REVIEW. Status + ReviewDecisionEvent commit cùng transaction. |
| Reject | [service.py:260](../backend/app/modules/requirements/service.py#L260) | Khóa/reload; chấp nhận NEEDS_REVIEW, không bắt buộc đã validate; snapshot NOT_RUN/OUTDATED/CURRENT và run liên quan. |
| Reopen | [service.py:180](../backend/app/modules/requirements/service.py#L180) | Chỉ APPROVED → NEEDS_REVIEW; lấy validation provenance của lần Approve trước; ghi REOPENED, không mất event cũ. **Không có REJECTED → Reopen**. |
| Archive | [service.py:281](../backend/app/modules/requirements/service.py#L281) | Chuyển ARCHIVED dưới row lock; không tạo ReviewDecisionEvent. Không tìm thấy route hard-delete Requirement trong router đã audit. |
| REST API | [router.py:43](../backend/app/modules/requirements/router.py#L43) | POST/GET list/detail, PATCH, approve/reject/reopen/archive, issues/evidence/review-decisions/revision-suggestion. Chưa có `/versions`. |

`source_analysis_run_id` và `generated_by` không được đổi tại PATCH: chúng là
provenance tạo ban đầu, không chứng minh người thực hiện lần sửa mới. `confidence`
cũng không được chấm lại khi edit. Không diễn giải confidence gốc là đánh giá của
AI về nội dung sau khi con người sửa.

### 2.2. Generation, Revision và Validation

| Luồng | Dữ liệu đã lưu | Những gì chưa lưu/không nên suy ra |
| --- | --- | --- |
| AI Generation | [dispatcher.py:275](../backend/app/modules/analysis/dispatcher.py#L275): source Needs đã CONFIRMED, feedback và context trong `AnalysisRun.input_snapshot.context`; output candidate requirements/confidence ở `output_json`; Requirement mang run tạo ra nó. | Một run có thể tạo nhiều Requirement. Output là nội dung AI đề xuất, không phải lịch sử mọi lần Save sau đó. Không có version record của mỗi artifact. |
| Single/bulk revision suggestion | [router.py:170](../backend/app/modules/requirements/router.py#L170): kiểm tra validation hiện hành và issue IDs, gọi AI, trả preview. [Requirements.tsx:267](../frontend/src/app/components/Requirements.tsx#L267): single suggestion cũng mở preview. | Endpoint này không tạo AnalysisRun revision riêng, không persist preview. Không có bằng chứng durable để phân biệt manual edit với việc copy/chỉnh lại một gợi ý. |
| Save revision | [Requirements.tsx:288](../frontend/src/app/components/Requirements.tsx#L288) gọi `onUpdate({description})`, cuối cùng là PATCH hiện tại. | Không tự resolve/approve. Selected issue IDs và nguồn gợi ý không được gửi như provenance trong PATCH hiện tại. Không tự gắn một Validation run làm Generation run. |
| Enqueue Validation | [analysis/service.py:222](../backend/app/modules/analysis/service.py#L222) | Input ban đầu chứa requirement_id, prompt version, retrieval config; **không đóng băng nội dung lúc enqueue**. |
| Context thực sự validate | [dispatcher.py:323](../backend/app/modules/analysis/dispatcher.py#L323), [409](../backend/app/modules/analysis/dispatcher.py#L409) | Worker đọc Requirement khi thực thi, lưu `context.requirement` gồm id/title/description/type/status; lưu `requirement_content_fingerprint`, `validation_context_captured_at`, Needs, hai tập evidence và context khác. Không có Requirement version ID. |
| Publish Validation | [dispatcher.py:474](../backend/app/modules/analysis/dispatcher.py#L474) | Khóa Requirement lúc publish; evidence, issue reconciliation, run output/completion commit dưới lease fencing. `_reconcile_issues()` có thể cập nhật cùng một issue row; issue row không phải lịch sử đầy đủ từng run. Lịch sử kết quả phải đọc `AnalysisRun.output_json`. |

Các snapshot run được stage và commit với artifact bằng AUD-004
([dispatcher.py:100](../backend/app/modules/analysis/dispatcher.py#L100)). Không có
cam kết lưu đầy đủ response của mọi attempt đã fail/rollback. Không suy ra snapshot
run COMPLETED đại diện cho tất cả các attempt gọi provider.

### 2.3. Currency, review concurrency và evidence snapshot

- [validation_snapshot.py:13](../backend/app/modules/requirements/validation_snapshot.py#L13):
  fingerprint `requirement_content_v1` chỉ gồm **title, description, type**;
  SHA-256 của JSON canonical, không dùng `updated_at`, không chuẩn hóa ngữ nghĩa.
- [validation_snapshot.py:33](../backend/app/modules/requirements/validation_snapshot.py#L33):
  run phải COMPLETED, đúng type/project/Requirement, context đủ; fingerprint lưu
  phải hợp lệ nếu có. Legacy context đầy đủ có thể xác minh mà không cần sửa run;
  thiếu dữ liệu thì không CURRENT. Reopen đòi context capture sau lần reopen mới nhất.
- [repository.py:108](../backend/app/modules/requirements/repository.py#L108):
  latest COMPLETED chọn theo `completed_at DESC, id DESC` trong project, rồi kiểm
  tra requirement_id. Không chọn “run bất kỳ có hash giống” để né latest stale run.
- [repository.py:37](../backend/app/modules/requirements/repository.py#L37):
  `FOR UPDATE` + `populate_existing=True` để reload sau khi chờ writer khác.
  [repository.py:128](../backend/app/modules/requirements/repository.py#L128) là
  publication lock dùng sau provider call, không giữ lock này trong lúc gọi AI.
- Evidence hiển thị lấy đúng run và content/status snapshot, không thay bằng live
  Feedback: [router.py:107](../backend/app/modules/requirements/router.py#L107),
  [validation_snapshot.py:89](../backend/app/modules/requirements/validation_snapshot.py#L89).

Versioning phải bổ sung vào các điểm này, không bỏ lock, không đổi fingerprint,
không đánh dấu CURRENT theo version number đơn thuần, không cập nhật evidence cũ.

### 2.4. Review Decision History (Gap 5)

[ReviewDecisionEvent](../backend/app/db/models/review_decision_event.py#L27) chứa
subject/project, decision, previous/new status, reviewer/time, confidence snapshot,
Generation/proposal source run, Validation run/status và proposal JSON.

[snapshot_requirement():28](../backend/app/modules/review_decisions/service.py#L28)
ghi id/title/description/type/status/generated_by/source_type/source_reference/
confidence/source_analysis_run_id. **Không có additional_context, Need link snapshot,
version ID, hoặc tất cả các edit trung gian**. Event được ghi tại quyết định, không
phải mỗi lần edit. `record()` chỉ `session.add()`, để service chuyển trạng thái commit.

Migration [0011](../backend/alembic/versions/20261107_0011_review_decision_integrity.py)
thêm trigger chống UPDATE/DELETE event và FK RESTRICT cho project/reviewer/source
run/validation run. Không có bảo đảm bất biến tuyệt đối trước TRUNCATE, DDL hoặc
DB owner/superuser. Không sửa các event đã tồn tại để gắn version suy đoán.

### 2.5. Project Baseline

- [RequirementBaseline](../backend/app/db/models/requirement_baseline.py): version
  theo project, name/notes/created_by/time, `snapshot` JSON; unique(project_id, version).
- [ReportService.create_baseline():60](../backend/app/modules/reports/service.py#L60)
  serialize `ProjectReport` hiện tại, yêu cầu ít nhất một APPROVED Requirement.
- Đây là **snapshot báo cáo cấp Project**, không phải full database snapshot:
  [ProjectReport/ApprovedRequirement](../backend/app/modules/reports/schemas.py#L79)
  gồm tập Requirement đã duyệt, các tổng hợp/Need/traceability/issues theo report
  schema. Supporting Feedback chủ yếu được tham chiếu bằng IDs/count; không tự
  kết luận mọi content của mọi Feedback đã được đóng băng đầy đủ.
- Detail/CSV/DOCX dùng `baseline.snapshot`
  ([service.py:85–166](../backend/app/modules/reports/service.py#L85)); không truy
  lại live Requirement để thay nội dung baseline. Chưa có per-Requirement version ID.
- Không tìm thấy API sửa snapshot Baseline; model không có trigger append-only tương
  đương ReviewDecisionEvent trong các migration đã đọc. “Project edit không đổi
  snapshot” không đồng nghĩa bất biến tuyệt đối ở DB.
- `next_baseline_version()` hiện dùng MAX + 1
  ([repository.py:87](../backend/app/modules/reports/repository.py#L87)). Không sao
  chép cách cấp số này sang Requirement Versions nếu thiếu parent row lock; không
  mở rộng sửa concurrency Baseline trong Gap 6A.

### 2.6. Dữ liệu có thể mất khi edit

Đã xác minh từ đường ghi: một edit chưa từng được validate/review/capture baseline
có thể bị edit tiếp ghi đè mà không còn snapshot cũ ở các cơ chế trên. Không có
actor/time/diff của từng edit. `updated_at` chỉ cho biết thời điểm update cuối;
không phân biệt thay nội dung với lifecycle metadata.

Snapshot rời rạc có thể giữ một số nội dung cũ, nhưng không đủ để xác định đầy đủ
thứ tự edit, tác giả, version number, hoặc nội dung chưa từng được snapshot.
**Không xác minh dữ liệu thực tế bị mất**, vì audit không truy cập database.

## 3. Bốn cơ chế độc lập

| Cơ chế | Đơn vị | Khi ghi | Không thay thế cho |
| --- | --- | --- | --- |
| Requirement Version History | Một bản nội dung Requirement đã lưu | Create/edit thực sự; hoặc anchor legacy minh bạch | Review, validation hay baseline |
| Review Decision History | Một quyết định Human | Approve/Reject/Reopen thành công | Edit history; Reopen không phải Reject/version nội dung |
| Project Baseline | Một snapshot ProjectReport, chủ yếu tập Requirement đã duyệt | User chủ động tạo baseline | Mỗi lần edit một Requirement hoặc backup toàn DB |
| Validation History | Một run kiểm tra một nội dung và context/evidence cụ thể | Validation chạy và persist kết quả | Nội dung version, hay bằng chứng rằng Human đã xem kết quả |

Một version có thể có nhiều Validation runs và nhiều review events; một baseline
có nhiều Requirements/versions; một Generation run có nhiều Requirement V1.
Không ép các quan hệ thành one-to-one. Một Requirement V2 chưa được approve không
thể được gọi là “version đã duyệt” chỉ vì V1 từng được approve.

## 4. Phạm vi snapshot và quy tắc tạo version

### 4.1. Nhóm trường

**Nhóm A — normative content, cũng là input AUD-001:** title, description, type.

**Nhóm B — metadata biên tập cần bảo toàn:** source_type, source_reference,
additional_context. Thay đổi nhóm B cũng tạo version tài liệu để không mất audit,
nhưng **không tự invalidate validation**, vì validator hiện không nhận chúng như
Requirement content. UI nói rõ “Thay đổi thông tin nguồn/ngữ cảnh”.

**Traceability snapshot:** `source_need_ids` sắp xếp ổn định, lấy từ các links tại
thời điểm capture. API hiện chưa sửa links; nếu về sau thêm chức năng này, phải
quyết định version policy trước. Không tái dựng danh sách Need của version cũ từ links live.

**Provenance snapshot:** generated_by, confidence gốc nullable, source_analysis_run_id
gốc. Các trường này được giữ để audit, không tự đổi thành tác giả/confidence của edit.

**Không tạo version:** status, reviewed_by/at, review_note, acknowledgment flags,
created_at/updated_at, validation state/issues, evidence mới ở Need, tên reviewer,
queue state, selection/filter UI. Lifecycle ở Review History, không ở content hash.

### 4.2. Thời điểm

| Hành động | Version |
| --- | --- |
| Create thủ công thành công | V1, HUMAN; commit cùng Requirement/links |
| AI Generation publish thành công | V1, AI; người yêu cầu và Generation run riêng; cùng fenced transaction |
| Lưu thay đổi nhóm A/B | Vn+1 chứa **nội dung sau Save**; version cũ giữ nguyên |
| PATCH không có thay đổi sau validation/trim hiện hành | Không thêm version; không tạo diff giả |
| Mở editor, hủy, copy suggestion, tạo preview AI | Không |
| BA lưu gợi ý AI, có/không chỉnh thêm | HUMAN Save; không gán một revision AnalysisRun chưa tồn tại |
| Approve/Reject/Reopen/Archive | Không tăng version nội dung; chỉ dùng version đang có cho provenance |
| Validation/revalidation | Không tạo content version |
| Lần ghi hợp lệ đầu tiên của legacy chưa có history | Có thể thêm một LEGACY_CAPTURE anchor; xem mục 8 |

Không thêm restore, branching, auto-apply hay tự Approve. Nếu tương lai có restore,
đó phải là một Save mới thành Vn+1, không UPDATE/xóa version cũ.

## 5. Database schema dự kiến

### 5.1. `requirement_versions`

Đề xuất **full snapshot JSONB**, không chỉ delta. Dùng JSON variant cho SQLite tests
theo convention hiện có. Snapshot đủ để đọc một version mà không replay cả chain.

| Trường | Kiểu dự kiến | Quy tắc |
| --- | --- | --- |
| id | UUID PK | Server tạo |
| project_id | UUID NOT NULL | Scope và FK project RESTRICT |
| requirement_id | UUID NOT NULL | Requirement gốc; không tạo Requirement ID mới cho mỗi version |
| version_number | INTEGER NOT NULL | >= 1; unique(requirement_id, version_number) |
| snapshot_schema_version | VARCHAR NOT NULL | `requirement_version_snapshot_v1` |
| content_snapshot | JSONB NOT NULL | Full nội dung A/B, source_need_ids và provenance snapshot |
| content_hash | VARCHAR(64) NOT NULL | SHA-256 canonical của nhóm A/B và sorted source_need_ids |
| validation_fingerprint | VARCHAR(64) NOT NULL | Giá trị của `content_fingerprint()` hiện có cho nhóm A |
| validation_fingerprint_version | VARCHAR NOT NULL | `requirement_content_v1`, không tự đổi thuật toán |
| change_kind | VARCHAR + CHECK | MANUAL_CREATE / AI_GENERATION / HUMAN_EDIT / LEGACY_CAPTURE |
| actor_type | VARCHAR + CHECK | HUMAN / AI / SYSTEM |
| actor_user_id | UUID NULL | User thực hiện Human Save; NULL cho AI/SYSTEM; FK users RESTRICT |
| initiated_by_user_id | UUID NULL | Người yêu cầu AI hoặc thao tác gây capture legacy; không gọi là AI author/reviewer |
| change_analysis_run_id | UUID NULL | Run tạo thay đổi; AI Generation V1 có run, Human edit hiện tại NULL |
| proposal_source_analysis_run_id | UUID NULL | Run nguồn tạo Requirement ban đầu nếu có; giữ nghĩa field gốc |
| changed_fields | JSONB NOT NULL | Danh sách tên field khác bản trước, không phải HTML/diff AI |
| change_note | TEXT NULL | Ghi chú user, optional; không phải ReviewDecisionEvent.review_note |
| recorded_at | TIMESTAMPTZ NOT NULL | Thời điểm ghi nhận version, không backdate thành thời điểm edit giả |

Snapshot lưu confidence Decimal dưới dạng string hoặc null theo snapshot Gap 5;
không tự gán confidence, không làm tròn thành nhãn High/Low trong persistence.
Không đưa status vào `content_hash`; full snapshot của version cũng không dùng status
như một lifecycle state có thể thay đổi về sau.

Hai hash có chủ đích khác nhau: hash version tài liệu bao phủ A/B/Need IDs; hash
validation chỉ bao phủ ba trường AI thực sự đọc. Canonicalizer của version phải
được version hóa; giữ nguyên text đã được service validate, enum `.value`, keys
sort, Need IDs sort/deduplicate. Không strip dấu tiếng Việt, không casefold hay coi
hai câu tương tự ngữ nghĩa là cùng một version. Không gộp null và chuỗi rỗng tùy ý.

### 5.2. Constraints, indexes và tính toàn vẹn

- Unique `(requirement_id, version_number)`; index queue/history dùng cùng leading
  requirement_id để truy vấn số version lớn nhất và list DESC.
- Scope FK dự kiến `(requirement_id, project_id)` → `requirements(id, project_id)`
  với ON DELETE RESTRICT. Cần thêm unique key tương ứng trên requirements; đây là
  index/constraint bổ sung, không UPDATE dữ liệu lịch sử. Không dựa chỉ vào UUID
  để cho phép version project A gắn Requirement project B.
- FK run/user/project mới dùng RESTRICT để không xóa/sửa provenance ngầm. Service
  kiểm tra các run liên quan cùng project, đúng loại nếu khai báo AI Generation;
  source run không được lấy từ latest Validation. Trường hợp legacy provenance
  bất nhất phải báo rõ/được xem xét, không tự sửa entity hoặc bịa run nguồn.
- CHECK enum string, version >= 1, snapshot là object, changed_fields là array,
  hash có độ dài hợp lệ; actor HUMAN cần actor_user_id; AI_GENERATION cần AI actor
  và change run. LEGACY_CAPTURE là SYSTEM, không gán AI/Human author quá khứ.
- Không FK trực tiếp source_need_ids JSON tới Need: đây là snapshot danh tính lịch
  sử; không cascade khi live links đổi. Truy cập live Need vẫn kiểm tra project.
- PostgreSQL BEFORE UPDATE/DELETE trigger chống sửa/xóa version; ORM guard cho
  unit tests. Không có API mutate version. Đây là **đề xuất**, chưa có trigger/model.
- Trigger này không chặn TRUNCATE/DDL/superuser. Runtime role nên không được
  TRUNCATE/ALTER/disable trigger; cần phê duyệt/hardening riêng, không tuyên bố
  immutable tuyệt đối. Không dùng fixtures cleanup trên Manual TEST.

### 5.3. Không thêm current-version pointer ở bước đầu

Head = version có `version_number` lớn nhất của Requirement, cấp số dưới parent row
lock. Không cần thêm pointer/counter mutable hoặc FK vòng trên `requirements`.
API batch lấy head bằng grouped query, không thêm N+1 per list row.

Invariant: khi đã có history, head snapshot phải phản ánh live tracked fields sau
mọi transaction nội dung thành công. Nếu phát hiện khác nhau do SQL ngoài ứng dụng
hoặc binary cũ, báo inconsistency; không tự ghi một version sửa lịch sử để che lỗi.
Version trigger bảo vệ history, **không chứng minh mọi direct SQL UPDATE live row
đều đã được version hóa**. Cần một write gateway trong service và rollout nhất quán.

Chọn phương án này thay vì nhét mọi edit vào ReviewDecisionEvent hoặc Baseline:
hai cơ chế đó có nghĩa nghiệp vụ khác, không có event tại mọi Save. Delta-only
storage tiết kiệm chỗ nhưng làm replay/legacy/schema evolution phức tạp hơn mức cần.

## 6. Validation gắn version, giữ CURRENT/OUTDATED

### 6.1. Run mới

Thêm vào `AnalysisRun.input_snapshot` **của run mới khi worker capture context**:

```json
{
  "requirement_version": {
    "id": "<version UUID>",
    "version_number": 2,
    "content_hash": "<version content hash>",
    "binding": "EXACT_SNAPSHOT"
  }
}
```

Đây là metadata do backend tạo, không nhận từ LLM hoặc tin một version ID tùy ý từ
frontend. Giữ nguyên `context.requirement`, fingerprint và capture time đang có.
Không cần thay prompt/output schema chỉ để AI biết version number.

Requirement/live head phải được đọc từ **một snapshot SQL nhất quán**, ví dụ một
SELECT join/subquery lấy Requirement và head version cùng statement. Đọc DTO mới
hoặc populate_existing; không kết hợp Requirement cũ trong identity map với head
vừa đọc. Khi có version, dùng nội dung version bất biến để dựng ba trường input
AI và kiểm tra khớp live row trong cùng snapshot. Không đọc version/live bằng hai
SELECT không khóa dưới READ COMMITTED rồi mặc định chúng cùng thời điểm.

Không thêm commit artifact trước AI call hoặc giữ parent row lock trong network
I/O. Khi publish, dùng lock AUD-001 hiện có; run/evidence/issues giữ metadata version
đã được capture, không đổi sang head mới. Lease mất → rollback toàn bộ publication.

Nội dung được capture lúc worker chạy, **không phải lúc enqueue**. Nếu edit sau
enqueue nhưng trước capture, run có thể kiểm tra bản mới theo contract hiện tại;
edit sau capture tạo version mới và fingerprint khác → kết quả cũ OUTDATED.
Một retry chưa commit có thể đọc context mới; metadata cuối phải phản ánh input
của attempt được publish, không tuyên bố mọi provider attempt đều đã được lưu.

### 6.2. Currency và các tình huống quan trọng

Giữ `validation_is_current()` làm source of truth:

- Cùng title/description/type, chỉ Approve/metadata/reviewer đổi → không tự OUTDATED.
- Một trong ba trường khác nội dung đã validate → OUTDATED, dù run kết thúc sau edit.
- Reopen → cần capture mới sau latest REOPENED, dù nội dung/hash chưa đổi.
- Run mới có version metadata phải xác minh version thuộc đúng Requirement/project
  và fingerprint trong version khớp context. Metadata lỗi không được fallback thành
  “legacy hợp lệ”.
- Legacy run có complete context vẫn áp dụng fallback AUD-001. Thiếu context/fingerprint
  có thể kiểm chứng → OUTDATED; không suy version ID từ thời gian hoặc live content.
- Version chỉ đổi nhóm B có thể dùng validation cùng nội dung A. UI ghi “Kiểm tra
  trên V1; nội dung kiểm tra tương đương V2”, không nói AI đã thực sự đọc V2.

**A → B → A:** V1, V2, V3 là ba lần Save, dù V3 và V1 cùng hash nội dung. Theo AUD-001,
run trên V1 có thể vẫn CURRENT đối với V3 nếu đó là latest COMPLETED được chọn,
không có Reopen barrier và mọi guard khác đạt. Link audit vẫn trỏ V1, không bị sửa
thành V3. Đề xuất giữ hành vi này để không âm thầm thay business rule.

Nếu muốn bắt revalidate sau **mọi** version ID mới, kể cả metadata-only hoặc quay
về nội dung cũ, đó là thay đổi policy riêng cần duyệt, không mặc định trong Gap 6B.
Phiên bản chính xác đã được validate và khả năng áp dụng kết quả cho nội dung hiện
tại là hai thông tin khác nhau.

### 6.3. Legacy chưa có anchor khi validate

Không tạo LEGACY_CAPTURE trong một transaction phụ trước AI rồi commit riêng:
sẽ phá ranh giới publication/fencing hoặc kéo dài row lock trong network I/O.
Với legacy chưa có version, run mới vẫn lưu complete context/fingerprint và binding
`UNVERSIONED_AT_CAPTURE`, version id/number null. Sau khi có history, **không sửa
run đó để giả rằng nó từng được bind với V1**.

Không đổi independent retrieval, hai evidence origins, allowlist, scoring, prompt,
snapshot hoặc quan hệ issue/evidence của Gap 1. Version detail lấy kết quả một run
từ `output_json`, không dùng issue rows đã reconcile để giả làm kết quả lịch sử.

## 7. Review, confidence và Baseline provenance

### 7.1. Review events mới

`proposal_snapshot` của event mới thêm object `requirement_version` gồm id/number/
content_hash. Nội dung snapshot hiện có, Generation source run, validation run/status
và confidence snapshot giữ nguyên nghĩa. Không cần UPDATE các event cũ hoặc đổi
trigger append-only đã áp dụng.

- Approve: row lock/reload → kiểm tra validation current và expected content token
  nếu client gửi → snapshot head version → status/event/version anchor nếu cần
  cùng transaction. Validation reference là run backend dùng cho guard, không chứng
  minh reviewer thực sự mở/xem nó.
- Reject: snapshot head version đang từ chối; Validation liên quan có thể NOT_RUN,
  OUTDATED hoặc CURRENT. Không ép validate trước Reject.
- Reopen: không tăng content version; event chỉ ra version đang mở lại. Bảo toàn
  validation reference/status từ **Approve trước đó** như Gap 5B.2; không thay bằng
  run mới nhất tại lúc reopen. UI phân biệt provenance đã duyệt trước với currency
  của review cycle sau Reopen.
- Events cũ không có version binding vẫn hiển thị snapshot cũ, với nhãn “Chưa lưu
  liên kết phiên bản”; không dùng hash/time để cập nhật/bịa link exact.

Human Save sau AI suggestion vẫn HUMAN. `change_analysis_run_id=null` hiện là đúng,
vì endpoint revision không tạo run riêng. Nếu sau này cần chứng minh AI assistance,
cần persist suggestion/provenance đúng kiến trúc trước; không lấy Validation run
hoặc Generation run cũ làm bằng chứng AI đã viết edit này.

Confidence giữ riêng: version có thể chụp giá trị nguồn tạo ban đầu, nhưng UI phải
nói “Độ tin cậy AI của đề xuất gốc”, không gọi là confidence của bản Human đã sửa.
Không tự thêm confidence mới, thay confidence event cũ, hoặc đưa version hash vào score.

### 7.2. Thống kê Gap 5

[statistics_service.py:91–120](../backend/app/modules/review_decisions/statistics_service.py#L91)
hiện dùng `(subject_type, subject_id)` làm proposal identity. Không đổi mẫu số,
event-level, Reopen hay all-time scope chỉ vì thêm bảng versions. Phiên bản nội
dung không mặc nhiên là một đề xuất AI độc lập mới. Thống kê theo version là một
contract/đợt thiết kế riêng, phải xử lý Human edits và legacy binding thiếu rõ ràng.

### 7.3. Baseline mới và cũ

Baseline mới có thể thêm `requirement_version_id/number` nullable vào từng
`ApprovedRequirement` trong **snapshot report mới**, cùng nội dung report đang có.
Baseline cũ deserialize bằng default null; xuất DOCX/CSV vẫn từ snapshot đã lưu,
không lookup version/live rồi thay nội dung. Không retro-fit version vào baseline cũ.

Đọc Requirement nội dung + head version để tạo report phải nhất quán; không gắn
V2 vào text V1 do hai query READ COMMITTED khác thời điểm. Không cam kết biến
`ProjectReport` thành transaction-consistent snapshot của toàn DB trong Gap 6.
Tính nhất quán toàn Project và race cấp số Baseline là công việc riêng.

## 8. Migration strategy và Requirement cũ

1. Khi được duyệt, kiểm tra source head thực tế và tạo migration mới kế thừa head.
   Source audit hiện có `20261109_0012`; tên dự kiến dạng
   `YYYYMMDD_0013_requirement_versions.py`, **chưa tạo hoặc dành trước revision**.
2. Migration chỉ thêm bảng/index/constraints/trigger (và unique parent key cần cho
   composite FK). Không sửa migrations 0009–0012. Không có INSERT/UPDATE backfill
   Requirement versions, Review events, AnalysisRun hoặc Baseline lịch sử.
3. Không tự thêm current-version pointer hoặc typed version FK vào các bảng cũ ở
   bước tối thiểu. JSON references mới được backend kiểm chứng; giới hạn: không có
   FK DB cho ID nằm trong JSON. Nếu cần enforce DB-level reference, thiết kế bảng
   binding riêng ở bước sau; không UPDATE event đã bị bảo vệ để thêm FK suy đoán.
4. Không đoán số version của dữ liệu cũ. GET lịch sử trả `data=[]`, meta total=0 và
   `history_status=NOT_RECORDED`/head null; không ghi database khi GET.
5. Lần **content edit thực sự** đầu tiên của legacy: dưới row lock, capture trạng
   thái trước edit thành V1 `LEGACY_CAPTURE`, rồi lưu nội dung sau thành V2 HUMAN_EDIT
   trong cùng transaction. Actor của V1=SYSTEM, recorded_at=hiện tại, author quá khứ
   chưa biết; initiated_by có thể là user thực hiện thao tác. Rollback → cả hai mất.
6. Lần Review thành công đầu tiên có thể tạo một V1 LEGACY_CAPTURE cùng transaction
   để event mới có exact content anchor. Đây là lần bắt đầu ghi nhận, **không phải
   một edit do Approve/Reject/Reopen**. Thao tác không hợp lệ/rollback không để lại
   anchor. No-op PATCH, GET, export hoặc validation không tự tạo anchor.
7. V1 legacy được mô tả “Bản đầu tiên được ghi nhận”, không “Bản gốc lúc tạo”. Có thể
   lưu `Requirement.created_at` như metadata gốc quan sát được, nhưng không dùng nó
   làm ngày tạo nội dung V1 hoặc gán người đang review là tác giả cũ.
8. Deploy sau khi dừng mọi old backend/worker writers. Binary cũ ghi content mà
   không append version sẽ phá invariant. Không có rolling mixed writers nếu chưa
   thêm compatibility gate. Chỉ kiểm thử migration trên disposable PostgreSQL riêng
   được xác minh; không dùng Manual Gap 2, Manual Gap 5 hoặc production để cleanup.
9. Downgrade xóa bảng versions sẽ mất lịch sử. Đề xuất migration tương lai từ chối
   downgrade khi bảng có dữ liệu; export/backup và quyết định operator riêng trước
   mọi phương án phá hủy. Không coi downgrade tự động là rollback an toàn.

## 9. API và UI dự kiến

### 9.1. Read APIs

Theo convention `DataResponse/ListResponse`, dưới
`/api/v1/projects/{project_id}/requirements/{requirement_id}`:

| Endpoint đề xuất | Nội dung |
| --- | --- |
| GET `/versions?page=1&page_size=20` | Summaries: id, number, recorded_at, actor/source, changed_fields, note, provenance; newest version_number DESC; page_size <= 100 |
| GET `/versions/{version_number}` | Full immutable snapshot, hashes, actor, run references; version number chỉ có nghĩa trong Requirement đang scope |
| GET `/versions/compare?from_version=1&to_version=3` | Hai snapshot IDs/numbers, changed_fields, old/new values; read-only, chỉ cùng Requirement |

Khai báo static `/versions/compare` trước dynamic path hoặc dùng typed numeric
parameter để không bị route shadowing. Không có POST/PATCH/DELETE version endpoint.
Create/PATCH hiện tại là write gateway. Response Requirement mới có optional
`current_version_id`, `current_version_number`, `version_history_status`; field null
cho legacy. Chưa triển khai các DTO này.

VIEWER được đọc; writer kế thừa EDITOR/OWNER và archived-project guard. Kiểm tra
membership, requirement.project_id, version.requirement_id/project_id; route UUID
và version number không thay cho authorization. Không fallback sang entity cùng
UUID/version ở project khác. Không lộ author email/tên nếu API không được phép trả.

### 9.2. Optimistic precondition cho editor đang giữ bản cũ

Row lock bảo đảm thứ tự/atomicity nhưng không chứng minh người Save/Approve đã đọc
nội dung mới nhất. Đề xuất frontend mới gửi **If-Match** content token, ví dụ
`"req-<id>-v3"`; legacy chưa có version dùng token riêng `"req-<id>-unversioned"`.
Kiểm tra token sau parent lock và reload; mismatch → 412, không Save/event/version,
UI cho tải lại và so sánh draft với bản mới. Áp dụng nhất quán cho PATCH và review
actions từ client mới; lifecycle guards vẫn bắt buộc.

Để giữ API cũ, giai đoạn đầu header optional; request cũ thiếu header vẫn được
serial hóa và mọi edit đều được lưu, nhưng **không tuyên bố ngăn stale-client lost
update cho client cũ**. Bắt buộc header/428 là một breaking contract cần duyệt
và triển khai đồng bộ client/tests. Không bắt buộc If-Match trong 6A.

### 9.3. Diff và UI

- Thêm section/tab “Lịch sử phiên bản” trong Requirement Detail, giữ Review History
  riêng. List Vn, ngày giờ locale, actor, nhóm field đổi, note; mở read-only detail.
- Compare chọn hai version, Before/After từng field. Text diff word/line nhẹ có thể
  dùng thuật toán deterministic, version hóa nếu lưu kết quả. **Không cần persist
  diff operations**: full snapshot là nguồn; `changed_fields` chỉ hỗ trợ scan.
- Không dùng LLM để tính diff, không gọi khác chữ là đổi nghĩa. Giữ nguyên dấu,
  whitespace và Unicode trong source snapshots; escape text, không render HTML thô.
  Diff lớn có thể fallback Before/After có nhãn, không cắt mất snapshot âm thầm.
- “Version mới nhất” khác “Version đã được approve”. Chỉ gắn review badge bằng
  event binding thật; không suy lịch sử status từ live status. Validation hiển thị
  run/phiên bản đã kiểm tra và applicability CURRENT/OUTDATED riêng.
- Version actor HUMAN vẫn có thể nằm trong Requirement ban đầu generated_by=AI.
  Source confidence null → N/A; không tạo score giả khi historical metadata thiếu.
- Reuse routing detail, ví dụ `?tab=versions&from=1&to=2`; parse positive integers,
  hỗ trợ refresh/Back/Forward. Guard login hiện chỉ bảo toàn safe pathname; không
  nới query tùy ý để giữ compare. Nếu muốn giữ tab qua login, whitelist riêng.
- Loading/empty/error/retry/pagination; empty legacy: “Chưa có lịch sử phiên bản
  được ghi nhận”, không khẳng định Requirement chưa từng sửa.
- So sánh/read version không có nút sửa snapshot, auto-apply hoặc tự approve.
  Live source Need/Feedback links nếu có phải ghi rõ đang mở dữ liệu hiện tại;
  evidence quá khứ đọc từ đúng Validation snapshot, không từ links live.

## 10. Transaction, concurrency và worker safety

### Human Save

```text
Authorize Project → lock Requirement FOR UPDATE + reload
 → read head under that lock → check lifecycle + optional If-Match
 → validate/normalize patch → compare tracked fields
 → [legacy: capture pre-edit anchor if real change]
 → update live Requirement + append next immutable snapshot
 → commit ONCE
```

Helper append version không commit. Dùng parent Requirement lock làm điểm serialize;
MAX(number)+1 chỉ thực hiện dưới lock, UNIQUE là lớp bảo vệ sau. Không dùng chỉ MAX
không khóa, số frontend gửi, hoặc timestamp để cấp version. Unique conflict phải
rollback và reload/report lỗi phù hợp, không tự ghi đè/renumber bản đã commit.

### Generation

Giữ lock/order/input reservation của AUD-002, không thêm đường Generate từ Need đã
có Requirement. Sau provider response, tạo Requirement/links/V1 cùng session;
`create_candidate()` nhận actor/requester context từ caller thực tế, không tự đoán
từ source run mới nhất. Dispatcher fence COMPLETED rồi commit cùng transaction;
mất lease/exception → không có Requirement/V1/link mồ côi. Không commit version
trung gian. Không cam kết exactly-once provider call sau crash.

### Review và Validation

Giữ khóa AUD-003: Requirement trước khi kiểm tra status/validation và snapshot event.
Không thêm lock UserNeed/Project ngược chiều chỉ để đọc snapshot source IDs. Creation
giữ thứ tự Need locks đang có; version append trên Requirement mới không cần tạo
thứ tự khóa toàn project mới. Các FK checks có row locks nên phải kiểm chứng thực
tế với worker fencing/heartbeat trên PostgreSQL, không chỉ dựa vào SQLite.

Validation capture chỉ đọc nhất quán; publication mới khóa Requirement. Không
đổi run binding sang head sau khi chờ lock. Review event đã commit luôn giữ version
và validation run đã snapshot. Request thứ hai sau khi đợi lock phải kiểm tra lại
status/optional If-Match. Rollback một transaction phải rollback tất cả version,
status, event và artifacts do transaction đó tạo.

## 11. Test plan bắt buộc trước khi duyệt triển khai hoàn tất

### Unit và API (stub/mock, không provider thật)

| ID | Trường hợp / expected |
| --- | --- |
| V01 | Manual create → V1 HUMAN, đúng user, confidence null, không tạo review event |
| V02 | Generation → V1 AI, đúng requester/Generation run; nhiều Requirement cùng run có history riêng |
| V03 | Edit từng nhóm A/B → snapshot trước giữ nguyên, after đúng, number tăng, actor đúng |
| V04 | Payload không đổi/trim tương đương hiện hành → không tạo version; null/invalid text không ghi gì |
| V05 | Approve/Reject/Reopen/Archive/Validate/suggestion preview → không tăng version nội dung |
| V06 | Human save suggestion → HUMAN; source Generation/confidence gốc không bị đổi thành revision confidence |
| V07 | Confidence null/Decimal, tiếng Việt/Unicode/newlines, optional metadata được snapshot chính xác |
| V08 | Legacy GET không ghi; edit đầu tạo anchor V1 + after V2; không bịa original actor/time |
| V09 | Legacy review đầu thành công có anchor + event binding; transition lỗi/rollback không để lại anchor |
| V10 | Version GET/list/compare scope đúng project/Requirement; Viewer đọc, writer quyền thiếu bị chặn |
| V11 | Pagination/order ổn định dù recorded_at trùng; version không tồn tại/compare chéo entity → lỗi |
| V12 | Không có mutation routes; ORM version UPDATE/DELETE bị chặn; live edit không đổi snapshot cũ |
| V13 | Validate V1 → approve metadata: CURRENT; edit nhóm A V2: OUTDATED; nhóm B: không tự invalid |
| V14 | Edit trong provider call: run bind đúng V1, publish sau đó không nhận V2 giả; Approve V2 bị chặn |
| V15 | Reopen không đổi nội dung: không tăng version nhưng OUTDATED; revalidate mới rồi approve, provenance đúng |
| V16 | A → B → A, cùng hash khác version: exact binding và content applicability phân biệt, policy hiện có giữ nguyên |
| V17 | Legacy complete context/no version binding dùng fallback; thiếu/malformed snapshot fail closed |
| V18 | Run binding sai project/id/hash → không CURRENT; retry context thuộc attempt thực sự publish |
| V19 | Evidence live edit/archive không đổi snapshot; run lịch sử không đọc current issue rows như kết quả cũ |
| V20 | Baseline cũ deserialize/export nguyên snapshot; baseline mới version/text nhất quán, không backfill |
| V21 | Review event cũ không đổi JSON/confidence/runs; event mới bind version thật; Reopen giữ approval provenance |
| V22 | Gap 5 statistics identity/counts/denominators không đổi khi entity có nhiều versions |
| V23 | Optional If-Match mismatch → 412 không ghi; header thiếu vẫn theo compatibility policy đã duyệt |
| V24 | Diff là read-only, escape text, long content fallback, hai snapshot không bị mutate trong quá trình compare |

### PostgreSQL integration/concurrency — chỉ sau khi được phép

- Hai editor độc lập cùng base version: client có If-Match chỉ một Save thành công;
  client cũ không có token vẫn serialize và không trùng version numbers. Không
  che giấu giới hạn stale-client behavior của client cũ.
- Edit ↔ Approve, Approve ↔ Reject, Reopen ↔ Edit/Approve; đúng event/version
  binding sau lock, không lost update do stale ORM state, không deadlock.
- Hai lần legacy capture cạnh tranh: chỉ một anchor; số thứ tự và transaction đúng.
- Publisher chờ lock trong khi editor commit/rollback; binding giữ bản đã evaluate.
- Worker hết lease sau AI response: tentative V1/Requirement rollback; retry/restart
  không tạo thêm artifact/version ngoài một publication hợp lệ.
- Lỗi INSERT version, constraint, event commit: live row/status/event cũng rollback.
- Trigger UPDATE/DELETE, FK RESTRICT, project isolation, source run/user delete;
  kiểm tra SQLSTATE/constraint cụ thể, không chấp nhận mọi DBAPIError là PASS.
- Fixtures disposable riêng có allowlist/confirmation/schema/revision guard mới;
  **không** bổ sung Manual databases vào cleanup allowlist. TRUNCATE trong fixtures
  là privileged cleanup riêng, không được quảng bá là bảo đảm append-only runtime.
- Migration từ head thực tế và dữ liệu legacy mẫu: zero history backfill, typed
  JSONB đúng, constraints/indexes/trigger đúng; `alembic check` phân biệt drift cũ.
  Không tự sửa `uq_user_need_evidence_review` ngoài phạm vi.

Dùng sessions độc lập, Events/Queue và xác nhận blocking thực, không chỉ sleep.

### Frontend/manual E2E tương lai

Create → V1 → edit V2 → compare → validate → approve → reopen (vẫn V2) → edit V3
→ revalidate → approve → baseline. Kiểm tra cả hai history tách biệt, evidence
snapshot, null confidence, provenance, export baseline cũ, deep link/refresh,
pagination, permission, 412 giữ draft, loading/error/retry và VI/EN.

### Regression nguồn đã có cần giữ

Không chạy lại trong 6A. Các test files hiện tại có bằng chứng contract cần bảo toàn:

- `tests/unit/test_validation_snapshot.py`: exact fingerprint, legacy fallback,
  reopen barrier và SQL lock compilation.
- `tests/api/test_validation_correctness.py`: metadata approve CURRENT, edit trong
  validation, evidence snapshot, legacy, stale session và rollback.
- `tests/api/test_review_decision_history.py`: Reject riêng; Approve → Reopen →
  Approve, snapshots/provenance/authorization/pagination. Tên test có chữ Reject
  không có nghĩa nó cho phép REJECTED → Reopen.
- `tests/integration/test_validation_locking_postgres.py`,
  `test_review_transitions_postgres.py`, `test_worker_leases_postgres.py`:
  locking/publication/review/fencing cần mở rộng cho version artifacts.
- `tests/api/test_reports_baselines.py`, `test_review_decision_statistics.py`,
  `test_matching_pipeline.py`: baseline/history/statistics và Gap 2 không regression.
- Frontend `tests/appRouting.test.ts`, `reviewHistory.test.ts`, `confidence.test.ts`:
  reuse mock infrastructure, thêm version API/compare tests phù hợp.

## 12. Rủi ro, giới hạn và giảm thiểu

| Rủi ro | Giảm thiểu/giới hạn |
| --- | --- |
| Gán lại lịch sử cũ không có bằng chứng | Không backfill từ timestamp/hash hay các snapshot rời; LEGACY_CAPTURE minh bạch |
| Number tăng khi chỉ review, khiến hiểu nhầm nội dung đổi | Version trigger fields rõ; review events riêng; exception legacy anchor có nhãn |
| Hai query đọc live/head lệch nhau | Một consistent statement/capture DTO; run giữ binding gốc khi publish |
| Sửa metadata làm validation stale ngoài ý muốn | Tách full content hash và validation fingerprint ba trường |
| Version ID mới bị dùng để né fingerprint/reopen guards | Giữ AUD-001/AUD-003; version chỉ provenance, consistency guard bổ sung |
| Con người sửa nhưng UI gán tác giả AI hoặc giữ confidence như đã chấm bản mới | Actor Save HUMAN; provenance/confidence đề xuất gốc có nhãn, không tự chấm lại |
| Preview AI không có run persistent | Change run null; không invent revision provenance; thiết kế AI suggestion history riêng nếu cần |
| FK RESTRICT tăng ràng buộc xóa User/Project/Run | Hiện không có Requirement hard-delete API; Archive vẫn hoạt động; cần duyệt retention/deletion policy mới trước migration |
| JSON references không có FK native | Backend scope/identity/hash checks, table versions immutable; có thể thêm binding model ở bước được duyệt sau |
| Direct SQL/binary cũ bỏ qua append | Stop old writers, central service, runtime role hạn chế, consistency audit; không tự sửa history |
| Trigger bị vượt qua bằng TRUNCATE/DDL | Role hardening/operational controls riêng; không tuyên bố tuyệt đối |
| Full snapshots tăng storage, diff tốn CPU | Snapshot nhỏ so với evidence; paging/lazy detail, Before/After fallback, đo trước khi tối ưu/compress |
| Xóa version bằng downgrade | Refuse nonempty downgrade, backup/approval riêng, không tự rollback phá hủy |
| Lầm Baseline là toàn bộ DB/phiên bản của một Requirement | Giữ ProjectReport snapshot schema và label; exports không đọc live thay quá khứ |

## 13. File và migration dự kiến cho giai đoạn sau

**Không file nào dưới đây được sửa trong Gap 6A.** Đây là inventory cho kế hoạch
sau khi người dùng duyệt thiết kế, không phải danh sách implementation đã hoàn thành.

- Mới: `backend/app/db/models/requirement_version.py` và module
  `backend/app/modules/requirements/versions.py` (service/repository/snapshot helpers
  có thể tách nếu cần), tests unit/API/PostgreSQL cho versions.
- `backend/app/db/models/__init__.py`, `requirement.py` (unique parent key/quan hệ),
  migration mới sau head hiện hành; không sửa migrations đã áp dụng.
- `backend/app/modules/requirements/service.py`, `repository.py`, `schemas.py`,
  `router.py`, `validation_snapshot.py`: atomic Save/capture, response/read APIs,
  optional If-Match và kiểm tra version binding.
- `backend/app/modules/analysis/dispatcher.py`: Generation V1 và immutable Validation
  context/version binding. Không thay retrieval/prompt/threshold/provider.
- `backend/app/modules/review_decisions/service.py`: chỉ thêm metadata vào proposal
  snapshot của event mới; giữ model/history/API cũ khi có thể, không mutate event cũ.
- `backend/app/modules/reports/schemas.py`, `service.py`, `repository.py`: version
  metadata mới nullable trong report/baseline mới và consistent reads.
- `frontend/src/types/requirement.ts`, `services/requirements.ts`, `app/App.tsx`,
  `app/components/Requirements.tsx`; component VersionHistory/compare mới,
  translation VI/EN và tests. Giữ routing/breadcrumb/ReviewHistory hiện tại.
- `docs/SYSTEM_DESIGN.md`, `docs/diagrams/database.dbml` cập nhật khi cấu trúc được
  triển khai; không sửa trong bước chỉ tạo tài liệu thiết kế này.

## 14. Quyết định cần review trước Gap 6B

| Quyết định | Khuyến nghị |
| --- | --- |
| Phạm vi trường tạo version | A + B để không mất thay đổi additional_context/source metadata; chỉ A tác động AUD-001 fingerprint |
| Tạo version đầu cho legacy | Lazy LEGACY_CAPTURE tại edit/review transaction hợp lệ; không backfill, không ghi từ GET/Validate |
| Lưu full snapshots hay deltas | Full JSONB snapshots + changed_fields; diff tính read-only khi xem |
| Head pointer | Chưa thêm pointer; MAX under Requirement lock + UNIQUE, batch head query cho API |
| Binding với run/event/baseline | Thêm JSON metadata cho bản ghi mới, null/unknown cho cũ; chấp nhận chưa có native FK cho JSON refs |
| V3 giống nội dung V1 | Giữ AUD-001 content applicability; exact evaluated version vẫn là V1. Không bắt revalidate chỉ vì ID khác |
| Optimistic concurrency contract | If-Match cho frontend mới, optional compatibility giai đoạn đầu; bắt buộc/428 cần duyệt riêng |
| Retention/deletion | FK RESTRICT và immutable version rows; Archive giữ nguyên; quyền TRUNCATE/DDL hardening riêng |
| AI-assisted Save attribution | HUMAN Save; chưa có revision run thì null, không gán provenance giả |
| Statistics theo version | Chưa đổi Gap 5 proposal identity/mẫu số; cần đặc tả thống kê riêng nếu muốn mở rộng |

Tiêu chí sẵn sàng triển khai: các lựa chọn trên được duyệt; migration chỉ additive;
legacy không bị rewrite; tests chứng minh version/status/event/worker publication
atomic và PostgreSQL concurrency đúng; không đổi CURRENT/OUTDATED, evidence hoặc
review lifecycle ngoài những điều đã được chấp thuận rõ ràng.

**Dừng ở Gap 6A. Chưa bắt đầu Gap 6B, chưa tạo migration hoặc kết nối database.**
