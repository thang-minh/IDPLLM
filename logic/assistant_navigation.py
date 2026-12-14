"""Global navigation catalogue. No API calls, no document actions."""
from logic.assistant_logic import normalize, parse_command

MAIN_FEATURE = "AI Document Processing"
NAV_KEY = "sd_assistant_navigation_request"
CATALOG_KEY = "sd_assistant_catalog"
PAGE_KEY = "sd_assistant_current_page"

# Exact feature names from app.py; unavailable routes are filtered against NAVIGATION_GROUPS.
GUIDES = {
    "Feedback": ("feedback", "Mở Gửi phản hồi, chọn Báo lỗi / Góp ý / Khác, nhập nội dung, đính kèm tối đa 2 ảnh nếu cần rồi nhấn Gửi phản hồi.", ["gui phan hoi", "phan hoi", "bao loi", "gop y", "feedback"]),
    "System Status": ("home", "Xem tổng quan và chọn nhóm chức năng ở sidebar.", ["trang chu", "tong quan", "bat dau"]),
    MAIN_FEATURE: ("document", "Tải PDF hoặc nhập văn bản, chạy PhoBERT, xác nhận nhãn nếu cần rồi chọn phân tích sâu. PDF scan cần OCR hoạt động.", ["phobert", "phan loai", "ocr", "trich xuat van ban", "tri tue tai lieu"]),
    "Form Extraction": ("form", "Mở chức năng Form, tải ảnh tài liệu và sử dụng các bước nhận diện/trích xuất trên trang.", ["trich xuat form", "form", "phan loai anh"]),
    "Document Q&A": ("rag", "Tải các tài liệu vào chức năng hỏi đáp, hoàn tất lập chỉ mục nếu được yêu cầu, rồi đặt câu hỏi.", ["hoi dap da tai lieu", "rag", "faiss"]),
    "Knowledge Graph": ("graph", "Mở Knowledge Graph, cung cấp tài liệu hoặc nội dung và chạy tạo biểu đồ tri thức.", ["knowledge graph", "bieu do tri thuc"]),
    "AI Redaction": ("redact", "Mở Redaction AI, cung cấp tài liệu, kiểm tra vùng cần che trước khi xuất bản sao.", ["redaction ai", "redaction", "che thong tin", "an thong tin"]),
    "Sentiment Analysis": ("sentiment", "Nhập văn bản vào trang Phân tích Cảm xúc và chạy phân tích.", ["phan tich cam xuc", "cam xuc"]),
    "Document Translator": ("translate", "Mở công cụ Dịch Văn bản, cung cấp văn bản, chọn ngôn ngữ đích và chạy dịch.", ["dich van ban", "dich tai lieu", "dich thuat"]),
    "PDF Merge": ("merge", "Tải các PDF, kiểm tra thứ tự, thực hiện ghép và tải file kết quả.", ["ghep pdf", "gop pdf", "noi pdf"]),
    "PDF Split": ("split", "Tải PDF, chọn phạm vi trang cần tách và tải kết quả.", ["tach pdf", "chia pdf"]),
    "PDF Editor": ("edit", "Tải PDF, chọn thao tác xoay, xóa hoặc sắp xếp trang, kiểm tra trước khi xuất.", ["bien tap pdf", "sua pdf", "xoay pdf"]),
    "PDF Signer": ("sign", "Tải PDF, cung cấp chữ ký/ảnh ký theo UI và kiểm tra vị trí trước khi xuất.", ["ky pdf", "ky tai lieu", "chu ky"]),
    "PDF Watermark": ("watermark", "Tải PDF, chọn nội dung/ảnh watermark, kiểm tra vị trí và xuất bản sao.", ["watermark", "dong dau", "dong dau pdf"]),
    "PDF Protect": ("protect", "Tải PDF, đặt mật khẩu theo UI, lưu mật khẩu an toàn và tải bản đã bảo vệ.", ["bao ve pdf", "dat mat khau pdf"]),
    "PDF Unlock": ("unlock", "Tải PDF được phép mở khóa, cung cấp mật khẩu hợp lệ nếu cần và xuất bản sao.", ["mo khoa pdf", "go mat khau pdf"]),
    "Table Extractor": ("table", "Tải PDF vào công cụ bảng, chạy trích xuất và kiểm tra dữ liệu trước khi xuất.", ["trich xuat bang", "bang pdf"]),
    "Document Converter": ("convert", "Chọn tài liệu nguồn và định dạng đích được UI hỗ trợ, sau đó chuyển đổi.", ["chuyen doi tai lieu", "chuyen doi", "convert"]),
    "Document Comparison": ("compare", "Tải hai ảnh tài liệu và chạy so sánh, kiểm tra các khác biệt được phát hiện.", ["so sanh tai lieu", "so sanh anh"]),
    "Document Storage": ("version", "Mở chức năng quản lý phiên bản để lưu, xem hoặc phân tích các phiên bản theo UI.", ["quan ly phien ban", "phien ban"]),
    "Batch Processing": (
    "batch",
    "Mở Xử lý tài liệu hàng loạt, tải nhiều file, "
    "chạy OCR và PhoBERT, xác minh nhãn rồi xuất Excel.",
    [
        "batch processing",
        "xu ly hang loat",
        "xu ly tai lieu hang loat",
    ],
),
}


