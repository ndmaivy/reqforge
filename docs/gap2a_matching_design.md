# Gap 2A — Quantitative Feedback → User Need Matching

## Phạm vi và baseline đã audit

Đây là thư viện và bộ đánh giá offline, **chưa được gọi từ runtime pipeline**.
Không đổi prompt/schema AI, API, database, lifecycle hay UI. Gap 2B/2C cần review riêng.

Luồng hiện tại:

```text
AnalysisService.start_feedback_analysis: quyền EDITOR → reservation → input IDs/prompt version
  → worker claim/lease → dispatcher._analyze_feedback → lock Feedback NEW
  → AIClient.analyze_feedback(project, feedback, eligible existing_needs)
  → CandidateNeed.matched_existing_need_id do LLM chọn
  → kiểm tra ID/Project, chỉ match CANDIDATE/CONFIRMED
  → UserNeedService.link_feedback HOẶC create_candidate
  → FeedbackNeedLink → ANALYZED → fenced transaction commit
  → BA Confirm/Reject → ReviewDecisionEvent
```

Bằng chứng source:

- `backend/app/ai/prompts/feedback_analysis.py`: `feedback_analysis_v3`, semantic instruction
  “same underlying problem or goal”; chưa có score/threshold Feedback → Need.
- `backend/app/ai/schemas/feedback_analysis.py`: `CandidateNeed` có confidence và ID matching;
  chưa có bốn thành phần cấu trúc, score components hoặc policy version.
- `backend/app/modules/analysis/dispatcher.py`: `_analyze_feedback` kiểm tra ID và eligibility,
  chưa xác minh semantic match. `output_json` giữ candidate outputs và mapping thực tế;
  input snapshot chỉ giữ request/IDs/version, chưa snapshot đầy đủ existing-Need context cho flow này.
- `backend/app/modules/needs/service.py`: `link_feedback` giữ lifecycle/confidence/proposal source
  gốc của existing Need; `create_candidate` lưu confidence và source AnalysisRun cho Need mới.
- `backend/app/db/models/feedback_need_link.py`: đã có `relevance_score` nullable nhưng các flow
  trên không gán score. Không tái định nghĩa field này trong Gap 2A.
- `dispatcher._persist_similarity`: SequenceMatcher 0.85 là Feedback ↔ Feedback, không phải matching.
- Gap 1 dùng `validation_evidence.py/lexical_dice_v1` để retrieve Feedback cho Validation;
  thuật toán đó không thực hiện Feedback → Need matching và không được chỉnh trong task này.
- `input_guards.py`, `leases.py` giữ reservation, recheck, claim/fencing và atomic publication.
  Chưa thay bất kỳ đoạn runtime nào trong các file này.

## Biểu diễn có cấu trúc, có căn cứ

`SemanticFrame` lưu raw source, normalized source, extractor version và các nhóm:

| Nhóm | Nội dung | Không xác định |
| --- | --- | --- |
| objects | Đối tượng/chức năng được nhắc trực tiếp | Tuple rỗng + `unknown_object` |
| actions | Hành vi mong muốn, phân biệt authenticate/unlink/delete… | Tuple rỗng + `unknown_action` |
| goals | Mục tiêu có câu chữ rõ, như không cần tạo mật khẩu | Tuple rỗng; không tự suy ra mục tiêu |
| contexts | Điều kiện có dimension/value, như online/offline, before/after, từng/toàn bộ | Tuple rỗng |

Mỗi concept có `quote` là substring **của normalized source**, đồng thời giữ source gốc để audit.
Polarity là AFFIRMED/NEGATED/UNKNOWN, gắn với hành động chính. “Không thể đăng nhập” không được
đồng nhất với chủ đích “không muốn đăng nhập”. Phủ định chưa xác định phạm vi buộc review.
Thành phần không nhận diện không được tự điền từ dự đoán hay confidence.

