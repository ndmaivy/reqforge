# OCR cho ReqForge

## MVP đã triển khai

Import Preview ưu tiên text layer theo từng trang PDF. Khi người dùng bật OCR
cục bộ và trang thiếu ký tự chữ hoặc số trong text layer, worker dùng PDFium
render ở 300 DPI và Tesseract 5 `vie+eng` để nhận dạng. PDF hỗn hợp giữ thứ tự
trang và chỉ OCR các trang đủ điều kiện. Text layer lỗi nhưng vẫn có ký tự chữ
hoặc số có thể lọt qua kiểm tra này.

Các dòng OCR mặc định bỏ chọn. Preview hiển thị số trang và cảnh báo kiểm tra
nội dung, ranh giới và độ tin cậy thấp. BA chọn dòng và chỉnh nội dung trước
khi Confirm. Batch dùng provenance hiện có để giữ tên/hash file, số trang,
phương thức OCR và hai giá trị văn bản trước/sau chỉnh sửa. Confirm dùng cùng
token ký và chống replay như các định dạng khác. Không cần migration.

OCR kế thừa kích thước upload, giới hạn văn bản, số trang PDF và số dòng Preview.
Mỗi lượt tối đa 10 trang OCR, 12 triệu pixel/trang, 12 giây cho một lần nhận dạng
trang và 90 giây cho worker. Tesseract chạy với một luồng OpenMP. Worker giữ
giới hạn CPU/bộ nhớ của parser hiện có và hai slot xử lý tài liệu dùng chung.
PDF raster giữ trong RAM. Trang không nhận được chữ có cảnh báo nếu các trang
khác có kết quả. Tài liệu hoàn toàn không có chữ trả lỗi, không tạo bản ghi.

### Bật và kiểm thử trên môi trường riêng

Cài Tesseract 5 và dữ liệu `vie`, `eng` trên máy chạy backend. Kiểm tra cả
hai mã bằng `tesseract --list-langs`. Từ `backend/`, cài phần phụ thuộc OCR
bằng `python3 -m pip install -e '.[dev,local-ocr]'`. Khi khởi động backend
TEST riêng, bật `IMPORT_PDF_OCR_ENABLED=true`. Flag mặc định tắt. Trong Import
Preview, chọn PDF rồi đánh dấu **Dùng OCR cục bộ cho trang PDF thiếu văn bản đọc được**.

Tạo bộ mẫu tổng hợp từ văn bản tham chiếu có sẵn. Chọn một font hỗ trợ dấu
tiếng Việt. Lệnh tạo mẫu dùng thư mục đầu ra mới.

```sh
cd backend
python3 -m evaluation.ocr_benchmark generate /tmp/reqforge-ocr-samples \
  --font '/System/Library/Fonts/Supplemental/Arial.ttf'
```

| Bài | Thao tác | Kỳ vọng |
| --- | --- | --- |
| Scan một trang, có dấu | Preview `scan-one.pdf` với OCR | Hiện ứng viên trang 1, cảnh báo OCR và checkbox bỏ chọn. So chữ/dấu với file tham chiếu. |
| Scan nhiều trang | Preview `scan-multiple.pdf` | Thứ tự và số trang đúng, từng ứng viên có thể chọn riêng. So từng ranh giới Feedback với tham chiếu. |
| Scan chất lượng thấp | Preview `scan-low-quality.pdf` | Kiểm tra cảnh báo và đánh dấu lỗi nhận dạng thực tế. Thử chọn một dòng, sửa chữ sai và bỏ qua dòng không dùng. |
| Scan trắng | Preview `scan-blank.pdf` | Báo không có văn bản đọc được. Không có batch hoặc Feedback mới. |
| PDF text | Preview [mẫu PDF text tiếng Việt](manual_e2e/imp_con_file/23_text_multi_page_vi.pdf) khi đã tích OCR | Đọc text layer bằng parser cũ. Các trang có text không chạy Tesseract. |
| Confirm và provenance | Kiểm tra History sau Preview, rồi chọn và sửa một ứng viên OCR, Confirm | Chỉ Confirm mới tạo một batch. Chi tiết giữ nội dung đã sửa, bản trích xuất gốc và số trang. Retry cùng preview không tạo bản sao. |
| Thiếu dependency | Dùng backend TEST riêng thiếu Tesseract hoặc thiếu `vie`/ `eng` | Preview báo lỗi tương ứng để người dùng biết cần cài gì. |

### Kết quả nghiệm thu OCR Manual E2E

