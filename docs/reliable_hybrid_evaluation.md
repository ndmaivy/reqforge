# Chuẩn bị evaluation Hybrid đáng tin cậy

Đợt này chỉ sửa tooling offline, test và tài liệu. Không đổi detector runtime, Matching
Gap2, prompt, schema DB hoặc các dịch vụ Manual. Không gọi provider trả phí.

## 1. Đối chiếu168 mẫu với confusion matrix140

Tập development168 mẫu có nhãn **đề xuất**, chưa được BA xác nhận:

| Quần thể | Số mẫu | Cách dùng |
| --- | ---: | --- |
| Proposed CONTRADICTS |56 | TP+FN |
| Proposed NO_CONFLICT |84 | TN+FP |
| Proposed UNCERTAIN |28 | Giữ trong báo cáo/CSV; không có truth nhị phân nên không vào matrix2x2 |
| UNKNOWN |0 | Không có nhãn này; code từ chối unknown thay vì coi là negative |
| Human-confirmed |0 | Chưa đủ điều kiện báo cáo chính thức |
| Thiếu nhãn human |168 | Toàn bộ split, không chỉ28 mẫu UNCERTAIN |

28 mẫu đều thuộc `insufficient_information`. ID có dạng
`con-v1-{family}-insufficient_information-{variant}` với variant1/2 cho14 family:
google, notification, offline, export, anonymous, payment, location, sharing,
retention, search, session, editing, invite, tracking. Danh sách từng ID, nội dung,
context và trạng thái nằm trong `gold_uncertain_cases.csv` của audit mới.

Với Rule baseline, cả28 mẫu này cho ABSTAIN. Chúng **không phải** provider UNCERTAIN,
sample lỗi, bị skip hoặc bị lọc vì không retrieve được. Rule abstain162 mẫu là một
chiều khác của dữ liệu: **50 positive FN +84 negative TN +28 gold-uncertain**.
Không cộng162 và28 như hai nhóm rời nhau. Rule không kết luận NO_CONFLICT cho84 mẫu;
policy metric vận hành coi không cảnh báo là negative, nên abstain trên negative
được tính TN. Cần đọc coverage cùng accuracy để không hiểu nhầm thành semantic accuracy.

| Metric | Tử số / mẫu số | Giá trị provisional |
| --- | --- | ---: |
| Precision |TP/(TP+FP) =6/6 |1,0000 |
| Recall |TP/(TP+FN) =6/56 |0,107143 |
| F1 |2TP/(2TP+FP+FN) =12/62 |0,193548 |
| Accuracy nhị phân |(TP+TN)/(TP+FP+TN+FN) =90/140 |0,642857 |
| Binary decision coverage |6/140 |0,042857 |
| Decision coverage trên toàn bộ split |6/168 |0,035714 |
| Gold-uncertain share |28/168 |0,166667 |
| Candidate Recall@10 |28 retrieved positive /56 proposed positives |0,5000 |

Matrix vẫn `[[84,0],[50,6]]` theo hàng/cột NO_CONFLICT, CONTRADICTS. Không dùng90/168
làm “binary accuracy” vì28 mẫu không có truth nhị phân. Selective metrics chỉ trên6
mẫu đã quyết định có mẫu số riêng; recall selective100% **không phải** recall toàn tập.

Report mới có `sample_accounting`, `binary_excluded`, `fractions` cho mọi metric và
denominators riêng của selective metrics. CSV lưu mọi mẫu/method và lý do loại khỏi
matrix. Không có provider run thì precision/recall/F1/abstain method là null/NOT_RUN;
MISSING output được tách khỏi model UNCERTAIN, provider error, SKIPPED budget và
NOT_RETRIEVED. Các reason có thể chồng lấp; không cộng chúng thành tổng sample.

## 2. Gán nhãn

[Hướng dẫn ngắn cho BA](contradiction_annotation_guide.md). Dataset240 cặp và
`datasets/con_v1/review_template.csv` gốc được giữ nguyên byte/hash. Thêm hai worksheet
blind (168 development,72 test) trong `backend/evaluation/annotation/con_v1_blind/`:
A/B, context, user segment, group, nhãn trống, reason, reviewer/time và certainty
LOW/MEDIUM/HIGH. Ẩn proposed_label; không có LLM gán nhãn hoặc tự điền reviewer.

