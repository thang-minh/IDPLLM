"""Floating native Streamlit assistant. Replaces V1 sidebar without changing its business API."""
import streamlit as st
from logic.assistant_logic import route
from logic.assistant_navigation import (
    MAIN_FEATURE, NAV_KEY, CATALOG_KEY, PAGE_KEY, build_catalog,
    synchronize_navigation, navigation_reply,
)

HISTORY_KEY = "msd_assistant_messages"
PENDING_KEY = "msd_assistant_pending"
OPEN_KEY = "sd_assistant_open"
SUGGEST_KEY = "sd_assistant_suggested_feature"
WELCOME = "Xin chào! Tôi là trợ lý SmartDoc. Hỏi tôi cách sử dụng các tính năng hoặc nhập lệnh mở nhanh."

CSS = """
<style>
.st-key-sd_float_launcher, .st-key-sd_float_panel {
    position: fixed !important; right: 24px; bottom: 22px; z-index: 9999;
    color: var(--text-color, #172033);
    width: min(400px, calc(100vw - 32px)) !important;
}
.st-key-sd_float_launcher { width: 64px !important; }
.st-key-sd_float_launcher button {
    width: 60px !important; height: 60px !important; border-radius: 50% !important;
    background: #5145cd !important; color: white !important; border: 0 !important;
    box-shadow: 0 7px 24px rgba(46,39,122,.28); font-size: 24px;
}
.st-key-sd_float_panel {
    padding: 15px 15px 10px; border: 1px solid rgba(125,135,155,.28);
    background: var(--background-color, #fff) !important; border-radius: 24px;
    box-shadow: 0 18px 56px rgba(15,23,42,.22);
    max-height: calc(100dvh - 40px); overflow-y: auto;
}
.st-key-sd_float_panel [data-testid="stVerticalBlock"] { gap: .45rem; }
.st-key-sd_float_panel p { font-size: 13px; line-height: 1.45; }
.st-key-sd_float_header { border-bottom: 1px solid rgba(125,135,155,.22); padding-bottom: 8px; }
.st-key-sd_float_header button { border: 0; background: transparent; padding: 0; }
.st-key-sd_float_intro { text-align: center; padding: 16px 4px 12px; }
.st-key-sd_float_intro p { margin: 5px 0; }
.st-key-sd_float_faq button { width: 100%; text-align: left; justify-content: flex-start; border-radius: 15px; font-weight: 600; min-height: 42px; }
.st-key-sd_float_faq button p { text-align: left; }
.st-key-sd_float_body { max-height: min(365px, calc(100dvh - 245px)) !important; min-height: 100px; }
.st-key-sd_float_panel [data-testid="stChatMessage"] { padding: 8px; border-radius: 14px; }
.st-key-sd_float_panel [data-testid="stChatMessage"] p { overflow-wrap: anywhere; }
.st-key-sd_float_composer { border-top: 1px solid rgba(125,135,155,.22); padding-top: 8px; }
.st-key-sd_float_composer [data-testid="stForm"] { padding: 0; border: 0; }
.st-key-sd_float_composer input { border-radius: 20px; font-size: 13px; }
.st-key-sd_float_composer button { border-radius: 50%; background: #5145cd; color: white; border: 0; min-height: 40px; }
@media (max-width: 600px) {
    .st-key-sd_float_panel { right: 8px; bottom: 8px; width: calc(100vw - 16px) !important; max-height: calc(100dvh - 16px); }
    .st-key-sd_float_launcher { right: 14px; bottom: 14px; }
}
</style>
"""

# Static, original SmartDoc icon; no external image request.
ICON = '''<svg width="70" height="70" viewBox="0 0 80 80" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SmartDoc robot"><rect x="4" y="4" width="72" height="72" rx="26" fill="#eeecff"/><path d="M40 17v8" stroke="#5145cd" stroke-width="4" stroke-linecap="round"/><circle cx="40" cy="15" r="4" fill="#5145cd"/><rect x="15" y="26" width="50" height="34" rx="13" fill="#5145cd"/><rect x="23" y="33" width="34" height="18" rx="8" fill="white"/><circle cx="32" cy="42" r="3" fill="#5145cd"/><circle cx="48" cy="42" r="3" fill="#5145cd"/><path d="M33 55h14" stroke="#c9c3ff" stroke-width="3" stroke-linecap="round"/><circle cx="64" cy="63" r="8" fill="#27b783" stroke="#eeecff" stroke-width="2"/></svg>'''


def append_assistant_message(content, role="assistant"):
    history = list(st.session_state.get(HISTORY_KEY, []))
    history.append({"role": role, "content": str(content)})
    st.session_state[HISTORY_KEY] = history[-40:]


def reset_assistant():
    # Called by V1 main UI on changed source. Preserve global history, invalidate staged label.
    st.session_state[PENDING_KEY] = None


RENDERED_KEY = "sd_assistant_rendered_this_run"


def prepare_assistant_navigation(navigation_groups):
    """Call before sidebar widgets, once per app run."""
    catalog = build_catalog(navigation_groups)
    st.session_state[CATALOG_KEY] = catalog
    st.session_state[RENDERED_KEY] = False
    return synchronize_navigation(st.session_state, catalog)


def render_global_assistant(selected_feature):
    """Non-document pages mount here, before their modules can call st.stop()."""
    state = st.session_state
    if state.get(PAGE_KEY) != selected_feature:
        state[PENDING_KEY] = None
        state[SUGGEST_KEY] = None
    state[PAGE_KEY] = selected_feature
    if selected_feature != MAIN_FEATURE:
        render_smartdoc_assistant(False, allow_actions=False)


