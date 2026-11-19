# CSV mẫu TEST — IMP + CON

**Chưa upload hoặc seed vào database.** Người dùng tự import qua frontend
http://127.0.0.1:5176/login sau khi tự đăng ký tài khoản TEST.

Hướng dẫn: [Môi trường và các bước Manual E2E](../../imp_con_manual_e2e_environment.md).
Phiếu kết quả: [checklist.md](checklist.md).

- `01_import_A.csv`: 3 Feedback. `02_import_B.csv`: 2 Feedback.
- `03_con_KEEP_A.csv`, `04_con_KEEP_B.csv`, `05_con_CLARIFICATION.csv`,
  `06_con_DEPENDENCY.csv`, `07_con_CONCURRENT.csv`: mỗi file 2 Feedback đối nghịch.
- `08_con_MULTI_PAIR.csv`: 3 Feedback để quan sát hai cặp, không tự giải quyết toàn Project.

Tất cả CSV dùng UTF-8 BOM. Các cặp có context TEST riêng, bằng nhau trong mỗi cặp.
A/B của panel dựa UUID, không phải dòng CSV. Source và ngày phản hồi không giả làm ngày import.
Đây là dữ liệu giả lập, không chứng minh độ chính xác semantic của AI.

Không Analyze/review A/B trước bài Undo an toàn. Dùng Project riêng cho Dependency 409.
Không chỉnh SQL, reset DB, thay threshold hoặc tạo artificial delay để ép kết quả demo.

Snapshot hạ tầng trước khi người dùng nhập dữ liệu: [environment_readiness.json](environment_readiness.json). Không dùng snapshot này để suy ra workflow Manual đã PASS.
