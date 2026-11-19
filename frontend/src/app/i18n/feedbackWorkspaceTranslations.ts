export const feedbackWorkspaceEN = {
  tabs: { inbox: "Feedback", imports: "Import history", contradictions: "Contradictions", excluded: "Excluded" },
  navigation: "Feedback workspace", add: "Add feedback", publicLink: "Public feedback link",
  warnings: (count: number) => `${count} extraction warnings — review before importing`,
};
export const feedbackWorkspaceVI: typeof feedbackWorkspaceEN = {
  tabs: { inbox: "Phản hồi", imports: "Lịch sử nhập", contradictions: "Mâu thuẫn", excluded: "Đã loại trừ" },
  navigation: "Quản lý phản hồi", add: "Thêm phản hồi", publicLink: "Liên kết nhận phản hồi",
  warnings: (count: number) => `${count} cảnh báo trích xuất — kiểm tra trước khi nhập`,
};
