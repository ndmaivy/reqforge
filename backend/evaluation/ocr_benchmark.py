"""Generate synthetic PDF smoke cases or score independent page transcriptions."""

import argparse
import json
import unicodedata
from collections import Counter
from pathlib import Path


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def distance(reference, prediction):
    previous = list(range(len(prediction) + 1))
    for index, expected in enumerate(reference, 1):
        current = [index]
        for column, actual in enumerate(prediction, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[column] + 1,
                    previous[column - 1] + (expected != actual),
                )
            )
        previous = current
    return previous[-1]


def score(reference, predictions):
    expected = {row["id"]: row for row in reference}
    actual = {row["id"]: row for row in predictions}
    if (
        len(expected) != len(reference)
        or len(actual) != len(predictions)
        or actual.keys() - expected
    ):
        raise ValueError("Page IDs must be unique and predictions must match reference page IDs")
    pages = []
    for key, gold in expected.items():
        result = actual.get(key, {})
        status = result.get("status", "missing")
        if status not in {"ok", "blank", "error", "timeout", "missing"}:
            raise ValueError(f"Invalid status for {key}")
        text = normalized(gold["text"])
        observed = normalized(result["text"]) if status == "ok" else ""
        blocks = Counter(map(normalized, gold["feedback"]))
        candidates = Counter(map(normalized, result["feedback"])) if status == "ok" else Counter()
        pages.append(
            {
                "id": key,
                "status": status,
                "char_edits": distance(text, observed),
                "gold_chars": len(text),
                "word_edits": distance(text.split(), observed.split()),
                "gold_words": len(text.split()),
                "exact_feedback": sum((blocks & candidates).values()),
                "gold_feedback": blocks.total(),
                "predicted_feedback": candidates.total(),
            }
        )

    def total(key):
        return sum(page[key] for page in pages)

    def ratio(a, b):
        return a / b if b else None

    summary = {
        key: total(key)
        for key in (
            "char_edits",
            "gold_chars",
            "word_edits",
            "gold_words",
            "exact_feedback",
            "gold_feedback",
            "predicted_feedback",
        )
    }
    summary.update(
        {
            "cer": ratio(total("char_edits"), total("gold_chars")),
            "wer": ratio(total("word_edits"), total("gold_words")),
            "exact_feedback_precision": ratio(total("exact_feedback"), total("predicted_feedback")),
            "exact_feedback_recall": ratio(total("exact_feedback"), total("gold_feedback")),
            "page_status": dict(Counter(page["status"] for page in pages)),
        }
    )
    return {"summary": summary, "pages": pages}


def generate(folder, font):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    text = [
        "Tôi muốn nhận thông báo khi có cập nhật.",
        "Cho phép tải báo cáo theo từng dự án.",
        "Hiển thị lịch sử chỉnh sửa yêu cầu.",
    ]
    cases = {
        "scan-one": [text[:2]],
        "scan-multiple": [text[:2], text[2:]],
        "scan-low-quality": [text[:2]],
        "scan-blank": [[]],
    }
    folder.mkdir(parents=True, exist_ok=True)
    reference = []
    for name, pages in cases.items():
        images = []
        for number, items in enumerate(pages, 1):
            lines = [f"{index}. {value}" for index, value in enumerate(items, 1)]
            image = Image.new("RGB", (1240, 1754), "white")
            draw = ImageDraw.Draw(image)
            face = ImageFont.truetype(str(font), 34)
            for index, line in enumerate(lines):
                draw.text((110, 170 + 92 * index), line, font=face, fill="black")
            if name == "scan-low-quality":
                image = (
                    image.resize((310, 439)).resize(image.size).filter(ImageFilter.GaussianBlur(2))
                )
            images.append(image)
            reference.append(
                {"id": f"{name}:{number}", "text": "\n".join(lines), "feedback": items}
            )
        with (folder / f"{name}.pdf").open("xb") as output:
            images[0].save(
                output, format="PDF", save_all=True, append_images=images[1:], resolution=150
            )
    with (folder / "synthetic-reference.json").open("x") as output:
        json.dump(reference, output, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    samples = commands.add_parser("generate")
    samples.add_argument("output", type=Path)
    samples.add_argument("--font", type=Path, required=True)
    benchmark = commands.add_parser("score")
    benchmark.add_argument("reference", type=Path)
    benchmark.add_argument("predictions", type=Path)
    args = parser.parse_args()
    if args.command == "generate":
        generate(args.output, args.font)
    else:
        result = score(
            json.loads(args.reference.read_text()), json.loads(args.predictions.read_text())
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
