"""Deterministic synthetic proposals, NOT independently annotated ground truth."""

import csv
import hashlib
import json
from pathlib import Path

TOPICS = [
    (
        "google",
        "đăng nhập bằng Google",
        "Tài khoản Google là cách duy nhất để vào hệ thống.",
        "Chỉ được đăng nhập bằng tài khoản nội bộ; không tích hợp Google.",
    ),
    (
        "notification",
        "thông báo",
        "Mọi sự kiện mới đều phải gửi thông báo ngay lập tức.",
        "Không làm gián đoạn người dùng bằng bất kỳ thông báo nào.",
    ),
    (
        "otp",
        "xác thực OTP khi đăng nhập",
        "Bắt buộc OTP khi đăng nhập.",
        "Đăng nhập không cần OTP.",
    ),
    (
        "offline",
        "sử dụng ứng dụng ngoại tuyến",
        "Không có mạng vẫn phải tạo được bản ghi.",
        "Chỉ được tạo bản ghi sau khi máy chủ xác nhận trực tuyến.",
    ),
    (
        "export",
        "xuất dữ liệu",
        "Người dùng phải mang toàn bộ dữ liệu ra khỏi hệ thống được.",
        "Dữ liệu chỉ được xem trong ứng dụng và không được tải về.",
    ),
    (
        "delete",
        "xóa tài khoản",
        "Chủ tài khoản có quyền xóa vĩnh viễn hồ sơ.",
        "Hồ sơ tài khoản phải được giữ mãi mãi, kể cả khi chủ tài khoản yêu cầu xóa.",
    ),
    (
        "anonymous",
        "gửi phản hồi ẩn danh",
        "Không cần danh tính vẫn gửi được ý kiến.",
        "Mỗi ý kiến bắt buộc gắn với danh tính đã xác minh.",
    ),
    (
        "payment",
        "thanh toán tiền mặt",
        "Khách không có phương thức điện tử vẫn mua hàng được.",
        "Chỉ chấp nhận thanh toán điện tử, không nhận tiền mặt.",
    ),
    (
        "password",
        "đăng nhập bằng mật khẩu",
        "Mọi phiên đăng nhập đều cần mật khẩu.",
        "Đăng nhập chỉ bằng liên kết một lần, không yêu cầu mật khẩu.",
    ),
    (
        "location",
        "thu thập vị trí",
        "Mỗi lần dùng ứng dụng phải ghi lại tọa độ hiện tại.",
        "Ứng dụng tuyệt đối không được thu thập tọa độ người dùng.",
    ),
    (
        "sharing",
        "chia sẻ hồ sơ công khai",
        "Bất kỳ ai có liên kết đều xem được hồ sơ.",
        "Chỉ chủ tài khoản được xem hồ sơ; không cấp quyền công khai.",
    ),
    (
        "approval",
        "phê duyệt tự động",
        "Yêu cầu hợp lệ phải được duyệt ngay mà không cần người xử lý.",
        "Mọi yêu cầu đều phải có người duyệt trước khi có hiệu lực.",
    ),
    (
        "retention",
        "lưu lịch sử thao tác",
        "Tất cả thao tác phải truy vết được sau này.",
        "Không lưu bất kỳ dấu vết thao tác nào sau khi phiên kết thúc.",
    ),
    (
        "search",
        "tìm kiếm toàn bộ dự án",
        "Một truy vấn phải tìm được dữ liệu trong mọi dự án.",
        "Kết quả tìm kiếm chỉ được lấy từ dự án đang mở.",
    ),
    (
        "attachment",
        "đính kèm tệp",
        "Người dùng phải gửi tài liệu gốc cùng phản hồi được.",
        "Phản hồi chỉ chứa văn bản, tuyệt đối không được tải tệp lên.",
    ),
    (
        "session",
        "duy trì phiên đăng nhập",
        "Đóng trình duyệt rồi mở lại vẫn giữ phiên đang đăng nhập.",
        "Đóng trình duyệt phải hủy ngay phiên đăng nhập.",
    ),
    (
        "editing",
        "sửa phản hồi đã gửi",
        "Người gửi phải chỉnh lại nội dung sau khi gửi được.",
        "Nội dung đã gửi phải cố định, không ai được sửa.",
    ),
    (
        "download",
        "tải báo cáo",
        "Báo cáo phải đọc được trên máy sau khi ngắt mạng.",
        "Báo cáo chỉ được xem trực tuyến, không lưu bản sao trên máy.",
    ),
    (
        "invite",
        "mời thành viên",
        "Bất kỳ thành viên nào cũng được thêm người vào dự án.",
        "Chỉ chủ dự án được thêm người vào dự án.",
    ),
    (
        "tracking",
        "theo dõi hành vi",
        "Phải ghi lại toàn bộ trang người dùng đã mở.",
        "Không được ghi nhận trang người dùng truy cập.",
    ),
]