Import giữ nguyên source/split, không ghi đè annotation version cũ. Certainty không
lọc hoặc reweight metric. Còn cần BA duyệt đủ240 mẫu, đo agreement, adjudicate bất
đồng và đánh giá tính đại diện trước kết quả chính thức. Template/group vẫn có thể
gây anchoring và tương quan; blind nhãn đề xuất không chứng minh hoàn toàn độc lập.

## 3. Retrieval development audit

Phân tích toàn bộ pair ranking trong cùng14 pool, mỗi pool21 Feedback (notification23).
Runtime@10 tìm đủ28 direct, bỏ sót cả28 indirect; các missed ranks lớn hơn40.
Context A/B của **28/28 misses đều có và trùng nhau**, nên không gán sai nguyên nhân
“thiếu/khác context”. Có91/140 slot top10 là cùng nội dung nhưng khác context
(thường web/mobile). 140 slot candidate =14 pool ×10; đây là quần thể khác với140
sample có truth nhị phân, dù hai con số tình cờ bằng nhau.

Các giả thuyết ngôn ngữ được ghi từng mẫu, có trích nội dung trong `retrieval_misses.csv`:

| Nhóm giả thuyết | Missed cases | Ví dụ |
| --- | ---: | --- |
| Khác cách diễn đạt |18 | “vào hệ thống” / “đăng nhập”; “bất kỳ thành viên” / “chỉ chủ dự án” |
| Đồng nghĩa/cụm liên quan |14 | “chỉnh lại” / “sửa”; “ghi lại” / “ghi nhận” |
| Phủ định/hạn chế gián tiếp |20 | “chỉ”, “duy nhất”, “bắt buộc”, “không cần” |
| Khác cấu trúc câu |12 | Lưu dấu vết / truy vết về sau; điều kiện trực tuyến/ngoại tuyến |

Các nhóm **chồng lấp**, không cộng thành28. Đây là analyst hypotheses, không phải nhãn
nguyên nhân được BA xác minh. Đặc biệt đề xuất CONTRADICTS của cặp “gửi thông báo ngay” /
“không làm gián đoạn” cần BA kiểm tra: thông báo im lặng có thể thỏa cả hai. Chưa sửa
nhãn đó hoặc tự coi nó là mâu thuẫn chuẩn.

Đã đo ba biến thể offline, trên cùng56 proposed positives development:

| Retrieval | Recall@5 | Recall@10 | Recall@20 | Recall@40 |
| --- | ---: | ---: | ---: | ---: |
| Runtime v1, giữ nguyên |28/56 |28/56 |28/56 |28/56 |
| Bỏ context, chỉ content |0/56 |0/56 |22/56 |28/56 |
| Scope soft penalty + endpoint diversity, dev-only |27/56 |40/56 |42/56 |42/56 |

Biến thể thử nghiệm dùng content score hiện có, giảm trọng số cặp context/segment khác
nhau xuống0,25 và cộng0,35 cho mỗi endpoint chưa được phủ; không có polarity/rule/label
gate. Tham số cố định trước phép đo, không tìm kiếm trên test. @10 tăng ròng12 positive:
tìm thêm14 indirect nhưng mất2 direct notification. Direct26/28, indirect14/28;
không che giấu regression. Rule hiện vẫn nhận diện cặp notification, nhưng đây chỉ là
retrieval experiment, **không phải kết quả Hybrid LLM**.

Đề xuất tiếp theo: BA xác nhận nhãn trước khi chọn cấu hình; tiếp tục kiểm tra diversity
và context như metadata tách biệt; khảo sát synonym/concept retrieval riêng CON hoặc
embedding offline với dữ liệu được phép. Không chỉnh dictionary/veto/weights Gap2.
Không chỉ tăng K (v1@40 vẫn50%) hoặc chỉ bỏ context (v1 content@10 kém hơn). Chưa promote
biến thể thử nghiệm, chưa đánh giá hoặc điều chỉnh theo test72 mẫu.