**8/8 PASS** theo tổng hợp xác nhận của người dùng và kiểm tra kỹ thuật trên
môi trường OCR TEST riêng `5181/18007`. Bảng ghi phạm vi bằng chứng hiện có
cho từng bài. Trình duyệt do người dùng kiểm thử. API smoke và automated tests
có kết quả riêng.

| Bài | Kết quả | Bằng chứng |
| --- | --- | --- |
| 1. Scan một trang có dấu | PASS | Người dùng kiểm thử UI. API Preview với Tesseract thật trả HTTP 200, hai ứng viên tiếng Việt ở trang 1, cả hai bỏ chọn mặc định. |
| 2. Scan nhiều trang | PASS | Người dùng kiểm thử UI. Smoke với Tesseract thật trả đủ ba ứng viên đúng thứ tự và số trang. |
| 3. Scan mờ | PASS | Người dùng kiểm thử UI. Smoke với Tesseract thật có cảnh báo độ tin cậy thấp và trả một ứng viên trên hai mục chuẩn. PASS áp dụng cho luồng cảnh báo và rà soát. |
| 4. PDF trắng | PASS | Người dùng kiểm thử UI với `scan-blank.pdf`. Kiểm tra file xác nhận một trang, không có text trích xuất được và ảnh toàn pixel trắng. Smoke trả `OCR_NO_TEXT`. `25_scan_no_text.pdf` có chữ trong ảnh nên không dùng cho bài này. |
| 5. PDF text tiếng Việt | PASS | Người dùng kiểm thử UI. `23_text_multi_page_vi.pdf` có text layer ở cả hai trang. Smoke riêng trên `text-control.pdf` dùng parser text ngay cả khi bật tùy chọn OCR. |
| 6. Chọn, sửa, Confirm và provenance | PASS | Người dùng hoàn tất luồng UI. Kiểm tra Test 8 xác nhận Project này có một Feedback và một Batch. Regression API kiểm tra bản trích xuất, số trang, phương thức OCR và nội dung sau chỉnh sửa. |
| 7. Xử lý thiếu dependency | PASS | Phần kiểm tra kỹ thuật của checklist. Regression xác nhận thiếu Tesseract trả `OCR_UNAVAILABLE` và server tắt OCR trả `OCR_DISABLED`. Chưa có bằng chứng Browser riêng cho từng biến thể thiếu `vie` hoặc `eng`. |
| 8. Confirm Import idempotency | PASS | Kiểm tra API trên Project riêng. Một Preview, hai POST Confirm với cùng payload và preview token. Cả hai trả HTTP 201 và response giống hệt. |

**Biên nhận Test 8.** Project `f03bcd76-8fbb-459d-b3b1-dbdb90955087` có số
Feedback/Batch lần lượt **0/0 → 1/1 → 1/1** trước Confirm, sau Confirm đầu và
sau retry. Toàn SQLite OCR TEST ghi nhận **1/1 → 2/2 → 2/2**. Retry trả
`imported_count: 1`, Feedback `8e7d1519-f6d3-4e26-8d71-e90879993f20` và Batch
`da76c1da-3c13-4436-a2d3-eb2e316ce3c0`. Toàn bộ bản ghi Feedback và Batch của
Project Test 6 giữ nguyên qua đối chiếu trước/sau.

**Automated regression lúc triển khai.** Backend SQLite **680 PASS, 82 SKIP**,
branch coverage **92,16%**. Frontend **245 PASS**, typecheck, build và Ruff PASS.
Regression API OCR dùng kết quả nhận dạng giả lập để kiểm tra persist và replay.
Các số này có phạm vi riêng với Browser UI và smoke Tesseract thật.

### Đo nhận dạng và tách Feedback

`python3 -m evaluation.ocr_benchmark score reference.json predictions.json`
nhận hai mảng JSON theo trang. Mỗi dòng tham chiếu có `id`, `text` là văn bản
chép từ ảnh, và `feedback` là mảng mục chuẩn. Prediction dùng cùng ID, thêm
`status` (`ok`, `blank`, `error`, `timeout`, `missing`). Dòng `ok` có
`text` nhận dạng và `feedback` từ bước tách ứng viên trước khi BA sửa.

Giữ cùng quy ước tiêu đề, số thứ tự và dấu câu trong hai trường `text`. Để đo
riêng nhận dạng, dùng văn bản OCR trước bước tách Feedback. Để đo toàn pipeline,
có thể dùng nội dung ghép từ Preview và bản tham chiếu cùng quy ước. Script báo
micro CER/WER giữ dấu và hoa/thường, chuẩn hóa NFC/khoảng trắng, dùng token tách
bằng khoảng trắng cho WER và đếm exact Feedback match theo từng trang. Trang
thiếu hoặc lỗi tính là văn bản bị xóa. Báo cáo số trang theo status để đọc kết quả
cùng coverage. Exact match còn chịu ảnh hưởng của lỗi chữ, vì vậy so ranh giới
và thứ tự đọc riêng khi review. Đánh giá chỉnh sửa/Confirm bằng bài Manual.