def build_catalog(groups):
    return {feature: {"group": group, "description": str(meta.get("desc", meta.get("description", "")))}
            for group, features in groups.items() for feature, meta in features.items()}


LEGACY_NAMES = {'System Status': 'Trang chủ', 'AI Document Processing': 'Trí tuệ Tài liệu (PDF)', 'Form Extraction': 'Trích xuất Form (Ảnh)', 'Document Q&A': 'Hỏi đáp Đa Tài liệu', 'AI Redaction': 'Redaction AI', 'Sentiment Analysis': 'Phân tích Cảm xúc', 'Document Translator': 'Dịch Văn bản', 'PDF Merge': 'Ghép PDF', 'PDF Split': 'Tách PDF', 'PDF Editor': 'Biên tập PDF Cơ bản', 'PDF Signer': 'Ký PDF', 'PDF Watermark': 'Đóng dấu Watermark PDF', 'PDF Protect': 'Bảo vệ PDF', 'PDF Unlock': 'Mở khóa PDF', 'Table Extractor': 'Trích xuất Bảng (PDF)', 'Document Converter': 'Chuyển đổi Tài liệu (Local)', 'Document Comparison': 'So sánh Tài liệu (Ảnh)', 'Document Storage': 'Quản lý Phiên bản'}


def resolve_feature(value, catalog):
    clean = normalize(value).strip(" .?!")
    matches = []
    for name in catalog:
        slug, _, aliases = GUIDES.get(name, ("", "", []))
        keys = {normalize(name), normalize(LEGACY_NAMES.get(name, name)), slug, *aliases} - {""}
        if clean in keys:
            matches.append(name)
    return matches[0] if len(matches) == 1 else None


def guide_feature(name, catalog):
    slug, guide, _ = GUIDES.get(name, ("", "", []))
    info = catalog[name]
    body = guide or info["description"] or "Mở chức năng và làm theo hướng dẫn trên trang."
    return f"**{name}**\n\n{body}\n\nNhóm: {info['group']}." + (f"\n\nLệnh mở nhanh: `/open {slug}`." if slug else "")