Phiên bản đầu dùng phrase recognizer có từ điển VI/EN nhỏ, `grounded_phrase_vi_v1`, không gọi LLM.
Alias nhiều cách diễn đạt được quy về concept backend sở hữu; chọn phrase dài nhất khi overlap
để “xóa liên kết” không thành hai hành động “xóa” và “liên kết”. Mệnh đề mục tiêu/điều kiện được
tách khỏi hành động chính nếu prefix đã có hành động. Từ nội dung chưa giải thích được gây review,
tránh bỏ qua khác biệt “báo cáo tài chính” và “báo cáo y tế”.

Đây là baseline nhận diện phạm vi hẹp, **không phải bộ hiểu ngữ nghĩa tổng quát**. Bộ từ điển,
function words, tách mệnh đề và polarity là heuristic phải version cùng extractor. Các câu dài,
mỉa mai, phủ định lồng nhau hoặc miền nghiệp vụ mới vẫn cần BA/thiết kế extraction tiếp theo.

Normalization: NFKC → casefold → `đ` thành `d` → NFKD bỏ combining marks → Unicode word tokens →
gộp whitespace. Điều này hỗ trợ dữ liệu có/không dấu, nhưng có nguy cơ nhập nhằng từ đồng dạng
khi bỏ dấu; không phải bằng chứng hiểu đúng mọi câu tiếng Việt.

## Công thức định lượng

Phiên bản `structured_dice_vi_v1`:

```text
D(A,B) = 2 × |A ∩ B| / (|A| + |B|)
D = 0 nếu một trong hai tập rỗng, kể cả khi cả hai cùng rỗng.

S_raw = 0.35 D(objects) + 0.40 D(actions)
      + 0.10 D(goals)  + 0.10 D(contexts) + 0.05 D(lexical_features)

S = 0 nếu có veto mâu thuẫn; ngược lại S = S_raw.
```

Objects/actions/goals/contexts so sánh **concept sets được phrase recognizer nhận diện**.
Lexical features là unigram + adjacent bigram sau normalization và bỏ function words;
không bỏ phủ định. Lexical overlap chỉ chiếm 5%, không được gọi là semantic confidence.

Trọng số là lựa chọn thiết kế thử nghiệm: 75% cho đối tượng/hành động; 20% cho mục tiêu/ngữ cảnh;
5% cho câu chữ. Chưa học hoặc tối ưu trọng số trên dữ liệu thực tế. Không renormalize khi thiếu
field; field thiếu nhận 0 điểm, không nhận “điểm giống nhau vì cùng thiếu”. Vì vậy self-match
chỉ có object/action có thể đạt 0.8, không nhất thiết 1.0.

Tính bằng Fraction, cộng trước rồi round half-up đến bảy chữ số bằng integer arithmetic.
Kết quả không phụ thuộc Decimal context của thread. Score components và `weighted_score`
trước veto được giữ riêng để giải thích. Không dùng SequenceMatcher hoặc AI confidence.

## Veto và ba vùng quyết định

`conservative_match_v1` áp dụng guard trước threshold:

1. Object rõ nhưng disjoint, hai hành động đơn rõ nhưng khác nhau, polarity đối lập hoặc cùng
   context dimension có giá trị xung đột → loại candidate, score 0, giữ nguyên nguyên nhân.
2. Thiếu thông tin, compound action/context, phạm vi object chưa rõ, context thiếu một phía,
   mục tiêu rõ khác nhau hoặc phần câu chưa nhận diện → NEEDS_REVIEW. Không ép thành NO_MATCH.
3. Với candidate không bị loại và không có uncertainty:
   - S ≥ match threshold và top-1/top-2 gap **lớn hơn** minimum margin → MATCH.
   - S ≥ match threshold nhưng gap ≤ margin → NEEDS_REVIEW, kể cả tie tuyệt đối.
   - Review threshold ≤ S < match threshold → NEEDS_REVIEW.
   - S < review threshold → NO_MATCH.
