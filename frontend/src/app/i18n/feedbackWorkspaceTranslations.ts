export const feedbackWorkspaceEN = {
  tabs: { inbox: "Feedback", imports: "Import history", contradictions: "Contradictions", excluded: "Excluded" },
  pendingWarning: (count: number) => `${count} suspected feedback pairs need BA review or clarification. This is a heuristic warning.`,
  legacyWarning: (count: number) => `${count} suspected pairs detected. Open the list to check their BA review status.`,
  warningError: "Unable to check for suspected contradictions.", viewContradictions: "View contradictions",
  historyIntro: "Each import has its own history. Open a batch for its feedback and Undo actions.", importPolicy: "Undo policy", historyFilterHelp: "Filter by import time; both selected days are included.",
  collectionChannel: "Collection channel", importChannel: "Imported file", channelHelp: "Collection channel; file provenance is shown separately below.",
  filterHelp: "File: import time. Other sources: creation time. Both selected days are included.",
  navigation: "Feedback workspace", add: "Add feedback", publicLink: "Public feedback link",
  warnings: (count: number) => `${count} extraction warnings — review before importing`,
};
export const feedbackWorkspaceVI: typeof feedbackWorkspaceEN = {
  tabs: { inbox: "Phản hồi", imports: "Lịch sử nhập", contradictions: "Mâu thuẫn", excluded: "Đã loại trừ" },
  pendingWarning: (count: number) => `${count} cặp nghi ngờ cần BA xem xét hoặc làm rõ. Đây là cảnh báo heuristic.`,
  legacyWarning: (count: number) => `Phát hiện ${count} cặp nghi ngờ. Mở danh sách để xem trạng thái BA review.`,
  warningError: "Không thể kiểm tra cảnh báo mâu thuẫn.", viewContradictions: "Xem mâu thuẫn",
  historyIntro: "Mỗi lần Import có lịch sử riêng. Mở batch để xem Feedback và thao tác Hoàn tác.", importPolicy: "Chính sách hoàn tác", historyFilterHelp: "Lọc theo thời điểm Import; bao gồm cả ngày bắt đầu và kết thúc.",
  collectionChannel: "Kênh thu thập", importChannel: "Nhập từ file", channelHelp: "Kênh thu thập; nguồn file được hiển thị riêng bên dưới.",
  filterHelp: "Nguồn file: ngày nhập. Nguồn khác: ngày tạo. Bao gồm cả hai ngày đã chọn.",
  navigation: "Quản lý phản hồi", add: "Thêm phản hồi", publicLink: "Liên kết nhận phản hồi",
  warnings: (count: number) => `${count} cảnh báo trích xuất — kiểm tra trước khi nhập`,
};