# FAQ: question, registered route, optional task-specific explanation.
# First four are the compact welcome screen. Remaining questions are expandable.
FAQ_ENTRIES = (
    ("Bắt đầu sử dụng SmartDoc", MAIN_FEATURE, "Chọn AI Document Processing, tải PDF hoặc nhập văn bản, nhấn Chạy Phân loại PhoBERT. Sau đó kiểm tra nhãn và chọn phân tích sâu nếu cần."),
    ("Phân loại tài liệu như thế nào?", MAIN_FEATURE, "Tải PDF hoặc nhập văn bản, nhấn Chạy Phân loại PhoBERT. Hệ thống dự đoán một trong 5 nhãn: Biên bản họp, Hóa đơn GTGT, Hợp đồng lao động, CV, Khác. Kiểm tra xác suất và xác nhận hoặc sửa nhãn."),
    ("Ghép PDF ở đâu?", "PDF Merge", None),
    ("Trích xuất bảng ở đâu?", "Table Extractor", None),
    ("Gửi phản hồi hoặc báo lỗi ở đâu?", "Feedback", None),
    ("Sửa nhãn phân loại như thế nào?", MAIN_FEATURE, "Sau khi chạy PhoBERT, chọn nhãn đúng trong khu vực xác minh rồi lưu. Nếu UI đã tích hợp HITL, dự đoán gốc được giữ nguyên và phản hồi được lưu. Có thể dùng /relabel Khác rồi /confirm trên trang tài liệu nếu đã tích hợp lệnh V1."),
    ("PDF scan không đọc được thì làm gì?", MAIN_FEATURE, "PDF scan cần OCR vì không có lớp văn bản. Kiểm tra Tesseract và ngôn ngữ vie/eng; nếu PDF vẫn không đọc được, kiểm tra cấu hình OCR của ứng dụng. Sau đó chạy lại phân loại."),
    ("Dịch văn bản ở đâu?", "Document Translator", None),
    ("Hỏi đáp nhiều tài liệu như thế nào?", "Document Q&A", None),
    ("Trích xuất thông tin từ ảnh ở đâu?", "Form Extraction", None),
    ("Tách PDF như thế nào?", "PDF Split", None),
    ("Chỉnh sửa trang PDF ở đâu?", "PDF Editor", None),
    ("Ký PDF ở đâu?", "PDF Signer", None),
    ("Đóng dấu watermark ở đâu?", "PDF Watermark", None),
    ("Đặt mật khẩu cho PDF ở đâu?", "PDF Protect", None),
    ("Mở khóa PDF ở đâu?", "PDF Unlock", None),
    ("Chuyển đổi tài liệu ở đâu?", "Document Converter", None),
    ("So sánh hai tài liệu ở đâu?", "Document Comparison", None),
    ("Che thông tin nhạy cảm ở đâu?", "AI Redaction", None),
    ("Tạo biểu đồ tri thức ở đâu?", "Knowledge Graph", None),
    ("Phân tích cảm xúc ở đâu?", "Sentiment Analysis", None),
    ("Xem lịch sử phiên bản ở đâu?", "Document Storage", None),
    ("Xem trạng thái hệ thống ở đâu?", "System Status", None),
    ("Phân tích sâu có cần API không?", MAIN_FEATURE, "PhoBERT chạy local, không cần API. Phân tích sâu bằng LLM cần API đã cấu hình và chỉ chạy khi bạn yêu cầu. Xác minh nhãn nếu hệ thống yêu cầu trước khi phân tích."),
    (
    "Xử lý nhiều tài liệu cùng lúc như thế nào?",
    "Batch Processing",
    None,
),
)


def available_faqs(catalog):
    return [entry for entry in FAQ_ENTRIES if entry[1] in catalog]


def faq_reply(message, catalog):
    clean = normalize(message).strip(" .?!")
    for question, name, answer in available_faqs(catalog):
        if clean == normalize(question).strip(" .?!"):
            if answer is None:
                return guide_feature(name, catalog), None
            slug = GUIDES[name][0]
            return (f"**{name}**\n\n{answer}\n\nNhóm: {catalog[name]['group']}.\n\nLệnh mở nhanh: `/open {slug}`.", None)
    return None


