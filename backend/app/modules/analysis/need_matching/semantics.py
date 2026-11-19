"""Bounded, explainable phrase recognition, not a general semantic language model."""

import re
import unicodedata
from dataclasses import asdict, dataclass

EXTRACTOR_VERSION = "grounded_phrase_vi_v1"

# Keys are backend-owned concepts. Aliases are reviewed rules, not learned embeddings.
OBJECTS = {
    "google_account": ("tài khoản Google", "Google account", "Google"),
    "facebook_account": ("tài khoản Facebook", "Facebook account", "Facebook"),
    "password": ("mật khẩu", "password"),
    "reminder": ("nhắc nhở", "lời nhắc", "lịch nhắc", "reminder"),
    "notification": ("thông báo", "notification"),
    "history": ("lịch sử uống thuốc", "lịch sử", "history"),
    "report": ("báo cáo", "report"),
    "profile": ("hồ sơ", "profile"),
    "file": ("tệp", "tập tin", "file"),
    "data": ("dữ liệu", "data"),
    "schedule": ("lịch uống thuốc", "lịch uống", "schedule"),
    "interface": ("giao diện", "interface"),
}
ACTIONS = {
    "authenticate": ("đăng nhập", "log in", "sign in", "login"),
    "unlink": ("xóa liên kết", "hủy liên kết", "ngắt liên kết", "unlink", "disconnect"),
    "link": ("liên kết", "connect"),
    "delete": ("xóa", "xoá", "delete", "remove"),
    "create": ("tạo", "create"),
    "edit": ("chỉnh sửa", "sửa", "thay đổi", "đổi", "cập nhật", "update", "edit", "change"),
    "export": ("xuất", "tải xuống", "export", "download"),
    "import": ("nhập dữ liệu", "nhập", "import", "upload"),
    "preview": ("xem trước", "preview"),
    "view": ("xem", "hiển thị", "show", "view"),
    "configure": ("tùy chỉnh", "cấu hình", "thiết lập", "configure", "customize"),
    "enable": ("bật", "enable"),
    "disable": ("tắt", "disable"),
}
GOALS = {
    "passwordless": (
        "không cần tạo mật khẩu mới",
        "không cần tạo mật khẩu",
        "không cần mật khẩu",
        "without a password",
    ),
    "save_time": ("tiết kiệm thời gian", "save time"),
    "avoid_missing": ("không bỏ lỡ", "tránh bỏ lỡ"),
    "avoid_confusion": ("tránh nhầm lẫn", "avoid confusion"),
}
CONTEXT = {
    "connectivity:offline": ("ngoại tuyến", "không có mạng", "offline"),
    "connectivity:online": ("trực tuyến", "có kết nối mạng", "online"),
    "timing:before_change": ("trước khi thay đổi", "trước khi sửa", "before editing"),
    "timing:after_change": ("sau khi thay đổi", "sau khi sửa", "after editing"),
    "scope:per_medication": ("từng loại thuốc", "mỗi loại thuốc", "per medication"),
    "scope:all_medications": ("toàn bộ thuốc", "tất cả thuốc", "all medications"),
    "account:work": ("tài khoản cơ quan", "work account"),
    "account:personal": ("tài khoản cá nhân", "personal account"),
    "platform:web": ("trên web", "on the web"),
    "platform:mobile": ("trên điện thoại", "on mobile"),
}
FUNCTION_WORDS = set(
    normalized
    for normalized in (
        "toi muon can nen cho phep nguoi dung he thong tinh nang kha nang su dung "
        "bang qua voi cua cac nhung mot va hoac duoc de bo sung xin vui long "
        "khong chang chua the co ma nham la nay nay se giup chung ta minh "
        "i want need users user the a to with via using allow shall should "
        "not never cannot can without if when on in for and or"
    ).split()
)


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold().replace("đ", "d")
    value = "".join(
        char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char)
    )
    return " ".join(re.findall(r"[^\W_]+", value, re.UNICODE))


@dataclass(frozen=True)
class GroundedConcept:
    concept: str
    quote: str  # Exact substring of normalized_source, never an invented paraphrase.


@dataclass(frozen=True)
class SemanticFrame:
    source: str
    normalized_source: str
    objects: tuple[GroundedConcept, ...]
    actions: tuple[GroundedConcept, ...]
    goals: tuple[GroundedConcept, ...]
    contexts: tuple[GroundedConcept, ...]
    polarity: str  # AFFIRMED / NEGATED / UNKNOWN, bound to the primary action.
    uncertainties: tuple[str, ...]
    extractor_version: str = EXTRACTOR_VERSION

    def snapshot(self) -> dict:
        return asdict(self)


