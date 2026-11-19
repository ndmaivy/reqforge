# CON-04 — Chính sách xử lý Feedback mâu thuẫn, phương án A

Ngày đối chiếu source: **2026-11-18**. Đây là tài liệu thống nhất hành vi CON-01–03
đã triển khai, không bổ sung quyền hạn, lifecycle, thuật toán hoặc cơ chế khôi phục.
Các đề xuất thay đổi chính sách trong mục 9 chưa được áp dụng.

## 1. Phạm vi và nguyên tắc

1. Hệ thống không tự quyết định Feedback nào đúng/sai. CON-01 chỉ đưa cảnh báo
   **có khả năng mâu thuẫn**, cần BA xem xét. Không có quyết định tự động theo score.
2. BA có ba lựa chọn: `KEEP_A_EXCLUDE_B`, `KEEP_B_EXCLUDE_A`, `NEEDS_CLARIFICATION`.
   A/B là thứ tự **UUID tăng dần**, không phải bên đúng/sai hoặc thứ tự nhập file.
3. KEEP chỉ được áp dụng khi **bên bị loại** là NEW và chứng minh được chưa được
   tiêu thụ bởi nghiệp vụ/AI. NEW không đủ để chứng minh chưa sử dụng.
4. Cả hai Feedback không được có exclusion nếu thực hiện KEEP. Bên được giữ không
   bắt buộc NEW, nhưng cặp phải còn là cảnh báo hợp lệ, không có bên ARCHIVED.
5. Exclusion là bản ghi riêng, có hiệu lực theo Feedback ID trong Project đối với
   **luồng xử lý mới**. Không xóa Feedback, không đổi nó thành ARCHIVED khi review.
6. Mỗi quyết định thành công lưu reviewer ID, thời gian, sequence, reason nếu có,
   raw Feedback/origin snapshots và phiên bản detector. Không sửa quyết định cũ.
7. Không tự Confirm/Reject/Reopen User Need/Requirement, không tạo Gap 5
   ReviewDecisionEvent giả, không sửa AnalysisRun/evidence/version/baseline cũ.
8. Phương án A **không bảo đảm giải quyết mọi cặp mâu thuẫn**, đặc biệt các cặp đã
   được Analysis/Generation/Validation sử dụng hoặc có lịch sử không xác minh được.

CON-01 dùng `feedback_opposition_vi_en_v1`, heuristic deterministic với từ vựng hữu
hạn. Chỉ xét cùng Project, NEW/ANALYZED, cùng đối tượng/hành động/ngữ cảnh đã nhận
diện và lập trường đối nghịch. Có thể bỏ sót diễn đạt phức tạp/UNKNOWN; không có
cảnh báo không chứng minh Project hoàn toàn nhất quán. Không gọi AI để phát hiện.

Phân biệt: VETO Gap 2 ngăn ghép Feedback → User Need không phù hợp; CON-01 phát hiện
cặp Feedback → Feedback; relation CONTRADICTS Gap 1 đánh giá evidence với Requirement.
Ba kết quả này không tự thay thế quyết định BA của CON-02.

## 2. “Chưa có dependency/history” nghĩa chính xác

`ConflictReviewService.resolve()` dùng `_guard_history(..., strict_manifest=True)`:

- Có bất kỳ AnalysisRun PENDING/RUNNING trong cùng Project → chặn KEEP, kể cả job
  không nhắc đến Feedback này. Đây là giới hạn bảo thủ, không phải proof đã tiêu thụ.
- Quét mọi trạng thái run, gồm FAILED; kiểm tra manifest theo loại AnalysisRun và
  UUID thực. Manifest không xác minh được → chặn. CONSISTENCY_CHECK không yêu cầu
  cùng manifest nhưng vẫn bị quét reference. Không tự chữa snapshot legacy.
- Feedback xuất hiện trong input/output/error history → chặn, dù status vẫn NEW,
  run FAILED, hoặc Validation đánh giá IRRELEVANT.
- Kiểm tra FK tới Feedback trong metadata các bảng và reference UUID trong các
  JSON/text snapshot được nhận diện theo Project/Requirement → chặn dependency.
- Phải tiếp tục cập nhật guard/live readers nếu sau này thêm loại consumer mới;
  không tuyên bố proof bao phủ những nguồn dữ liệu ngoài hệ thống chưa được audit.

**Hai ngoại lệ phải trình bày rõ, không hiểu “history” theo nghĩa mọi metadata:**

