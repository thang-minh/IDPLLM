import os
from datetime import datetime
from html import escape

import nltk
import pytesseract
import streamlit as st
from dotenv import load_dotenv

# =========================================================
# 1. PAGE CONFIG (MUST BE FIRST STREAMLIT CALL)
# =========================================================
st.set_page_config(
    page_title="SmartDoc AI – Document Studio",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "About": "# SmartDoc AI Platform\nNền tảng xử lý tài liệu thông minh toàn diện."
    },
)

# =========================================================
# 2. ENVIRONMENT & SYSTEM INTEGRATION
# =========================================================
load_dotenv()

TESSERACT_PATH_ENV = os.getenv("TESSERACT_CMD")
POPPLER_PATH_ENV_CONFIG = os.getenv("POPPLER_PATH")

OPENROUTER_API_KEY_ENV = os.getenv("OPENROUTER_API_KEY")
GROQ_API_KEY_ENV = os.getenv("GROQ_API_KEY")
API_KEY_CONFIG = GROQ_API_KEY_ENV if GROQ_API_KEY_ENV else OPENROUTER_API_KEY_ENV

if TESSERACT_PATH_ENV and os.path.exists(TESSERACT_PATH_ENV):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH_ENV
elif os.name == "nt":
    for path in [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]:
        if os.path.exists(path):
            pytesseract.pytesseract.tesseract_cmd = path
            break


def ensure_nltk_resource(resource_path, download_name):
    try:
        nltk.data.find(resource_path)
    except LookupError:
        try:
            nltk.download(download_name, quiet=True)
        except Exception:
            pass


ensure_nltk_resource("tokenizers/punkt", "punkt")
ensure_nltk_resource("corpora/wordnet", "wordnet")
ensure_nltk_resource("corpora/omw-1.4", "omw-1.4")

# =========================================================
# 3. IMPORT UI MODULES & DESIGN SYSTEM
# =========================================================
from ui_modules.main_smartdoc_ui import show_main_smartdoc_ui
from ui_modules.form_extractor_ui import show_form_extractor_ui
from ui_modules.version_manager_ui import show_version_manager_ui
from ui_modules.multi_doc_qna_ui import show_multi_doc_qna_ui
from ui_modules.knowledge_graph_ui import show_knowledge_graph_ui
from ui_modules.pdf_redaction_ui import show_pdf_redaction_ui
from ui_modules.table_extractor_ui import show_table_extractor_ui
from ui_modules.compare_module_ui import show_compare_module_ui
from ui_modules.converter_ui import show_converter_ui
from ui_modules.sentiment_analyzer_ui import show_sentiment_analyzer_ui
from ui_modules.translator_ui import show_translator_ui
from ui_modules.pdf_merge_ui import show_pdf_merge_ui
from ui_modules.pdf_split_ui import show_pdf_split_ui
from ui_modules.pdf_watermark_ui import show_pdf_watermark_ui
from ui_modules.pdf_unlock_ui import show_pdf_unlock_ui
from ui_modules.pdf_protect_ui import show_pdf_protect_ui
from ui_modules.pdf_editor_ui import show_pdf_editor_ui
from ui_modules.pdf_signer_ui import show_pdf_signer_ui
from ui_modules.batch_processing_ui import show_batch_processing_ui

from ui_modules.feedback_ui import show_feedback_ui

from ui_modules.assistant_ui import (
    prepare_assistant_navigation, render_global_assistant, render_document_fallback,
)
from logic.assistant_navigation import NAV_KEY, CURRENT_KEY

from ui_utils.dark_mode import manage_dark_mode
from ui_utils.ui_components import (
    get_runtime_system_status,
    render_sidebar_system_status,
    render_svg_icon,
)
from ui_modules.auth_ui import (
    clear_auth_session,
    is_authenticated,
    render_auth_page,
    render_sidebar_user_card,
    restore_session_from_cookie,
    scrub_oauth_url_hash,
    sync_auth_cookie,
)
from logic.usage_tracker import track_feature_navigation

