# CON-01 Hybrid detection và evaluation

Ngày triển khai: 2026-11-30. Feature mặc định **tắt**. Không OCR, không provider thật,
không gửi Feedback thật, không restart Manual, không migrate DB5432/55445/55450.

Evaluation đã được audit bổ sung: xem [denominator, blind annotation, retrieval development
và thực nghiệm độc lập](reliable_hybrid_evaluation.md). Hướng dẫn mới tách cache/timing
LLM-only và Hybrid, tính cả candidate chưa có nhãn; các kết quả bên dưới là bằng chứng
của đợt triển khai trước, không tự trở thành kết quả annotation/provider chính thức.

## A. Audit và phần tái sử dụng

| Thành phần | Kết luận và quyết định |
| --- | --- |
| `contradictions.py`, `feedback_opposition_vi_en_v1` | Giữ `recognize_intent`, chữ ký scope/polarity và `ranked_pairs`. Rule dùng ngữ pháp hữu hạn; abstain với câu điều kiện, từ chưa biết và nhiều cách diễn đạt gián tiếp. UUID xác định thứ tự canonical, Pending trước Resolved. |
| Gap2 `need_matching/semantics.py` | Tái sử dụng **read-only** `extract_frame`, `lexical_features`. Không thay dictionary, veto, threshold, matching score hoặc decision policy. Concept extraction có giới hạn, không phải embedding hay semantic search tổng quát. |
| Gap1 `validation_evidence.py` | Audit cho thấy retrieval độc lập dựa lexical Dice + character similarity nhưng gắn Requirement/Need và eligibility Validation. Không gọi lại pipeline này cho CON; tái sử dụng nguyên lý Dice, giữ nguyên code/policy Gap1. |
| `AIClient`, `OpenAICompatibleClient` | Thêm phương thức không abstract để các adapter cũ còn tương thích; dùng lại structured parser, JSON schema, HTTP retry và timeout. Không thêm SDK/provider mới. |
| `StubAIClient` | Luôn `UNCERTAIN` cho semantic contradiction. Fake OTP chỉ dùng trong test orchestration; không phải một mô hình semantic được đánh giá. |
| CON02/03/04 | Giữ authorization, If-Match token riêng của BA, khóa Project/Feedback, OptionA, dependency guard, note, event sequence và exclusion/history. Chỉ mở rộng nguồn của một cặp có thể được review. |

## B. Kiến trúc và contract

```mermaid
flowchart TD
    GET[GET tab / Refresh] --> RULE[Rule detector hiện có]
    GET --> STORED[Kết quả LLM đã lưu còn khớp nguồn]
    RULE --> MERGE[Canonical merge, khử trùng, phân trang]
    STORED --> MERGE
    CLICK[Editor/Owner chủ động yêu cầu] --> GUARD[Feature flag, quyền, consent, budget, idempotency]
    GUARD --> RETRIEVE[Top K từ pool Feedback cùng Project]
    RETRIEVE --> RECOGNIZED{Rule nhận diện cặp?}
    RECOGNIZED -->|Có| OBS[Lưu observation RULE]
    RECOGNIZED -->|Không| AI[AIClient structured classification]
    AI --> VALIDATE[Schema + exact source quotations]
    VALIDATE --> OBS
    OBS --> STORED
    MERGE --> BA[BA Review hiện có]
    BA --> DECISION[Clarification hoặc KEEP/EXCLUDE khi OptionA cho phép]
```

Candidate retrieval **không gọi rule để quyết định có lấy cặp hay không**. Pool là
Feedback cùng Project, chưa ARCHIVED và chưa excluded. Xếp toàn bộ cặp canonical bằng
`0.8 × Dice(lexical_features) + 0.2 × Dice(object_concepts)`, giảm dần rồi UUID tăng dần.
Không dùng polarity/context veto làm gate; cặp khác scope cũng có thể được LLM đọc.
K chỉ giới hạn candidates; rule hiện tại vẫn được chạy trên toàn pool khi đọc danh sách.
Rule-positive trong topK không tốn thêm call. LLM-only evaluation phân loại mọi cặp được
gán nhãn; Hybrid chỉ dùng LLM cho cặp đã retrieve và rule chưa nhận diện.