- Import Batch/origin chỉ chứng minh nguồn nhập, không tự chứng minh tiêu thụ AI.
  Feedback mới nhập vẫn có thể đủ điều kiện loại trừ.
- Ba bảng review-only `feedback_conflict_cases`, `feedback_conflict_review_events`,
  `feedback_exclusions` được bỏ qua trong phép chứng minh **chưa tiêu thụ AI/nghiệp vụ**.
  Nhờ vậy có thể quyết định tiếp sau “Cần làm rõ”. Tuy nhiên exclusion đã có vẫn bị
  guard riêng chặn KEEP; ba bảng này **không** bị bỏ qua khi bảo vệ xóa/Undo Import.

Vì vậy không nên viết trong KLTN rằng “Feedback có bất kỳ lịch sử nào đều không thể
loại”. Cách viết đúng: “Chỉ loại NEW được chứng minh chưa có dependency hoặc lịch sử
**tiêu thụ nghiệp vụ/AI**, với ngoại lệ rõ ràng cho metadata nguồn và lịch sử review-only”.

## 3. Điều kiện chung, quyền và kết quả

Trước mọi quyết định: xác minh thành viên Project, EDITOR/OWNER, Project ACTIVE;
khóa Project rồi hai Feedback theo UUID, reload dữ liệu, kiểm tra token snapshot,
case chưa RESOLVED và detector còn nhận diện cặp không ARCHIVED.

| Trường hợp | Kết quả hiện tại |
|---|---|
| KEEP, bên loại NEW/chưa dùng, không có exclusion và mọi guard đạt | Một event + một exclusion; case RESOLVED; Feedback gốc giữ nguyên |
| KEEP thiếu lý do hoặc chỉ whitespace | 422; không tạo event/exclusion |
| Bên loại ANALYZED | 409 `not_new`; không loại |
| Feedback đã dùng trong Analysis/Generation/Validation/link/snapshot | 409 `analysis_history`, `dependent_data` hoặc `historical_reference` |
| Lịch sử/manifest cùng Project không thể xác minh | 409 `unverifiable_history`; không suy đoán an toàn |
| Job cùng Project PENDING/RUNNING | KEEP bị chặn `active_analysis`; có thể `busy` nếu tranh khóa trước |
| Một bên đã có exclusion, ở cặp khác chưa RESOLVED | KEEP bị chặn `already_excluded`; không giữ lại/loại lần hai |
| Token cũ sau edit/archive/review/exclusion khác | 409 `stale`, kèm trạng thái mới nhất có thể đọc |
| Case đã RESOLVED hoặc cặp không còn hợp lệ/đã ARCHIVED | 409 `not_current` nếu token còn hợp lệ; token cũ có thể gặp `stale` trước |
| Hai BA tranh khóa | 409 `busy` cho request không lấy được khóa; sau commit cần đọc lại token |
| VIEWER quyết định | 403; vẫn có quyền đọc Project/history |
| Không có quyền Project hoặc Feedback/case khác Project | 404, không trả dữ liệu Project kia |
| Project ARCHIVED | Chỉ đọc; quyết định bị chặn 409 bởi Project lifecycle |
| IDs không hợp lệ/không canonical/hai IDs giống nhau | 422 |

Đây là thứ tự kiểm tra thực tế: không bảo đảm cùng một request sai nhiều điều kiện
luôn nhận một reason cụ thể. Thất bại không được ghi thành quyết định BA thành công.

**NEEDS_CLARIFICATION:** vẫn phải qua điều kiện chung/quyền/token/khóa/cặp hiện hành,
nhưng không chạy guard loại trừ. Được ghi cho Feedback đã phân tích/có dependency;
reason không bắt buộc, không tạo reason giả. Tăng revision và append event, không có
exclusion, không tạm giữ hoặc tự chặn Analysis/Matching/Generation/Validation.
Job đang chạy có thể gây `busy` ở điều kiện khóa chung; không khẳng định clarification
luôn thành công trong mọi tình huống cạnh tranh.

## 4. Sơ đồ luồng