### Ca OTP và hai đường tạo cảnh báo

Với A “Hệ thống bắt buộc người dùng xác thực OTP khi đăng nhập” và B “Hệ thống
cho phép người dùng đăng nhập mà không cần xác thực OTP”, nếu cùng phạm vi
đăng nhập thì A bắt buộc điều kiện mà B cho phép bỏ qua. Rule hiện abstain
trên cả hai câu. A gặp marker `khi` trong bộ lọc cấu trúc điều kiện của
`recognize_intent`. B dùng “không cần” bên trong mệnh đề cho phép. Grammar
chỉ gắn polarity cho directive ở đầu request sau các prefix được hỗ trợ,
và yêu cầu một hành động chính có đối tượng nhận diện được. B không tạo được
intent theo contract đó. Đây là giới hạn nhận diện ở nhánh rule.

Regression cặp OTP đầy đủ chạy trên pool hai Feedback. Retrieval trả cặp,
rule abstain, fake classifier nhận đúng nội dung và có thể trả
`CONTRADICTS` qua contract evidence. Kiểm tra này có phạm vi luồng xử lý.
Trên pool thực tế, cặp OTP còn phụ thuộc top-K và phạm vi. Hybrid nên cho
cặp qua nhánh semantic nếu retrieval chọn được, yêu cầu dẫn chứng từ cả
A/B và trả `UNCERTAIN` khi phạm vi hay ngoại lệ chưa rõ. BA vẫn quyết định
sau khi xem cảnh báo.

### Giữ cảnh báo direct khi thử diversity

Phép đo lại chỉ dùng 168 mẫu development và cùng 56 positive đề xuất. Hai
cặp mất là `con-v1-notification-direct-1` và `con-v1-notification-direct-2`
(“Cho phép thông báo” / “Không cho phép thông báo”). Với runtime v1 chúng
xếp 3 và 4 trong pool notification, điểm 0,9666667. Với scope diversity
chúng xếp 12 và 13, content score 0,6. Trước lượt chọn thứ 10, cả hai cặp
đã có hai endpoint được phủ nên không nhận bonus. Cặp ở slot 10 có hai
endpoint mới và được cộng 0,70 dù bị giảm trọng số do khác scope. Kết quả
cho thấy trade-off của novelty ngay ở cutoff 10.

Đã thử offline hợp tập các cặp rule nhận diện được trên toàn pool với
top-10 scope diversity, dedupe theo cặp trong pool. Không dùng nhãn để
chọn ứng viên. Nhãn đề xuất chỉ dùng để tính bảng dưới đây.

| Phương án development | Tổng cặp được phủ | Direct | Indirect | Tổng positive đề xuất được phủ |
| --- | ---: | ---: | ---: | ---: |
| Runtime v1 top-10 | 140 | 28/28 | 0/28 | 28/56 |
| Scope diversity top-10 | 140 | 26/28 | 14/28 | 40/56 |
| Hợp tập rule + scope diversity top-10 | 142 | 28/28 | 14/28 | 42/56 |

`42/56` đo độ phủ của hai đường kết hợp, với 142 cặp sau dedupe. Đây là
phạm vi khác với một ranker top-10 và chưa có phán quyết LLM. Đề xuất giữ
cảnh báo direct từ rule độc lập với ngân sách LLM. Dùng retrieval diversity
cho semantic, dedupe theo cặp và snapshot, rồi đo riêng độ phủ direct,
indirect, cặp ngoài nhãn và số lượt provider dự kiến. Nếu cần tổng ngân sách
cứng cho cả hai đường, so sánh phương án dành slot rule trên development sau
khi có nhãn BA. Chưa đổi runtime, Matching Gap 2, threshold hay test split.

## 4. Chạy ba phương pháp độc lập

### Chọn retrieval và freeze từ development đã chốt