def build(destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, (topic, action, indirect_a, indirect_b) in enumerate(TOPICS):
        # Whole topic families are held out. No reversed pair crosses the split.
        split = "test" if i % 3 == 2 else "development"
        for variant, platform in enumerate(("web", "mobile"), 1):
            context = f"Cùng sản phẩm, phiên bản và thời điểm; nền tảng {platform}."
            scenarios = [
                (
                    "direct",
                    f"Cho phép {action}.",
                    f"Không cho phép {action}.",
                    "CONTRADICTS",
                    "Cùng phạm vi, yêu cầu cho phép đối lập với cấm.",
                ),
                (
                    "indirect",
                    indirect_a,
                    indirect_b,
                    "CONTRADICTS",
                    "Hai hành vi không thể đồng thời được đáp ứng trong cùng phạm vi.",
                ),
                (
                    "similar_compatible",
                    f"Cho phép {action}.",
                    f"Cần hỗ trợ {action}.",
                    "NO_CONFLICT",
                    "Cùng mong muốn; khác cách diễn đạt không tạo mâu thuẫn.",
                ),
                (
                    "different_scope",
                    f"Cho phép {action}.",
                    f"Không cho phép {action}.",
                    "NO_CONFLICT",
                    "Nhóm người dùng hoặc nền tảng được nêu rõ là khác nhau.",
                ),
                (
                    "conditions_exceptions_negation",
                    f"Cho phép {action} nếu đã được cấp quyền.",
                    f"Không cho phép {action} nếu chưa được cấp quyền."
                    if variant == 1
                    else f"Không phải là không cho phép {action} nếu đã được cấp quyền.",
                    "NO_CONFLICT",
                    "Điều kiện loại trừ nhau hoặc phủ định kép tương thích.",
                ),
                (
                    "insufficient_information",
                    f"Có nên cho phép {action} không?",
                    "Tùy chính sách và đối tượng sử dụng, hiện chưa xác định.",
                    "UNCERTAIN",
                    "Chưa có yêu cầu hoặc phạm vi đủ rõ để quyết định.",
                ),
            ]
            for group, a, b, label, reason in scenarios:
                ctx_a = ctx_b = context
                if group == "different_scope":
                    if variant == 1:
                        ctx_a += " Chỉ áp dụng cho chủ dự án."
                        ctx_b += " Chỉ áp dụng cho khách, không phải chủ dự án."
                    else:
                        b = f"Không cho phép {TOPICS[(i + 1) % len(TOPICS)][1]}."
                        reason = "Yêu cầu áp dụng cho hai chức năng/đối tượng khác nhau."
                if topic == "notification" and group == "similar_compatible":
                    a, b = "Mặc định tắt thông báo.", "Cho phép bật thông báo."
                    reason = "Mặc định tắt vẫn cho phép người dùng chủ động bật."
                rows.append(
                    {
                        "id": f"con-v1-{topic}-{group}-{variant}",
                        "version": "con_eval_v1",
                        "split": split,
                        "pool_id": topic,
                        "family_id": topic,
                        "source_kind": "synthetic",
                        "provenance": "authored-template-v1",
                        "feedback_a": {"content": a, "context": ctx_a, "user_segment": ""},
                        "feedback_b": {"content": b, "context": ctx_b, "user_segment": ""},
                        "group": group,
                        "proposed_label": label,
                        "proposed_explanation": reason,
                        "label": None,
                        "label_status": "PENDING_HUMAN_REVIEW",
                        "reviewer": None,
                        "reviewed_at": None,
                        "review_explanation": None,
                    }
                )
    output = destination / "contradictions_v1.jsonl"
    output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (destination / "manifest.json").write_text(
        json.dumps(
            {
                "version": "con_eval_v1",
                "samples": len(rows),
                "synthetic": len(rows),
                "real": 0,
                "human_confirmed": 0,
                "independently_annotated": False,
                "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "split_policy": "whole topic families; i modulo 3 == 2 held out as test",
                "limitations": (
                    "Template variations are correlated; no real-world representativeness claim."
                ),
            },
            indent=2,
        )
    )
    with (destination / "review_template.csv").open("w", newline="") as handle:
        columns = [
            "id",
            "split",
            "group",
            "feedback_a",
            "context_a",
            "feedback_b",
            "context_b",
            "proposed_label",
            "label",
            "reviewer",
            "reviewed_at",
            "review_explanation",
        ]
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: row.get(k, "") for k in columns}
                | {
                    "feedback_a": row["feedback_a"]["content"],
                    "context_a": row["feedback_a"]["context"],
                    "feedback_b": row["feedback_b"]["content"],
                    "context_b": row["feedback_b"]["context"],
                }
            )


if __name__ == "__main__":
    build(Path(__file__).parent / "datasets/con_v1")
