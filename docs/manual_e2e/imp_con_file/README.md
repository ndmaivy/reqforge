# Dữ liệu giả lập Manual E2E IMP + CON + FILE

Frontend: http://127.0.0.1:5177/login — Backend: http://127.0.0.1:18003/docs.
Database: `reqforge_imp_con_file_manual_test`, port 55445, revision 20261118_0016.

**Các file chưa được import. Không có tài khoản hoặc dữ liệu nghiệp vụ được seed.**

- Đọc [hướng dẫn, thứ tự Project và checklist](../../final_imp_con_file_manual_e2e.md).
- Điền [checklist_results.csv](checklist_results.csv), các ô kết quả đang trống.
- [samples_manifest.json](samples_manifest.json): 20 file, mục đích và SHA-256.
- [extraction_readiness.json](extraction_readiness.json): chỉ trích xuất offline, không phải Browser E2E.
- [environment_readiness.json](environment_readiness.json): snapshot trạng thái khi bàn giao.

01/02 dành riêng A/B và Undo. 03 dành edit/drop/cancel. 10–16 mỗi file nên dùng một
Project riêng để review/dependency không ảnh hưởng nhau. 20–24 là tài liệu hợp lệ hoặc
mơ hồ để xem preview; 25–29 cố ý lỗi/OCR/khóa/quá giới hạn, không được tạo batch.
A/B trên panel theo UUID, không theo thứ tự dòng CSV.

Mọi chữ và hình trong mẫu đều là dữ liệu TEST không nhạy cảm. PDF text nhúng một subset
font DejaVu Sans từ bản cài local để giữ tiếng Việt; không cần cài font để xem PDF.
Không đưa mật khẩu, bearer token hoặc preview token vào bảng kết quả/bằng chứng chia sẻ.