def render_document_fallback():
    """Guidance only if the document UI does not yet include the V1 hook."""
    state = st.session_state
    if state.get(PAGE_KEY) == MAIN_FEATURE and not state.get(RENDERED_KEY):
        render_smartdoc_assistant(False, allow_actions=False)


def _handle(message, has_content, threshold, current_page, allow_actions=True):
    state = st.session_state
    append_assistant_message(message, "user")
    nav = navigation_reply(message, state.get(CATALOG_KEY, {}), current_page)
    state[SUGGEST_KEY] = None
    if nav is not None:
        reply, target = nav
        append_assistant_message(reply)
        # Show a real navigation button for a feature guide without automatically navigating.
        if not target:
            state[SUGGEST_KEY] = next((name for name in state.get(CATALOG_KEY, {}) if reply.startswith(f"**{name}**\n")), None)
        if target:
            state[PENDING_KEY] = None
            state[NAV_KEY] = target
        st.rerun()
    if current_page != MAIN_FEATURE:
        append_assistant_message("Tôi chưa nhận diện được yêu cầu. Dùng /tools để xem chức năng hoặc /open document để xử lý tài liệu.")
        st.rerun()
    if not allow_actions:
        append_assistant_message("Hãy sử dụng các nút trên trang AI Document Processing. Các lệnh thực thi cần điểm tích hợp Assistant V1 trong UI tài liệu.")
        st.rerun()
        return None
    response, action = route(message, state, bool(has_content), threshold)
    if response:
        append_assistant_message(response)
    if action is not None:
        return action
    st.rerun()


def render_smartdoc_assistant(has_content, threshold=0.70, *, allow_actions=True):
    """V1-compatible callable. Return business action only to active document page."""
    state = st.session_state
    if state.get(RENDERED_KEY):
        return None
    state[RENDERED_KEY] = True
    current_page = state.get(PAGE_KEY, MAIN_FEATURE)
    state.setdefault(OPEN_KEY, False)
    state.setdefault(HISTORY_KEY, [])
    st.markdown(CSS, unsafe_allow_html=True)
    if not state[OPEN_KEY]:
        with st.container(key="sd_float_launcher"):
            if st.button("💬", key="sd_float_open", help="Mở trợ lý SmartDoc"):
                state[OPEN_KEY] = True
                st.rerun()
        return None

    quick = None
    with st.container(key="sd_float_panel"):
        with st.container(key="sd_float_header"):
            left, mid, right = st.columns([1, 5, 1], gap="small")
            with left:
                st.markdown(ICON.replace('width="70" height="70"', 'width="34" height="34"'), unsafe_allow_html=True)
            with mid:
                st.markdown("**Trợ lý SmartDoc**")
                st.caption("Hỏi cách dùng các tính năng")
            with right:
                if st.button("×", key="sd_float_close", help="Đóng trợ lý"):
                    state[OPEN_KEY] = False
                    st.rerun()
        with st.container(height=365, border=False, key="sd_float_body"):
            if not state[HISTORY_KEY]:
                with st.container(key="sd_float_intro"):
                    st.markdown(ICON, unsafe_allow_html=True)
                    st.markdown("**Mình có thể giúp gì?**")
                    st.caption("Hỏi mình cách sử dụng SmartDoc hoặc mở nhanh chức năng bạn cần.")
                with st.container(key="sd_float_faq"):
                    st.caption("CÂU HỎI THƯỜNG GẶP")
                    for i, (label, cmd) in enumerate([
                        ("Bắt đầu sử dụng SmartDoc", "/tools"),
                        ("Phân loại tài liệu như thế nào?", "phân loại ở đâu"),
                        ("Ghép PDF ở đâu?", "ghép pdf ở đâu"),
                        ("Trích xuất bảng ở đâu?", "trích xuất bảng ở đâu"),
                        ("Dịch văn bản ở đâu?", "dịch văn bản ở đâu"),
                    ]):
                        if st.button(label + "  →", key=f"sd_faq_{i}", use_container_width=True):
                            quick = cmd
            else:
                for item in state[HISTORY_KEY]:
                    with st.chat_message(item["role"]):
                        if item["role"] == "user":
                            st.text(item["content"])
                        else:
                            st.markdown(item["content"])
                suggestion = state.get(SUGGEST_KEY)
                if suggestion in state.get(CATALOG_KEY, {}) and suggestion != current_page:
                    if st.button("Mở " + suggestion + "  →", key="sd_float_suggest", use_container_width=True):
                        quick = "/open " + suggestion
                # Route shortcuts are actual buttons; navigation only, never auto-run tools.
                a,b = st.columns(2)
                if a.button("Chức năng", key="sd_float_tools", use_container_width=True):
                    quick = "/tools"
                if b.button("Mở PhoBERT", key="sd_float_doc", use_container_width=True):
                    quick = "/open document"
        with st.container(key="sd_float_composer"):
            with st.form("sd_float_form", clear_on_submit=True, border=False):
                c1,c2 = st.columns([5,1], gap="small")
                with c1:
                    message = st.text_input("Nhập câu hỏi", placeholder="Nhập câu hỏi hoặc /help…", label_visibility="collapsed", max_chars=300)
                with c2:
                    submitted = st.form_submit_button("➤", help="Gửi câu hỏi")
            x,y = st.columns([3,2])
            x.caption("Trợ lý local · không gọi API mặc định")
            if y.button("Chat mới", key="sd_float_clear", use_container_width=True):
                state[HISTORY_KEY] = []
                state[PENDING_KEY] = None
                state[SUGGEST_KEY] = None
                st.rerun()
        request = quick or (message.strip() if submitted else "")
        if request:
            return _handle(request, has_content, threshold, current_page, allow_actions)
    return None