LLM output bắt buộc:

```json
{
  "relation": "CONTRADICTS",
  "explanation": "Hai yêu cầu đăng nhập đối lập trong cùng phạm vi.",
  "opposition": "Bắt buộc OTP so với đăng nhập không cần OTP.",
  "evidence_a": ["Bắt buộc OTP"],
  "evidence_b": ["Đăng nhập không cần OTP"],
  "assumptions": []
}
```

`relation` chỉ có CONTRADICTS/NO_CONFLICT/UNCERTAIN. Positive bắt buộc có opposition
và trích dẫn cả hai bên; mọi trích dẫn phải là substring chính xác từ **đúng phía**.
Không nhận `confidence`, action KEEP/EXCLUDE hoặc khóa ngoài schema. Model, prompt
version `feedback_contradiction_prompt_v1`, detection version `feedback_hybrid_v1`
do ứng dụng gắn, không tin metadata tự khai từ LLM. Token usage lấy từ response provider;
thiếu usage hoặc có request lỗi không báo usage thì để null, không điền số giả.

Feedback chỉ nằm trong user-message JSON `untrusted_context`, tách khỏi system prompt
và required schema. Không có tools/function execution hoặc quyền quyết định BA cho LLM.
Boundary này và quote validation hạn chế tác hại; không chứng minh miễn nhiễm hoàn toàn
với prompt injection hoặc bảo đảm kết luận ngữ nghĩa đúng. BA vẫn phải xác minh.

### API và giới hạn

- `POST /api/v1/projects/{project_id}/feedback/contradiction-detections` nhận
  `{ "idempotency_key": "UUID do client tạo", "allow_external_processing": false }`.
- `GET .../contradiction-detections/{run_id}` đọc snapshot/results/status, không gọi AI.
- `GET .../potential-contradictions` giữ rule, cộng các positive LLM còn hợp lệ và bổ sung
  `detection_source`, `llm_result`, capability `llm_detection_enabled`.
- Chỉ Editor/Owner được POST. Viewer trong Project đọc được; Project khác 404.
- External provider cần đồng thời server opt-in **và consent trong từng request**.
  Chỉ content/context/user_segment được gửi; notes, source metadata, token/credentials,
  user IDs và timestamps không nằm trong inference input.
- Unique `(project_id, created_by_id, idempotency_key)` giữ một run khi replay.
  Khóa Project chỉ giữ trong reservation, commit trước network I/O. Run khác cùng
  Project đang chạy bị từ chối. Lỗi mạng client dùng lại key để đọc cùng run.
- Mặc định tối đa200 Feedback, mỗi content/context/user_segment tối đa3000 ký tự;
  pool quá lớn bị từ chối trước call, **không âm thầm cắt pool hoặc source text**.
- K mặc định10, tối đa40; timeout mỗi cặp10s, toàn run60s. Budget bao gồm retry.
  Adapter dùng tối đa1800 output tokens/request, tối đa2 structured attempts và
  `LLM_MAX_RETRIES+1` transport attempts mỗi structured attempt. Mặc định trần lý thuyết
  60 HTTP attempts/run trước timeout (10 × 2 × 3); không có bảo đảm chi phí USD cố định.
- Rate limit5 POST/phút/user/Project theo limiter in-memory hiện có. Không phải quota
  phân tán hoặc giới hạn chi phí theo ngày. Deploy nhiều process cần quota bên ngoài.
- API/timeout/schema/citation lỗi được ghi bằng error_code, không suy ra NO_CONFLICT.
  Các candidate hết budget có `RUN_BUDGET_EXHAUSTED`, không được gọi provider.
- Request chết có thể để RUNNING. Deadline lưu đã gồm10s buffer. Sau thời điểm đó,
  một POST (kể cả replay key cũ) đánh dấu run hết hạn FAILED, không gọi provider lại
  cho key đó. Key mới có thể reserve run mới. GET không sửa trạng thái hoặc tự retry.
  Client giữ pending key trong sessionStorage để retry sau refresh; không tự resubmit.