4. Không có candidate → NO_MATCH, không tạo ID hoặc entity. Khi toàn bộ candidate bị loại nhưng
   thiếu object/action để kết luận, trả NEEDS_REVIEW không có proposed Need.

Các nhãn là **khuyến nghị matching**, không phải lifecycle UserNeed và không tự tạo/link Need.
Mục đích là hạn chế false merge; review nhiều hơn là trade-off được báo cáo riêng.

## Ranking, top-k và replay

Score toàn bộ candidate snapshot do caller cung cấp, sort `score DESC, need_id ASC`.
Không early-stop, không lexical prefilter làm mất candidate, không random. Vetoed candidates
vẫn xuất hiện với score 0 để audit, nhưng không được chọn cho đề xuất. So sánh top hai viable
trước khi cắt top-k báo cáo, kể cả k=1; k không phải semantic threshold.

`MatchingPolicy` yêu cầu tường minh match/review threshold, margin, candidate_limit, calibration ID.
Không thêm global runtime config ở 2A. Evaluation dùng k bằng số candidate lớn nhất trong tập
development (hiện là 2), không phải giới hạn production đề xuất. Ít candidate hơn k lấy hết.

Snapshot trả về raw/normalized frames, Need IDs, score components, reason codes, versions, policy
và SHA-256 của raw input/candidate set đã sort/config. Đổi thứ tự candidate không đổi replay;
đổi config thay fingerprint. Đây là output **trong bộ nhớ**, chưa được ghi AnalysisRun/DB.

Nếu 2B bổ sung LLM extraction, phải lưu output extraction và candidate snapshot. Replay cùng
snapshot extraction có thể deterministic; gọi LLM lại trên text không được hứa cho cùng kết quả.

## Dataset và chọn threshold

`backend/tests/fixtures/need_matching_vi.json`: 62 ví dụ **giả lập do người triển khai biên soạn**,
có positive/negative/hard-negative, phủ định, ngữ cảnh, thiếu thông tin và nhiều candidate.
Nhãn không do BA/người dùng thật adjudicate. Mỗi MATCH chỉ rõ target, để chọn nhầm Need vẫn tính
false merge. 30 development dùng chủ yếu authentication/profile; 32 held-out dùng các miền
history/reminder/report/file/notification. Đây là engineering holdout, không phải nghiên cứu
độc lập/blind evaluation; bộ quy tắc và dữ liệu do cùng người triển khai biên soạn.

Grid search chỉ đọc development: cutpoints là các score/gap đã quan sát và biên 0/1.
Thứ tự mục tiêu: ít false merge nhất → nhiều TP nhất → accuracy ba nhãn → ít false split nhất →
cutoffs cao hơn → margin nhỏ nhất cần thiết. Không đọc held-out labels để fit policy.

Kết quả thử nghiệm hiện tại, **chưa calibrated trên dữ liệu người dùng**:

- Match threshold: **0.7625000**.
- Review threshold: **0.6388889**.
- Minimum top-1/top-2 margin: **0.0285714**.

Không có hard-coded runtime default cho các số này. Tham số được CLI dựng lại từ dataset.
Kết quả và dataset hash được lưu ở [evaluation summary](gap2a_evaluation_summary.json).
Nhiều ambiguity bị semantic guard chặn trước threshold; dữ liệu chưa đủ chứng minh review cutoff
hoặc margin là tốt nhất. Không dùng kết quả này làm cam kết production precision.

| Metric | Development (30) | Held-out (32) |
| --- | ---: | ---: |
| Correct MATCH / predicted MATCH | 11/11 | 9/9 |
| Match precision | 100% | 100% |
| Match recall | 100% (11/11) | 75% (9/12) |
| False merge, gồm chọn nhầm target | 0 | 0 |
| False split (MATCH bị NO_MATCH) | 0 | 0 |
| MATCH chuyển sang NEEDS_REVIEW | 0 | 3/12 |
| Accuracy ba nhãn, có kiểm tra target | 100% | 87.5% |
| Tỷ lệ khuyến nghị MATCH/NO_MATCH | 66.67% | 56.25% |

