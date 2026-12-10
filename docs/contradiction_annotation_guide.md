# Hướng dẫn BA gán nhãn cặp Feedback

Dùng bản sao của `backend/evaluation/annotation/con_v1_blind/development_blind_review.csv`
và `test_blind_review.csv`, xuất từ đúng dataset240 cặp hiện có. Các file chứa A/B,
context, user segment, nhóm tình huống và ô review trống. Nhãn đề xuất đã được ẩn để
giảm anchoring; không lấy `proposed_label` trong template cũ làm đáp án chuẩn.

Bản dễ đọc trong Excel: `backend/evaluation/annotation/con_v1_blind/ba_review_blank.xlsx`.
Hai sheet có wrap text, freeze cột, filter và dropdown nhãn/certainty; không chứa nhãn
đề xuất hoặc nhãn BA điền sẵn. Sao chép riêng cho mỗi reviewer. Khi hoàn tất, xuất
**từng sheet** sang CSV UTF-8, giữ nguyên header/ID/A/B/context/split. `review-import`
nhận CSV, không nhận XLSX trực tiếp. Các ô review chỉ là dữ liệu người dùng nhập;
dropdown không thay thế kiểm tra schema khi import. Không sửa sheet test để điều chỉnh
thuật toán. Có thể tạo workbook trống mới, không ghi đè file đã gán nhãn:

```sh
cd backend
python3 -m evaluation.review_workbook --output /tmp/ba-review-R1.xlsx
```

## Bắt đầu trong Excel

1. Mỗi người lưu một bản sao workbook dưới dạng `.xlsx`, ví dụ
   `ba-review-R1.xlsx` và `ba-review-R2.xlsx`. Bắt đầu ở sheet **development**
   (168 cặp). Giữ sheet **test** (72 cặp) cho đợt đánh giá giữ kín.
2. Trên từng dòng, chỉ điền năm cột review `label`, `review_explanation`,
   `review_confidence`, `reviewer` và `reviewed_at`. Ghi ngắn điều kiện chung,
   đoạn quyết định trong cả A và B, và vì sao chúng xung đột, cùng tồn tại hoặc
   còn thiếu thông tin. Với `UNCERTAIN`, ghi rõ cần làm rõ điều gì.
3. Lưu bản `.xlsx` riêng của từng người, giữ nguyên header, ID, split, thứ tự cột
   và dữ liệu nguồn. Sau khi đối chiếu hai bản độc lập và thống nhất bất đồng,
   giữ cả hai bản gốc và xuất sheet kết luận thành **CSV UTF-8** để import sang
   một phiên bản dataset mới.

## Cách chọn nhãn

Đọc hai nội dung và xác định đối tượng, người dùng, thời điểm, phiên bản và điều kiện.
Hỏi: **Có thể thỏa mãn cả hai yêu cầu trong cùng phạm vi đã nêu không?**

| Nhãn | Dùng khi | Ví dụ |
| --- | --- | --- |
| CONTRADICTS | Cùng phạm vi rõ ràng, không thể đồng thời thỏa cả hai | Bắt buộc OTP mỗi lần đăng nhập / Đăng nhập không cần OTP, cùng nhóm người dùng và điều kiện |
| NO_CONFLICT | Hai yêu cầu có thể cùng tồn tại; gồm các đối tượng hoặc điều kiện được phân biệt rõ | Mặc định tắt thông báo / Cho phép người dùng bật thông báo |
| UNCERTAIN | Thiếu thông tin để quyết định, câu chỉ là câu hỏi/đề xuất chưa rõ, hoặc phải tự thêm giả định đáng kể | Chỉ nói “không làm gián đoạn” và “gửi thông báo ngay”: chưa biết thông báo im lặng có thỏa cả hai không |

Cho phép / không cho phép Google hoặc thông báo là CONTRADICTS khi scope trùng.
Nếu hai câu áp dụng cho hai nhóm hoặc nền tảng được phân biệt rõ, không tự ghép chúng
thành cùng phạm vi. Phủ định kép, “chỉ”, ngoại lệ, mặc định và quyền tùy chọn phải đọc
đầy đủ. Tương đồng từ khóa không chứng minh mâu thuẫn; khác từ cũng không chứng minh
không mâu thuẫn. Nhóm tình huống chỉ giúp điều hướng, không quyết định nhãn.

## Điền từng dòng

- `label`: đúng một trong CONTRADICTS / NO_CONFLICT / UNCERTAIN.
- `review_explanation`: lý do ngắn, dẫn hai đoạn quyết định và phạm vi; nếu UNCERTAIN,
  ghi thông tin cần hỏi thêm. Không sửa nội dung/context để làm khớp nhãn mong muốn.
- `review_confidence`: HIGH / MEDIUM / LOW, là mức chắc chắn **về nhãn bạn chọn**.
  Có thể HIGH cho UNCERTAIN nếu chắc chắn thông tin đang thiếu. Đây không phải xác suất
  đã hiệu chỉnh và không làm mẫu tự bị loại khỏi phép tính.