# Apply Global Document Studio Design System CSS
manage_dark_mode()

# =========================================================
# 4. NAVIGATION REGISTRY WITH CLEAN URL ENDPOINTS
# =========================================================
NAVIGATION_GROUPS = {
    "SYSTEM": {
        "System Status": {
            "label": "Trang chủ",
            "url_path": "home",
            "default": True,
            "icon": "home",
            "desc": "Không gian làm việc chính, trạng thái hệ thống và lối tắt nhanh.",
            "route": lambda: show_home_dashboard(),
        },
        "Feedback": {
            "label": "Gửi phản hồi",
            "url_path": "feedback",
            "icon": "message",
            "desc": "Gửi báo lỗi, góp ý và ảnh minh họa cho SmartDoc.",
            "route": lambda: show_feedback_ui(),
        },
    },
    "AI DOCUMENT": {
        "AI Document Processing": {
            "label": "Phân tích & Phân loại PDF",
            "url_path": "pdf-analysis",
            "icon": "cpu",
            "desc": "Phân loại tài liệu tiếng Việt với PhoBERT, OCR và phân tích sâu bằng LLM.",
            "route": lambda: show_main_smartdoc_ui(API_KEY_CONFIG, POPPLER_PATH_ENV_CONFIG),
        }, 
        "Batch Processing": {
            "label": "Xử lý tài liệu hàng loạt",
            "url_path": "batch-processing",
            "icon": "layers",
            "desc": (
               "OCR và phân loại PhoBERT nhiều tài liệu, "
               "xác minh và xuất Excel."
            ),
        "route": lambda: show_batch_processing_ui(),
        },
        
        "Form Extraction": {
            "label": "Trích xuất Form (Ảnh)",
            "url_path": "form-extraction",
            "icon": "scan",
            "desc": "Nhận diện loại giấy tờ bằng EfficientNetV2B0, OCR và trích xuất dữ liệu JSON.",
            "route": lambda: show_form_extractor_ui(API_KEY_CONFIG),
        },
        "Document Storage": {
            "label": "Quản lý Phiên bản",
            "url_path": "document-storage",
            "icon": "folder",
            "desc": "Lưu trữ lịch sử tài liệu, so sánh thay đổi và khôi phục các phiên bản trước.",
            "route": lambda: show_version_manager_ui(API_KEY_CONFIG),
        },
    },
    "AI KNOWLEDGE": {
        "Document Q&A": {
            "label": "Hỏi đáp Đa Tài liệu",
            "url_path": "document-qa",
            "icon": "message",
            "desc": "Tìm kiếm ngữ nghĩa và hỏi đáp trên nhiều tài liệu PDF với FAISS RAG.",
            "route": lambda: show_multi_doc_qna_ui(API_KEY_CONFIG, POPPLER_PATH_ENV_CONFIG),
        },
        "Knowledge Graph": {
            "label": "Sơ đồ Tri thức (Graph)",
            "url_path": "knowledge-graph",
            "icon": "network",
            "desc": "Trực quan hóa mối quan hệ giữa các thực thể quan trọng trong tài liệu.",
            "route": lambda: show_knowledge_graph_ui(API_KEY_CONFIG, POPPLER_PATH_ENV_CONFIG),
        },
    },
    "AI SECURITY": {
        "AI Redaction": {
            "label": "Che thông tin nhạy cảm",
            "url_path": "ai-redaction",
            "icon": "shield",
            "desc": "Phát hiện và xóa vĩnh viễn dữ liệu PII (CCCD, SĐT, Email, STK) trong PDF.",
            "route": lambda: show_pdf_redaction_ui(),
        },
    },
    "DOCUMENT TOOLS": {
        "Table Extractor": {
            "label": "Trích xuất Bảng (PDF)",
            "url_path": "table-extractor",
            "icon": "table",
            "desc": "Nhận diện bảng biểu từ PDF và xuất sang Excel/CSV sạch sẽ.",
            "route": lambda: show_table_extractor_ui(),
        },
        "Document Comparison": {
            "label": "So sánh Tài liệu (Ảnh)",
            "url_path": "document-comparison",
            "icon": "compare",
            "desc": "Đối chiếu 2 phiên bản ảnh tài liệu và tô sáng từng khác biệt.",
            "route": lambda: show_compare_module_ui(),
        },
        "Document Converter": {
            "label": "Chuyển đổi Định dạng",
            "url_path": "document-converter",
            "icon": "convert",
            "desc": "Chuyển đổi cục bộ giữa Ảnh, PDF và Microsoft Word (.docx).",
            "route": lambda: show_converter_ui(),
        },
        "Sentiment Analysis": {
            "label": "Phân tích Cảm xúc",
            "url_path": "sentiment-analysis",
            "icon": "activity",
            "desc": "Đánh giá sắc thái văn bản, từ khóa nổi bật và gợi ý phản hồi.",
            "route": lambda: show_sentiment_analyzer_ui(API_KEY_CONFIG),
        },
        "Document Translator": {
            "label": "Dịch Văn bản AI",
            "url_path": "document-translator",
            "icon": "languages",
            "desc": "Dịch tài liệu đa ngôn ngữ giữ nguyên ngữ cảnh chuyên môn.",
            "route": lambda: show_translator_ui(API_KEY_CONFIG),
        },
        "PDF Editor": {
            "label": "Biên tập Trang PDF",
            "url_path": "pdf-editor",
            "icon": "edit",
            "desc": "Xoay, xóa, sắp xếp lại trang và thêm chú thích văn bản vào PDF.",
            "route": lambda: show_pdf_editor_ui(),
        },
        "PDF Signer": {
            "label": "Ký & Đóng dấu PDF",
            "url_path": "pdf-signer",
            "icon": "pen",
            "desc": "Chèn ảnh chữ ký hoặc con dấu vào vị trí tùy chỉnh trên trang PDF.",
            "route": lambda: show_pdf_signer_ui(),
        },
        "PDF Merge": {
            "label": "Ghép nhiều PDF",
            "url_path": "pdf-merge",
            "icon": "layers",
            "desc": "Gộp nhiều tệp PDF thành một tài liệu hoàn chỉnh theo thứ tự.",
            "route": lambda: show_pdf_merge_ui(),
        },
        "PDF Split": {
            "label": "Tách trang PDF",
            "url_path": "pdf-split",
            "icon": "scissors",
            "desc": "Tách PDF thành từng trang riêng lẻ hoặc theo khoảng trang tùy chọn.",
            "route": lambda: show_pdf_split_ui(),
        },
        "PDF Watermark": {
            "label": "Đóng dấu Watermark",
            "url_path": "pdf-watermark",
            "icon": "droplet",
            "desc": "Đóng dấu chìm văn bản hoặc logo lên các trang PDF để bảo vệ bản quyền.",
            "route": lambda: show_pdf_watermark_ui(),
        },
        "PDF Protect": {
            "label": "Bảo vệ PDF (Mật khẩu)",
            "url_path": "pdf-protect",
            "icon": "lock",
            "desc": "Mã hóa AES-256 và thiết lập mật khẩu, quyền in/sao chép cho PDF.",
            "route": lambda: show_pdf_protect_ui(),
        },
        "PDF Unlock": {
            "label": "Mở khóa PDF",
            "url_path": "pdf-unlock",
            "icon": "unlock",
            "desc": "Gỡ bỏ mật khẩu và giới hạn quyền trên file PDF được phép truy cập.",
            "route": lambda: show_pdf_unlock_ui(),
        },
    },

}

