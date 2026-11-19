# Phiếu kết quả Manual E2E — IMP + CON

Môi trường: http://127.0.0.1:5176 ; backend 18002 ; DB `reqforge_imp_con_manual_test`,
port 55443, revision `20261117_0015`. AI: StubAIClient.

Người kiểm thử: __________  Ngày/giờ, múi giờ: __________  Browser/profile: __________

Tất cả bài nghiệp vụ **CHƯA CHẠY** khi bàn giao. Điền PASS / FAIL / SKIP và ghi bằng chứng
(request status, batch/case/event ID, ảnh màn hình nếu cần). Không dán JWT/password vào phiếu.

| ID | Bài kiểm thử | Kết quả mong đợi | PASS/FAIL/SKIP | Bằng chứng / lý do SKIP |
|---|---|---|---|---|
| IMP-01 | Import A (3) rồi B (2), Project trống | 5 Feedback, 2 batch độc lập | Chưa chạy | |
| IMP-02 | Import history và batch detail | Đúng tên/người/ngày/count; B trước A, đúng thứ tự dòng | Chưa chạy | |
| IMP-03 | Feedback Detail → nguồn → batch | Đúng file/vị trí/import time, link đúng batch | Chưa chạy | |
| IMP-04 | Lọc file A/B và hôm nay | 3/2 kết quả; total/pagination đúng trước Undo | Chưa chạy | |
| IMP-05 | Lọc bằng feedback_date cũ | Không nhầm ngày phản hồi với ngày nhập | Chưa chạy | |
| IMP-06 | Khoảng ngày sai/reset/open-ended | Có validation; reset về đúng dữ liệu | Chưa chạy | |
| IMP-07 | Undo B khi chưa Analyze/review | Xóa đúng 2 của B, A còn nguyên 3 | Chưa chạy | |
| IMP-08 | History/detail sau Undo, thử lần hai | Metadata UNDONE còn, không dựng nội dung đã xóa; chặn lặp | Chưa chạy | |
| IMP-09 | Tự ghi manual / gửi public form (tùy chọn) | Nguồn đúng, không gán file giả | Chưa chạy | |
| IMP-10 | Cross-day/midnight/DST/legacy (tùy chọn) | Không sửa DB để tạo demo; SKIP nếu thiếu fixture/thời điểm | Chưa chạy | |
| CON-01 | Cặp Google file 03 | Cảnh báo heuristic, không auto quyết định | Chưa chạy | |
| CON-02 | KEEP A / EXCLUDE B | Lý do bắt buộc, cần xác nhận, đúng B theo UUID | Chưa chạy | |
| CON-03 | KEEP B / EXCLUDE A, file 04 | Đúng A, không xóa gốc/auto ARCHIVED | Chưa chạy | |
| CON-04 | Excluded list/detail/source/history | Đúng reason/reviewer/time/case/event, snapshot tách live | Chưa chạy | |
| CON-05 | Clarification, file 05 | Không exclusion/restore; history tăng, không hold AI | Chưa chạy | |
| CON-06 | Clarification rồi thử Undo batch đó | 409 vì history, Feedback/metadata/history còn | Chưa chạy | |
| CON-07 | Viewer và Project isolation | Chỉ đọc, không quyết định; Project không có quyền không lộ data | Chưa chạy | |
| CON-08 | Hai reviewer cùng panel/token, file 07 | Chỉ một thành công, người còn lại conflict/refetch, không auto retry | Chưa chạy | |
| CON-09 | Sửa Feedback sau khi panel mở | Stale 409, không ghi đè dữ liệu hay ghi event sai | Chưa chạy | |
| CON-10 | Validation trên file 06 ở Project riêng | Candidate IDs được snapshot; Feedback còn NEW | Chưa chạy | |
| CON-11 | KEEP Feedback NEW đã Validate | 409 history/dependency, run/snapshot không đổi | Chưa chạy | |
| CON-12 | Clarification trên cặp đã có dependency | Không exclusion, giữ history, điều kiện chung vẫn áp dụng | Chưa chạy | |
| CON-13 | Analyze rồi KEEP (tùy chọn) | 409 not_new/dependency; không xóa lịch sử AI | Chưa chạy | |
| CON-14 | Project có job PENDING/RUNNING (tùy chọn) | KEEP chặn; SKIP nếu stub quá nhanh để quan sát | Chưa chạy | |
| CON-15 | Excluded không vào xử lý mới | NEW_ONLY bỏ qua, SELECTED bị chặn; Validation candidate không dùng excluded | Chưa chạy | |
| CON-16 | Lọc/người/ngày/pagination/refresh/deep link | Dữ liệu đúng scope, Back/Forward hoạt động | Chưa chạy | |
| CON-17 | Nhiều cặp, file 08 (tùy chọn) | Không restore, không sửa event cũ, giữ theo cặp không giữ vĩnh viễn | Chưa chạy | |
| CON-18 | Archive thường / Project archived | Không nhầm exclusion; Project archived chỉ đọc | Chưa chạy | |
| REG-01 | Origin/Import/Undo/Matching/Validation/History | Các ràng buộc cũ còn, không tạo Gap 5 event giả | Chưa chạy | |

Lưu ý: Validation stub trả IRRELEVANT cho evidence, không dùng section SUPPORTS/CONTRADICTS
trống làm bằng chứng retrieval thất bại. Phải xem candidate IDs/input snapshot ở bài CON-10.
Không tuyên bố real-provider E2E hoặc semantic accuracy PASS từ các bài dùng stub này.
