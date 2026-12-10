"""Development-only diagnostics and retrieval ablations; no runtime policy changes."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import replace

from app.modules.analysis.need_matching.semantics import lexical_features, normalize
from app.modules.feedback.contradiction_candidates import retrieve_pairs
from evaluation.accounting import fraction

EXPERIMENTS = ("runtime_v1", "content_only", "scope_diversity_dev_v1")
# Fixed before measuring this experiment. Not fitted to held-out test labels.
EXPERIMENT_PARAMETERS = {"new_endpoint_bonus": 0.35, "different_context_multiplier": 0.25}

# Analyst hypotheses about wording, not verified causal labels or gold annotations.
WORDING_NOTES = {
    "google": (
        ["paraphrase", "indirect_negation", "sentence_structure"],
        "vào hệ thống / đăng nhập; duy nhất / chỉ được; nội bộ / Google",
    ),
    "notification": (
        ["paraphrase", "indirect_negation", "sentence_structure"],
        "gửi thông báo / làm gián đoạn: BA cần xác minh thông báo im lặng có thỏa cả hai",
    ),
    "offline": (
        ["synonym_or_related_phrase", "sentence_structure"],
        "không có mạng / xác nhận trực tuyến; trạng thái kết nối đối lập",
    ),
    "export": (
        ["synonym_or_related_phrase", "indirect_negation"],
        "mang dữ liệu ra / tải về; chỉ được xem là hạn chế gián tiếp",
    ),
    "anonymous": (
        ["paraphrase", "indirect_negation"],
        "không cần danh tính / bắt buộc gắn danh tính",
    ),
    "payment": (
        ["paraphrase", "indirect_negation", "sentence_structure"],
        "không có phương thức điện tử / chỉ chấp nhận điện tử",
    ),
    "location": (
        ["synonym_or_related_phrase", "indirect_negation"],
        "ghi tọa độ / thu thập tọa độ",
    ),
    "sharing": (
        ["paraphrase", "indirect_negation"],
        "bất kỳ ai có liên kết / chỉ chủ tài khoản; hồ sơ cùng đối tượng",
    ),
    "retention": (
        ["paraphrase", "synonym_or_related_phrase", "sentence_structure"],
        "truy vết thao tác / dấu vết thao tác",
    ),
    "search": (["paraphrase", "indirect_negation"], "mọi dự án / chỉ dự án đang mở"),
    "session": (
        ["paraphrase", "synonym_or_related_phrase"],
        "giữ phiên / hủy phiên sau khi đóng trình duyệt",
    ),
    "editing": (
        ["synonym_or_related_phrase", "indirect_negation"],
        "chỉnh lại / cố định, không ai được sửa",
    ),
    "invite": (["paraphrase", "indirect_negation"], "bất kỳ thành viên / chỉ chủ dự án"),
    "tracking": (
        ["synonym_or_related_phrase", "sentence_structure"],
        "ghi lại / ghi nhận; trang đã mở / trang truy cập",
    ),
}


def pools_for(rows):
    from evaluation.contradictions import text_item

    pools = defaultdict(dict)
    for row in rows:
        for side in ("a", "b"):
            item = text_item(row[f"feedback_{side}"])
            pools[row["pool_id"]][item["id"]] = item
    if any(len(pool) > 200 for pool in pools.values()):
        raise ValueError("Pool exceeds runtime bound")
    return pools


def experiment_pairs(items, limit, variant):
    if variant == "runtime_v1":
        return retrieve_pairs(items, limit)
    if variant not in EXPERIMENTS:
        raise ValueError("Unknown retrieval experiment")
    originals = {item["id"]: item for item in items}
    content = [{**item, "context": "", "user_segment": ""} for item in items]
    candidates = [
        replace(c, a=originals[c.a["id"]], b=originals[c.b["id"]])
        for c in retrieve_pairs(content, len(items) * (len(items) - 1) // 2)
    ]
    if variant == "content_only":
        return candidates[:limit]
    # Prefer covering more feedback rather than spending K on a few near-duplicate hubs.
    # Context is a soft penalty, never a polarity/rule/label gate. No gold labels enter here.
    covered, selected = set(), []
    while candidates and len(selected) < limit:

        def priority(candidate):
            a, b = candidate.a, candidate.b
            same_context = normalize(a["context"]) == normalize(b["context"])
            same_segment = normalize(a["user_segment"]) == normalize(b["user_segment"])
            multiplier = (
                1
                if same_context and same_segment
                else EXPERIMENT_PARAMETERS["different_context_multiplier"]
            )
            novelty = (a["id"] not in covered) + (b["id"] not in covered)
            return (
                candidate.score * multiplier + EXPERIMENT_PARAMETERS["new_endpoint_bonus"] * novelty
            )

        candidates.sort(key=lambda c: (-priority(c), c.a["id"], c.b["id"]))
        best = candidates.pop(0)
        selected.append(replace(best, rank=len(selected) + 1))
        covered.update((best.a["id"], best.b["id"]))
    return selected


def audit_retrieval(rows, provisional=True):
    from evaluation.contradictions import text_item

    if not rows or any(row["split"] != "development" for row in rows):
        raise ValueError("Retrieval experiments are development-only; test stays sealed")
    truth = "proposed_label" if provisional else "label"
    if not provisional and any(row["label_status"] != "CONFIRMED" for row in rows):
        raise ValueError("Human confirmation required")
    pools = pools_for(rows)
    positives = [row for row in rows if row[truth] == "CONTRADICTS"]
    keys = {
        row["id"]: (
            row["pool_id"],
            *sorted(text_item(row[f"feedback_{side}"])["id"] for side in ("a", "b")),
        )
        for row in rows
    }
    measurements, full = {}, {}
    candidates10 = []
    for variant in EXPERIMENTS:
        for k in (5, 10, 20, 40):
            ranks = {}
            for pool, by_id in pools.items():
                for candidate in experiment_pairs(list(by_id.values()), k, variant):
                    ranks[pool, candidate.a["id"], candidate.b["id"]] = candidate.rank
                    if variant == "runtime_v1" and k == 10:
                        candidates10.append(
                            {
                                "pool_id": pool,
                                "identical_content_different_context": candidate.a["content"]
                                == candidate.b["content"]
                                and candidate.a["context"] != candidate.b["context"],
                            }
                        )
            found = [row["id"] for row in positives if keys[row["id"]] in ranks]
            measurements[f"{variant}@{k}"] = {
                **fraction(len(found), len(positives)),
                "found_positive_ids": found,
                "missed_positive_ids": [r["id"] for r in positives if r["id"] not in found],
                "per_group": {
                    group: fraction(
                        sum(r["id"] in found for r in positives if r["group"] == group),
                        sum(r["group"] == group for r in positives),
                    )
                    for group in sorted({r["group"] for r in positives})
                },
            }
    for pool, by_id in pools.items():
        for candidate in retrieve_pairs(list(by_id.values()), len(by_id) * (len(by_id) - 1) // 2):
            full[pool, candidate.a["id"], candidate.b["id"]] = candidate
    missed = []
    for row in positives:
        candidate = full[keys[row["id"]]]
        if candidate.rank <= 10:
            continue
        a, b = row["feedback_a"], row["feedback_b"]
        categories, note = WORDING_NOTES.get(row["pool_id"], (["needs_manual_audit"], ""))
        missing = not a["context"].strip() or not b["context"].strip()
        different = normalize(a["context"]) != normalize(b["context"])
        missing_item = {
            "id": row["id"],
            "pool_id": row["pool_id"],
            "group": row["group"],
            "feedback_a": a["content"],
            "context_a": a["context"],
            "feedback_b": b["content"],
            "context_b": b["context"],
            "rank": candidate.rank,
            "score": candidate.score,
            "same_content_tokens": len(
                lexical_features(a["content"]) & lexical_features(b["content"])
            ),
            "missing_context": missing,
            "different_context": different,
            "analyst_hypotheses": ";".join(categories),
            "analyst_note_not_gold": note,
        }
        missed.append(missing_item)
    report = {
        "split": "development",
        "provisional_not_ground_truth": provisional,
        "positive_denominator": len(positives),
        "experiments": measurements,
        "experiment_parameters": EXPERIMENT_PARAMETERS,
        "runtime_changed": False,
        "missed_at_10": len(missed),
        "missed_groups": dict(Counter(r["group"] for r in missed)),
        "wording_hypotheses_overlap_counts": dict(
            Counter(tag for r in missed for tag in r["analyst_hypotheses"].split(";"))
        ),
        "missing_context_count": sum(r["missing_context"] for r in missed),
        "different_context_count": sum(r["different_context"] for r in missed),
        "top10_identical_content_different_context": fraction(
            sum(r["identical_content_different_context"] for r in candidates10), len(candidates10)
        ),
        "label_caution": "Wording hypotheses are analyst notes, not independent labels. "
        "Notification send vs interruption may coexist silently; ask BA.",
    }
    return report, missed


def write_audit(rows, dataset, destination, provisional=True):
    from evaluation.contradictions import evaluate

    if destination.exists():
        raise ValueError("Audit destination exists; preserve prior evidence")
    if not rows or any(row["split"] != "development" for row in rows):
        raise ValueError("Audit is development-only; do not score the held-out test")
    report, records = evaluate(rows, k=10, provisional=provisional)
    retrieval, missed = audit_retrieval(rows, provisional)
    destination.mkdir(parents=True)
    report["dataset_sha256"] = hashlib.sha256(dataset.read_bytes()).hexdigest()
    (destination / "denominator_audit.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False)
    )
    (destination / "retrieval_audit.json").write_text(
        json.dumps(retrieval, indent=2, ensure_ascii=False)
    )
    for name, data in (
        ("all_sample_accounting.csv", records),
        (
            "gold_uncertain_cases.csv",
            [
                {
                    **row,
                    "feedback_a": row["feedback_a"]["content"],
                    "context_a": row["feedback_a"]["context"],
                    "feedback_b": row["feedback_b"]["content"],
                    "context_b": row["feedback_b"]["context"],
                }
                for row in rows
                if row["proposed_label" if provisional else "label"] == "UNCERTAIN"
            ],
        ),
        ("retrieval_misses.csv", missed),
    ):
        if data:
            with (destination / name).open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(data[0]))
                writer.writeheader()
                writer.writerows(data)