GROUP_DISPLAY_LABELS = {
    "AI DOCUMENT": "AI Tài liệu",
    "AI KNOWLEDGE": "Tri thức & Hỏi đáp",
    "AI SECURITY": "Bảo mật PII",
    "DOCUMENT TOOLS": "Công cụ PDF & Văn bản",
}

# =========================================================
# 5. HOME DASHBOARD (DOCUMENT STUDIO WORKSPACE)
# =========================================================
FEATURE_PAGES = {}
URL_PATH_TO_FEATURE = {}


def navigate_to(feature_name: str) -> None:
    page_obj = FEATURE_PAGES.get(feature_name)
    if page_obj is not None:
        st.switch_page(page_obj)


def _render_home_tool_card(
    feature_key: str,
    title: str,
    description: str,
    tag: str,
    tag_type: str,
    icon_name: str,
    cta_label: str,
    btn_key: str,
) -> None:
    icon_svg = render_svg_icon(icon_name, size=20, color="#2563EB")
    badge_cls = {
        "info": "badge-soft-info",
        "success": "badge-soft-success",
        "warning": "badge-soft-warning",
        "neutral": "badge-soft-neutral",
    }.get(tag_type, "badge-soft-neutral")

    with st.container(border=True):
        card_html = (
            '<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">'
            '<div style="width: 38px; height: 38px; border-radius: 10px; background: #EFF6FF; border: 1px solid #BFDBFE; '
            f'display: flex; align-items: center; justify-content: center;">{icon_svg}</div>'
            f'<span class="{badge_cls}">{escape(tag)}</span>'
            '</div>'
            f'<div style="font-size: 16px; font-weight: 700; color: #0F172A; margin-bottom: 6px; letter-spacing: -0.015em;">{escape(title)}</div>'
            f'<div style="font-size: 13.5px; color: #475569; line-height: 1.55; min-height: 58px; margin-bottom: 14px;">{escape(description)}</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)
        if st.button(cta_label, key=btn_key, type="primary", use_container_width=True):
            navigate_to(feature_key)


def show_home_dashboard() -> None:
    sys_status = get_runtime_system_status()
    profile = st.session_state.get("auth_profile") or {}
    user = st.session_state.get("auth_user") or {}
    display_name = profile.get("full_name") or (user.get("email") or "bạn").split("@")[0]

    def _pill(label: str, ok: bool, ok_txt: str, fail_txt: str) -> str:
        dot = '<span class="sd-dot-ok"></span>' if ok else '<span class="sd-dot-warn"></span>'
        status_str = ok_txt if ok else fail_txt
        return f'<span class="sd-dark-pill">{dot}<span>{escape(label)}: {escape(status_str)}</span></span>'

    pills_html = "".join(
        [
            _pill("Tesseract OCR", sys_status["ocr"], "Sẵn sàng", "Chưa cài"),
            _pill("LLM API", sys_status["llm"], "Đã kết nối", "Chưa cấu hình"),
            _pill("EfficientNetV2", sys_status["efficientnet"], "Sẵn sàng", "Chưa tải"),
            _pill("PhoBERT", sys_status["phobert"], "Sẵn sàng", "Chưa tải"),
        ]
    )

    hero_html = (
        '<div class="sd-dark-surface" style="border-radius: 16px; padding: 28px 32px; margin-bottom: 28px; '
        'box-shadow: 0 12px 30px -10px rgba(15, 23, 42, 0.28); border: 1px solid rgba(255,255,255,0.08);">'
        '<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 16px;">'
        '<div style="max-width: 720px;">'
        f'<div style="font-size: 13px; font-weight: 600; color: #93C5FD; margin-bottom: 6px;">Xin chào, {escape(display_name)}</div>'
        '<h1 style="margin: 0 0 10px 0; font-size: 28px; font-weight: 800; color: #FFFFFF; letter-spacing: -0.025em; line-height: 1.22;">'
        'Không gian Xử lý Tài liệu Thông minh'
        '</h1>'
        '<p style="margin: 0; font-size: 14.5px; color: #CBD5E1; line-height: 1.6;">'
        'Tự động phân loại văn bản, bóc tách biểu mẫu JSON, hỏi đáp đa tài liệu RAG và biên tập PDF chuyên sâu trong một nền tảng thống nhất.'
        '</p>'
        '</div>'
        '</div>'
        f'<div style="display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.12);">{pills_html}</div>'
        '</div>'
    )
    st.markdown(hero_html, unsafe_allow_html=True)

    st.markdown(
        '<div style="margin-bottom: 12px;">'
        '<h3 style="margin: 0; font-size: 18px; font-weight: 700; color: #0F172A;">Quy trình AI cốt lõi</h3>'
        '<p style="margin: 3px 0 0 0; font-size: 13.5px; color: #64748B;">Chọn tác vụ để mở ngay không gian xử lý chuyên sâu.</p>'
        '</div>',
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        _render_home_tool_card(
            feature_key="Form Extraction",
            title="Trích xuất Form & Ảnh",
            description="Phân loại tự động hóa đơn, CCCD, biểu mẫu với EfficientNetV2, chạy OCR và xuất dữ liệu JSON có cấu trúc.",
            tag="EfficientNet + LLM",
            tag_type="info",
            icon_name="scan",
            cta_label="Mở Trích xuất Form",
            btn_key="home_cta_form",
        )
    with c2:
        _render_home_tool_card(
            feature_key="AI Document Processing",
            title="Phân tích & Phân loại PDF",
            description="Phân loại tài liệu tiếng Việt cục bộ bằng PhoBERT, tóm tắt nội dung và hỏi đáp trực tiếp trên file PDF.",
            tag="PhoBERT + LLM",
            tag_type="success",
            icon_name="cpu",
            cta_label="Mở Phân tích PDF",
            btn_key="home_cta_doc",
        )
    with c3:
        _render_home_tool_card(
            feature_key="Document Q&A",
            title="Hỏi đáp Đa Tài liệu (RAG)",
            description="Lập chỉ mục vector FAISS cho nhiều tệp PDF cùng lúc và đặt câu hỏi có trích dẫn ngữ cảnh chính xác.",
            tag="RAG + FAISS",
            tag_type="warning",
            icon_name="message",
            cta_label="Mở Hỏi đáp RAG",
            btn_key="home_cta_rag",
        )

    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)

    st.markdown(
        '<div style="margin-bottom: 12px;">'
        '<h3 style="margin: 0; font-size: 18px; font-weight: 700; color: #0F172A;">Tiện ích Tài liệu & Bảo mật</h3>'
        '<p style="margin: 3px 0 0 0; font-size: 13.5px; color: #64748B;">Truy cập nhanh các công cụ thường dùng khác trong SmartDoc.</p>'
        '</div>',
        unsafe_allow_html=True,
    )

    quick_tools = [
        ("AI Redaction", "Che thông tin nhạy cảm", "Tự động phát hiện & xóa vĩnh viễn PII trong PDF.", "shield"),
        ("Knowledge Graph", "Sơ đồ Tri thức", "Trực quan hóa thực thể và quan hệ trong tài liệu.", "network"),
        ("Table Extractor", "Trích xuất Bảng PDF", "Chuyển bảng biểu PDF sang Excel / CSV nhanh chóng.", "table"),
        ("Document Converter", "Chuyển đổi Định dạng", "Chuyển đổi Ảnh, PDF và Word cục bộ không cần mạng.", "convert"),
        ("Document Translator", "Dịch Văn bản AI", "Dịch đa ngôn ngữ giữ nguyên ngữ cảnh tài liệu.", "languages"),
        ("Document Storage", "Quản lý Phiên bản", "Lưu lịch sử tài liệu và khôi phục phiên bản cũ.", "folder"),
    ]

    for row_start in (0, 3):
        cols = st.columns(3, gap="medium")
        for idx, (fkey, ftitle, fdesc, ficon) in enumerate(quick_tools[row_start : row_start + 3]):
            with cols[idx]:
                with st.container(border=True):
                    svg = render_svg_icon(ficon, size=18, color="#2563EB")
                    tile_html = (
                        '<div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">'
                        '<div style="width: 32px; height: 32px; border-radius: 8px; background: #F1F5F9; '
                        f'display: flex; align-items: center; justify-content: center; flex-shrink: 0;">{svg}</div>'
                        f'<div style="font-size: 14.5px; font-weight: 700; color: #0F172A;">{escape(ftitle)}</div>'
                        '</div>'
                        f'<div style="font-size: 13px; color: #64748B; line-height: 1.5; min-height: 40px; margin-bottom: 10px;">{escape(fdesc)}</div>'
                    )
                    st.markdown(tile_html, unsafe_allow_html=True)
                    if st.button("Mở công cụ", key=f"home_quick_{fkey}", use_container_width=True):
                        navigate_to(fkey)



# =========================================================
# 6. REGISTER ALL URL ROUTES VIA st.navigation (position="hidden")
# =========================================================
def _make_page_handler(feature_key: str, group_key: str, route_fn):
    def _page_runner():
        track_feature_navigation(feature_key, group_key)
        route_fn()

    _page_runner.__name__ = f"route_{feature_key.lower().replace(' ', '_').replace('&', 'and')}"
    return _page_runner


_all_nav_pages = []
for _grp_key, _feats in NAVIGATION_GROUPS.items():
    for _fname, _meta in _feats.items():
        _is_default = bool(_meta.get("default", False))
        _handler = _make_page_handler(_fname, _grp_key, _meta["route"])
        _page = st.Page(
            _handler,
            title=f"{_meta['label']} – SmartDoc AI",
            url_path=_meta["url_path"],
            default=_is_default,
        )
        FEATURE_PAGES[_fname] = _page
        URL_PATH_TO_FEATURE["" if _is_default else _meta["url_path"]] = _fname
        _all_nav_pages.append(_page)

# Đăng ký toàn bộ endpoint trước cổng Auth để deep-link (vd /form-extraction) không bị 404
active_page = st.navigation(_all_nav_pages, position="hidden")

# =========================================================
# 7. AUTHENTICATION GATE (COOKIE PERSISTENCE + EMAIL & GOOGLE PKCE)
# =========================================================
restore_session_from_cookie(require_admin=False)

if not is_authenticated():
    render_auth_page(require_admin=False)
    st.stop()

sync_auth_cookie(require_admin=False)
scrub_oauth_url_hash()

_active_profile = st.session_state.get("auth_profile") or {}
if _active_profile and not _active_profile.get("is_active", True):
    st.error("Tài khoản của bạn hiện đang bị tạm khóa bởi Quản trị viên.")
    if st.button("Đăng xuất", type="primary"):
        clear_auth_session()
        st.rerun()
    st.stop()

# URL router is the sole source of truth. The existing assistant queues
# NAV_KEY and reruns; consume the request AFTER the authentication gate.
current_feat = URL_PATH_TO_FEATURE.get(active_page.url_path, "System Status")
requested_feature = st.session_state.pop(NAV_KEY, None)
if requested_feature in FEATURE_PAGES and requested_feature != current_feat:
    navigate_to(requested_feature)

# Keep the V3 assistant's legacy compatibility state aligned with the URL.
# No legacy selectbox/radio widgets are created anymore.
st.session_state[CURRENT_KEY] = current_feat

# =========================================================
# 8. CUSTOM SIDEBAR — DIRECT SCANNABLE NAVIGATION + SEARCH
# =========================================================
prepare_assistant_navigation(NAVIGATION_GROUPS)

with st.sidebar:
    brand_html = (
        '<div style="display: flex; align-items: center; gap: 11px; padding: 2px 4px 12px 4px; border-bottom: 1px solid #E2E8F0; margin-bottom: 12px;">'
        '<div style="background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%); width: 36px; height: 36px; border-radius: 9px; '
        'display: flex; align-items: center; justify-content: center; color: #FFFFFF; font-weight: 800; font-size: 17px; flex-shrink: 0;">S</div>'
        '<div>'
        '<div style="font-weight: 800; font-size: 15.5px; color: #0F172A; letter-spacing: -0.02em; line-height: 1.2;">SmartDoc AI</div>'
        '<div style="font-size: 11.5px; color: #64748B; font-weight: 500;">Document Studio</div>'
        '</div></div>'
    )
    st.markdown(brand_html, unsafe_allow_html=True)

    nav_query = st.text_input(
        "Tìm chức năng",
        placeholder="Tìm nhanh công cụ...",
        label_visibility="collapsed",
        key="sidebar_nav_search",
    ).strip().lower()

    if not nav_query:
        if st.button(
            "Trang chủ",
            key="nav_btn_home",
            type="primary" if current_feat == "System Status" else "secondary",
            use_container_width=True,
        ):
            if current_feat != "System Status":
                navigate_to("System Status")

    for grp_key in ["AI DOCUMENT", "AI KNOWLEDGE", "AI SECURITY", "DOCUMENT TOOLS"]:
        feats = NAVIGATION_GROUPS[grp_key]
        grp_title = GROUP_DISPLAY_LABELS.get(grp_key, grp_key)

        matching_items = [
            (fname, meta)
            for fname, meta in feats.items()
            if not nav_query
            or nav_query in meta["label"].lower()
            or nav_query in fname.lower()
            or nav_query in meta["desc"].lower()
            or nav_query in meta["url_path"].lower()
        ]
        if not matching_items:
            continue

        is_group_active = any(fname == current_feat for fname, _ in matching_items)

        if nav_query or grp_key in ("AI DOCUMENT", "AI KNOWLEDGE", "AI SECURITY"):
            st.markdown(f'<div class="sd-nav-group-label">{escape(grp_title)}</div>', unsafe_allow_html=True)
            for fname, meta in matching_items:
                if st.button(
                    meta["label"],
                    key=f"nav_item_{fname}",
                    type="primary" if current_feat == fname else "secondary",
                    use_container_width=True,
                ):
                    if current_feat != fname:
                        navigate_to(fname)
        else:
            with st.expander(f"{grp_title} ({len(matching_items)})", expanded=is_group_active):
                for fname, meta in matching_items:
                    if st.button(
                        meta["label"],
                        key=f"nav_item_{fname}",
                        type="primary" if current_feat == fname else "secondary",
                        use_container_width=True,
                    ):
                        if current_feat != fname:
                            navigate_to(fname)

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # Direct feedback shortcut, available in every navigation group.
    if st.button("💬  Gửi phản hồi", key="sd_feedback_nav", type="primary" if current_feat == "Feedback" else "secondary", use_container_width=True):
        navigate_to("Feedback")

    # Compact Collapsible System Status Section
    render_sidebar_system_status()
    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)
    render_sidebar_user_card()

    st.caption(
        f"<p style='font-size: 11px; color: #94A3B8; text-align: center; margin-top: 8px;'>SmartDoc AI © {datetime.now().year}</p>",
        unsafe_allow_html=True,
    )

# =========================================================
# 9. RUN ACTIVE PAGE ENDPOINT
# =========================================================
# Mount once at app level (document page keeps its existing V1 action hook).
render_global_assistant(current_feat)

# Streamlit executes the registered page and its usage tracking wrapper.
active_page.run()

# Guidance-only fallback when the document UI has no Assistant V1 hook.
render_document_fallback()