```mermaid
flowchart TD
    F[Feedback cùng Project, không ARCHIVED] --> D[CON-01 nhận diện cặp nghi ngờ]
    D --> W[Cảnh báo heuristic, chưa kết luận đúng sai]
    W --> H[BA mở cặp và tự chọn quyết định]
    H --> G{Quyền, Project, khóa, token và cặp còn hợp lệ?}
    G -- Không --> E[Lỗi 403 / 404 / 409 / 422, không ghi quyết định]
    G -- Có --> C{Lựa chọn BA}
    C -- Cần làm rõ --> N[Append event, CLARIFICATION_REQUIRED]
    N --> U[Không exclusion, không tự tạm dừng luồng AI]
    N --> H
    C -- KEEP --> S{Lý do, NEW, chưa loại, chưa dùng và kiểm chứng được?}
    S -- Không --> E
    S -- Có --> T[Một transaction: event + exclusion + case RESOLVED]
    T --> B[Feedback gốc được giữ, luồng nghiệp vụ mới lọc exclusion]
    T --> R[CON-03 và lịch sử BA: snapshot + nguồn + reviewer + thời gian]
    N --> R
```

CON-02 không gọi AI hoặc chờ network. Project/Feedback NOWAIT và token kiểm tra lại
trạng thái trước ghi; commit event/exclusion/case cùng transaction, rollback cùng nhau.
Nếu transaction đầu rollback, token cũ có thể vẫn hợp lệ cho lần thử có chủ đích;
nếu đã commit, request cũ không được tự ghi đè. Frontend xác nhận trước POST,
disable trong lúc gửi và khi 409 refetch/giữ draft, **không tự POST lại**.

## 5. Tình huống một Feedback thuộc nhiều cặp

| Tình huống | Hành vi đã xác minh |
|---|---|
| F xuất hiện trong nhiều cảnh báo | Mỗi canonical pair có case/history riêng; không auto resolve các case còn lại |
| F đã bị loại ở case khác | Mọi KEEP trong cặp chứa F bị chặn, kể cả định “giữ F”; không phục hồi ngầm |
| Cặp khác chứa F đã loại, còn được detector nhận diện | Có thể ghi NEEDS_CLARIFICATION; F vẫn bị loại, không tạo exclusion thứ hai |
| F từng được giữ trong case 1, sau đó bị đề nghị loại ở case 2 | Có thể thành công nếu F vẫn NEW/chưa tiêu thụ và mọi guard đạt; quyết định case 1 không đổi |
| NEEDS_CLARIFICATION nhiều lần trên cùng cặp | Mỗi quyết định token mới tạo sequence mới; sau đó có thể KEEP nếu vẫn đủ điều kiện |
| Case RESOLVED | Không ghi thêm clarification hoặc đảo quyết định qua workflow hiện tại |

**“Được giữ” là quyết định theo cặp tại thời điểm review, không phải khóa giữ vĩnh viễn
toàn Project.** Sau case 2, CON-03 có thể cho thấy Feedback được giữ trong snapshot cũ
nhưng live Feedback hiện đã có exclusion riêng. Không được diễn giải rằng hệ thống
đã giải quyết nhất quán toàn bộ đồ thị mâu thuẫn hoặc xác nhận một Feedback đúng tuyệt đối.

CON-01 vẫn có thể hiển thị Feedback đã loại (NEW/ANALYZED) và cặp đã RESOLVED cùng
badge/trạng thái review. Cảnh báo heuristic không phải queue chỉ gồm case chưa xử lý.
Lịch sử case vẫn xem được khi edit/archive khiến cặp không còn nằm trong detector.

## 6. Excluded, ARCHIVED và Undo Import

| Loại | Feedback gốc | Hiệu lực/historic |
|---|---|---|
| Excluded bởi CON-02 | Giữ nguyên; exclusion tách khỏi status | Bị lọc khỏi xử lý mới; event/snapshot/nguồn còn để truy vết |
| ARCHIVED thông thường | Giữ nguyên, status ARCHIVED | Không chứng minh BA đã quyết định mâu thuẫn; không tự xuất hiện trong CON-03 |
| Undo Import an toàn (IMP-01) | Xóa Feedback NEW của đúng batch nếu mọi guard đạt | Batch metadata/manifest giữ trạng thái UNDONE; detail không giả tạo Feedback đã xóa |

Archive là trục độc lập: API archive hiện có thể archive cả Feedback đã bị loại,
nhưng exclusion/event vẫn giữ và CON-03 vẫn liệt kê; không xem đó là restore.
Không dùng archive để thay thế workflow CON-02. Xem Feedback/nguồn và đọc history
không thay đổi trạng thái hay quyết định.