def navigation_reply(message, catalog, current_page):
    """Return (reply, target) or None to delegate to the document router."""
    raw = message.strip()
    faq = faq_reply(raw, catalog)
    if faq is not None:
        return faq
    clean = normalize(raw).strip(" .?!")
    if clean in {"/tools", "/help", "huong dan", "tro giup", "lenh tat", "co nhung chuc nang nao", "bat dau"}:
        tools = "\n".join(f"- `{('/open ' + GUIDES[n][0]) if n in GUIDES else '/open ' + n}` — {n}" for n in catalog)
        return ("Chọn chức năng trong danh sách hoặc nhập lệnh mở nhanh.\n\n" + tools +
                "\n\nỞ trang AI Document Processing: `/classify`, `/review`, `/relabel Khác`, `/confirm`, `/analyze yes`. Chỉ phân tích Groq khi bạn yêu cầu rõ ràng.", None)
    if clean.startswith("/open "):
        name = resolve_feature(raw.split(maxsplit=1)[1], catalog)
        return (guide_feature(name, catalog), name) if name else ("Không tìm thấy chức năng. Nhập `/tools` để xem danh sách.", None)
    if clean == "/open":
        return ("Dùng `/open merge` hoặc `/open <tên chức năng>`. Xem `/tools`.", None)
    for prefix in ("mo trang ", "di den ", "chuyen den ", "vao trang ", "mo "):
        if clean.startswith(prefix):
            name = resolve_feature(clean[len(prefix):], catalog)
            if name:
                return guide_feature(name, catalog), name
    # Only explicit navigation opens pages; questions merely offer a shortcut.
    for prefix in ("cach ", "lam sao de ", "huong dan ", "toi muon "):
        if clean.startswith(prefix):
            clean = clean[len(prefix):]
            break
    for suffix in (" o dau", " nhu the nao", " the nao", " bang cach nao"):
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)]
            name = resolve_feature(clean, catalog)
            if name:
                return guide_feature(name, catalog), None
    cmd = parse_command(raw)
    if current_page != MAIN_FEATURE and cmd.name in {"classify", "review", "relabel", "confirm", "analyze", "upload", "ocr", "qa"}:
        return ("Thao tác này thuộc trang AI Document Processing. Dùng `/open document` để mở trang, sau đó thực hiện lại lệnh trên tài liệu hiện tại. Không có thao tác nào đã được thực thi.", None)
    if current_page != MAIN_FEATURE and cmd.name == "translate" and "Document Translator" in catalog:
        return guide_feature("Document Translator", catalog), None
    if current_page != MAIN_FEATURE and cmd.name == "status":
        return f"Bạn đang ở trang **{current_page}**. Để xem trạng thái PhoBERT, mở `/open document`.", None
    # Preserve V1 commands on the document page.
    if cmd.name != "unknown":
        return None
    name = resolve_feature(clean, catalog)
    if name:
        return guide_feature(name, catalog), None
    return None


CURRENT_KEY = "current_nav_feature"
GROUP_WIDGET_KEY = "selected_nav_group"
FEATURE_WIDGET_KEY = "feature_nav_radio"


def set_destination(state, catalog, target):
    """Only call before widget creation or from an on_change callback."""
    if target not in catalog:
        return None
    state[CURRENT_KEY] = target
    state[GROUP_WIDGET_KEY] = catalog[target]["group"]
    state[FEATURE_WIDGET_KEY] = target
    return target


def consume_navigation(state, catalog):
    return set_destination(state, catalog, state.pop(NAV_KEY, None))


def synchronize_navigation(state, catalog):
    """Resolve a queued navigation or restore the canonical active route."""
    if not catalog:
        return None
    target = consume_navigation(state, catalog)
    if target is None:
        target = state.get(CURRENT_KEY)
        if target not in catalog:
            target = "System Status" if "System Status" in catalog else next(iter(catalog))
    return set_destination(state, catalog, target)


def change_group(state, catalog):
    group = state.get(GROUP_WIDGET_KEY)
    options = [name for name, meta in catalog.items() if meta["group"] == group]
    if not options:
        return None
    current = state.get(CURRENT_KEY)
    return set_destination(state, catalog, current if current in options else options[0])


def change_feature(state, catalog):
    target = state.get(FEATURE_WIDGET_KEY)
    if target in catalog and catalog[target]["group"] == state.get(GROUP_WIDGET_KEY):
        state[CURRENT_KEY] = target
        return target
    return None
