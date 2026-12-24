import type { FeedbackSourceMetadata as Metadata } from "../../types/feedback";

const labels = {
  reference_code: "Mã tham chiếu mô tả (không phải bằng chứng file)", survey_name: "Tên khảo sát", question_code: "Mã câu hỏi",
  session_code: "Mã phiên phỏng vấn / kiểm thử", product_version: "Phiên bản sản phẩm", platform: "Nền tảng", rating: "Điểm đánh giá (1–5)",
};

export function FeedbackSourceMetadataView({ value }: { value?: Metadata | null }) {
  const entries = Object.entries(value ?? {}).filter(([key, val]) => key in labels && val != null);
  return <section className="space-y-2 rounded border p-3 text-sm" aria-label="Metadata riêng của nguồn">
    <h3 className="font-semibold">Metadata riêng của nguồn</h3>
    {entries.length ? entries.map(([key, val]) => <p key={key} className="break-words">{labels[key as keyof typeof labels]}: {String(val)}</p>) : <p className="text-slate-500">Chưa có metadata nguồn được ghi nhận.</p>}
    <p className="text-xs text-slate-500">Thông tin mô tả nguồn thu thập, không chứng minh có file gốc. Tài liệu kiểm chứng được hiển thị riêng.</p>
  </section>;
}

export function sourceMetadataPayload(value?: Metadata | null): Metadata | null {
  if (!value) return null;
  const fields = Object.entries(value).filter(([key, val]) => key !== "schema_version" && val != null && String(val).trim() !== "");
  return fields.length ? { schema_version: 1, ...Object.fromEntries(fields.map(([key, val]) => [key, typeof val === "string" ? val.trim() : val])) } : null;
}

export function FeedbackSourceMetadataEditor({ value, onChange, showReference = true }: { value: Metadata; onChange: (value: Metadata) => void; showReference?: boolean }) {
  return <details open className="rounded border p-3" data-source-metadata-editor>
    <summary className="cursor-pointer text-sm font-medium">Metadata riêng của nguồn (không bắt buộc)</summary>
    <p className="my-2 text-xs text-slate-600">Chỉ nhập mã/tên không nhạy cảm. Không nhập tên người, email, mật khẩu, token hoặc nội dung phiên phỏng vấn. Không thay thế nguồn file Import.</p>
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {showReference && <label className="text-xs">{labels.reference_code}<input aria-label={labels.reference_code} maxLength={120} value={value.reference_code ?? ""} onChange={event => onChange({ ...value, reference_code: event.target.value || null })} className="mt-1 w-full rounded border p-2" /></label>}
      {(["survey_name", "question_code", "session_code", "product_version"] as const).map(key => <label key={key} className="text-xs">{labels[key]}
        <input aria-label={labels[key]} maxLength={key === "survey_name" ? 160 : 80} value={value[key] ?? ""} onChange={event => onChange({ ...value, [key]: event.target.value || null })} className="mt-1 w-full rounded border p-2" />
      </label>)}
      <label className="text-xs">Nền tảng<select aria-label="Nền tảng nguồn" value={value.platform ?? ""} onChange={event => onChange({ ...value, platform: (event.target.value || null) as Metadata["platform"] })} className="mt-1 w-full rounded border p-2"><option value="">Không xác định</option>{["WEB", "MOBILE", "DESKTOP", "OTHER"].map(val => <option key={val}>{val}</option>)}</select></label>
      <label className="text-xs">Điểm đánh giá (1–5)<input aria-label={labels.rating} type="number" min={1} max={5} step={1} value={value.rating ?? ""} onChange={event => onChange({ ...value, rating: event.target.value ? Number(event.target.value) : null })} className="mt-1 w-full rounded border p-2" /></label>
    </div>
  </details>;
}