Scan mờ, tài liệu nhiều cột, bảng phức tạp và chữ viết tay cần BA rà kỹ. MVP
dùng dòng/đoạn từ Tesseract và dấu đầu mục để nhóm, chưa có thao tác split/merge
trong Preview hoặc lưu bounding box. Bằng chứng trên bộ mẫu tổng hợp có phạm vi
smoke test. Để kết luận chất lượng cần tập scan có bản chép độc lập và ngưỡng
nghiệm thu được chốt trước.

### Kết quả smoke trên mẫu tổng hợp

Tesseract 5.5.0 `vie+eng` chạy trong container Linux ARM64 tạm. Scan rõ một
và nhiều trang giữ đủ 5 ứng viên và đúng số trang. Scan mờ chỉ trả 1 ứng viên
so với 2 mục chuẩn và có cảnh báo độ tin cậy thấp. Scan trắng trả `OCR_NO_TEXT`.
PDF control đọc được text layer ngay cả khi bật OCR.

Trên 4 trang có chữ, so văn bản **ghép từ Preview** với tham chiếu đã bỏ số
thứ tự cho CER **9/269 (3,35%)**, WER **8/62 (12,90%)**. Có 4 khớp chính xác
trong 6 ứng viên và 7 mục chuẩn. Trang trắng được thống kê riêng. Đây là số đo
end-to-end trên mẫu tổng hợp nhỏ. CER/WER riêng cho output thô và chất lượng
trên corpus scan đại diện vẫn chưa được đo.

## Thiết kế ban đầu

Ngày nghiên cứu: 2026-12-02. Không cài engine/model OCR, không chạy benchmark hoặc gửi
tài liệu người dùng tới cloud. Các nhận xét về độ phức tạp tích hợp là đánh giá thiết kế;
không có số CER/WER/latency thực nghiệm của ReqForge ở thời điểm này.

## Hiện trạng trước khi triển khai

`backend/app/modules/feedback/file_extraction.py` dùng pypdf lấy text/layout, chưa có
OCR. PDF image-only trả `PDF_OCR_REQUIRED`; PDF hỗn hợp giữ text và cảnh báo
`PDF_OCR_PAGE_n`. Multi-column hiện được cảnh báo và bỏ chọn tự động. Không đổi hành vi
này trong đợt xác minh. `import_preview.py` đã có preview không ghi Feedback, chữ ký
rows_digest gắn user/project, chỉnh content/bỏ dòng và confirm atomic/replay-safe.

`FeedbackSourceLocation` hiện chưa chứa bbox/column/engine; Preview chỉ cho chỉnh content
của row đã trích xuất, không có thao tác split/merge hay thêm row tùy ý. Vì vậy không thể
chỉ nối output OCR vào API cũ rồi tuyên bố có provenance vùng ảnh và sửa boundary đầy đủ.
Cần thiết kế version mới và regression riêng trước triển khai.

## So sánh lựa chọn