Ngay cả khi chỉ có NEEDS_CLARIFICATION, review history đã tạo cũng chặn hard-delete
và Undo liên quan. Không bỏ qua review-only khi xóa để tránh mất truy vết.

## 7. Tác động tới luồng nghiệp vụ và bảo toàn lịch sử

| Luồng | Hiệu lực hiện tại | Bằng chứng source |
|---|---|---|
| Analysis NEW_ONLY / SELECTED / worker | Predicate lọc exclusion; selected/internal consumers khóa và kiểm tra; worker recheck trước AI | `analysis/service.py:106`, `analysis/dispatcher.py:180`, `feedback/eligibility.py` |
| Matching | Capture chỉ lấy input eligible; BA resolve và tạo/link Need kiểm tra lại; không sửa score/VETO/threshold | `analysis/need_matching/policy.py:58`, `service.py:71`, `needs/service.py:280,303` |
| Generation | Nguồn Feedback của Need qua eligible links; Option A không loại Feedback đã tạo dependency | `analysis/dispatcher.py:689` |
| Validation grouping / independent retrieval | Lọc exclusion trong hai nguồn; independent retrieval vẫn không dùng grouping làm filter | `analysis/dispatcher.py:340`, `analysis/validation_evidence.py:49` |
| Revision/evidence UI, live reports/new baselines | Eligible links cho dữ liệu hiện hành; không ghi lại snapshot cũ | `requirements/router.py:215,422`, `reports/service.py:412` |
| AI/Validation/Gap 5/Gap 6/baseline lịch sử | Snapshot/run/event/version đã lưu không bị rewrite | `feedback/conflict_reviews.py:299`, các read APIs/history hiện có |
| CON-03 | Chỉ exclusion thực; tách decision snapshot khỏi live Feedback, origin đã lưu; bất nhất báo 409 không auto-repair | `feedback/exclusions.py:_serialize`, `ExcludedFeedback.tsx` |

Không tự thay đổi Validation CURRENT/OUTDATED khi xem/review CON. Option A chặn loại
Feedback đã được Validation tiêu thụ, nên không cần phát minh cơ chế invalidation hồi tố.
Generation không bị thay bằng một heuristic cặp mâu thuẫn; AI confidence không bị dùng
làm quyết định giữ/loại và CON review không đi vào thống kê ReviewDecisionEvent Gap 5.

Event/exclusion có PostgreSQL trigger chống UPDATE/DELETE, FK RESTRICT và constraint
cặp/sequence/provenance theo migration 0015. Case status/revision là projection mutable.
Không tuyên bố bất biến tuyệt đối trước privileged TRUNCATE, disable trigger, ALTER hoặc
can thiệp quản trị. Runtime DB role hardening là công việc riêng, chưa đổi trong CON-04.

## 8. Đối chiếu bằng chứng, tests và phần chưa kiểm chứng

Source quyết định chính:

- `backend/app/modules/feedback/conflict_reviews.py:38` (payload/note), `:147` (token),
  `:211` (quyền/locks), `:237` (stale/current), `:254` (KEEP eligibility), `:299` (event/commit).
- `backend/app/modules/feedback/import_batches.py:172` (guard history), `:233` (Undo).
- `backend/app/modules/feedback/contradictions.py:67,151,213` (abstention/pairs/scope).
- `backend/app/modules/feedback/service.py:148,275,287` (edit/archive/delete).
- `backend/app/modules/projects/service.py:39` (role/archived Project).
- `backend/alembic/versions/20261117_0015_feedback_conflict_reviews.py:83` (triggers).
- `frontend/src/app/components/ConflictReviewPanel.tsx:44,72` (confirmation, permission,
  retry/conflict và controls), `FeedbackManagement.tsx:597` (archived/VIEWER readonly).

Tests đã có: `test_contradiction_rules.py`, `test_feedback_contradictions.py`,
`test_conflict_review.py`, `test_excluded_feedback.py`,
`integration/test_conflict_reviews_postgres.py` và nhóm CON trong `appRouting.test.ts`.
Chúng kiểm tra detection, quyền, stale/conflict, history, snapshot, origin/Undo,
exclusion readers và concurrency/rollback/PostgreSQL trigger.