Precision = correct target MATCH / mọi predicted MATCH (kể cả MATCH sai target/AMBIGUOUS).
Recall = correct target MATCH / mọi gold MATCH. False split chỉ tính gold MATCH → NO_MATCH;
deferred matches được thống kê riêng, không giấu trong mẫu số. Mẫu số 0 trả null, không tự gán 100%.
Held-out còn 1 NON_MATCH bị chuyển review, không bị ghép sai. Không tune rules/weights để ép các
case held-out còn lại PASS; cần tập nhãn BA lớn hơn, có domain split trước khi production.

Ví dụ thực đo: Google login paraphrase trong yêu cầu nhận S=0.7625 (object=1, action=1,
goal=0, context=0, lexical=0.25). Login đối đầu unlink có S_raw=0.35625 nhưng bị veto → S=0.
Hai candidate Google login có S=0.8 và 0.775 → review vì gap 0.025 ≤ margin thử nghiệm.

## Reproduce và kiểm thử

Từ `backend/`, chạy offline, không cần database hoặc provider:

```sh
python3 -m app.modules.analysis.need_matching.evaluation \
  --dataset tests/fixtures/need_matching_vi.json \
  --output /tmp/reqforge-gap2a-evaluation.json
```

Unit tests kiểm tra công thức, missing fields, veto, paraphrase, Unicode/có-không dấu, near tie,
threshold boundary, invalid config, candidate permutation, multi-thread và Decimal context,
snapshot serialization, calibration split, chọn sai target, null denominator và immutable result.
Full backend regression chỉ chạy SQLite/stub trong lượt 2A; PostgreSQL-specific tests được skip.
Chưa xác minh bằng AI provider thật hoặc browser UI matching (chưa có integration).

Verification của mốc 2A: 38 unit tests mới PASS; toàn backend 223 PASS/42 PostgreSQL SKIPPED,
branch coverage 91.16%; Ruff và diff whitespace check PASS. Frontend hiện tại 33 tests PASS,
typecheck/build PASS; không đổi frontend. Chưa chạy lại PostgreSQL trong mốc thư viện thuần này.

## Điểm phải chốt trước Gap 2B

- Cần thêm dữ liệu BA thật, định nghĩa nhãn/đồng thuận và đánh giá theo miền dự án. Chỉ có 9 MATCH
  prediction trong held-out; precision 100% ở đây không chứng minh ngưỡng phù hợp deployment.
- Chọn có tiếp tục baseline từ điển bảo thủ hay bổ sung LLM trích xuất quote có kiểm tra grounding.
  Không cho LLM tự gán canonical concepts/score rồi coi đó là backend verification.
- NEEDS_REVIEW cần proposal persistence và cách BA chọn existing Need hoặc tạo Need mới. Không
  tự link/create provisional Need chỉ để giữ flow cũ, vì có thể tạo duplicate hoặc ghép sai.
- 2B phải snapshot Feedback/Need title+description/candidate eligibility và policy theo run,
  lưu proposal/provenance trong transaction có fencing. `relevance_score` hiện tại không đủ lưu
  mọi candidate, uncertainty, policy hoặc quyết định chưa được chấp nhận; không ghi đè legacy links.
- Chốt candidate cap/operational scaling riêng; baseline scan O(N), không dùng k để bỏ qua tie.
  API caller phải project-scope và lọc CANDIDATE/CONFIRMED; pure scorer không phải authorization layer.

Manual E2E sau 2B/2C: paraphrase Google login → đúng đề xuất; login/unlink → không match;
hai candidate sát nhau → BA chọn; unknown → review; kiểm tra score khác AI confidence;
retry/crash/concurrency không ghi proposal/link trùng; Confirm/Reject và Gap 5 history giữ nguyên.
Hiện tại chỉ review offline report và rule traces; UI runtime vẫn dùng flow cũ.