def _recognize(text: str, aliases: dict) -> tuple[tuple[GroundedConcept, ...], list[tuple]]:
    hits = []
    for concept, phrases in aliases.items():
        for phrase in phrases:
            normalized = normalize(phrase)
            for match in re.finditer(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", text):
                hits.append((match.start(), match.end(), concept, match.group()))
    # Longest phrase wins overlapping spans: 'xóa liên kết' must not become 'xóa' + 'liên kết'.
    chosen = []
    for hit in sorted(hits, key=lambda hit: (-(hit[1] - hit[0]), hit[0], hit[2])):
        if not any(hit[0] < prior[1] and prior[0] < hit[1] for prior in chosen):
            chosen.append(hit)
    atoms = {GroundedConcept(hit[2], hit[3]) for hit in chosen}
    return tuple(sorted(atoms, key=lambda atom: (atom.concept, atom.quote))), sorted(chosen)


def extract_frame(source: str) -> SemanticFrame:
    """Recognize only supported phrases. Unknown slots remain empty, never inferred."""
    text = normalize(source)
    # Separate purpose/condition tails to avoid treating secondary actions as the main need.
    core = text
    for match in re.finditer(
        r"\b(?:ma khong can|without|nham|de|truoc khi|sau khi|khi|neu)\b", text
    ):
        prefix = text[: match.start()]
        if _recognize(prefix, ACTIONS)[0]:
            core = prefix
            break
    objects, _ = _recognize(core, OBJECTS)
    actions, hits = _recognize(core, ACTIONS)
    goals, _ = _recognize(text, GOALS)
    contexts, _ = _recognize(text, CONTEXT)
    uncertainties = []
    if not objects:
        uncertainties.append("unknown_object")
    if not actions:
        uncertainties.append("unknown_action")
    action_keys = {item.concept for item in actions}
    polarity = "UNKNOWN"
    if len(action_keys) == 1:
        polarities = set()
        for start, _, _, _ in hits:
            prefix = core[:start]
            negative = re.search(
                r"\b(?:khong|chang|not|never)(?: (?:muon|can|nen|duoc|want|need|to))* $",
                prefix,
            )
            inability = re.search(r"\b(?:khong the|chua the|cannot|can not) $", prefix)
            polarities.add("UNKNOWN" if inability else "NEGATED" if negative else "AFFIRMED")
        if len(polarities) == 1:
            polarity = polarities.pop()
    if polarity == "UNKNOWN":
        uncertainties.append("unknown_or_compound_action_polarity")
    if polarity == "AFFIRMED" and re.search(r"\b(?:khong|chang|not|never)\b", core):
        known_negative_spans = _recognize(core, GOALS)[1] + _recognize(core, CONTEXT)[1]
        if any(
            not any(start <= match.start() < end for start, end, _, _ in known_negative_spans)
            for match in re.finditer(r"\b(?:khong|chang|not|never)\b", core)
        ):
            uncertainties.append("unbound_negation")
    # Unparsed conditions are not silently equivalent to no condition.
    if re.search(r"\b(?:neu|khi|trong truong hop|if|when)\b", text) and not contexts:
        uncertainties.append("unparsed_condition")
    remainder = list(text)
    for vocabulary in (OBJECTS, ACTIONS, GOALS, CONTEXT):
        for start, end, _, _ in _recognize(text, vocabulary)[1]:
            remainder[start:end] = " " * (end - start)
    unexplained = sorted(set("".join(remainder).split()) - FUNCTION_WORDS)
    if unexplained:
        # Unknown qualifiers/nouns must not silently vanish (e.g. financial vs medical report).
        uncertainties.append("unparsed_terms:" + ",".join(unexplained))
    return SemanticFrame(
        source, text, objects, actions, goals, contexts, polarity, tuple(uncertainties)
    )


def lexical_features(text: str) -> set[str]:
    # Keep negation words; lexical overlap is only a minor, explicitly lexical component.
    stop = {
        "toi",
        "muon",
        "can",
        "nguoi",
        "dung",
        "cho",
        "phep",
        "he",
        "thong",
        "i",
        "want",
        "the",
        "a",
        "to",
        "user",
        "users",
    }
    tokens = [token for token in normalize(text).split() if token not in stop]
    return set(tokens) | {f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False)}