Bổ sung `backend/tests/api/test_contradiction_policy.py` (**14 trường hợp**) để xác minh
multi-case, giữ rồi loại ở case khác, clarification nhiều lần/không hold/không restore,
AI job không liên quan, generation manifest FAILED/COMPLETED, archive và Undo khi chỉ
có review-only history. Fixtures generation là dữ liệu lịch sử giả lập có chủ đích;
không phải bằng chứng end-to-end bằng provider thật.

Kết quả lượt CON-04: **83 backend SQLite/stub PASS**, **34 frontend CON mock/jsdom PASS**;
Ruff và diff/whitespace checks PASS. Không thay runtime, schema hay migration. Không
chạy lại full backend/frontend build/coverage vì không thay runtime/frontend; không
kết nối PostgreSQL. Log/JUnit ở `/tmp/con04-backend-targeted.log`,
`/tmp/con04-backend-targeted.xml`, `/tmp/con04-frontend-con.log`.

Bằng chứng PostgreSQL đã có từ CON-03: **316 PASS, 1 SKIP có chủ đích**; xem
[CON-03 verification](con03_excluded_feedback.md). Đây là kết quả lượt trước, **không**
phải lượt PostgreSQL CON-04. Các case mới multi-pair hiện chỉ kiểm tra tuần tự SQLite;
chưa bổ sung chạy PostgreSQL concurrency giữa hai case khác nhau có chung Feedback.

Những hạn chế/điểm chưa nhất quán về UX cần ghi nhận, chưa tự sửa:

- Panel của cặp chưa RESOLVED có thể vẫn hiện KEEP nếu có Feedback đã bị loại ở case
  khác (`ConflictReviewPanel.tsx:72` không pre-disable theo exclusion). Backend chặn
  409 `already_excluded` và UI hiển thị reason/refetch; không phải lỗ hổng restore.
- Cụm “Feedback được giữ lại” là lịch sử theo cặp; chưa có nhãn riêng dễ thấy cho tình
  huống bên từng được giữ sau này cũng bị loại. CON-03 đã tách snapshot/live, nhưng UX
  tình huống này cần Manual E2E, không khẳng định giảng viên sẽ hiểu chỉ từ nhãn hiện tại.
- Manual Browser E2E cho toàn bộ tổ hợp CON/multi-case chưa thực hiện trong task này.
  Không suy ra coverage semantic/precision trên dữ liệu BA thật từ test giả lập.
- Không phát hiện lỗi runtime khiến exclusion vượt dependency guard qua các tests
  trên; điều này không phải chứng minh không còn lỗi trong mọi lịch trình concurrency.

## 9. Các quyết định trước phương án B hoặc mở rộng chính sách

Chưa triển khai; cần duyệt riêng:

1. Có muốn “giữ” có hiệu lực toàn Project và khóa mọi case khác hay chỉ theo cặp như
   hiện tại? Nếu thay đổi cần quy tắc precedence, graph consistency và audit mới.
2. Có cấm cả clarification trên cặp chứa Feedback đã loại, hoặc bắt buộc note cho
   clarification không? Hiện vẫn cho phép theo điều kiện chung, note optional.
3. Khi cho loại Feedback đã dùng: Need/Requirement đang CONFIRMED/APPROVED được hold,
   cảnh báo hay yêu cầu Human Reopen thế nào? Không tự sửa status/nội dung hậu duệ.
4. Cần evidence-eligibility freshness/provenance theo phiên bản, validation rerun và
   kiểm soát in-flight publication ra sao mà vẫn giữ toàn bộ history cũ?
5. Restore/supersede exclusion và đảo quyết định cần event mới, authorization, stale
   guard và xử lý các case/liên kết đã phát sinh thế nào? Không xóa event cũ.
6. Nâng từ vựng/semantic detection, đánh giá bằng dữ liệu BA thật và tối ưu Project lớn;
   không tăng độ bao phủ bằng cách coi trùng từ khóa là mâu thuẫn.

Các mục này là câu hỏi thiết kế để quyết định sau, không phải policy mới tự áp dụng.

## 10. Checklist Manual E2E chung CON-01–04

Dùng Manual TEST **riêng đã được phê duyệt** ở 0015, mock/stub nếu cần. Không tự
migrate/reset database Manual cũ hay dùng cleanup harness trên dữ liệu cần giữ.

- [ ] Tạo cặp “Cho phép đăng nhập bằng Google.” / “Không cho phép đăng nhập bằng Google.”;
  CON-01 cảnh báo đúng, giữ nguyên status/dữ liệu, không có reverse pair trùng.
