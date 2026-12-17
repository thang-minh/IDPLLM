# app.py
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
from ui_modules.company_admin_ui import show_company_admin_ui
from ui_modules.company_documents_ui import show_company_documents_ui

from ui_modules.assistant_ui import (
    prepare_assistant_navigation,
    render_global_assistant,
    render_document_fallback,
)
from logic.assistant_navigation import NAV_KEY, CURRENT_KEY

from ui_utils.dark_mode import manage_dark_mode
from ui_utils.ui_components import (
    get_runtime_system_status,
    render_sidebar_system_status,
    render_svg_icon,
)
from ui_modules.landing_ui import render_landing_page
from logic.security_service import (
    is_company_enterprise_eligible,
    resolve_unauth_routing,
    sanitize_internal_route_path,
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
from logic.company_service import (
    accept_company_invitation,
    create_company_for_user,
    decline_company_invitation,
    fetch_my_company_memberships,
    fetch_my_member_permission_overrides,
    fetch_my_pending_invitations,
    is_feature_allowed_in_workspace,
    request_company_cancellation,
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
    "ENTERPRISE": {
        "Company Documents": {
            "label": "Kho Tài liệu Doanh nghiệp",
            "url_path": "company-documents",
            "icon": "folder",
            "desc": "Lưu trữ tài liệu doanh nghiệp trên Supabase Storage và phân quyền truy cập chi tiết.",
            "route": lambda: show_company_documents_ui(
                st.session_state.get("active_company_membership"),
                api_key=API_KEY_CONFIG or "",
                poppler_path=POPPLER_PATH_ENV_CONFIG or "",
            ),
        },
        "Company Admin": {
            "label": "Quản trị Doanh nghiệp",
            "url_path": "company-admin",
            "icon": "shield",
            "desc": "Quản lý phòng ban, mời nhân viên, vai trò tùy chỉnh và nhật ký trong phạm vi doanh nghiệp.",
            "route": lambda: show_company_admin_ui(st.session_state.get("active_company_membership")),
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
    "ENTERPRISE": "Doanh nghiệp",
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
    access_token = st.session_state.get("auth_access_token") or ""
    display_name = profile.get("full_name") or (user.get("email") or "bạn").split("@")[0]

    active_membership = st.session_state.get("active_company_membership")
    all_memberships = st.session_state.get("_all_company_memberships") or []
    pending_invs = st.session_state.get("_pending_company_invitations") or []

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

    workspace_note = "Không gian làm việc Cá nhân"
    if active_membership:
        co = active_membership.get("companies") or {}
        role = active_membership.get("company_roles") or {}
        workspace_note = f"{co.get('name', 'Doanh nghiệp')} · Vai trò: {role.get('name', 'Thành viên')}"

    hero_html = (
        '<div class="sd-dark-surface" style="border-radius: 16px; padding: 28px 32px; margin-bottom: 24px; '
        'box-shadow: 0 12px 30px -10px rgba(15, 23, 42, 0.28); border: 1px solid rgba(255,255,255,0.08);">'
        '<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 16px;">'
        '<div style="max-width: 740px;">'
        f'<div style="font-size: 13px; font-weight: 600; color: #93C5FD; margin-bottom: 6px;">Xin chào, {escape(display_name)} · {escape(workspace_note)}</div>'
        '<h1 style="margin: 0 0 10px 0; font-size: 28px; font-weight: 800; color: #FFFFFF; letter-spacing: -0.025em; line-height: 1.22;">'
        'Không gian Xử lý Tài liệu Thông minh'
        '</h1>'
        '<p style="margin: 0; font-size: 14.5px; color: #CBD5E1; line-height: 1.6;">'
        'Tự động phân loại văn bản, bóc tách biểu mẫu JSON, hỏi đáp đa tài liệu RAG và quản trị tài liệu doanh nghiệp theo phân quyền chuyên sâu.'
        '</p>'
        '</div>'
        '</div>'
        f'<div style="display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.12);">{pills_html}</div>'
        '</div>'
    )
    st.markdown(hero_html, unsafe_allow_html=True)

    _reg_success_msg = st.session_state.pop("_company_reg_success_msg", None)
    if _reg_success_msg:
        st.success(_reg_success_msg)

    _cancel_success_msg = st.session_state.pop("_company_cancel_success_msg", None)
    if _cancel_success_msg:
        st.success(_cancel_success_msg)

    _pending_cos, _active_non_vip_cos, _vip_cos = _partition_company_statuses(all_memberships)
    _user_id_cur = user.get("id") or profile.get("id") or ""
    _has_company = bool(_pending_cos or _active_non_vip_cos or _vip_cos)
    _manageable_cos = _get_manageable_companies(all_memberships, _user_id_cur)
    _pending_cancel_cos = [c for c in _manageable_cos if c.get("cancel_request_status") == "pending"]
    _cancellable_cos = [c for c in _manageable_cos if c.get("cancel_request_status") != "pending"]

    with st.container(border=True):
        c_ent_info, c_ent_btn = st.columns([3, 1.2], vertical_alignment="center")
        with c_ent_info:
            if not _has_company:
                st.markdown(
                    "🚀 **Nâng cấp lên Không gian Doanh nghiệp (SmartDoc Enterprise)**  \n"
                    "<span style='font-size:13px; color:#64748B;'>Tạo không gian doanh nghiệp độc lập để quản lý phòng ban, mời nhân viên, phân quyền RBAC và kho tài liệu chung.</span>",
                    unsafe_allow_html=True,
                )
            elif _pending_cancel_cos:
                pc_names = ", ".join(c.get("name", "Doanh nghiệp") for c in _pending_cancel_cos)
                st.markdown(
                    f"⏳ **Đã gửi yêu cầu hủy đăng ký doanh nghiệp `{escape(pc_names)}`**  \n"
                    "<span style='font-size:13px; color:#64748B;'>Yêu cầu đang chờ Platform Admin kiểm tra phê duyệt và thu hồi quyền doanh nghiệp.</span>",
                    unsafe_allow_html=True,
                )
            elif _pending_cos:
                p_names = ", ".join(c.get("name", "Doanh nghiệp") for c in _pending_cos)
                st.markdown(
                    f"⏳ **Hồ sơ đăng ký doanh nghiệp `{escape(p_names)}` đang chờ phê duyệt**  \n"
                    "<span style='font-size:13px; color:#64748B;'>Platform Admin sẽ phê duyệt kích hoạt; nếu không còn nhu cầu, bạn có thể gửi yêu cầu hủy đăng ký.</span>",
                    unsafe_allow_html=True,
                )
            elif _active_non_vip_cos:
                a_names = ", ".join(c.get("name", "Doanh nghiệp") for c in _active_non_vip_cos)
                st.markdown(
                    f"🏢 **Doanh nghiệp `{escape(a_names)}` đã duyệt (`active`) – Chờ bật Enterprise (VIP)**  \n"
                    "<span style='font-size:13px; color:#64748B;'>Liên hệ Platform Admin để kích hoạt quyền VIP, hoặc gửi yêu cầu hủy đăng ký nếu muốn ngừng doanh nghiệp.</span>",
                    unsafe_allow_html=True,
                )
            else:
                v_names = ", ".join(c.get("name", "Doanh nghiệp") for c in _vip_cos)
                st.markdown(
                    f"🏢 **Đang sử dụng SmartDoc Enterprise – `{escape(v_names)}`**  \n"
                    "<span style='font-size:13px; color:#64748B;'>Doanh nghiệp đang hoạt động với đầy đủ quyền Enterprise. Nếu cần giải thể/ngừng sử dụng, hãy gửi yêu cầu hủy về Admin.</span>",
                    unsafe_allow_html=True,
                )
        with c_ent_btn:
            if not _has_company:
                if st.button(
                    "🏢 Đăng ký Doanh nghiệp",
                    key="home_open_company_reg_btn",
                    type="primary",
                    use_container_width=True,
                ):
                    st.session_state["_trigger_company_reg_modal"] = True
                    st.rerun()
            elif _cancellable_cos:
                if st.button(
                    "🚫 Hủy đăng ký Doanh nghiệp",
                    key="home_open_company_cancel_btn",
                    type="secondary",
                    use_container_width=True,
                ):
                    st.session_state["_trigger_company_cancel_modal"] = True
                    st.rerun()
            elif _pending_cancel_cos:
                st.button(
                    "⏳ Chờ Admin duyệt hủy",
                    key="home_pending_cancel_status_btn",
                    disabled=True,
                    use_container_width=True,
                )
            else:
                st.button(
                    "🏢 Đã thuộc Doanh nghiệp",
                    key="home_member_of_co_badge_btn",
                    disabled=True,
                    use_container_width=True,
                )

    # Hiển thị lời mời tham gia doanh nghiệp đang chờ (nếu có)
    if pending_invs:
        with st.container(border=True):
            st.markdown("#### ✉️ Bạn có lời mời tham gia Doanh nghiệp")
            for inv in pending_invs:
                co_info = inv.get("companies") or {}
                role_info = inv.get("company_roles") or {}
                dept_info = inv.get("departments") or {}
                ic1, ic2, ic3 = st.columns([2.2, 0.9, 0.8])
                with ic1:
                    st.write(
                        f"**{co_info.get('name', 'Doanh nghiệp')}** — Vai trò: **{role_info.get('name', 'Nhân viên')}**"
                        + (f" · Phòng ban: {dept_info.get('name')}" if dept_info.get("name") else "")
                    )
                with ic2:
                    if st.button("Chấp nhận", key=f"home_accept_inv_{inv['id']}", type="primary", use_container_width=True):
                        ok, msg, joined_cid = accept_company_invitation(access_token, inv["id"])
                        if ok:
                            st.session_state["active_company_id"] = joined_cid
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                with ic3:
                    if st.button("Từ chối", key=f"home_decline_inv_{inv['id']}", use_container_width=True):
                        ok, msg = decline_company_invitation(access_token, inv["id"])
                        if ok:
                            st.info(msg)
                            st.rerun()
                        else:
                            st.error(msg)

    # Thông tin Doanh nghiệp đang làm việc & danh sách doanh nghiệp đang tham gia
    if all_memberships:
        with st.expander(f"🏢 Doanh nghiệp bạn đang tham gia ({len(all_memberships)})", expanded=bool(active_membership)):
            co_status_vn = {
                "pending": "Chờ phê duyệt",
                "active": "Đang hoạt động",
                "locked": "Tạm khóa",
                "inactive": "Ngừng hoạt động",
            }
            if active_membership:
                act_co = active_membership.get("companies") or {}
                act_role = active_membership.get("company_roles") or {}
                act_dept = active_membership.get("departments") or {}
                st.markdown(
                    f"**Không gian hiện tại:** {escape(act_co.get('name', ''))} "
                    f"(`{escape(act_co.get('company_code') or act_co.get('slug') or '—')}`) · "
                    f"Trạng thái: **{escape(co_status_vn.get(act_co.get('status', 'active'), ''))}**"
                )
                st.caption(
                    f"Vai trò của bạn: **{act_role.get('name', 'Thành viên')}** · "
                    f"Phòng ban: **{act_dept.get('name') or 'Chưa phân'}** · "
                    f"MST: {act_co.get('tax_code') or '—'} · "
                    f"Đại diện: {act_co.get('representative_name') or '—'} · "
                    f"Địa chỉ: {act_co.get('address') or '—'}"
                )
            for m in all_memberships:
                co = m.get("companies") or {}
                r_obj = m.get("company_roles") or {}
                is_cur = (active_membership or {}).get("company_id") == m.get("company_id")
                mc1, mc2 = st.columns([2.6, 1])
                with mc1:
                    ent_lbl = "Đã bật VIP" if co.get("enterprise_enabled") else "Chưa bật VIP"
                    st.caption(
                        f"{'✅' if is_cur else '•'} **{co.get('name', 'Doanh nghiệp')}** — "
                        f"Vai trò: {r_obj.get('name', 'Thành viên')} · "
                        f"Trạng thái DN: {co_status_vn.get(co.get('status', ''), co.get('status', ''))} · "
                        f"Enterprise: {ent_lbl}"
                    )
                with mc2:
                    if not is_cur and co.get("status") == "active" and bool(co.get("enterprise_enabled", False)) and m.get("status") == "active":
                        if st.button("Chuyển sang", key=f"home_sw_co_{m['company_id']}", use_container_width=True):
                            st.session_state["active_company_id"] = m["company_id"]
                            st.session_state["_workspace_switched"] = True
                            st.rerun()

    # Quy trình AI cốt lõi (lọc theo quyền vai trò nếu đang ở trong doanh nghiệp)
    core_cards = [
        (
            "Form Extraction",
            "Trích xuất Form & Ảnh",
            "Phân loại tự động hóa đơn, CCCD, biểu mẫu với EfficientNetV2, chạy OCR và xuất dữ liệu JSON có cấu trúc.",
            "EfficientNet + LLM",
            "info",
            "scan",
            "Mở Trích xuất Form",
            "home_cta_form",
        ),
        (
            "AI Document Processing",
            "Phân tích & Phân loại PDF",
            "Phân loại tài liệu tiếng Việt cục bộ bằng PhoBERT, tóm tắt nội dung và hỏi đáp trực tiếp trên file PDF.",
            "PhoBERT + LLM",
            "success",
            "cpu",
            "Mở Phân tích PDF",
            "home_cta_doc",
        ),
        (
            "Document Q&A",
            "Hỏi đáp Đa Tài liệu (RAG)",
            "Lập chỉ mục vector FAISS cho nhiều tệp PDF cùng lúc và đặt câu hỏi có trích dẫn ngữ cảnh chính xác.",
            "RAG + FAISS",
            "warning",
            "message",
            "Mở Hỏi đáp RAG",
            "home_cta_rag",
        ),
    ]
    allowed_core = [c for c in core_cards if is_feature_allowed_in_workspace(c[0], active_membership)]
    if allowed_core:
        st.markdown(
            '<div style="margin-bottom: 12px;">'
            '<h3 style="margin: 0; font-size: 18px; font-weight: 700; color: #0F172A;">Quy trình AI cốt lõi</h3>'
            '<p style="margin: 3px 0 0 0; font-size: 13.5px; color: #64748B;">Chọn tác vụ được cấp quyền để mở ngay không gian xử lý chuyên sâu.</p>'
            '</div>',
            unsafe_allow_html=True,
        )
        cols = st.columns(len(allowed_core), gap="medium")
        for idx, card in enumerate(allowed_core):
            with cols[idx]:
                _render_home_tool_card(*card)

    st.markdown("<div style='height: 1.25rem;'></div>", unsafe_allow_html=True)

    # Tiện ích nhanh & Doanh nghiệp (theo quyền)
    quick_tools = [
        ("Company Documents", "Kho Tài liệu Doanh nghiệp", "Lưu trữ, phân quyền và quản lý tài liệu doanh nghiệp.", "folder"),
        ("Company Admin", "Quản trị Doanh nghiệp", "Phòng ban, nhân viên, vai trò tùy chỉnh và nhật ký.", "shield"),
        ("AI Redaction", "Che thông tin nhạy cảm", "Tự động phát hiện & xóa vĩnh viễn PII trong PDF.", "shield"),
        ("Knowledge Graph", "Sơ đồ Tri thức", "Trực quan hóa thực thể và quan hệ trong tài liệu.", "network"),
        ("Table Extractor", "Trích xuất Bảng PDF", "Chuyển bảng biểu PDF sang Excel / CSV nhanh chóng.", "table"),
        ("Document Converter", "Chuyển đổi Định dạng", "Chuyển đổi Ảnh, PDF và Word cục bộ không cần mạng.", "convert"),
        ("Document Translator", "Dịch Văn bản AI", "Dịch đa ngôn ngữ giữ nguyên ngữ cảnh tài liệu.", "languages"),
        ("Document Storage", "Quản lý Phiên bản", "Lưu lịch sử tài liệu và khôi phục phiên bản cũ.", "folder"),
    ]
    allowed_quick = [t for t in quick_tools if is_feature_allowed_in_workspace(t[0], active_membership)][:6]

    if allowed_quick:
        st.markdown(
            '<div style="margin-bottom: 12px;">'
            '<h3 style="margin: 0; font-size: 18px; font-weight: 700; color: #0F172A;">Công cụ & Không gian làm việc</h3>'
            '<p style="margin: 3px 0 0 0; font-size: 13.5px; color: #64748B;">Truy cập nhanh các tính năng được cấp quyền trong phiên làm việc hiện tại.</p>'
            '</div>',
            unsafe_allow_html=True,
        )
        for row_start in range(0, len(allowed_quick), 3):
            row_items = allowed_quick[row_start : row_start + 3]
            cols = st.columns(3, gap="medium")
            for idx, (fkey, ftitle, fdesc, ficon) in enumerate(row_items):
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

def _partition_company_statuses(all_memberships: list):
    """Phân nhóm doanh nghiệp người dùng đang tham gia: (pending, active_non_vip, active_vip)."""
    pending_cos = []
    active_non_vip_cos = []
    vip_cos = []
    for m in (all_memberships or []):
        co = m.get("companies") or {}
        st_co = co.get("status")
        if st_co == "pending":
            pending_cos.append(co)
        elif st_co == "active":
            if bool(co.get("enterprise_enabled", False)):
                vip_cos.append(co)
            else:
                active_non_vip_cos.append(co)
    return pending_cos, active_non_vip_cos, vip_cos


def _get_manageable_companies(all_memberships: list, user_id: str) -> list:
    """Trả về các doanh nghiệp active/pending mà người dùng là người tạo hoặc Quản trị viên doanh nghiệp."""
    result = []
    seen_ids = set()
    for m in (all_memberships or []):
        co = m.get("companies") or {}
        cid = co.get("id") or m.get("company_id")
        if not cid or cid in seen_ids:
            continue
        if co.get("status") not in ("pending", "active"):
            continue
        is_owner_creator = bool(user_id and co.get("created_by") == user_id)
        is_co_adm = bool((m.get("company_roles") or {}).get("is_company_admin", False)) and m.get("status") == "active"
        if is_owner_creator or is_co_adm:
            seen_ids.add(cid)
            result.append(co)
    return result


@st.dialog("Hủy đăng ký Doanh nghiệp")
def _show_company_cancellation_dialog(all_memberships: list) -> None:
    """Popup gửi yêu cầu hủy đăng ký doanh nghiệp về cho Platform Admin duyệt và thu hồi quyền."""
    profile = st.session_state.get("auth_profile") or {}
    user = st.session_state.get("auth_user") or {}
    access_token = st.session_state.get("auth_access_token") or ""
    user_id = user.get("id") or profile.get("id") or ""

    manageable = _get_manageable_companies(all_memberships, user_id)
    cancellable = [c for c in manageable if c.get("cancel_request_status") != "pending"]

    if not cancellable:
        pending_cancel = [c for c in manageable if c.get("cancel_request_status") == "pending"]
        if pending_cancel:
            names = ", ".join(c.get("name", "Doanh nghiệp") for c in pending_cancel)
            st.warning(
                f"⏳ Yêu cầu hủy đăng ký doanh nghiệp **{names}** đã được gửi và đang chờ Platform Admin phê duyệt & hủy quyền."
            )
        else:
            st.info("Bạn không có doanh nghiệp nào đủ điều kiện gửi yêu cầu hủy đăng ký.")
        if st.button("Đóng", key="dlg_cancel_co_close", use_container_width=True):
            st.rerun()
        return

    st.warning(
        "Yêu cầu hủy đăng ký sẽ được gửi về **Platform Admin** để kiểm tra phê duyệt và **thu hồi toàn bộ quyền Enterprise**, "
        "chuyển doanh nghiệp sang trạng thái ngừng hoạt động (`inactive`)."
    )
    co_map = {
        f"{c.get('name', 'Doanh nghiệp')} ({'Enterprise VIP' if c.get('enterprise_enabled') else c.get('status', '')})": c["id"]
        for c in cancellable
    }
    with st.form("home_cancel_company_form", clear_on_submit=True):
        selected_label = st.selectbox("Chọn doanh nghiệp cần hủy đăng ký", list(co_map.keys()))
        reason = st.text_area(
            "Lý do hủy đăng ký (gửi cho Platform Admin)",
            placeholder="Ví dụ: Ngừng sử dụng không gian doanh nghiệp, chuyển về tài khoản cá nhân...",
            height=90,
        )
        c_sub, c_back = st.columns([2, 1])
        with c_sub:
            submitted = st.form_submit_button("Gửi yêu cầu hủy về Admin", type="primary", use_container_width=True)
        with c_back:
            cancelled = st.form_submit_button("Đóng", use_container_width=True)

        if cancelled:
            st.rerun()

        if submitted:
            ok, msg = request_company_cancellation(
                access_token=access_token,
                company_id=co_map[selected_label],
                reason=reason,
            )
            if ok:
                st.session_state["_company_cancel_success_msg"] = msg
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Đăng ký Doanh nghiệp trên SmartDoc AI")
def _show_company_registration_dialog(all_memberships: list) -> None:
    """Popup biểu mẫu đăng ký Doanh nghiệp mới (chỉ tạo trạng thái pending, chờ Platform Admin duyệt)."""
    profile = st.session_state.get("auth_profile") or {}
    user = st.session_state.get("auth_user") or {}
    access_token = st.session_state.get("auth_access_token") or ""

    pending_cos, active_non_vip_cos, _ = _partition_company_statuses(all_memberships)

    if pending_cos:
        p_names = ", ".join(c.get("name", "Doanh nghiệp") for c in pending_cos)
        st.warning(
            f"⏳ Yêu cầu đăng ký doanh nghiệp **{p_names}** của bạn đang ở trạng thái **Chờ Platform Admin phê duyệt** "
            "(hệ thống không tạo thêm doanh nghiệp trùng lặp khi đang chờ duyệt)."
        )
        if st.button("Đóng", key="dlg_reg_close_pending", use_container_width=True):
            st.rerun()
        return

    if active_non_vip_cos:
        a_names = ", ".join(c.get("name", "Doanh nghiệp") for c in active_non_vip_cos)
        st.info(
            f"🏢 Doanh nghiệp **{a_names}** đã được phê duyệt (`active`) nhưng **chưa được Platform Admin kích hoạt quyền Enterprise (VIP)**. "
            "Nếu bạn muốn đăng ký thêm một doanh nghiệp mới khác, hãy điền biểu mẫu bên dưới."
        )

    st.caption(
        "Gửi yêu cầu mở không gian doanh nghiệp độc lập để quản lý phòng ban, mời nhân viên và phân quyền vai trò. "
        "Yêu cầu sẽ được Quản trị viên hệ thống kiểm tra và phê duyệt kích hoạt (tài khoản cá nhân vẫn giữ nguyên quyền user)."
    )
    with st.form("home_create_company_form", clear_on_submit=True):
        nc_name = st.text_input("Tên doanh nghiệp *", placeholder="Công ty Cổ phần Công nghệ XYZ")
        nc1, nc2 = st.columns(2)
        with nc1:
            nc_code = st.text_input("Mã doanh nghiệp (tùy chọn)", placeholder="XYZ-TECH")
            nc_tax = st.text_input("Mã số thuế", placeholder="0312345678")
            nc_email = st.text_input("Email doanh nghiệp", value=user.get("email") or "")
        with nc2:
            nc_rep = st.text_input("Người đại diện pháp luật", value=profile.get("full_name") or "")
            nc_ind = st.text_input("Ngành nghề", placeholder="Tài chính / Nhân sự / Pháp lý")
            nc_phone = st.text_input("Số điện thoại", placeholder="0901234567")
        nc_addr = st.text_input("Địa chỉ trụ sở", placeholder="Số nhà, đường, quận/huyện, tỉnh/thành phố")
        c_sub, c_cancel = st.columns([2, 1])
        with c_sub:
            submitted = st.form_submit_button("Gửi yêu cầu đăng ký Doanh nghiệp", type="primary", use_container_width=True)
        with c_cancel:
            cancelled = st.form_submit_button("Hủy", use_container_width=True)

        if cancelled:
            st.rerun()

        if submitted:
            ok, msg, new_co = create_company_for_user(
                access_token=access_token,
                name=nc_name,
                tax_code=nc_tax,
                industry=nc_ind,
                contact_email=nc_email,
                contact_phone=nc_phone,
                company_code=nc_code,
                address=nc_addr,
                representative_name=nc_rep,
            )
            if ok and new_co:
                st.session_state["_company_reg_success_msg"] = msg
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Mở khóa SmartDoc Enterprise")
def _show_enterprise_upgrade_modal(all_memberships: list) -> None:
    """Popup mời nâng cấp / đăng ký Doanh nghiệp khi tài khoản Personal hoặc chưa đủ VIP truy cập tính năng Enterprise."""
    st.write(
        "Bạn đang sử dụng SmartDoc AI Personal. Tính năng này chỉ khả dụng trong môi trường doanh nghiệp. "
        "Hãy đăng ký doanh nghiệp để mở khóa hệ thống quản lý tài liệu, cộng tác nhóm và các công cụ AI nâng cao."
    )

    pending_cos, active_non_vip_cos, _ = _partition_company_statuses(all_memberships)

    if active_non_vip_cos:
        co_names = ", ".join(c.get("name", "Doanh nghiệp") for c in active_non_vip_cos)
        st.info(
            f"Doanh nghiệp **{co_names}** của bạn đã được duyệt (`active`) nhưng **chưa được cấp quyền Enterprise (VIP)** "
            "bởi Platform Admin (không cần đăng ký doanh nghiệp lại)."
        )
        if st.button("Để sau", key="dlg_ent_close_active_non_vip", use_container_width=True):
            st.rerun()
        return

    if pending_cos:
        co_names = ", ".join(c.get("name", "Doanh nghiệp") for c in pending_cos)
        st.warning(
            f"Yêu cầu đăng ký doanh nghiệp **{co_names}** đang ở trạng thái **Chờ Platform Admin phê duyệt** "
            "(không tạo thêm yêu cầu trùng lặp)."
        )
        if st.button("Để sau", key="dlg_ent_close_pending", use_container_width=True):
            st.rerun()
        return

    c_reg, c_later = st.columns(2)
    with c_reg:
        if st.button("Đăng ký doanh nghiệp", key="dlg_ent_register_btn", type="primary", use_container_width=True):
            st.session_state["_trigger_company_reg_modal"] = True
            if st.session_state.get(CURRENT_KEY) != "System Status":
                navigate_to("System Status")
            else:
                st.rerun()
    with c_later:
        if st.button("Để sau", key="dlg_ent_later_btn", use_container_width=True):
            st.rerun()


# =========================================================
# 6. REGISTER ALL URL ROUTES VIA st.navigation (position="hidden")
# =========================================================
def _make_page_handler(feature_key: str, group_key: str, route_fn):
    def _page_runner():
        active_m = st.session_state.get("active_company_membership")
        if feature_key in ("Company Documents", "Company Admin"):
            eligible, elig_msg = is_company_enterprise_eligible(active_m)
            if not eligible:
                st.warning(f"🔒 **{feature_key}** là tính năng Enterprise (VIP): {elig_msg}")
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Mở khóa SmartDoc Enterprise", key=f"gate_up_{feature_key}", type="primary", use_container_width=True):
                        st.session_state["_trigger_enterprise_modal"] = True
                        st.rerun()
                with b2:
                    if st.button("Quay về Trang chủ", key=f"gate_home_{feature_key}", use_container_width=True):
                        navigate_to("System Status")
                return

        if active_m is not None and feature_key not in ("System Status", "Feedback"):
            comp = active_m.get("companies") or {}
            if comp.get("status") != "active":
                st.error(f"Doanh nghiệp '{comp.get('name', '')}' hiện đang ở trạng thái '{comp.get('status')}'.")
                return
            if active_m.get("status") != "active":
                st.error("Tài khoản nhân viên của bạn trong doanh nghiệp này đang bị tạm khóa.")
                return
            if not is_feature_allowed_in_workspace(feature_key, active_m):
                role_name = (active_m.get("company_roles") or {}).get("name", "Nhân viên")
                st.error(
                    f"Vai trò **{role_name}** trong doanh nghiệp **{comp.get('name', '')}** "
                    f"chưa được cấp quyền sử dụng chức năng **{feature_key}**."
                )
                if st.button("Quay về Trang chủ", type="primary"):
                    navigate_to("System Status")
                return

        track_feature_navigation(feature_key, group_key)
        route_fn()

    _page_runner.__name__ = f"route_{feature_key.lower().replace(' ', '_').replace('&', 'and')}"
    return _page_runner


_AUX_PUBLIC_PATHS = {
    "login": "Đăng nhập – SmartDoc AI",
    "register": "Đăng ký tài khoản – SmartDoc AI",
    "forgot-password": "Khôi phục mật khẩu – SmartDoc AI",
    "app": "Ứng dụng – SmartDoc AI",
}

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

for _aux_slug, _aux_title in _AUX_PUBLIC_PATHS.items():
    _all_nav_pages.append(
        st.Page(
            lambda: navigate_to("System Status"),
            title=_aux_title,
            url_path=_aux_slug,
            default=False,
        )
    )

# Đăng ký toàn bộ endpoint trước cổng Auth để deep-link (vd /form-extraction)
# và các route công khai (/login, /register, /forgot-password, /app) không bị 404
active_page = st.navigation(_all_nav_pages, position="hidden")

# =========================================================
# 7. AUTHENTICATION GATE (PKCE + LANDING PAGE + DEEP-LINK)
# =========================================================
restore_session_from_cookie(require_admin=False)

if not is_authenticated():
    _active_unauth_url = getattr(active_page, "url_path", "") or ""
    _allowed_deep_paths = set(URL_PATH_TO_FEATURE.keys()) - {""}
    _routing_decision = resolve_unauth_routing(
        active_url_path=_active_unauth_url,
        query_params=dict(st.query_params),
        allowed_feature_paths=_allowed_deep_paths,
        current_pending_path=st.session_state.get("_post_login_path"),
    )
    if _routing_decision.get("next_path"):
        st.session_state["_post_login_path"] = _routing_decision["next_path"]

    if _routing_decision["view"] == "auth":
        render_auth_page(
            require_admin=False,
            default_tab=_routing_decision["default_tab"],
            show_back_to_landing=_routing_decision["show_back_to_landing"],
        )
    else:
        render_landing_page()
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

# =========================================================
# 7.5. WORKSPACE / MULTI-TENANT CONTEXT RESOLUTION
# =========================================================
_auth_user = st.session_state.get("auth_user") or {}
_auth_token = st.session_state.get("auth_access_token") or ""
_user_id = _auth_user.get("id") or _active_profile.get("id") or ""

def _clear_workspace_scoped_state() -> None:
    """Xóa sạch cache/quyền của doanh nghiệp cũ khi chuyển đổi không gian làm việc."""
    from logic.ai_pipeline_service import clear_tenant_rag_cache

    clear_tenant_rag_cache()
    for k in list(st.session_state.keys()):
        if k.startswith(("_dl_bytes_", "co_", "cd_", "ent_rag_", "ent_kg_", "mdqna_", "redaction_", "red_")) or k in (
            "active_company_membership",
            "_last_tracked_feature",
            "kg_nodes",
            "kg_edges",
            "kg_report",
            "kg_last_files",
        ):
            st.session_state.pop(k, None)


_raw_memberships = fetch_my_company_memberships(_user_id, _auth_token)
_memberships = [
    m for m in _raw_memberships
    if not (
        (m.get("companies") or {}).get("status") == "inactive"
        and (m.get("companies") or {}).get("cancel_request_status") == "approved"
    )
]
_pending_invitations = fetch_my_pending_invitations(_auth_token)
st.session_state["_all_company_memberships"] = _memberships
st.session_state["_pending_company_invitations"] = _pending_invitations

# Mặc định chỉ tự chọn doanh nghiệp đang hoạt động VÀ đã mở quyền Enterprise (VIP)
if "active_company_id" not in st.session_state:
    active_list = [
        m for m in _memberships
        if m.get("status") == "active"
        and (m.get("companies") or {}).get("status") == "active"
        and bool((m.get("companies") or {}).get("enterprise_enabled", False))
    ]
    st.session_state["active_company_id"] = active_list[0]["company_id"] if active_list else None

_selected_cid = st.session_state.get("active_company_id")
_active_membership = next((m for m in _memberships if m.get("company_id") == _selected_cid), None)
if _selected_cid and _active_membership is None:
    st.session_state["active_company_id"] = None

# Luôn tải lại quyền thực tế (kèm company_member_permissions) theo đúng doanh nghiệp hiện tại
if _active_membership is not None:
    _active_membership = dict(_active_membership)
    _active_membership["_member_overrides"] = fetch_my_member_permission_overrides(
        _active_membership["company_id"],
        _active_membership["id"],
        _auth_token,
    )
st.session_state["active_company_membership"] = _active_membership

# URL router is the sole source of truth. The existing assistant queues
# NAV_KEY and reruns; consume the request AFTER the authentication gate.
_active_auth_url = getattr(active_page, "url_path", "") or ""
_allowed_deep_paths = set(URL_PATH_TO_FEATURE.keys()) - {""}
_pending_post_login = sanitize_internal_route_path(
    st.session_state.pop("_post_login_path", None),
    _allowed_deep_paths,
)

if _pending_post_login:
    _pending_feat = URL_PATH_TO_FEATURE.get(_pending_post_login)
    if (
        _pending_feat in FEATURE_PAGES
        and _pending_feat != URL_PATH_TO_FEATURE.get(_active_auth_url)
        and is_feature_allowed_in_workspace(_pending_feat, _active_membership)
    ):
        navigate_to(_pending_feat)

if _active_auth_url in _AUX_PUBLIC_PATHS:
    navigate_to("System Status")

current_feat = URL_PATH_TO_FEATURE.get(_active_auth_url, "System Status")
if st.session_state.pop("_workspace_switched", False):
    _clear_workspace_scoped_state()
    st.session_state["active_company_membership"] = _active_membership
    if not is_feature_allowed_in_workspace(current_feat, _active_membership):
        navigate_to("System Status")

requested_feature = st.session_state.pop(NAV_KEY, None)
if requested_feature in FEATURE_PAGES and requested_feature != current_feat:
    if is_feature_allowed_in_workspace(requested_feature, _active_membership):
        navigate_to(requested_feature)

st.session_state[CURRENT_KEY] = current_feat

# Lọc danh mục điều hướng theo quyền vai trò hiện tại cho Sidebar & Assistant
_visible_nav_groups = {}
for _gk, _feats in NAVIGATION_GROUPS.items():
    _allowed = {
        _fn: _meta
        for _fn, _meta in _feats.items()
        if is_feature_allowed_in_workspace(_fn, _active_membership)
    }
    if _allowed:
        _visible_nav_groups[_gk] = _allowed

prepare_assistant_navigation(_visible_nav_groups)

# =========================================================
# 8. CUSTOM SIDEBAR — WORKSPACE SWITCHER + RBAC NAVIGATION
# =========================================================
with st.sidebar:
    brand_html = (
        '<div style="display: flex; align-items: center; gap: 11px; padding: 2px 4px 12px 4px; border-bottom: 1px solid #E2E8F0; margin-bottom: 10px;">'
        '<div style="background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%); width: 36px; height: 36px; border-radius: 9px; '
        'display: flex; align-items: center; justify-content: center; color: #FFFFFF; font-weight: 800; font-size: 17px; flex-shrink: 0;">S</div>'
        '<div>'
        '<div style="font-weight: 800; font-size: 15.5px; color: #0F172A; letter-spacing: -0.02em; line-height: 1.2;">SmartDoc AI</div>'
        '<div style="font-size: 11.5px; color: #64748B; font-weight: 500;">Enterprise Document Studio</div>'
        '</div></div>'
    )
    st.markdown(brand_html, unsafe_allow_html=True)

    # Bộ chuyển đổi Không gian làm việc (Cá nhân / Nhiều Doanh nghiệp)
    if _memberships:
        ws_labels = ["Không gian cá nhân"]
        ws_values = [None]
        _co_st_suffix = {
            "pending": " (Chờ phê duyệt)",
            "locked": " (Đã khóa)",
            "inactive": " (Ngừng hoạt động)",
        }
        for m in _memberships:
            co = m.get("companies") or {}
            co_st = co.get("status", "active")
            if co_st != "active":
                lock_suffix = _co_st_suffix.get(co_st, f" ({co_st})")
            elif not bool(co.get("enterprise_enabled", False)):
                lock_suffix = " (Chưa bật VIP)"
            elif m.get("status") != "active":
                lock_suffix = " (TV bị khóa)"
            else:
                lock_suffix = ""
            ws_labels.append(f"🏢 {co.get('name', 'Doanh nghiệp')}{lock_suffix}")
            ws_values.append(m["company_id"])

        cur_ws_idx = ws_values.index(_selected_cid) if _selected_cid in ws_values else 0
        if st.session_state.pop("_reset_ws_selector", False) or (
            isinstance(st.session_state.get("sidebar_workspace_selector"), int)
            and st.session_state["sidebar_workspace_selector"] >= len(ws_labels)
        ):
            st.session_state["sidebar_workspace_selector"] = cur_ws_idx

        chosen_ws_idx = st.selectbox(
            "Không gian làm việc",
            range(len(ws_labels)),
            index=cur_ws_idx,
            format_func=lambda i: ws_labels[i],
            key="sidebar_workspace_selector",
        )
        if ws_values[chosen_ws_idx] != st.session_state.get("active_company_id"):
            chosen_cid = ws_values[chosen_ws_idx]
            if chosen_cid is not None:
                chosen_m = next((m for m in _memberships if m.get("company_id") == chosen_cid), None)
                elig_ok, _ = is_company_enterprise_eligible(chosen_m)
                if not elig_ok:
                    st.session_state["_reset_ws_selector"] = True
                    st.session_state["_trigger_enterprise_modal"] = True
                    st.rerun()
            _clear_workspace_scoped_state()
            st.session_state["active_company_id"] = chosen_cid
            st.session_state["_workspace_switched"] = True
            st.rerun()

        if _active_membership:
            role_label = (_active_membership.get("company_roles") or {}).get("name", "Thành viên")
            dept_label = (_active_membership.get("departments") or {}).get("name")
            role_meta_line = f"Vai trò: {role_label}" + (f" · {dept_label}" if dept_label else "")
            st.caption(role_meta_line)

    if _pending_invitations:
        st.info(f"Bạn có {len(_pending_invitations)} lời mời tham gia doanh nghiệp tại Trang chủ.")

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

    _is_ent_eligible, _ = is_company_enterprise_eligible(_active_membership)
    for grp_key in ["ENTERPRISE", "AI DOCUMENT", "AI KNOWLEDGE", "AI SECURITY", "DOCUMENT TOOLS"]:
        if grp_key == "ENTERPRISE" and not _is_ent_eligible:
            ent_feats = NAVIGATION_GROUPS.get("ENTERPRISE", {})
            ent_matches = [
                (fname, meta)
                for fname, meta in ent_feats.items()
                if not nav_query
                or nav_query in meta["label"].lower()
                or nav_query in fname.lower()
                or nav_query in meta["desc"].lower()
            ]
            if ent_matches:
                st.markdown('<div class="sd-nav-group-label">Doanh nghiệp (VIP)</div>', unsafe_allow_html=True)
                for fname, meta in ent_matches:
                    if st.button(
                        f"🔒 {meta['label']}",
                        key=f"nav_locked_{fname}",
                        type="secondary",
                        use_container_width=True,
                        help="Tính năng Enterprise – Nhấn để xem thông tin mở khóa",
                    ):
                        st.session_state["_trigger_enterprise_modal"] = True
                        st.rerun()
            continue

        feats = _visible_nav_groups.get(grp_key)
        if not feats:
            continue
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

        if nav_query or grp_key in ("ENTERPRISE", "AI DOCUMENT", "AI KNOWLEDGE", "AI SECURITY"):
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
# 9. RUN ACTIVE PAGE ENDPOINT & UPGRADE / REGISTRATION MODALS
# =========================================================
if st.session_state.pop("_trigger_enterprise_modal", False):
    st.session_state.pop("_trigger_company_cancel_modal", None)
    st.session_state.pop("_trigger_company_reg_modal", None)
    st.session_state.pop("_open_company_reg_form", None)
    _show_enterprise_upgrade_modal(_memberships)
elif st.session_state.pop("_trigger_company_cancel_modal", False):
    st.session_state.pop("_trigger_company_reg_modal", None)
    st.session_state.pop("_open_company_reg_form", None)
    _show_company_cancellation_dialog(_memberships)
elif st.session_state.pop("_trigger_company_reg_modal", False) or st.session_state.pop("_open_company_reg_form", False):
    _show_company_registration_dialog(_memberships)

render_global_assistant(current_feat)
active_page.run()
render_document_fallback()