| Phương án | Tiếng Việt, scan và layout | Tách Feedback/Preview | Local, tốc độ và chi phí |
| --- | --- | --- | --- |
| Tesseract 5 LSTM `vie+eng` + PDF renderer | Có traineddata `vie`; cần đo dấu tiếng Việt trên scan thật. Nhận ảnh, hOCR/TSV có vị trí; PDF scan phải rasterize. Deskew/PSM ảnh hưởng segmentation, nhiều cột vẫn cần kiểm tra thứ tự. | Dùng block/line/bbox + bullet/số thứ tự/khoảng cách, không coi một dòng OCR là một Feedback. Chuyển thành candidate hiện có, bắt buộc review. | CPU local, không phí API; mất tài nguyên render/OCR. Dễ bắt đầu hơn hệ layout nhiều model theo đánh giá tích hợp; chưa đo giây/trang. [Dữ liệu ngôn ngữ](https://tesseract-ocr.github.io/tessdoc/Data-Files-in-different-versions.html), [output/CLI](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html), [quality](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html). |
| PaddleOCR, pin bản và model có `lang=vi` | Tài liệu PP-OCRv5 Latin model liệt kê Vietnamese. OCR text boxes chưa tự giải quyết thứ tự cột/tables; PP-Structure là pipeline layout khác cần đánh giá. Không lấy benchmark đa ngôn ngữ của hãng làm CER tiếng Việt ReqForge. | Cần adapter, layout-order và segmenter; cùng Preview contract. | Local CPU/GPU, tải model và thêm dependency/runtime; không phí API local. Chưa xác minh tương thích/performance macOS ARM hay môi trường deploy. [Multilingual models](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.en.md). |
| Docling + OCR backend được chọn | Có pipeline PDF layout/reading order/table và chạy local. Tiếng Việt phụ thuộc OCR backend/model; không mặc định mọi backend nhận `vi` tốt. | Document tree hữu ích cho nhiều cột nhưng vẫn cần định nghĩa ranh giới Feedback và mapping provenance. | Nhiều model/pipeline hơn adapter tối thiểu; cần đo RAM/cold start/CPU. Không chọn chỉ vì kết quả demo. [Dự án chính thức](https://github.com/docling-project/docling). |
| Google Cloud Vision document text detection | Có tiếng Việt và PDF/TIFF OCR; trả cấu trúc/vị trí, vẫn cần kiểm tra reading order/boundary trên dữ liệu riêng. | Chuyển output về candidate, giữ model/request provenance; không tự tạo Feedback. | Không chạy local; cần export consent, credentials, network, tính tiền theo dịch vụ và storage. Không gọi trong đợt này, không điền giá chưa xác nhận. [Language support](https://docs.cloud.google.com/vision/docs/languages), [PDF workflow](https://docs.cloud.google.com/vision/docs/pdf). |

Không có phương án nào có thể tự suy ra boundary nghiệp vụ từ việc nhận đúng ký tự.
Tốc độ thực tế phải đo trên cùng CPU, DPI, trang, concurrency và trạng thái warm/cold;
không dùng con số từ phần cứng/model khác để xếp hạng trực tiếp.

## MVP đề xuất

Chọn **Tesseract 5 local + vie/eng + rasterization PDFium trong process riêng** làm
baseline MVP có giới hạn. Đây là đề xuất về phạm vi khóa luận, chưa phải kết luận engine
chính xác nhất. Đối chiếu PaddleOCR nếu baseline không đạt tiêu chí trên development.

1. Người dùng chọn OCR rõ ràng khi Preview báo scan, feature flag mặc định OFF. Không OCR
   ngầm khi refresh, không auto chuyển sang LLM/cloud, không đọc tài liệu ngoài upload.
2. Preflight PDF bằng giới hạn/chặn active content hiện có; xác định từng trang text,
   image-only hoặc hỗn hợp. Trang text giữ extractor cũ; OCR chỉ vùng/trang cần thiết,
   không nhập trùng text layer và OCR. Text-layer quá ít/kém cần người dùng xác nhận.
3. Render từng trang tuần tự bằng PDFium ở 300DPI ban đầu, đóng bitmap/page ngay sau dùng.
   PDFium không thread-safe; dùng process thay thread để parallel nếu sau này cần.
   [Giới hạn và API renderer](https://pypdfium2.readthedocs.io/en/stable/python_api.html).
4. Deskew/rotation có ghi tham số; giữ ảnh gốc và tọa độ gốc để đối chiếu. TSV/hOCR →
   blocks/lines/words, Unicode NFC giữ dấu, không tự sửa từ phủ định theo dictionary/LLM.
5. MVP bảo đảm nội dung in, một cột hoặc hai cột rõ ràng có gutter. Nhóm line trong từng
   cột rồi top-to-bottom; không sort toàn trang chỉ theo y vì sẽ trộn cột. Heuristic cột
   và threshold chốt trên dev. Layout mơ hồ, bảng/phức tạp/viết tay: cảnh báo, bỏ chọn và
   yêu cầu sửa/review hoặc báo ngoài phạm vi; không tuyên bố hỗ trợ đầy đủ.
6. Tách theo bullet/number/question code, khoảng cách và paragraph geometry. Wrapped line
   nối trong cùng paragraph/cột; heading/header/footer đánh dấu bỏ chọn. Không tách mù
   theo mỗi dòng hoặc mỗi dấu chấm. Không nối qua trang nếu thiếu bằng chứng.
7. Adapter tạo row candidates với content, page, vị trí, warnings. Mọi row OCR ban đầu
   `selected=false`, chỉ nhập khi người dùng chọn/xác nhận. Cần thiết kế bổ sung location
   schema/extraction version và UI warnings trước triển khai; không đặt tọa độ vào notes
   hoặc metadata người dùng để né schema. Nếu boundary sai cần split/merge thì yêu cầu
   sửa nguồn/chia file trong MVP; không âm thầm bỏ Feedback.
8. Token ký file hash, original OCR row digest và version/model hash; confirm reuse luồng
   atomic/idempotent hiện có. Giữ original OCR text khác edited content, origin bất biến,
   batch history và Undo guards. Không xem OCR confidence là xác suất đúng đã hiệu chỉnh.

Đề xuất trần thử nghiệm ban đầu, chưa đo/áp dụng: 10 trang OCR, 12MP/trang, 120MP/document,
500 candidates, CPU local một OCR job tại một thời điểm, wall-time90s/document. Byte/text
limit giữ hiện hành hoặc siết hơn. Đây là cấu hình OCR riêng: không tự tăng timeout20s
của parser hiện tại. Process có RAM/CPU cap, timeout/cancel/error không confirm một phần.
Model/dependency pin và tải trước offline; ghi model hash, license của engine/model/renderer
trước khi đóng gói. Kiểm tra macOS ARM/Linux và giới hạn Render trước lựa chọn deploy.

## Đánh giá thực nghiệm riêng cho OCR

Chuẩn bị khoảng 40–60 trang có quyền sử dụng: text PDF control, scan rõ, thấp DPI, lệch,
dấu tiếng Việt/Việt-Anh, một/hai cột, danh sách nhiều dòng, header/footer và mixed PDF.
Tách theo **document gốc**, không theo trang để cùng tài liệu không lọt dev/test. Người
đánh giá chép chuẩn và đánh dấu từng Feedback, vùng ảnh, thứ tự đọc; review/adjudicate.
Không dùng output OCR/LLM tự động làm bản chuẩn. Không lấy 240 cặp contradiction làm
OCR corpus: đó không phải dữ liệu ảnh hay ground truth segmentation.

Với khoảng cách Levenshtein có substitution S, deletion D, insertion I:

- `CER=(S+D+I)/N_char_gold`; NFC, giữ dấu và hoa/thường trong metric chính, công bố quy
  tắc whitespace/punctuation. `N=0` ghi riêng, không chia0. CER có thể lớn hơn1.
- `WER=(S+D+I)/N_word_gold`; primary word tokenization bằng whitespace cho tiếng Việt
  (thực chất đơn vị âm tiết), ghi rõ; nếu dùng word segmenter phải pin version và báo
  metric khác, không đổi tokenization để làm đẹp kết quả.
- Micro CER/WER cộng edit counts/denominator; macro là trung bình trang, báo cả hai và
  số trang lỗi/bỏ sót. Failure/timeout không biến thành CER0; ghi coverage. Với trang
  gold không rỗng và extraction failure, tính toàn bộ text bị xóa trong end-to-end.
- Boundary precision/recall/F1: gold boundaries theo thứ tự; primary exact boundary,
  secondary dung sai một dòng. Boundary alignment dựa vùng/line gold; sai reading order
  báo riêng, không chỉ dựa char offsets dễ dịch do OCR lỗi. One-to-one matching.
- Exact Feedback precision/recall/F1: một predicted block phải khớp một gold Feedback
  và không merge/split. Tính cả thừa/thiếu, báo over/under-segmentation; thêm overlap
  bbox IoU>=0,8 như metric phụ, chốt threshold trên dev. Không dùng chỉ count accuracy.
- Báo tỷ lệ trang đúng thứ tự cột, tài liệu hoàn chỉnh không bỏ trang, số row cần sửa,
  thời gian BA sửa/review và exact match sau sửa **tách** chất lượng raw OCR.
- Latency p50/p95/trang và/document, cold/warm, total wall/RAM, timeout/error/page coverage,
  hardware/DPI/model/checksum. Cost local là tài nguyên/ops, không giả định bằng0 tổng chi
  phí; cloud cost chỉ có khi chạy được phép và có usage/bảng giá thật.

Acceptance gate cần BA chốt trước benchmark; ví dụ mục tiêu dev **đề xuất** CER<=5%,
boundary F1>=0,90 trên scan rõ một cột, không silent page loss. Chưa có đo để nói đạt.
PDF khó vẫn có thể ngoài MVP dù nhóm đơn giản đạt. Freeze cấu hình trước hold-out và
báo từng nhóm, không tối ưu threshold trên test.

## Việc cần duyệt trước triển khai

Chốt corpus/quyền sử dụng và tiêu chí, spike offline so sánh hai engine trên dev, chốt
resource budget/provenance contract, rồi mới thay parser/schema/UI theo đợt riêng có
regression Import Preview/History/Undo. Không tạo migration hoặc thay luồng import trong
đợt tài liệu này. OCR không là điều kiện để gán nhãn/evaluate Hybrid trên text hiện có.