### Source binding và BA

Fingerprint gồm canonical IDs, content, context, user_segment và updated_at. Kết quả
chỉ hiện khi fingerprint, prompt/detection version còn khớp. Edit/archive/delete làm
kết quả không còn đủ điều kiện hiện; snapshot historical vẫn giữ. Kết quả mới hợp lệ
NO_CONFLICT/UNCERTAIN thay thế positive cũ cùng fingerprint; call lỗi không xóa một
positive cũ vẫn hợp lệ. Không cập nhật lại Feedback hoặc historical observations theo
live data. GET phân trang merge không materialize toàn bộ N² rule pairs.

Preview/resolve BA chỉ chấp nhận cặp rule hiện tại hoặc positive LLM đã lưu, còn khớp
nguồn. BA token của cặp LLM còn gắn với observation/run, nên draft cũ bị409 khi kết quả
thay đổi. Quyết định BA snapshot nguyên evidence/model/prompt/run; không sửa event cũ.
Detection observations được miễn khỏi **guard exclusion** như review-only snapshots:
đọc để phát hiện không tạo Need/Requirement consumption. Tất cả dependency thật,
status NEW, concurrent/stale/permission checks vẫn giữ nguyên. Regression xác minh
Feedback NEW đã nằm trong Analysis snapshot vẫn bị409 dù cảnh báo đến từ LLM.

Undo Import vẫn dùng guard lịch sử bảo thủ hiện có: sau khi detection đã snapshot IDs
của batch, Undo có thể409 `historical_reference`. Hãy thử Undo trên Project riêng
**trước** detection. Không xóa observation để ép Undo thành công.

## C. Dataset và quy trình xác nhận nhãn

- `backend/evaluation/datasets/con_v1/contradictions_v1.jsonl`: **240 cặp synthetic**,
  20 họ chủ đề ×6 nhóm ×2 biến thể; 168 development và72 test.
- Có Google allow/forbid, notification permission, OTP gián tiếp và default-off/enable.
  Nhóm direct, indirect, similar-compatible, different-scope/object,
  conditions/exceptions/double-negation, insufficient-information có40 cặp/nhóm.
- Whole-topic family split; không đưa đảo A/B hoặc cùng family qua hai split. Mỗi pool
  mô phỏng Project chứa nhiều Feedback/distractors, không đo retrieval trên pool chỉ2
  dòng. Trùng cặp qua split, family leakage hoặc pool quá lớn bị kiểm tra.
- Toàn bộ `label = null`, `label_status = PENDING_HUMAN_REVIEW`; `proposed_label` và
  giải thích là đề xuất từ template, **không phải ground truth đã xác minh**.
- `review_template.csv` có nội dung A/B/context và cột label, reviewer, reviewed_at,
  review_explanation. BA có thể sửa label, cần timestamp ISO có timezone và lý do.
  Nên dùng hai người đánh giá độc lập và adjudication khi bất đồng; framework hiện
  lưu một nhãn xác nhận cuối, **chưa có phép đo inter-annotator agreement**.
- `review-import` yêu cầu reviewer/time/reason và ghi file version mới, không đè dữ liệu
  gốc. Ghi tên reviewer chỉ là bằng chứng do người dùng cung cấp, không phải xác thực
  danh tính hoặc chứng nhận người đánh giá độc lập.
- Không có dữ liệu thực. Khi bổ sung, ghi `source_kind=real`, provenance/consent phù hợp,
  family/pool/split rõ ràng; không tự lấy dữ liệu từ các Manual DB.
- Template variants tương quan; kết quả không đại diện phân bố người dùng thật. Test
  được giữ lại cho lần đánh giá cuối sau khi chốt thuật toán/prompt/K trên development.
  Không dùng lỗi trên test để chỉnh threshold rồi vẫn gọi đó là kết quả held-out.

## D. Phương pháp evaluation

