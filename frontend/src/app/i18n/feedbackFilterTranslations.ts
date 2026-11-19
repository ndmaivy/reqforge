export const feedbackFiltersEN = {
  from: "From date", to: "To date", origin: "Entry origin", batch: "Source file / import",
  allOrigins: "All origins", allBatches: "All files / imports", allStatuses: "All import states",
  file: "Imported from file", manual: "Entered manually", public: "Public form", unknown: "Unknown origin",
  help: "Dates filter the batch import time for file imports, or Feedback creation time for other origins. Both selected days are included in the displayed timezone; feedback/edited dates are not used.",
  historyHelp: "Dates filter the original import time, including both selected days in the displayed timezone.",
  timezone: "Timezone", invalid: "Enter valid dates with From date no later than To date.",
  clear: "Clear filters", refresh: "Refresh results", filename: "Find filename", moreBatches: "Load more imports",
  batchEmpty: "No recorded imports in this project.", batchError: "Unable to load source files. Retry.",
  results: "Total results", onPage: "This page", recordedAt: "Imported / created at", unknownDate: "Not recorded",
  page: (page: number, pages: number, total: number) => `Page ${page} of ${pages} · ${total} results`,
};
export const feedbackFiltersVI: typeof feedbackFiltersEN = {
  from: "Từ ngày", to: "Đến ngày", origin: "Nguồn ghi nhận", batch: "File nguồn / lần nhập",
  allOrigins: "Tất cả nguồn ghi nhận", allBatches: "Tất cả file / lần nhập", allStatuses: "Tất cả trạng thái nhập",
  file: "Nhập từ file", manual: "Nhập thủ công", public: "Biểu mẫu công khai", unknown: "Không xác định nguồn",
  help: "Ngày lọc là thời gian nhập batch với nguồn file, hoặc thời gian tạo Feedback với nguồn khác. Bao gồm cả hai ngày theo múi giờ hiển thị; không dùng ngày phản hồi hoặc ngày chỉnh sửa.",
  historyHelp: "Lọc theo thời gian nhập gốc, bao gồm cả hai ngày theo múi giờ hiển thị.",
  timezone: "Múi giờ", invalid: "Nhập ngày hợp lệ; Từ ngày không được sau Đến ngày.",
  clear: "Xóa bộ lọc", refresh: "Làm mới kết quả", filename: "Tìm tên file", moreBatches: "Tải thêm lần nhập",
  batchEmpty: "Project chưa có lần nhập được ghi nhận.", batchError: "Không thể tải file nguồn. Hãy thử lại.",
  results: "Tổng kết quả", onPage: "Trong trang", recordedAt: "Ngày nhập / tạo", unknownDate: "Chưa ghi nhận",
  page: (page, pages, total) => `Trang ${page} / ${pages} · ${total} kết quả`,
};