Sau khi [đối chiếu và chốt hai bản BA](contradiction_annotation_guide.md#đối-chiếu-hai-bản-review-development),
chạy từ `backend/`:

```sh
python3 -m evaluation.ba_workflow --dataset /tmp/con-reviewed-development-v2.jsonl \
  retrieval --k 10 --output /tmp/con-retrieval-development-k10.json
```

Báo cáo so runtime top-K, scope diversity top-K và hợp tập rule + scope
diversity. Chỉ dùng nhãn BA xác nhận của development. Báo cáo ghi tử/mẫu số
Recall@K, coverage trên pool ứng viên và trên các mẫu đã gán nhãn, số cặp ứng
viên ngoài annotation, ID được tìm thấy và positive bị bỏ sót. Cột Recall
của hợp tập đo độ phủ sau dedupe vì hợp tập có thể vượt K.

Precision, Recall và F1 của **semantic classification** cần prediction cache
tương ứng. Dùng `evaluation.contradictions evaluate` với dataset đã chốt và
cache riêng cho từng phương pháp. Evaluator báo ma trận TP/FP/TN/FN, P/R/F1
và coverage, tách mẫu gold UNCERTAIN khỏi ma trận nhị phân và vẫn giữ chúng
trong accounting. Báo retrieval cạnh semantic để thấy positive mất trước
classifier và để phân biệt không truy hồi, abstention, lỗi và hết budget.
Collector semantic hiện dùng retrieval runtime v1. Hai biến thể offline có
báo cáo retrieval; cần bổ sung planner/cache binding tương ứng nếu chọn một
trong hai cho thực nghiệm semantic.

Tạo JSON cấu hình ở đường dẫn riêng sau khi chốt development. Trường
`retrieval` nhận `runtime_v1`, `scope_diversity_dev_v1` hoặc
`rule_plus_scope_diversity`. Điền `k`, `model`, `provider`, `max_pairs`,
`pair_timeout_seconds`, `total_timeout_seconds`, `input_usd_per_million`
và `output_usd_per_million`. Giá chưa xác minh để null. Ghi model/version cụ
thể, không đưa API key vào tệp. Sau đó:

```sh
python3 -m evaluation.ba_workflow --dataset /tmp/con-reviewed-development-v2.jsonl \
  freeze --config /tmp/con-selected-config.json --output /tmp/con-freeze.json
python3 -m evaluation.ba_workflow --dataset /tmp/con-reviewed-development-v2.jsonl \
  verify --manifest /tmp/con-freeze.json
```

Manifest chốt hash của development đã chốt, kết quả retrieval, nội dung
nguồn held-out, config, code liên quan, phiên bản prompt và dependency chính.
Giữ manifest và SHA-256 ở nơi chia sẻ của nhóm trước khi nhận nhãn test.
Sau khi import nhãn test sang bản mới, chạy `verify` với dataset mới và cùng
manifest. Công cụ chấp nhận bổ sung trường review trên test và báo lỗi nếu
nguồn test, nhãn development, code hay cấu hình thay đổi so với manifest
đã lưu. Freeze và verify là bước offline riêng, chưa tự ràng buộc lệnh
`collect`. Trước thực nghiệm thật, đối chiếu tham số collector với manifest,
chạy dry-run để chốt ngân sách gồm cặp ngoài annotation, rồi xin phép chi phí
và dữ liệu gửi ra ngoài. Lưu prediction cache, manifest và report JSON/CSV
cùng nhau để tái lập phép đo.

`evaluate --method rule` không cần cache. `collect --method llm_only` gọi tất cả sample
của split. `collect --method hybrid` retrieve theo **runtime v1** với K đã chốt, bỏ qua
rule-positive và gọi tất cả candidate còn lại, kể cả candidate chưa có nhãn. Evaluation
chỉ chấm trên cùng sample IDs có nhãn; token/cost/latency tính **mọi call thực tế**, không
chỉ những call có sample ID. Các cặp bị retrieval bỏ sót vẫn có hàng CSV và tính FN nếu
gold positive và rule không phát hiện. Không lấy subset dễ hơn cho từng method.

Mỗi cache có dataset SHA256, split, toàn bộ evaluation IDs, method, plan, prompt/detection
versions, sample digests, errors, citations và telemetry. Cache sai method/K/version/IDs
hoặc dry-run/in-progress không được dùng làm experiment hoàn tất. LLM-only và Hybrid
có wall timing riêng. Dùng chung LLM-only cache để phân tích Hybrid vẫn được đánh dấu
`REUSED_CACHE_NOT_INDEPENDENTLY_TIMED`; không gọi đó là chạy Hybrid độc lập.

Thời gian là offline planning + sequential inference + checkpoint overhead; không phải
latency production/browser/DB. HTTP retries có thể tiêu thụ token; thiếu usage trả null.
USD chỉ tính khi usage đầy đủ và có giá input/output do người chạy cung cấp. Không tự
lookup hoặc điền giá. Stub được ghi STUB_PLUMBING_ONLY, không là semantic experiment.

### Không cần API key: audit và preflight

Chạy từ `backend/`, không dùng TEST_DATABASE_URL:

```sh
python3 -m evaluation.contradictions audit --split development \
  --allow-provisional --output /tmp/con-dev-audit

python3 -m evaluation.contradictions collect --method llm_only \
  --adapter configured --dry-run --max-pairs 200 --output /tmp/con-llm-plan.json
python3 -m evaluation.contradictions collect --method hybrid \
  --adapter configured --dry-run --k 10 --max-pairs 200 --output /tmp/con-hybrid-plan.json
```

Dry-run không tạo provider client và không cần key. Plan ghi số pair calls, unlabelled
calls và trần HTTP attempts/output tokens (2 structured ×2 transport attempts mỗi pair,
1800 output tokens mỗi HTTP request). Prompt-token/USD chưa biết. --max-pairs áp dụng
cả unlabelled calls; --timeout giới hạn mỗi pair, --total-timeout giới hạn toàn run.
Hết tổng budget ghi SKIPPED/NOT_ATTEMPTED, khác UNCERTAIN và provider failure.

Preflight development đã thực hiện: LLM-only168 pair calls; Hybrid134, gồm41 cặp có
sample label và93 cặp chưa có nhãn. 93 cặp đó vẫn có thể phát sinh token/cost, nên không
được chỉ cộng usage của41 cặp được chấm điểm. Trần transport attempts lần lượt672/536;
đây là trần kế hoạch có retry, không phải số request đã gửi. Request provider thật:0.

### Khi đã có phê duyệt chi phí và export dữ liệu

Trước tiên xác nhận đủ nhãn split, adjudicate, freeze dataset/prompt/K/code, cấu hình
LLM_PROVIDER/LLM_MODEL/LLM_API_KEY/LLM_BASE_URL trong shell riêng. Không commit key hoặc
đưa nó vào command history. Có API key **không tự có nghĩa là được phép chạy**.

```sh
# Chỉ thực hiện sau phê duyệt riêng; các lệnh này CHƯA được chạy với provider thật
python3 -m evaluation.contradictions evaluate --method rule \
  --dataset /tmp/con-reviewed-final.jsonl --split test --output /tmp/con-test-rule.json

python3 -m evaluation.contradictions collect --method llm_only --adapter configured \
  --dataset /tmp/con-reviewed-final.jsonl --split test --max-pairs 72 \
  --allow-paid --allow-external --total-timeout 1200 --output /tmp/con-test-llm.json

python3 -m evaluation.contradictions collect --method hybrid --adapter configured \
  --dataset /tmp/con-reviewed-final.jsonl --split test --k 10 --max-pairs 72 \
  --allow-paid --allow-external --total-timeout 1200 --output /tmp/con-test-hybrid.json

python3 -m evaluation.contradictions evaluate --method all \
  --dataset /tmp/con-reviewed-final.jsonl --split test --k 10 \
  --predictions /tmp/con-test-llm.json --hybrid-predictions /tmp/con-test-hybrid.json \
  --output /tmp/con-test-comparison.json
```

Có thể thêm `--input-usd-per-million` và `--output-usd-per-million` khi có bảng giá đã
xác nhận cho đúng model/thời điểm. Không có giá thì cost null. Mỗi output path phải mới;
không ghi đè một run đã có phí. Khi run bị ngắt, giữ checkpoint và điều tra; không tự
rerun toàn bộ. Thu thập tất cả sample, gồm gold UNCERTAIN, để không thiên lệch cohort.

## 5. Điều kiện trước khi đưa số liệu vào khóa luận

- BA xác nhận nhãn, lý do và certainty; xử lý các nhãn semantic còn có thể sai.
- Người gán nhãn độc lập, báo agreement/adjudication; không chứng nhận từ việc điền tên.
- Freeze hold-out72 mẫu và cấu hình; chỉ dùng development để phát triển retrieval.
- Bổ sung/đánh giá dữ liệu thực có consent và tính đại diện; các template lặp có tương quan,
  không dùng khoảng tin cậy giả định240 mẫu đều độc lập khi điều đó chưa được kiểm chứng.
- Chạy provider đã được phép, ghi model/version, latency, failures, tokens, giá/cost và
  sample denominators. Hiện chưa có kết quả semantic LLM/Hybrid hoặc số liệu test cuối.
- Giữ policy abstention/no-warning và coverage; không dùng selective100% để thay recall
  toàn tập. Báo cả số mẫu bị bỏ sót trước classification và các regression theo nhóm.

Không cần PostgreSQL cho đợt này. Không kết nối production5432 hoặc Manual55445/55450;
không migrate/reset/restart, commit/push/deploy. Các thay đổi Hybrid trước đó trong
worktree được giữ nguyên.

## 6. Artifact, thay đổi và kiểm chứng

- [Audit denominator và danh sách exclusions](../backend/evaluation/reports/reliable_dev_audit/denominator_audit.json).
- [28 mẫu UNCERTAIN đầy đủ ID/A/B/context](../backend/evaluation/reports/reliable_dev_audit/gold_uncertain_cases.csv).
- [Mọi sample/method và eligibility](../backend/evaluation/reports/reliable_dev_audit/all_sample_accounting.csv).
- [Ranking, nhóm nguyên nhân và misses](../backend/evaluation/reports/reliable_dev_audit/retrieval_misses.csv),
  [các phép đo retrieval](../backend/evaluation/reports/reliable_dev_audit/retrieval_audit.json).
- [Preflight độc lập hai phương pháp](../backend/evaluation/reports/reliable_dev_audit/experiment_preflight.json).
- [Worksheet development](../backend/evaluation/annotation/con_v1_blind/development_blind_review.csv)
  và [worksheet test](../backend/evaluation/annotation/con_v1_blind/test_blind_review.csv), tất cả nhãn còn trống.

43 tests offline PASS (evaluation hiện có, reliability mới và hybrid/provider deterministic),
Ruff app/tests/alembic/evaluation PASS, git diff --check PASS. Một warning deprecation
Starlette/httpx hiện có, không có failure. Kiểm tra CLI round-trip riêng cho LLM-only và
Hybrid dùng stub; fake provider chỉ phục vụ oracle usage/metrics, không được lưu làm
semantic experiment thật. Không chạy lại full API/PostgreSQL/frontend suite vì không
thay runtime, model DB hoặc UI. Source hashes runtime so với baseline cũ và SHA256
dataset gốc được đối chiếu không đổi; cả72 test rows/split giữ nguyên.

Các file code thay đổi trong lượt evaluation này:

```text
backend/evaluation/contradictions.py
backend/evaluation/accounting.py
backend/evaluation/review_pack.py
backend/evaluation/retrieval_audit.py
backend/evaluation/experiments.py
backend/tests/unit/test_reliable_evaluation.py
docs/contradiction_annotation_guide.md
docs/reliable_hybrid_evaluation.md
docs/hybrid_contradiction_detection.md
docs/SYSTEM_DESIGN.md
```

Kèm artifact mới trong `backend/evaluation/annotation/con_v1_blind/` và
`backend/evaluation/reports/reliable_dev_audit/`. Dataset/template/baseline report cũ
được giữ nguyên; không sửa nhãn hoặc test split để làm đẹp các số đo.