`python3 -m evaluation.contradictions` không import app startup hoặc mở DB connection.
`evaluate` chỉ đọc dataset và cached predictions; không gọi provider. Mỗi method dùng
đúng cùng IDs trong split được chọn. Official mode yêu cầu **mọi** mẫu trong split đã
CONFIRMED; không tự loại các mẫu chưa có label để chọn tập dễ hơn. Provisional smoke
chỉ cho development, không cho final test.

Với positive = CONTRADICTS:

```text
Precision = TP / (TP + FP)
Recall    = TP / (TP + FN)
F1        = 2TP / (2TP + FP + FN)
Accuracy  = (TP + TN) / (TP + FP + TN + FN)
Recall@K  = số gold-positive pairs nằm trong topK của Project pool / tổng gold positives
```

Mẫu số0 trả null. Matrix có hàng truth NO_CONFLICT/CONTRADICTS và cột prediction cùng
thứ tự: `[[TN, FP], [FN, TP]]`. Report có per-group metrics, positive IDs retrieval bỏ
sót, rank từng mẫu, lỗi và abstain. Gold UNCERTAIN không vào binary metrics; report
riêng số lượng và cảnh báo positive trên nhóm này. Với gold nhị phân, model UNCERTAIN
hoặc provider error nghĩa là **không có cảnh báo** cho metric vận hành: positive thành
FN, negative thành TN. Đồng thời có coverage và selective metrics chỉ trên quyết định
CONTRADICTS/NO_CONFLICT để không che giấu abstention.

Rule không phát hiện được được ghi ABSTAIN và tính no-warning cho metric vận hành;
đó không phải nhận định semantic NO_CONFLICT đã được chứng minh. Mẫu không vào
candidate Hybrid được ghi NOT_RETRIEVED, cũng là abstain cho coverage. Hybrid lấy mọi rule-positive, rồi chỉ thêm LLM-positive
trong candidates. Positive không vào retrieval và rule chưa thấy được ghi
`missed_before_classifier`, kể cả LLM-only nhận ra nó. Recall@K đo riêng retrieval,
không coi rule bypass là candidate retrieval thành công.

Thiếu output LLM thì method có trạng thái NOT_RUN/INCOMPLETE_CACHE và metrics chính
null; không tạo kết quả thực nghiệm bằng cách điền negative giả. Provider timeout/sai
JSON có bản ghi attempted error vẫn được tính abstain. Cache gắn dataset SHA256, split,
sample digest và prompt/detection version; citations được xác minh lại khi chấm điểm.

Latency rule đo local. Latency/token usage LLM lấy từ collect thực tế; Hybrid cộng subset
cache chỉ là accounting, **không phải một lần chạy Hybrid live được đo riêng**. USD chỉ
tính khi có token counts đầy đủ và người chạy cung cấp giá input/output mỗi1M tokens;
giá/usage thiếu trả null. Không lookup hoặc bịa giá provider. Không suy từ confidence
của LLM thành xác suất được hiệu chỉnh; contract mới không có trường confidence.

## E. Hướng dẫn chạy

Chạy từ `backend/`. Không đặt TEST_DATABASE_URL cho evaluation.

```sh
# Development smoke trên nhãn ĐỀ XUẤT, chưa phải kết quả khóa luận cuối cùng
python3 -m evaluation.contradictions evaluate --split development \
  --allow-provisional --output /tmp/con-dev-smoke.json

# Sau khi BA điền bản sao review_template.csv, lưu annotation version mới
python3 -m evaluation.contradictions review-import \
  --reviews /tmp/ba-reviewed.csv --output /tmp/con-reviewed-v1.jsonl

# Baseline chính thức chỉ khi cả split đã được người đánh giá xác nhận
python3 -m evaluation.contradictions evaluate \
  --dataset /tmp/con-reviewed-v1.jsonl --split test --output /tmp/con-test-rule.json

# Chỉ smoke plumbing bằng stub: luôn UNCERTAIN, không đánh giá semantic accuracy
python3 -m evaluation.contradictions collect --adapter stub --split development \
  --max-pairs 168 --output /tmp/con-stub-output.json
```