- [ ] Hai câu cùng ý/khác chức năng hoặc ngữ cảnh: không suy ra mâu thuẫn chỉ từ từ khóa;
  ghi nhận cả trường hợp detector abstain. A/B theo UUID, không dựa thứ tự nhập.
- [ ] KEEP mỗi hướng trên các cặp mới: note rỗng/whitespace bị chặn; xác nhận rồi mới ghi;
  có đúng event/exclusion, raw Feedback/status/origin và history còn nguyên.
- [ ] Clarification một/nhiều lần: không loại, không tự tạm dừng AI; token cũ bị chặn;
  sau đó KEEP nếu đủ điều kiện, history sequence mới nhất trước.
- [ ] Feedback NEW đã có Validation snapshot hoặc Analysis/Generation/dependency:
  KEEP 409 có reason, không mất history; clarification vẫn qua điều kiện chung.
- [ ] Job cùng Project PENDING/RUNNING, kể cả không chọn cặp này: KEEP bị chặn; khi job
  hoàn tất phải tải lại và đánh giá eligibility, không giả định sau đó chắc chắn được loại.
- [ ] Một Feedback có nhiều cặp: loại B ở case 1 rồi thử giữ/loại B ở case khác đều bị chặn;
  clarification case khác không khôi phục B. Warning cũ có thể vẫn hiện badge đã loại.
- [ ] Giữ A ở case 1 rồi loại A ở case 2 khi vẫn NEW/chưa dùng: event 1 không đổi;
  đối chiếu snapshot/live ở CON-03 và ghi nhận vấn đề diễn giải nhãn nếu có.
- [ ] Hai BA cùng token: một commit, người kia busy/stale; không auto retry POST, không
  duplicate event. Sửa Feedback sau khi BA mở panel: stale trước khi áp dụng.
- [ ] Owner/Editor quyết định; Viewer đọc nhưng POST bị chặn; nonmember/Project khác
  không lộ dữ liệu. Project ARCHIVED readonly kể cả Owner.
- [ ] CON-03 lọc ngày/reviewer, phân trang/refresh/deep link/Back/Forward, xem Feedback,
  nguồn Import và cặp/history. Không có nút restore hoặc sửa quyết định.
- [ ] Feedback ARCHIVED thông thường không vào CON-03. Archive riêng một Feedback đã
  excluded không làm mất exclusion/history; detector có thể bỏ cặp archived.
- [ ] Undo batch chưa có lịch sử hoạt động đúng IMP-01; batch đã có review, kể cả chỉ
  clarification, bị chặn Undo; không ảnh hưởng batch khác và không dựng Feedback đã xóa.
- [ ] Analysis NEW_ONLY không lấy excluded; SELECTED bị chặn; Matching/Generation/
  independent Validation mới không sử dụng excluded. Không tự Reject/Reopen hậu duệ.
- [ ] Đọc lại AnalysisRun/evidence/Gap 5 history/Gap 6 versions/baseline cũ: snapshot còn
  đúng nội dung từng đánh giá, không thay bằng live Feedback đã sửa.

## 11. An toàn và phạm vi thay đổi CON-04

Chỉ thêm tài liệu, liên kết tài liệu và regression tests. Không có API/UI/runtime hoặc
migration mới. Tests chạy SQLite file riêng trong tmp_path và mock frontend; đã bỏ
TEST_DATABASE_URL, integrity URL và cờ cleanup khỏi môi trường subprocess trước pytest.
Không kết nối Docker/PostgreSQL, không chạy migration/cleanup, không thay đổi production
5432, Manual 55432/55435 hay verification 55434, 55436–55442. Không restart Manual
5175/18001, không gọi provider thật, commit, push hoặc deploy.

Files thay đổi trong CON-04:

- `docs/con04_feedback_contradiction_policy.md` (mới).
- `docs/con01_feedback_contradictions.md`, `docs/con02_option_a_implementation.md`,
  `docs/con03_excluded_feedback.md`, `docs/SYSTEM_DESIGN.md` (liên kết chính sách chung).
- `backend/tests/api/test_contradiction_policy.py` (mới, 14 regression cases).

Đã so hash 269 file ứng dụng/frontend/migration trước và sau lượt kiểm tra; không có
file runtime/schema/migration thay đổi. Không cập nhật kết quả PostgreSQL cũ thành
một lượt chạy mới và không tuyên bố Manual E2E PASS.
