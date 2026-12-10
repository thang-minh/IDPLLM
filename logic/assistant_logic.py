"""Local, deterministic command router for SmartDoc. No LLM or network calls."""
from dataclasses import dataclass
import math
import re
import unicodedata


@dataclass(frozen=True)
class Command:
    name: str
    argument: str = ""


def normalize(value):
    value = unicodedata.normalize("NFD", str(value).casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", value.replace("đ", "d").replace("_", " ")).strip()


ALIASES = {
    "huong dan": "help", "tro giup": "help", "lenh tat": "help",
    "tai tai lieu": "upload", "tai pdf": "upload",
    "ocr": "ocr", "trich xuat van ban": "ocr",
    "phan loai": "classify", "phan loai tai lieu": "classify",
    "phan loai tai lieu nay": "classify", "chay phobert": "classify",
    "trang thai": "status", "ket qua": "status",
    "kiem tra nhan": "review", "kiem tra ket qua": "review",
    "sua nhan": "relabel", "doi nhan": "relabel",
    "xac nhan nhan": "review", # guidance only; explicit /confirm commits
    "phan tich sau": "analyze", "phan tich tai lieu": "analyze",
    "dich tai lieu": "translate", "hoi dap": "qa",
}
COMMANDS = {"help", "status", "upload", "ocr", "classify", "review", "relabel", "confirm", "analyze", "translate", "qa"}
LABELS = {
    "bien ban hop": "Biên bản họp", "hoa don gtgt": "Hóa đơn GTGT",
    "hop dong lao dong": "Hợp đồng lao động", "cv": "CV", "khac": "Khác",
}
LABEL_ALIASES = {"bbh": "bien ban hop", "hoa don": "hoa don gtgt", "hd gtgt": "hoa don gtgt", "hdld": "hop dong lao dong", "hop dong": "hop dong lao dong", "ho so xin viec": "cv"}


def parse_command(message):
    message = message.strip()
    if message.startswith("/"):
        parts = message[1:].split(maxsplit=1)
        name = parts[0].casefold() if parts else ""
        return Command(name if name in COMMANDS else "unknown", parts[1].strip() if len(parts) == 2 else "")
    clean = normalize(message).rstrip(".!?")
    for prefix in ("sua nhan thanh ", "doi nhan thanh ", "sua nhan sang ", "doi nhan sang "):
        if clean.startswith(prefix):
            return Command("relabel", clean[len(prefix):])
    return Command(ALIASES.get(clean, "unknown"))


def label_name(label):
    return LABELS.get(normalize(label), str(label))


def resolve_label(argument, probabilities):
    key = normalize(argument)
    key = LABEL_ALIASES.get(key, key)
    # Preserve exact label IDs from the model, not a hardcoded label ordering.
    matches = [label for label in probabilities if normalize(label) == key]
    return matches[0] if len(matches) == 1 else None


def valid_result(result):
    if not isinstance(result, dict) or result.get("error"):
        return False
    p = result.get("probabilities")
    if not isinstance(p, dict) or len(p) != 5 or result.get("label") not in p:
        return False
    if {normalize(k) for k in p} != set(LABELS):
        return False
    try:
        c = float(result["confidence"])
        values = [float(x) for x in p.values()]
        return (math.isfinite(c) and 0 <= c <= 1 and all(math.isfinite(x) and 0 <= x <= 1 for x in values)
                and abs(sum(values) - 1) < 0.01 and abs(c - float(p[result["label"]])) < 0.0001)
    except (ValueError, TypeError, KeyError):
        return False


def confirmed_label(state):
    review = state.get("msd_classification_review")
    result = state.get("msd_phobert_result")
    pid = state.get("msd_prediction_id")
    if pid and isinstance(review, dict) and review.get("prediction_id") == pid and valid_result(result):
        label = review.get("confirmed_label")
        if label in result["probabilities"]:
            return label
    return None


def can_analyze(state, threshold=0.70):
    result = state.get("msd_phobert_result")
    return bool(state.get("msd_local_done") and state.get("msd_full_text") and valid_result(result)
                and (confirmed_label(state) is not None or float(result["confidence"]) >= threshold))


HELP = """**Lệnh SmartDoc Assistant**

`/upload` — hướng dẫn tải PDF hoặc nhập text.  
`/ocr` — hướng dẫn trích xuất và xử lý PDF scan.  
`/classify` — chạy PhoBERT local cho tài liệu hiện tại.  
`/status` — xem trạng thái pipeline.  
`/review` — xem dự đoán và nhãn xác nhận.  
`/relabel Khác` — đề xuất sửa nhãn (chưa lưu).  
`/confirm` — xác nhận nhãn đang đề xuất hoặc nhãn hiện tại.  
`/confirm CV` — xác nhận trực tiếp nhãn cụ thể.  
`/analyze` — hướng dẫn phân tích Groq; `/analyze yes` thực hiện gửi văn bản.  
`/qa` — hướng dẫn hỏi đáp.  
`/translate` — hướng dẫn dịch thuật.

Có thể nhập tiếng Việt, ví dụ: “phân loại tài liệu này”, “sửa nhãn thành Khác”."""


def route(message, state, has_content, threshold=0.70):
    """Return (response, action). State mutations only stage a relabel, never commit it."""
    cmd = parse_command(message)
    name, arg = cmd.name, cmd.argument
    result = state.get("msd_phobert_result")
    ready = bool(has_content and state.get("msd_local_done") and valid_result(result))
    pid = state.get("msd_prediction_id")
    confirmed = confirmed_label(state) if ready else None
    pending = state.get("msd_assistant_pending")
    staged = pending.get("label") if ready and pid and isinstance(pending, dict) and pending.get("prediction_id") == pid else None
    if ready and staged not in result["probabilities"]:
        staged = None
    if name not in {"relabel", "confirm", "analyze", "unknown"} and arg:
        return f"Lệnh `/{name}` không nhận tham số. Gõ `/help` để xem cú pháp.", None
    if name == "help":
        return HELP, None
    if name == "upload":
        return "Ở bước 1, chọn Upload PDF hoặc Nhập văn bản trực tiếp. Chatbot không tự truy cập file trên máy bạn.", None
    if name == "ocr":
        return "Tải PDF ở bước 1 rồi dùng `/classify` để trích xuất văn bản và phân loại. PDF có lớp text được đọc trực tiếp; PDF scan cần OCR dự phòng hoạt động. Lệnh /ocr hiện chỉ hướng dẫn, không ép chạy OCR riêng.", None
    if name in {"status", "review"}:
        if not has_content:
            return "Chưa có tài liệu. Tải PDF hoặc nhập văn bản tại bước 1.", None
        if not ready:
            return "Đã có đầu vào nhưng chưa có kết quả hợp lệ. Gõ `/classify`.", None
        status = f"PhoBERT: **{label_name(result['label'])}** — Softmax {float(result['confidence']):.2%}.\n\nNhãn xác nhận: **{label_name(confirmed) if confirmed else 'Chưa xác nhận'}**."
        if staged:
            status += f"\n\nNhãn đề xuất sửa: **{label_name(staged)}** (chưa lưu)."
        if not can_analyze(state, threshold):
            status += "\n\nCần xác minh trước khi phân tích sâu."
        elif state.get("msd_llm_done"):
            status += "\n\nĐã có kết quả phân tích sâu."
        else:
            status += "\n\nCó thể phân tích sâu khi bạn yêu cầu."
        return status + "\n\nDùng `/relabel <nhãn>` hoặc `/confirm` để xác minh.", None
    if name == "classify":
        if not has_content:
            return "Chưa có tài liệu. Hãy tải PDF hoặc nhập văn bản trước.", None
        if state.get("msd_local_done"):
            return "Đã có lượt phân loại. Dùng `/review` hoặc nhấn Phân loại lại ở bước 2 để bắt đầu lượt mới.", None
        return None, {"name": "classify"}
    if name in {"relabel", "confirm"}:
        if not ready or not pid:
            return "Cần chạy `/classify` và có kết quả hợp lệ trước khi xác nhận nhãn.", None
        if name == "relabel" and not arg:
            return "Chọn nhãn bằng `/relabel <nhãn>`: Biên bản họp, Hóa đơn GTGT, Hợp đồng lao động, CV, Khác. Sau đó dùng `/confirm` để lưu.", None
        label = resolve_label(arg, result["probabilities"]) if arg else (staged or confirmed or result["label"])
        if label is None:
            return "Nhãn không hợp lệ. Các nhãn: Biên bản họp, Hóa đơn GTGT, Hợp đồng lao động, CV, Khác.", None
        if name == "relabel":
            state["msd_assistant_pending"] = {"prediction_id": pid, "label": label}
            return f"Đề xuất nhãn **{label_name(label)}**. Chưa lưu dữ liệu. Gõ `/confirm` để xác nhận hoặc `/relabel <nhãn>` để thay đổi.", None
        return None, {"name": "confirm", "label": label, "prediction_id": pid}
    if name == "analyze":
        if arg and normalize(arg) != "yes":
            return "Dùng `/analyze` hoặc `/analyze yes`.", None
        if not ready:
            return "Hãy chạy `/classify` trước khi phân tích.", None
        if not can_analyze(state, threshold):
            return "Kết quả có xác suất thấp hoặc chưa hợp lệ. Dùng `/review` rồi xác nhận nhãn trước.", None
        if state.get("msd_llm_done"):
            return "Đã có kết quả phân tích ở bước 3. Nhấn Làm mới Phân tích nếu cần chạy lại.", None
        if not arg:
            return "Phân tích sâu sẽ gửi nội dung văn bản (tối đa 12.000 ký tự theo pipeline hiện tại) tới Groq API. Nếu đồng ý gửi, gõ `/analyze yes` hoặc nhấn nút phân tích ở bước 3.", None
        return None, {"name": "analyze"}
    if name in {"translate", "qa"}:
        if not has_content or not can_analyze(state, threshold) or not state.get("msd_llm_done"):
            return "Hãy hoàn tất phân loại, xác minh nếu cần và phân tích sâu trước. Sau đó mở tab tương ứng ở bước 3.", None
        return ("Mở tab Dịch thuật ở bước 3, chọn ngôn ngữ rồi nhấn Dịch ngay. Lệnh này chỉ hướng dẫn." if name == "translate" else "Mở tab Chat với Tài liệu ở bước 3, nhập câu hỏi rồi nhấn Gửi câu hỏi. Lệnh này chỉ hướng dẫn."), None
    return "Chưa nhận diện được yêu cầu. Gõ `/help` để xem các lệnh hỗ trợ. Tôi không tự thực thi lệnh không rõ ràng.", None
