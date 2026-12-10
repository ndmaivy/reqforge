import type { ValidationGuidanceIssue } from "../../utils/validationHistory";

/** Advisory snapshot content only; never an accepted requirement or automatic action. */
export function ValidationIssueGuidance({ issue, historical = false }: { issue: ValidationGuidanceIssue; historical?: boolean }) {
  const suggestion = issue.suggestion?.trim(), change = issue.suggestedChange?.trim(), proposed = issue.suggestedRequirement?.trim();
  const hasSuggestion = !!(suggestion || change || proposed);
  const testFixture = issue.reason?.startsWith("TEST FIXTURE:");
  return <div className="space-y-3 text-sm" data-validation-guidance>
    {testFixture && <p className="rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">TEST FIXTURE — dữ liệu giả lập để kiểm tra giao diện, không phải bằng chứng AI thật đã phân tích chính xác.</p>}
    <div><p className="text-xs font-semibold text-slate-500">Đoạn nội dung có vấn đề</p><blockquote className="mt-1 whitespace-pre-wrap break-words border-l-2 border-amber-400 pl-3">{issue.problematicText || "AI chưa chỉ rõ đoạn nội dung có vấn đề."}</blockquote></div>
    <div><p className="text-xs font-semibold text-slate-500">Vì sao được đánh dấu</p><p className="mt-1 whitespace-pre-wrap break-words">{issue.reason || "Snapshot chưa lưu lý do cụ thể."}</p></div>
    <div className="rounded border border-blue-100 bg-blue-50 p-2"><p className="text-xs font-semibold text-blue-900">{historical ? "Hướng chỉnh sửa đã ghi nhận — lịch sử" : "Hướng chỉnh sửa đề xuất — BA cần xem xét"}</p>
      {hasSuggestion ? <div className="mt-1 space-y-2 whitespace-pre-wrap break-words text-xs text-blue-950">
        {suggestion && <p>{issue.suggestion}</p>}{change && <p>{issue.suggestedChange}</p>}
        {proposed && <details><summary>Đề xuất nội dung Requirement</summary><p className="mt-2">{issue.suggestedRequirement}</p><p className="mt-2 font-medium">Gợi ý này chưa được BA xác nhận và chưa được lưu.</p></details>}
      </div> : <p className="mt-1 text-xs text-slate-600">Chưa có gợi ý chỉnh sửa cụ thể từ AI. BA cần đối chiếu nguồn và làm rõ thông tin trước khi sửa.</p>}
    </div>
    <p className="text-xs leading-5 text-slate-600">{historical ? "Gợi ý lịch sử chỉ để truy vết; không coi là đề xuất đang có hiệu lực. Đối chiếu Issue của lần Validation mới nhất trước khi chỉnh sửa." : "Bước tiếp theo: BA xem xét → chỉnh sửa Requirement → lưu → chạy Validation lại → kiểm tra kết quả. Lưu nội dung không tự đóng Issue hoặc phê duyệt Requirement."}</p>
  </div>;
}
