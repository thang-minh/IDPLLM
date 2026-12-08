# ui_utils/ui_components.py
import os
from html import escape
from typing import Dict, List, Optional
import streamlit as st

# =========================================================
# 1. LUCIDE-STYLE 2PX STROKE SVG ICON LIBRARY (NO EMOJI CLUTTER)
# =========================================================
_SVG_PATHS: Dict[str, str] = {
    "home": '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5"/><path d="M9 21V13h6v8"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    "scan": '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><line x1="7" y1="12" x2="17" y2="12"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "network": '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M10.7 7.2L6.3 16.8M13.3 7.2l4.4 9.6M7.5 19h9"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "table": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
    "compare": '<rect x="3" y="4" width="7" height="16" rx="1.5"/><rect x="14" y="4" width="7" height="16" rx="1.5"/>',
    "convert": '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "languages": '<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>',
    "edit": '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    "pen": '<path d="M12 19l7-7 3 3-7 7-3-3z"/><path d="M18 13l-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/><path d="M2 2l7.586 7.586"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/>',
    "droplet": '<path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/>',
    "lock": '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "unlock": '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
    "sparkles": '<path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
}


def render_svg_icon(name: str, size: int = 18, color: str = "#2563EB") -> str:
    """Trả về mã SVG gọn 1 dòng theo chuẩn Lucide 2px stroke."""
    path = _SVG_PATHS.get(name, _SVG_PATHS["file"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'style="flex-shrink: 0; display: inline-block; vertical-align: middle;">'
        f'{path}</svg>'
    )


# =========================================================
# 2. RUNTIME SYSTEM STATUS (REAL CHECKS, ZERO MOCK DATA)
# =========================================================
def get_runtime_system_status() -> Dict[str, bool]:
    tesseract_cmd = os.getenv("TESSERACT_CMD")
    tesseract_online = False
    if tesseract_cmd and os.path.exists(tesseract_cmd):
        tesseract_online = True
    elif os.name == "nt":
        for path in [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]:
            if os.path.exists(path):
                tesseract_online = True
                break

    groq_key = os.getenv("GROQ_API_KEY")
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    llm_configured = bool(groq_key or openrouter_key)

    poppler_env = os.getenv("POPPLER_PATH")
    poppler_available = bool(poppler_env and os.path.exists(poppler_env))

    model_path = os.path.join("models", "model_AI_documen", "best_document_image_classifier_2classes.keras")
    efficientnet_loaded = os.path.exists(model_path)

    phobert_dir = os.path.join("models", "phobert_classifier")
    phobert_available = os.path.exists(phobert_dir)

    return {
        "ocr": tesseract_online,
        "llm": llm_configured,
        "poppler": poppler_available,
        "efficientnet": efficientnet_loaded,
        "phobert": phobert_available,
    }


# =========================================================
# 3. REUSABLE SAAS UI COMPONENTS
# =========================================================
def render_status_badge(text: str, status_type: str = "neutral") -> str:
    badge_classes = {
        "success": "badge-soft-success",
        "warning": "badge-soft-warning",
        "error": "badge-soft-danger",
        "danger": "badge-soft-danger",
        "info": "badge-soft-info",
        "indigo": "badge-soft-indigo",
        "neutral": "badge-soft-neutral",
    }
    cls = badge_classes.get(status_type, "badge-soft-neutral")
    return f'<span class="{cls}">{escape(str(text))}</span>'


def render_page_header(
    title: str,
    description: str,
    badges: Optional[List[Dict[str, str]]] = None,
    breadcrumb: Optional[str] = None,
    icon: str = "file",
) -> None:
    """Header đồng bộ chuẩn Document Studio trên mọi trang chức năng."""
    badges_html = ""
    if badges:
        rendered = [render_status_badge(b.get("text", ""), b.get("type", "neutral")) for b in badges]
        badges_html = f'<div style="display: flex; flex-wrap: wrap; gap: 6px; align-items: center;">{"".join(rendered)}</div>'

    crumb_html = ""
    if breadcrumb:
        crumb_html = (
            f'<div style="font-size: 12px; font-weight: 600; color: #2563EB; margin-bottom: 4px;">'
            f'{escape(breadcrumb)}</div>'
        )

    icon_svg = render_svg_icon(icon, size=20, color="#2563EB")
    header_html = (
        '<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; '
        'gap: 14px; padding-bottom: 16px; margin-bottom: 20px; border-bottom: 1px solid #E2E8F0;">'
        '<div style="display: flex; align-items: flex-start; gap: 14px; flex: 1; min-width: 260px;">'
        '<div style="width: 42px; height: 42px; border-radius: 10px; background: #EFF6FF; border: 1px solid #BFDBFE; '
        f'display: flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: 2px;">{icon_svg}</div>'
        '<div>'
        f'{crumb_html}'
        f'<h2 style="margin: 0; font-size: 23px; font-weight: 800; letter-spacing: -0.025em; color: #0F172A; line-height: 1.25;">{escape(title)}</h2>'
        f'<p style="color: #475569; font-size: 14px; margin: 5px 0 0 0; max-width: 680px; line-height: 1.55;">{escape(description)}</p>'
        '</div></div>'
        f'<div style="padding-top: 4px;">{badges_html}</div>'
        '</div>'
    )
    st.markdown(header_html, unsafe_allow_html=True)


def render_section_header(title: str, badge_text: Optional[str] = None, badge_type: str = "neutral") -> None:
    """Tiêu đề gọn cho từng khối Card trong không gian làm việc."""
    badge_html = render_status_badge(badge_text, badge_type) if badge_text else ""
    html = (
        '<div style="display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px;">'
        f'<div style="font-weight: 700; font-size: 14.5px; color: #0F172A;">{escape(title)}</div>'
        f'{badge_html}'
        '</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def render_pipeline_stepper(steps: list, current_step: int) -> None:
    """Bộ chỉ báo tiến trình nhiều bước rõ ràng với vòng tròn số / dấu tích."""
    html_parts = []
    for label, step_idx in steps:
        clean_label = str(label)
        if step_idx < current_step:
            cls = "pipeline-step completed"
            marker = "✓"
        elif step_idx == current_step:
            cls = "pipeline-step active"
            marker = str(step_idx)
        else:
            cls = "pipeline-step"
            marker = str(step_idx)
        html_parts.append(
            f'<span class="{cls}">'
            f'<span class="pipeline-step-num">{marker}</span>'
            f'<span>{escape(clean_label)}</span>'
            f'</span>'
        )

    separator = '<span class="pipeline-separator"></span>'
    bar_html = f'<div class="pipeline-step-bar">{separator.join(html_parts)}</div>'
    st.markdown(bar_html, unsafe_allow_html=True)


def render_empty_state(
    icon: str = "upload",
    title: str = "Chưa có tài liệu nào được chọn",
    description: str = "Tải lên một tệp tài liệu phía trên để bắt đầu quy trình xử lý.",
) -> None:
    """Empty state cân đối với biểu tượng SVG tinh tế (tương thích ngược nếu truyền emoji)."""
    if icon in _SVG_PATHS:
        icon_inner = render_svg_icon(icon, size=24, color="#2563EB")
    else:
        icon_inner = render_svg_icon("upload", size=24, color="#2563EB")

    html = (
        '<div style="background-color: #FFFFFF; border: 1.5px dashed #CBD5E1; border-radius: 12px; '
        'padding: 2rem 1.5rem; text-align: center; margin: 0.75rem 0;">'
        '<div style="width: 48px; height: 48px; border-radius: 12px; background: #EFF6FF; border: 1px solid #BFDBFE; '
        f'display: inline-flex; align-items: center; justify-content: center; margin-bottom: 10px;">{icon_inner}</div>'
        f'<div style="font-weight: 700; color: #0F172A; font-size: 15px;">{escape(title)}</div>'
        f'<div style="color: #64748B; font-size: 13.5px; max-width: 460px; margin: 5px auto 0 auto; line-height: 1.55;">{escape(description)}</div>'
        '</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def render_sidebar_system_status() -> None:
    """Khung trạng thái runtime gọn gàng ở cuối thanh Sidebar."""
    status = get_runtime_system_status()
    ocr_badge = '<span class="badge-soft-success">Sẵn sàng</span>' if status["ocr"] else '<span class="badge-soft-danger">Chưa cài</span>'
    llm_badge = '<span class="badge-soft-info">Đã kết nối</span>' if status["llm"] else '<span class="badge-soft-warning">Thiếu Key</span>'
    model_badge = '<span class="badge-soft-success">Sẵn sàng</span>' if status["efficientnet"] else '<span class="badge-soft-neutral">Chưa tải</span>'
    poppler_badge = '<span class="badge-soft-success">Có sẵn</span>' if status["poppler"] else '<span class="badge-soft-neutral">Mặc định</span>'

    with st.expander("Trạng thái hệ thống", expanded=False):
        status_html = (
            '<div style="display: flex; flex-direction: column; gap: 8px; font-size: 12.5px; padding-top: 2px;">'
            f'<div style="display: flex; justify-content: space-between; align-items: center;"><span style="color: #475569; font-weight: 500;">Tesseract OCR</span>{ocr_badge}</div>'
            f'<div style="display: flex; justify-content: space-between; align-items: center;"><span style="color: #475569; font-weight: 500;">LLM API</span>{llm_badge}</div>'
            f'<div style="display: flex; justify-content: space-between; align-items: center;"><span style="color: #475569; font-weight: 500;">EfficientNetV2</span>{model_badge}</div>'
            f'<div style="display: flex; justify-content: space-between; align-items: center;"><span style="color: #475569; font-weight: 500;">Poppler PDF</span>{poppler_badge}</div>'
            '</div>'
        )
        st.markdown(status_html, unsafe_allow_html=True)