- `reviewer`: mã người đánh giá; `reviewed_at`: ISO8601 có timezone, ví dụ
  `2026-11-30T14:30:00+07:00`. Định dạng cột là text để spreadsheet không tự đổi ngày.
- Chưa quyết định thì để `label` trống; không điền UNKNOWN hoặc dùng NO_CONFLICT thay
  cho “không biết”. Dòng trống vẫn PENDING, không được âm thầm bỏ khỏi evaluation.

Giữ nguyên ID, split, group, A/B, context và user segment. Import kiểm tra các cột nguồn,
nhãn, lý do, reviewer, timestamp và confidence; dữ liệu không hợp lệ không được ghi
một phần. Template cũ vẫn import được; confidence thiếu được báo NOT_RECORDED.

## Độc lập và adjudication

### Đối chiếu hai bản review development

R1 và R2 điền độc lập toàn bộ 168 dòng sheet **development** trong hai bản XLSX
riêng. Dùng một mã reviewer nhất quán cho mỗi bản. Có thể nộp trực tiếp XLSX
hoặc xuất riêng sheet development thành CSV UTF-8. Người chọn thuật toán chỉ
dùng development. Giữ sheet test để đánh giá độc lập sau freeze.

Từ `backend/`, chạy lệnh sau khi nhận đủ hai bản:

```sh
python3 -m evaluation.ba_workflow compare \
  --r1 /tmp/ba-review-R1.xlsx --r2 /tmp/ba-review-R2.xlsx \
  --output /tmp/con-adjudication-v1
```

`agreement.json` có ma trận 3×3 (hàng R1, cột R2), tỷ lệ đồng thuận, Cohen's
kappa không trọng số và danh sách bất đồng kèm lý do của mỗi BA. `UNCERTAIN`
là một nhãn trong phép đo. Kappa để null khi mẫu số bằng 0. Công cụ kiểm tra
đủ ID development, các trường nguồn bất biến, reviewer khác nhau, certainty và
timestamp có múi giờ. Hai mã reviewer giúp truy vết hồ sơ. Tính độc lập đến
từ cách tổ chức review trước khi hai người xem bản của nhau.

Người chốt nhãn mở `adjudication.xlsx`, đối chiếu bất đồng và điền quyết định
có lý do cho **mọi dòng**, kể cả dòng đồng thuận. Dùng mã adjudication riêng.
Với bất đồng, ghi cả điểm khác nhau và căn cứ để chọn nhãn cuối. Giữ hai bản
R1/R2 và báo cáo ban đầu để lưu bằng chứng trước adjudication.

```sh
python3 -m evaluation.ba_workflow adjudicate \
  --r1 /tmp/ba-review-R1.xlsx --r2 /tmp/ba-review-R2.xlsx \
  --final /tmp/con-adjudication-v1/adjudication.xlsx \
  --output /tmp/con-reviewed-development-v2.jsonl
```

Lệnh chỉ nhập quyết định do người chốt điền. Dataset mới giữ nguyên các dòng
test và ghi hash ba tệp review cùng nhãn development đã xác nhận. Giữ các tệp
này cùng dataset version mới.

### Quy trình lưu và import theo split

1. Tạo bản sao riêng R1/R2; hai BA đánh giá độc lập trước khi xem nhãn của nhau hoặc
   output model. Không điền sẵn nhãn từ LLM hay chấp nhận hàng loạt nhãn đề xuất.
2. Giữ hai file gốc để tính agreement trước adjudication. Bất đồng phải được trao đổi
   và ghi quyết định cuối có lý do; không tự majority-vote hoặc chuyển LOW thành nhãn khác.
3. Thử quy trình trên development trước, chốt hướng dẫn/prompt/retrieval/K. Test72 mẫu
   giữ nguyên; người chỉnh thuật toán không dùng nhãn test để tối ưu. Gán nhãn test do
   người đánh giá độc lập thực hiện và giữ kín cho tới lúc chốt cấu hình thực nghiệm.
4. Import file kết luận vào dataset version mới. Công cụ không xác thực danh tính người
   gõ reviewer và không tự chứng nhận tính độc lập. Chưa có đo inter-rater agreement
   hoặc adjudication tự động; cần hoàn thành trước khi dùng số liệu chính thức.

```sh
cd backend
python3 -m evaluation.contradictions review-import \
  --reviews /tmp/ba-development-final.csv --output /tmp/con-reviewed-v2.jsonl
```

Có thể import tiếp test review vào một version mới từ version đã chứa development.
Chỉ làm sau khi đã chốt thuật toán và nhận nhãn test từ người đánh giá độc lập:

```sh
python3 -m evaluation.contradictions review-import \
  --dataset /tmp/con-reviewed-v2.jsonl --reviews /tmp/ba-test-final.csv \
  --output /tmp/con-reviewed-v3.jsonl
```

Giữ toàn bộ240 mẫu và split; official evaluation yêu cầu cả split được xác nhận.
Dataset vẫn là synthetic và có biến thể template tương quan. Gán nhãn đúng không tự
biến nó thành dữ liệu thực hoặc bảo đảm khả năng khái quát cho người dùng thật.