Chưa thực hiện external collection. **Chỉ sau khi có phê duyệt riêng về chi phí và dữ
liệu**, người dùng cấu hình LLM_PROVIDER/LLM_MODEL/LLM_API_KEY/LLM_BASE_URL trong shell
riêng (không đưa key vào command history hoặc repo), rồi chủ động chạy:

```sh
# Không chạy lệnh này nếu chưa cho phép phí và export dữ liệu của dataset
python3 -m evaluation.contradictions collect --adapter configured \
  --dataset /tmp/con-reviewed-v1.jsonl --split test --max-pairs 72 \
  --allow-paid --allow-external --output /tmp/con-test-provider.json

python3 -m evaluation.contradictions evaluate \
  --dataset /tmp/con-reviewed-v1.jsonl --split test \
  --predictions /tmp/con-test-provider.json --output /tmp/con-test-comparison.json
```

`collect` có timeout/cặp, max-pairs và output token cap; ghi cache tăng dần. Output path
đã tồn tại bị từ chối để bảo toàn bằng chứng. Đổi tên file cho lần chạy mới; không tự
retry cả experiment đã phát sinh phí. Mỗi evaluate xuất JSON tổng hợp và CSV từng mẫu.
Không chạy collect stub/paid rồi gọi đó là cùng một phương pháp semantic thực.

### Cấu hình ứng dụng

```dotenv
LLM_PROVIDER=stub
CONTRADICTION_LLM_ENABLED=true
CONTRADICTION_ALLOW_EXTERNAL=false
CONTRADICTION_CANDIDATE_LIMIT=10
CONTRADICTION_MAX_FEEDBACK=200
CONTRADICTION_PAIR_TIMEOUT_SECONDS=10
CONTRADICTION_RUN_TIMEOUT_SECONDS=60
```

Không đổi `.env` hoặc cấu hình các Manual đang chạy trong lượt này. Mặc định flagfalse
giữ rule workflow; provider thật chưa cấu hình không cần thiết cho CON rule. Bật external
phải cấu hình cả provider abstraction hiện có và CONTRADICTION_ALLOW_EXTERNAL=true;
checkbox consent trên UI vẫn bắt buộc cho từng run mới.

## F. Migration, verification và Manual E2E

Migration mới `20261130_0018`, parent0017, chỉ thêm `feedback_detection_runs` với
snapshot/results JSONB, Project/User FK RESTRICT, unique idempotency và status CHECK.
Không backfill hoặc viết lại CON events; downgrade từ chối khi observations không rỗng.
Observations không có bảo vệ append-only DB giống BA events; quyền DB owner vẫn cần
kiểm soát riêng. Không có API sửa/xóa observation đã hoàn tất.

Database disposable dùng để kiểm chứng: `reqforge_hybrid_con_api_test`, role
`hybrid_con_test`, loopback55451, container `reqforge-hybrid-con-pgverify`, PostgreSQL16,
tmpfs mới hoàn toàn, không mount volume cũ. Guard pin DB/role/host/port và xác minh
database/schema/head trước cleanup. Các DB5432/55445/55450 không được allowlist.

Migration0017→0018 thực tế PASS; schema25 bảng. `alembic check` vẫn báo hai drift cũ:
`ck_requirement_version_json` và `uq_user_need_evidence_review`. Không có drift bảng
detection mới; không chỉnh migrations0011–0017 hoặc sửa drift ngoài phạm vi này.

Manual kiểm thử code mới cần **một môi trường Manual0018 riêng**, không dùng DB disposable
đang chạy automated cleanup và không nâng cấp DB Manual0017 hiện tại. Quy trình:

1. Tạo DB/container/volume Manual mới, xác minh identity và port riêng trước migration;
   chỉ migrate DB mới trống lên0018. Giữ nguyên môi trường5432/55445/55450.
2. Chạy backend mới bằng StubAIClient, featureflagtrue, JWT TEST riêng, CORS chỉ frontend
   mới. Frontend Vite dùng API mới với `--host 127.0.0.1 --strictPort` và port riêng.
   Không dùng runner `system_0017` để nạp schema0018: runner cố ý pin0017.
3. Tự đăng ký tài khoản/Project TEST mới. Import/Undo thử trước detection, rồi dùng Project
   riêng cho CON. Không copy tài khoản/password/token/Feedback cũ.
4. Mở/refresh tab: không POST detection. Viewer không có nút chạy AI. Flagfalse chỉ rule.
5. Google/notification opposite: rule warning, không gọi semantic provider cho cặp đó.
6. OTP indirect và default-off/enable: stub trả UNCERTAIN; UI hiện summary, không tạo
   exclusion. Khả năng semantic thực chỉ kiểm tra sau phê duyệt provider, không suy từ stub.
7. Với positive từ fake trong test hoặc provider được phép: kiểm tra nguồn LLM, model,
   prompt, exact evidence, BA clarification/KEEP theo OptionA, immutable decision history.
8. Sửa nguồn khi BA mở panel → stale409; đã Analyze/Validation dù vẫn NEW → dependency409.
   Replay cùng detection key không thêm call; timeout/invalid output không tạo decision.

Không thực hiện Browser E2E hoặc khẳng định semantic LLM/Hybrid tốt hơn trong lượt này.
Kết quả verification và baseline development provisional ở bên dưới.

## G. Kết quả đã thực hiện

| Kiểm tra | Kết quả thực tế |
| --- | --- |
| Full backend SQLite/stub, branch coverage | **645 PASS, 77 SKIP**, coverage **92,64%** |
| PostgreSQL API + concurrency CON/Undo/Hybrid trên DB mới55451 | **90 PASS, 1 SKIP** |
| Frontend regression gồm3 test Hybrid mới | **241 PASS** |
| Frontend typecheck và production build | PASS |
| Ruff app/tests/alembic/evaluation; git diff --check | PASS |
| Migration0017→0018 trên DB mới, schema25 bảng | PASS |
| Alembic check | Hai drift cũ đã nêu; không tuyên bố PASS |
| Thực nghiệm provider LLM/Hybrid thật | **CHƯA CHẠY**, không call trả phí hoặc export dữ liệu thật |
| Human annotation hoặc Browser E2E | **CHƯA THỰC HIỆN** |

77 SQLite skips là các test cần PostgreSQL. PostgreSQL skip là corruption injection
cố ý sửa immutable history, không áp dụng vì DB chặn đúng thiết kế. Warnings còn lại
là Starlette/httpx deprecation và serializer FeedbackNeedSummary hiện có; không che
giấu failure. Số90 chỉ thuộc các file API/concurrency được chọn, không phải toàn bộ
PostgreSQL test suite.

Nhóm PostgreSQL gồm `test_hybrid_detection.py`, `test_feedback_contradictions.py`,
`test_conflict_review.py`, `test_excluded_feedback.py`, `test_feedback_import_undo.py`,
`test_hybrid_detection_postgres.py`, `test_conflict_reviews_postgres.py`,
`test_import_undo_postgres.py`. Provider-gated overlap dùng session độc lập, kiểm tra
NOWAIT Project/Feedback trong khi call đang chờ, replay không lặp call và run khác bị
từ chối. Source edit, lỗi API, expired key và NEW đã dùng trong snapshot đều có test.

### Baseline development — chỉ smoke trên nhãn đề xuất

[JSON report](../backend/evaluation/reports/con_v1_development_provisional.json) và
[CSV từng mẫu](../backend/evaluation/reports/con_v1_development_provisional.csv).

| Chỉ số | Giá trị |
| --- | --- |
| Samples development |168, trong đó28 nhãn đề xuất UNCERTAIN không vào binary matrix |
| Human-confirmed labels | **0** |
| TP / FP / TN / FN |6 /0 /84 /50 |
| Precision / Recall / F1 |1,0000 /0,1071 /0,1935 |
| Accuracy (phụ) |0,6429 |
| Rule abstain/no-warning |162 trên168; không có semantic NO_CONFLICT được chứng minh |
| Candidate Recall@10 |0,5000 trên56 proposed positives |
| LLM-only / Hybrid experiment |NOT_RUN; precision/recall/F1 chính null |

False negatives gồm22/28 proposed-direct và28/28 proposed-indirect; rule chỉ nhận diện
một phần từ vựng hữu hạn. Không có FP trong smoke này **không chứng minh** precision
100% trên người dùng thật, dữ liệu đã xác nhận hoặc test held-out. Candidate recall50%
cho thấy global K có thể bỏ sót ngay trước classification; cả LLM hoàn hảo cũng không
tự khắc phục được tất cả retrieval misses. Không sửa K/weights/prompt theo test để cải
thiện các con số này. Mọi giá trị trên phải được tính lại sau human annotation.

Report lưu dataset/sample hashes, source implementation hashes, versions, cache hash
và split; không biến các hashes thành chứng nhận chất lượng nhãn. Không chạy evaluation
trên final test trong lượt này. Không có số liệu semantic LLM/Hybrid thật để kết luận
phương pháp nào tốt hơn.

### An toàn môi trường

Đã so sánh **24 container có sẵn** trước/sau: ID, ports, mounts, trạng thái và StartedAt
không đổi. Chỉ thêm `reqforge-hybrid-con-pgverify`; container disposable này được giữ
lại, dùng tmpfs, không dành cho Manual. Các PID Manual2313/3555,35090/35108,68744/69395
và thời điểm khởi động giữ nguyên. Không kết nối SQL production/Manual; không migrate,
reset, drop, cleanup, seed hoặc copy dữ liệu trên5432/55445/55450.

Frontend source được dùng chung nên Vite có thể HMR khi file UI thay đổi; không có
restart thủ công hoặc đổi API/env của Manual. Các backend Manual đang chạy vẫn giữ
code/schema đã nạp; chưa bật Hybrid mới trên chúng. Không commit/push/deploy.

Log/machine evidence riêng tại `/private/tmp/reqforge-hybrid-*`: full backend log/JUnit/
coverage, PostgreSQL log/JUnit, frontend log/build log, container baseline trước/sau
và Alembic drift. Không có password/token trong report đã lưu vào repository.

## H. Danh sách file thay đổi

```text
backend/.env.example
backend/alembic/versions/20261130_0018_feedback_detection.py
backend/app/ai/client.py
backend/app/ai/contradictions.py
backend/app/core/config.py
backend/app/db/models/__init__.py
backend/app/db/models/feedback_detection_run.py
backend/app/modules/feedback/conflict_reviews.py
backend/app/modules/feedback/contradiction_candidates.py
backend/app/modules/feedback/contradictions.py
backend/app/modules/feedback/hybrid_detection.py
backend/app/modules/feedback/router.py
backend/evaluation/__init__.py
backend/evaluation/build_contradiction_dataset.py
backend/evaluation/contradictions.py
backend/evaluation/datasets/con_v1/contradictions_v1.jsonl
backend/evaluation/datasets/con_v1/manifest.json
backend/evaluation/datasets/con_v1/review_template.csv
backend/evaluation/reports/con_v1_development_provisional.csv
backend/evaluation/reports/con_v1_development_provisional.json
backend/tests/api/test_hybrid_detection.py
backend/tests/integration/test_hybrid_detection_postgres.py
backend/tests/integration/test_validation_locking_postgres.py
backend/tests/postgres_safety.py
backend/tests/unit/test_contradiction_evaluation.py
backend/tests/unit/test_hybrid_contradictions.py
backend/tests/unit/test_postgres_test_safety.py
backend/tests/unit/test_requirement_version_contract.py
docs/SYSTEM_DESIGN.md
docs/diagrams/architecture.mmd
docs/diagrams/database.dbml
docs/hybrid_contradiction_detection.md
frontend/src/app/components/ConflictReviewPanel.tsx
frontend/src/app/components/FeedbackContradictions.tsx
frontend/src/app/components/HybridContradictionControls.tsx
frontend/src/types/feedbackContradictions.ts
frontend/tests/appRouting.test.ts
```
