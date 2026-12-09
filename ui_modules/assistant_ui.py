# """Floating native Streamlit assistant. Replaces V1 sidebar without changing its business API."""
# import streamlit as st
# from logic.assistant_logic import route
# from logic.assistant_navigation import (
#     MAIN_FEATURE, NAV_KEY, CATALOG_KEY, PAGE_KEY, build_catalog,
#     synchronize_navigation, navigation_reply,
# )

# HISTORY_KEY = "msd_assistant_messages"
# PENDING_KEY = "msd_assistant_pending"
# OPEN_KEY = "sd_assistant_open"
# SUGGEST_KEY = "sd_assistant_suggested_feature"
# WELCOME = "Xin chào! Tôi là trợ lý SmartDoc. Hỏi tôi cách sử dụng các tính năng hoặc nhập lệnh mở nhanh."

# CSS = """
# <style>
# .st-key-sd_float_launcher, .st-key-sd_float_panel {
#     position: fixed !important; right: 24px; bottom: 22px; z-index: 9999;
#     color: var(--text-color, #172033);
#     width: min(400px, calc(100vw - 32px)) !important;
# }
# .st-key-sd_float_launcher { width: 64px !important; }
# .st-key-sd_float_launcher button {
#     width: 60px !important; height: 60px !important; border-radius: 50% !important;
#     background: #5145cd !important; color: white !important; border: 0 !important;
#     box-shadow: 0 7px 24px rgba(46,39,122,.28); font-size: 24px;
# }
# .st-key-sd_float_panel {
#     padding: 15px 15px 10px; border: 1px solid rgba(125,135,155,.28);
#     background: var(--background-color, #fff) !important; border-radius: 24px;
#     box-shadow: 0 18px 56px rgba(15,23,42,.22);
#     max-height: calc(100dvh - 40px); overflow-y: auto;
# }
# .st-key-sd_float_panel [data-testid="stVerticalBlock"] { gap: .45rem; }
# .st-key-sd_float_panel p { font-size: 13px; line-height: 1.45; }
# .st-key-sd_float_header { border-bottom: 1px solid rgba(125,135,155,.22); padding-bottom: 8px; }
# .st-key-sd_float_header button { border: 0; background: transparent; padding: 0; }
# .st-key-sd_float_intro { text-align: center; padding: 16px 4px 12px; }
# .st-key-sd_float_intro p { margin: 5px 0; }
# .st-key-sd_float_faq button { width: 100%; text-align: left; justify-content: flex-start; border-radius: 15px; font-weight: 600; min-height: 42px; }
# .st-key-sd_float_faq button p { text-align: left; }
# .st-key-sd_float_body { max-height: min(365px, calc(100dvh - 245px)) !important; min-height: 100px; }
# .st-key-sd_float_panel [data-testid="stChatMessage"] { padding: 8px; border-radius: 14px; }
# .st-key-sd_float_panel [data-testid="stChatMessage"] p { overflow-wrap: anywhere; }
# .st-key-sd_float_composer { border-top: 1px solid rgba(125,135,155,.22); padding-top: 8px; }
# .st-key-sd_float_composer [data-testid="stForm"] { padding: 0; border: 0; }
# .st-key-sd_float_composer input { border-radius: 20px; font-size: 13px; }
# .st-key-sd_float_composer button { border-radius: 50%; background: #5145cd; color: white; border: 0; min-height: 40px; }
# @media (max-width: 600px) {
#     .st-key-sd_float_panel { right: 8px; bottom: 8px; width: calc(100vw - 16px) !important; max-height: calc(100dvh - 16px); }
#     .st-key-sd_float_launcher { right: 14px; bottom: 14px; }
# }
# </style>
# """

# # Static, original SmartDoc icon; no external image request.
# ICON = '''<svg width="70" height="70" viewBox="0 0 80 80" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SmartDoc robot"><rect x="4" y="4" width="72" height="72" rx="26" fill="#eeecff"/><path d="M40 17v8" stroke="#5145cd" stroke-width="4" stroke-linecap="round"/><circle cx="40" cy="15" r="4" fill="#5145cd"/><rect x="15" y="26" width="50" height="34" rx="13" fill="#5145cd"/><rect x="23" y="33" width="34" height="18" rx="8" fill="white"/><circle cx="32" cy="42" r="3" fill="#5145cd"/><circle cx="48" cy="42" r="3" fill="#5145cd"/><path d="M33 55h14" stroke="#c9c3ff" stroke-width="3" stroke-linecap="round"/><circle cx="64" cy="63" r="8" fill="#27b783" stroke="#eeecff" stroke-width="2"/></svg>'''


# def append_assistant_message(content, role="assistant"):
#     history = list(st.session_state.get(HISTORY_KEY, []))
#     history.append({"role": role, "content": str(content)})
#     st.session_state[HISTORY_KEY] = history[-40:]


# def reset_assistant():
#     # Called by V1 main UI on changed source. Preserve global history, invalidate staged label.
#     st.session_state[PENDING_KEY] = None


# RENDERED_KEY = "sd_assistant_rendered_this_run"


# def prepare_assistant_navigation(navigation_groups):
#     """Call before sidebar widgets, once per app run."""
#     catalog = build_catalog(navigation_groups)
#     st.session_state[CATALOG_KEY] = catalog
#     st.session_state[RENDERED_KEY] = False
#     return synchronize_navigation(st.session_state, catalog)


# def render_global_assistant(selected_feature):
#     """Non-document pages mount here, before their modules can call st.stop()."""
#     state = st.session_state
#     if state.get(PAGE_KEY) != selected_feature:
#         state[PENDING_KEY] = None
#         state[SUGGEST_KEY] = None
#     state[PAGE_KEY] = selected_feature
#     if selected_feature != MAIN_FEATURE:
#         render_smartdoc_assistant(False, allow_actions=False)


# def render_document_fallback():
#     """Guidance only if the document UI does not yet include the V1 hook."""
#     state = st.session_state
#     if state.get(PAGE_KEY) == MAIN_FEATURE and not state.get(RENDERED_KEY):
#         render_smartdoc_assistant(False, allow_actions=False)


# def _handle(message, has_content, threshold, current_page, allow_actions=True):
#     state = st.session_state
#     append_assistant_message(message, "user")
#     nav = navigation_reply(message, state.get(CATALOG_KEY, {}), current_page)
#     state[SUGGEST_KEY] = None
#     if nav is not None:
#         reply, target = nav
#         append_assistant_message(reply)
#         # Show a real navigation button for a feature guide without automatically navigating.
#         if not target:
#             state[SUGGEST_KEY] = next((name for name in state.get(CATALOG_KEY, {}) if reply.startswith(f"**{name}**\n")), None)
#         if target:
#             state[PENDING_KEY] = None
#             state[NAV_KEY] = target
#         st.rerun()
#     if current_page != MAIN_FEATURE:
#         append_assistant_message("Tôi chưa nhận diện được yêu cầu. Dùng /tools để xem chức năng hoặc /open document để xử lý tài liệu.")
#         st.rerun()
#     if not allow_actions:
#         append_assistant_message("Hãy sử dụng các nút trên trang AI Document Processing. Các lệnh thực thi cần điểm tích hợp Assistant V1 trong UI tài liệu.")
#         st.rerun()
#         return None
#     response, action = route(message, state, bool(has_content), threshold)
#     if response:
#         append_assistant_message(response)
#     if action is not None:
#         return action
#     st.rerun()


# def render_smartdoc_assistant(has_content, threshold=0.70, *, allow_actions=True):
#     """V1-compatible callable. Return business action only to active document page."""
#     state = st.session_state
#     if state.get(RENDERED_KEY):
#         return None
#     state[RENDERED_KEY] = True
#     current_page = state.get(PAGE_KEY, MAIN_FEATURE)
#     state.setdefault(OPEN_KEY, False)
#     state.setdefault(HISTORY_KEY, [])
#     st.markdown(CSS, unsafe_allow_html=True)
#     if not state[OPEN_KEY]:
#         with st.container(key="sd_float_launcher"):
#             if st.button("💬", key="sd_float_open", help="Mở trợ lý SmartDoc"):
#                 state[OPEN_KEY] = True
#                 st.rerun()
#         return None

#     quick = None
#     with st.container(key="sd_float_panel"):
#         with st.container(key="sd_float_header"):
#             left, mid, right = st.columns([1, 5, 1], gap="small")
#             with left:
#                 st.markdown(ICON.replace('width="70" height="70"', 'width="34" height="34"'), unsafe_allow_html=True)
#             with mid:
#                 st.markdown("**Trợ lý SmartDoc**")
#                 st.caption("Hỏi cách dùng các tính năng")
#             with right:
#                 if st.button("×", key="sd_float_close", help="Đóng trợ lý"):
#                     state[OPEN_KEY] = False
#                     st.rerun()
#         with st.container(height=365, border=False, key="sd_float_body"):
#             if not state[HISTORY_KEY]:
#                 with st.container(key="sd_float_intro"):
#                     st.markdown(ICON, unsafe_allow_html=True)
#                     st.markdown("**Mình có thể giúp gì?**")
#                     st.caption("Hỏi mình cách sử dụng SmartDoc hoặc mở nhanh chức năng bạn cần.")
#                 with st.container(key="sd_float_faq"):
#                     st.caption("CÂU HỎI THƯỜNG GẶP")
#                     for i, (label, cmd) in enumerate([
#                         ("Bắt đầu sử dụng SmartDoc", "/tools"),
#                         ("Phân loại tài liệu như thế nào?", "phân loại ở đâu"),
#                         ("Ghép PDF ở đâu?", "ghép pdf ở đâu"),
#                         ("Trích xuất bảng ở đâu?", "trích xuất bảng ở đâu"),
#                         ("Dịch văn bản ở đâu?", "dịch văn bản ở đâu"),
#                     ]):
#                         if st.button(label + "  →", key=f"sd_faq_{i}", use_container_width=True):
#                             quick = cmd
#             else:
#                 for item in state[HISTORY_KEY]:
#                     with st.chat_message(item["role"]):
#                         if item["role"] == "user":
#                             st.text(item["content"])
#                         else:
#                             st.markdown(item["content"])
#                 suggestion = state.get(SUGGEST_KEY)
#                 if suggestion in state.get(CATALOG_KEY, {}) and suggestion != current_page:
#                     if st.button("Mở " + suggestion + "  →", key="sd_float_suggest", use_container_width=True):
#                         quick = "/open " + suggestion
#                 # Route shortcuts are actual buttons; navigation only, never auto-run tools.
#                 a,b = st.columns(2)
#                 if a.button("Chức năng", key="sd_float_tools", use_container_width=True):
#                     quick = "/tools"
#                 if b.button("Mở PhoBERT", key="sd_float_doc", use_container_width=True):
#                     quick = "/open document"
#         with st.container(key="sd_float_composer"):
#             with st.form("sd_float_form", clear_on_submit=True, border=False):
#                 c1,c2 = st.columns([5,1], gap="small")
#                 with c1:
#                     message = st.text_input("Nhập câu hỏi", placeholder="Nhập câu hỏi hoặc /help…", label_visibility="collapsed", max_chars=300)
#                 with c2:
#                     submitted = st.form_submit_button("➤", help="Gửi câu hỏi")
#             x,y = st.columns([3,2])
#             x.caption("Trợ lý local · không gọi API mặc định")
#             if y.button("Chat mới", key="sd_float_clear", use_container_width=True):
#                 state[HISTORY_KEY] = []
#                 state[PENDING_KEY] = None
#                 state[SUGGEST_KEY] = None
#                 st.rerun()
#         request = quick or (message.strip() if submitted else "")
#         if request:
#             return _handle(request, has_content, threshold, current_page, allow_actions)
#     return None


# """Floating native Streamlit assistant. Replaces V1 sidebar without changing its business API."""
# import streamlit as st
# from logic.assistant_logic import route
# from logic.assistant_navigation import (
#     MAIN_FEATURE, NAV_KEY, CATALOG_KEY, PAGE_KEY, build_catalog,
#     synchronize_navigation, navigation_reply, available_faqs,
# )

# HISTORY_KEY = "msd_assistant_messages"
# PENDING_KEY = "msd_assistant_pending"
# OPEN_KEY = "sd_assistant_open"
# SUGGEST_KEY = "sd_assistant_suggested_feature"
# WELCOME = "Xin chào! Tôi là trợ lý SmartDoc. Hỏi tôi cách sử dụng các tính năng hoặc nhập lệnh mở nhanh."

# # Keep floating styles local. The rest of the app uses manage_dark_mode() and
# # the shared Document Studio design system; do not override its global widgets.
# CSS = """
# <style>
# .st-key-sd_float_launcher, .st-key-sd_float_panel {
#     position: fixed !important;
#     right: 24px !important;
#     bottom: 22px !important;
#     z-index: 9999 !important;
#     margin: 0 !important;
# }
# .st-key-sd_float_launcher { width: 56px !important; }
# .st-key-sd_float_launcher button {
#     width: 56px !important; height: 56px !important;
#     min-height: 56px !important; padding: 0 !important;
#     border-radius: 16px !important;
#     background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%) !important;
#     color: #FFFFFF !important; border: 1px solid #2563EB !important;
#     box-shadow: 0 8px 24px rgba(15,23,42,.20) !important;
# }
# .st-key-sd_float_launcher button p { color: #FFFFFF !important; font-size: 21px !important; }
# .st-key-sd_float_panel {
#     --sd-chat-surface: var(--background-color, #FFFFFF);
#     --sd-chat-text: var(--text-color, #0F172A);
#     --sd-chat-muted: #64748B;
#     --sd-chat-line: #E2E8F0;
#     width: min(400px, calc(100vw - 32px)) !important;
#     padding: 14px !important;
#     border: 1px solid var(--sd-chat-line) !important;
#     border-radius: 16px !important;
#     background: var(--sd-chat-surface) !important;
#     color: var(--sd-chat-text) !important;
#     box-shadow: 0 12px 40px rgba(15,23,42,.18) !important;
#     max-height: calc(100dvh - 40px) !important;
#     overflow-y: auto !important;
# }
# .st-key-sd_float_panel [data-testid="stVerticalBlock"] { gap: .5rem; }
# .st-key-sd_float_panel p { font-size: 13px; line-height: 1.5; overflow-wrap: anywhere; }
# .st-key-sd_float_header { border-bottom: 1px solid var(--sd-chat-line); padding-bottom: 10px; }
# .st-key-sd_float_header [data-testid="stHorizontalBlock"] { align-items: center; }
# .st-key-sd_float_header button {
#     background: transparent !important; border: 0 !important;
#     box-shadow: none !important; color: var(--sd-chat-text) !important;
#     min-width: 30px !important; min-height: 30px !important; padding: 0 !important;
# }
# .st-key-sd_float_header button p { font-size: 20px !important; }
# .st-key-sd_float_intro { text-align: center; padding: 18px 8px 12px; }
# .st-key-sd_float_intro p { margin: 4px 0; }
# .st-key-sd_float_body { height: min(410px, calc(100dvh - 235px)) !important; min-height: 80px; }
# .st-key-sd_float_body [data-testid="stChatMessage"] {
#     padding: 9px 10px; border-radius: 10px;
#     border: 1px solid rgba(148,163,184,.24);
# }
# .st-key-sd_float_body [data-testid="stChatMessage"] p { overflow-wrap: anywhere; }
# .st-key-sd_float_faq button {
#     width: 100% !important; justify-content: space-between !important;
#     min-height: 44px !important; padding: 9px 12px !important;
#     text-align: left; font-weight: 600; border-radius: 9px !important;
#     border: 1px solid #CBD5E1 !important;
#     background: var(--sd-chat-surface) !important;
#     color: var(--sd-chat-text) !important; box-shadow: none !important;
# }
# .st-key-sd_float_faq button::after { content: "→"; color: #2563EB; font-size: 17px; flex: 0 0 auto; }
# .st-key-sd_float_faq button:hover { border-color: #2563EB !important; background: #EFF6FF !important; color: #1D4ED8 !important; }
# .st-key-sd_float_faq button:hover p { color: #1D4ED8 !important; }
# .st-key-sd_float_faq button p { text-align: left; font-size: 13px; margin: 0; }
# .st-key-sd_float_faq [data-testid="stVerticalBlock"] { gap: 6px; }
# .st-key-sd_float_composer { border-top: 1px solid var(--sd-chat-line); padding-top: 10px; }
# .st-key-sd_float_composer [data-testid="stForm"] { padding: 0 !important; border: 0 !important; }
# .st-key-sd_float_composer input { border-radius: 8px !important; font-size: 13px; }
# .st-key-sd_float_composer [data-testid="stFormSubmitButton"] button {
#     width: 100% !important; min-width: 0 !important; min-height: 40px !important;
#     border-radius: 8px !important; background: #2563EB !important;
#     border: 1px solid #2563EB !important; color: #FFFFFF !important;
#     padding: 4px !important;
# }
# .st-key-sd_float_composer [data-testid="stFormSubmitButton"] button p { color: #FFFFFF !important; }
# @media (max-width: 640px) {
#     .st-key-sd_float_panel { right: 8px !important; bottom: 8px !important; width: calc(100vw - 16px) !important; max-height: calc(100dvh - 16px) !important; padding: 10px !important; }
#     .st-key-sd_float_launcher { right: 14px !important; bottom: 14px !important; }
#     .st-key-sd_float_header [data-testid="stColumn"], .st-key-sd_float_composer [data-testid="stColumn"] { min-width: 0 !important; }
# }
# </style>
# """

# # Same S branding and navy-to-blue gradient used by the existing auth/sidebar.
# ICON = """<svg width="70" height="70" viewBox="0 0 80 80" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SmartDoc"><defs><linearGradient id="sd-chat-logo-gradient" x1="0%" y1="0%" x2="100%" y2="100%"><stop stop-color="#0F172A"/><stop offset="1" stop-color="#2563EB"/></linearGradient></defs><rect x="4" y="4" width="72" height="72" rx="18" fill="url(#sd-chat-logo-gradient)"/><text x="40" y="53" font-family="Arial,sans-serif" font-size="42" font-weight="800" text-anchor="middle" fill="#FFFFFF">S</text><circle cx="68" cy="68" r="8" fill="#10B981" stroke="#FFFFFF" stroke-width="3"/></svg>"""


# def append_assistant_message(content, role="assistant"):
#     history = list(st.session_state.get(HISTORY_KEY, []))
#     history.append({"role": role, "content": str(content)})
#     st.session_state[HISTORY_KEY] = history[-40:]


# def reset_assistant():
#     # Called by V1 main UI on changed source. Preserve global history, invalidate staged label.
#     st.session_state[PENDING_KEY] = None


# RENDERED_KEY = "sd_assistant_rendered_this_run"


# def prepare_assistant_navigation(navigation_groups):
#     """Call before sidebar widgets, once per app run."""
#     catalog = build_catalog(navigation_groups)
#     st.session_state[CATALOG_KEY] = catalog
#     st.session_state[RENDERED_KEY] = False
#     return synchronize_navigation(st.session_state, catalog)


# def render_global_assistant(selected_feature):
#     """Non-document pages mount here, before their modules can call st.stop()."""
#     state = st.session_state
#     if state.get(PAGE_KEY) != selected_feature:
#         state[PENDING_KEY] = None
#         state[SUGGEST_KEY] = None
#     state[PAGE_KEY] = selected_feature
#     if selected_feature != MAIN_FEATURE:
#         render_smartdoc_assistant(False, allow_actions=False)


# def render_document_fallback():
#     """Guidance only if the document UI does not yet include the V1 hook."""
#     state = st.session_state
#     if state.get(PAGE_KEY) == MAIN_FEATURE and not state.get(RENDERED_KEY):
#         render_smartdoc_assistant(False, allow_actions=False)


# def _handle(message, has_content, threshold, current_page, allow_actions=True):
#     state = st.session_state
#     append_assistant_message(message, "user")
#     nav = navigation_reply(message, state.get(CATALOG_KEY, {}), current_page)
#     state[SUGGEST_KEY] = None
#     if nav is not None:
#         reply, target = nav
#         append_assistant_message(reply)
#         # Show a real navigation button for a feature guide without automatically navigating.
#         if not target:
#             state[SUGGEST_KEY] = next((name for name in state.get(CATALOG_KEY, {}) if reply.startswith(f"**{name}**\n")), None)
#         if target:
#             state[PENDING_KEY] = None
#             state[NAV_KEY] = target
#         st.rerun()
#     if current_page != MAIN_FEATURE:
#         append_assistant_message("Tôi chưa nhận diện được yêu cầu. Dùng /tools để xem chức năng hoặc /open document để xử lý tài liệu.")
#         st.rerun()
#     if not allow_actions:
#         append_assistant_message("Hãy sử dụng các nút trên trang AI Document Processing. Các lệnh thực thi cần điểm tích hợp Assistant V1 trong UI tài liệu.")
#         st.rerun()
#         return None
#     response, action = route(message, state, bool(has_content), threshold)
#     if response:
#         append_assistant_message(response)
#     if action is not None:
#         return action
#     st.rerun()


# def _render_faqs(catalog, show_title=True):
#     """Visible question text is also the actual message; no hidden slash command."""
#     selected = None
#     entries = available_faqs(catalog)
#     if not entries:
#         return None
#     with st.container(key="sd_float_faq"):
#         if show_title:
#             st.markdown('<div style="font-size:11px;font-weight:700;letter-spacing:.05em;color:#64748B;">CÂU HỎI THƯỜNG GẶP</div>', unsafe_allow_html=True)
#         for i, (question, _, _) in enumerate(entries[:4]):
#             if st.button(question, key=f"sd_faq_{i}", use_container_width=True):
#                 selected = question
#         if len(entries) > 4:
#             with st.expander("Xem thêm câu hỏi", expanded=False):
#                 for i, (question, _, _) in enumerate(entries[4:], start=4):
#                     if st.button(question, key=f"sd_faq_{i}", use_container_width=True):
#                         selected = question
#     return selected


# def render_smartdoc_assistant(has_content, threshold=0.70, *, allow_actions=True):
#     """V1-compatible callable. Return business action only to active document page."""
#     state = st.session_state
#     if state.get(RENDERED_KEY):
#         return None
#     state[RENDERED_KEY] = True
#     current_page = state.get(PAGE_KEY, MAIN_FEATURE)
#     state.setdefault(OPEN_KEY, False)
#     state.setdefault(HISTORY_KEY, [])
#     st.markdown(CSS, unsafe_allow_html=True)
#     if not state[OPEN_KEY]:
#         with st.container(key="sd_float_launcher"):
#             if st.button("💬", key="sd_float_open", help="Mở trợ lý SmartDoc"):
#                 state[OPEN_KEY] = True
#                 st.rerun()
#         return None

#     quick = None
#     with st.container(key="sd_float_panel"):
#         with st.container(key="sd_float_header"):
#             left, mid, right = st.columns([1, 5, 1], gap="small")
#             with left:
#                 st.markdown(ICON.replace('width="70" height="70"', 'width="34" height="34"').replace('sd-chat-logo-gradient', 'sd-chat-header-gradient'), unsafe_allow_html=True)
#             with mid:
#                 st.markdown("**Trợ lý SmartDoc**")
#                 st.caption("Document Studio · Hỗ trợ sử dụng")
#             with right:
#                 if st.button("×", key="sd_float_close", help="Đóng trợ lý"):
#                     state[OPEN_KEY] = False
#                     st.rerun()
#         with st.container(height=420, border=False, key="sd_float_body"):
#             if not state[HISTORY_KEY]:
#                 with st.container(key="sd_float_intro"):
#                     st.markdown(ICON, unsafe_allow_html=True)
#                     st.markdown("**Bạn cần hỗ trợ gì?**")
#                     st.caption("Tìm hiểu các tính năng và mở nhanh công cụ xử lý tài liệu.")
#                 quick = _render_faqs(state.get(CATALOG_KEY, {}))
#             else:
#                 for item in state[HISTORY_KEY]:
#                     with st.chat_message(item["role"]):
#                         if item["role"] == "user":
#                             st.text(item["content"])
#                         else:
#                             st.markdown(item["content"])
#                 suggestion = state.get(SUGGEST_KEY)
#                 if suggestion in state.get(CATALOG_KEY, {}) and suggestion != current_page:
#                     if st.button("Mở " + suggestion + "  →", key="sd_float_suggest", use_container_width=True):
#                         quick = "/open " + suggestion
#                 # Route shortcuts are actual buttons; navigation only, never auto-run tools.
#                 a,b = st.columns(2)
#                 if a.button("Chức năng", key="sd_float_tools", use_container_width=True):
#                     quick = "/tools"
#                 if b.button("Mở PhoBERT", key="sd_float_doc", use_container_width=True):
#                     quick = "/open document"
#                 with st.expander("Câu hỏi thường gặp", expanded=False):
#                     faq_choice = _render_faqs(state.get(CATALOG_KEY, {}), show_title=False)
#                     if faq_choice:
#                         quick = faq_choice
#         with st.container(key="sd_float_composer"):
#             with st.form("sd_float_form", clear_on_submit=True, border=False):
#                 c1,c2 = st.columns([5,1], gap="small")
#                 with c1:
#                     message = st.text_input("Nhập câu hỏi", placeholder="Nhập câu hỏi hoặc /help…", label_visibility="collapsed", max_chars=300)
#                 with c2:
#                     submitted = st.form_submit_button("➤", help="Gửi câu hỏi", type="primary")
#             x,y = st.columns([3,2])
#             x.caption("Trợ lý local · không gọi API mặc định")
#             if y.button("Chat mới", key="sd_float_clear", use_container_width=True):
#                 state[HISTORY_KEY] = []
#                 state[PENDING_KEY] = None
#                 state[SUGGEST_KEY] = None
#                 st.rerun()
#         request = quick or (message.strip() if submitted else "")
#         if request:
#             return _handle(request, has_content, threshold, current_page, allow_actions)
#     return None
"""Floating native Streamlit assistant. Replaces V1 sidebar without changing its business API."""
import streamlit as st
from logic.assistant_logic import route
from logic.assistant_navigation import (
    MAIN_FEATURE, NAV_KEY, CATALOG_KEY, PAGE_KEY, build_catalog,
    synchronize_navigation, navigation_reply, available_faqs,
)

HISTORY_KEY = "msd_assistant_messages"
PENDING_KEY = "msd_assistant_pending"
OPEN_KEY = "sd_assistant_open"
SUGGEST_KEY = "sd_assistant_suggested_feature"
FAQ_MORE_KEY = "sd_assistant_faq_more"
FAQ_VISIBLE_KEY = "sd_assistant_faq_visible"
WELCOME = "Xin chào! Tôi là trợ lý SmartDoc. Hỏi tôi cách sử dụng các tính năng hoặc nhập lệnh mở nhanh."

# Keep floating styles local. The rest of the app uses manage_dark_mode() and
# the shared Document Studio design system; do not override its global widgets.
CSS = """
<style>
/* Local isolation: Document Studio's global card rules must not style every
   nested Streamlit block in the floating assistant. */
.st-key-sd_float_launcher, .st-key-sd_float_panel {
    position: fixed !important; right: 24px !important; bottom: 22px !important;
    z-index: 9999 !important; margin: 0 !important; box-sizing: border-box !important;
}
.st-key-sd_float_launcher { width: 56px !important; }
.st-key-sd_float_launcher button {
    width: 56px !important; min-height: 56px !important; padding: 0 !important;
    border-radius: 16px !important;
    background: linear-gradient(135deg,#0F172A,#2563EB) !important;
    border: 0 !important; color: #fff !important;
    box-shadow: 0 8px 24px rgba(15,23,42,.20) !important;
}
.st-key-sd_float_launcher button p { color: #fff !important; font-size: 21px !important; }
.st-key-sd_float_panel.st-key-sd_float_panel {
    --sd-chat-surface: #FFFFFF;
    --sd-chat-text: #0F172A;
    --sd-chat-muted: #64748B;
    --sd-chat-line: #E2E8F0;
    --sd-chat-soft: #F8FAFC;
    width: min(400px, calc(100vw - 32px)) !important;
    max-height: calc(100dvh - 36px) !important;
    padding: 0 !important;
    gap: 0 !important;
    border: 1px solid var(--sd-chat-line) !important;
    border-radius: 18px !important;
    background: var(--sd-chat-surface) !important;
    color: var(--sd-chat-text) !important;
    box-shadow: 0 12px 36px rgba(15,23,42,.16) !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
}
/* Only reset layout wrappers, not native input controls or chat messages. */
.st-key-sd_float_panel.st-key-sd_float_panel :is(
    [data-testid="stVerticalBlock"], [data-testid="stVerticalBlockBorderWrapper"],
    [data-testid="stHorizontalBlock"], [data-testid="stColumn"],
    [data-testid="stElementContainer"], [data-testid="stLayoutWrapper"],
    [data-testid="stMarkdown"],
    [data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"],
    [data-testid="stButton"], [data-testid="stTextInput"], [data-testid="stForm"],
    [data-testid="stFormSubmitButton"], [data-testid="stExpander"]
) {
    background: transparent !important; box-shadow: none !important;
    border: 0 !important; border-radius: 0 !important;
    padding: 0 !important; margin: 0 !important;
    min-width: 0 !important; box-sizing: border-box !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stVerticalBlock"] { gap: 8px !important; }
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stHorizontalBlock"] { gap: 8px !important; }
.st-key-sd_float_panel.st-key-sd_float_panel p {
    font-size: 13px !important; line-height: 1.45 !important;
    overflow-wrap: anywhere; margin: 0 !important;
    color: var(--sd-chat-text) !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stCaptionContainer"] p {
    color: var(--sd-chat-muted) !important; font-size: 11px !important;
}
/* Header is one flat strip with a single divider. */
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_header {
    padding: 14px 15px !important;
    border-bottom: 1px solid var(--sd-chat-line) !important;
    flex-shrink: 0 !important;
}
.st-key-sd_float_header [data-testid="stHorizontalBlock"],
.st-key-sd_float_composer [data-testid="stHorizontalBlock"] {
    align-items: center !important; flex-wrap: nowrap !important;
}
.st-key-sd_float_header .sd-chat-brand {display:flex;align-items:center;gap:10px;min-width:0;}
.st-key-sd_float_header .sd-chat-brand svg {flex-shrink:0;display:block;}
.st-key-sd_float_header .sd-chat-brand-title {font-size:14px;font-weight:700;line-height:1.3;color:#0F172A;}
.st-key-sd_float_header .sd-chat-brand-subtitle {font-size:11px;line-height:1.4;color:#64748B;margin-top:3px;}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_header button {
    width: 100% !important; min-width: 32px !important; min-height: 32px !important;
    padding: 0 !important; background: transparent !important; border: 0 !important;
    box-shadow: none !important; border-radius: 8px !important;
}
.st-key-sd_float_panel .st-key-sd_float_header button p {font-size:22px !important;color:#64748B !important;}
.st-key-sd_float_panel .st-key-sd_float_header button:hover {background:#F1F5F9 !important;}
/* The middle is the primary scrolling region. */
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_body {
    height: clamp(150px, calc(100dvh - 185px), 410px) !important;
    max-height: clamp(150px, calc(100dvh - 185px), 410px) !important;
    min-height: 0 !important;
    overflow-y: auto !important; overflow-x: hidden !important;
    padding: 14px 15px 12px !important;
    scrollbar-width: thin; scrollbar-color: #CBD5E1 transparent;
}
.st-key-sd_float_intro .sd-chat-welcome {
    text-align:center; padding:8px 4px 14px;
}
.st-key-sd_float_intro .sd-chat-welcome svg {display:block;margin:0 auto 10px;}
.st-key-sd_float_intro .sd-chat-welcome-title {font-size:17px;font-weight:700;line-height:1.4;color:#0F172A;}
.st-key-sd_float_intro .sd-chat-welcome-subtitle {font-size:13px;line-height:1.55;color:#64748B;margin:5px auto 0;max-width:275px;}
.st-key-sd_float_faq .sd-chat-faq-title {
    font-size:11px;font-weight:700;letter-spacing:.045em;
    color:#64748B;line-height:1.5;margin:2px 0 4px;
}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_faq button {
    width: 100% !important; justify-content: space-between !important;
    min-height: 43px !important; padding: 9px 12px !important;
    text-align: left !important; border-radius: 9px !important;
    border: 1px solid #E2E8F0 !important;
    background: #FFFFFF !important; color: #0F172A !important;
    box-shadow: none !important;
}
.st-key-sd_float_faq button::after { content: "→"; color: #2563EB; font-size: 17px; flex: 0 0 auto; margin-left:8px; }
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_faq button:hover {
    border-color: #93C5FD !important; background: #EFF6FF !important;
}
.st-key-sd_float_faq .st-key-sd_float_faq_toggle button::after { content: "↕"; }
.st-key-sd_float_faq button p {text-align:left !important;font-weight:500 !important;white-space:normal !important;}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stExpander"] details {
    border:0 !important;box-shadow:none !important;background:transparent !important;border-radius:0 !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stExpander"] summary {
    border:0 !important;box-shadow:none !important;background:transparent !important;
    padding:8px 0 !important; min-height:32px !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stExpanderDetails"] {padding:0 !important;}
.st-key-sd_float_panel.st-key-sd_float_panel [data-testid="stChatMessage"] {
    padding: 9px 10px !important; border-radius: 10px !important;
    background:#F8FAFC !important;border:1px solid #E2E8F0 !important;
    box-shadow:none !important;
}
.st-key-sd_float_panel [data-testid="stChatMessage"] pre {white-space:pre-wrap !important;overflow-wrap:anywhere;}
/* Footer: one input border, square send button, and optional small reset. */
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer {
    border-top: 1px solid var(--sd-chat-line) !important;
    padding: 12px 15px 10px !important;
    flex-shrink:0 !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer [data-baseweb="input"] {
    background:#F8FAFC !important;border:1px solid #CBD5E1 !important;
    box-shadow:none !important;border-radius:10px !important;min-height:42px !important;
}
.st-key-sd_float_panel .st-key-sd_float_composer [data-baseweb="input"]:focus-within {border-color:#2563EB !important;}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer [data-baseweb="input"] > div {
    border:0 !important;box-shadow:none !important;background:transparent !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer input {
    background:transparent !important;border:0 !important;box-shadow:none !important;
    padding:10px 12px !important;font-size:13px !important;color:#0F172A !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer [data-testid="stFormSubmitButton"] button {
    width:100% !important; min-width:42px !important; height:42px !important;
    min-height:42px !important; padding:0 !important; border-radius:10px !important;
    background:#2563EB !important;color:#fff !important;border:0 !important;box-shadow:none !important;
}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_composer [data-testid="stFormSubmitButton"] button p {color:#fff !important;font-size:19px !important;}
.st-key-sd_float_panel.st-key-sd_float_panel .st-key-sd_float_clear button {
    border:0 !important;background:transparent !important;box-shadow:none !important;
    min-height:26px !important;padding:2px 4px !important;white-space:nowrap !important;
}
.st-key-sd_float_panel .st-key-sd_float_clear button p {font-size:11px !important;color:#2563EB !important;}
@media (max-width:640px) {
    .st-key-sd_float_panel.st-key-sd_float_panel {right:8px !important;bottom:8px !important;width:calc(100vw - 16px) !important;max-height:calc(100dvh - 16px) !important;}
    .st-key-sd_float_launcher {right:14px !important;bottom:14px !important;}
}
</style>
"""

# Same S branding and navy-to-blue gradient used by the existing auth/sidebar.
ICON = """<svg width="70" height="70" viewBox="0 0 80 80" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SmartDoc"><defs><linearGradient id="sd-chat-logo-gradient" x1="0%" y1="0%" x2="100%" y2="100%"><stop stop-color="#0F172A"/><stop offset="1" stop-color="#2563EB"/></linearGradient></defs><rect x="4" y="4" width="72" height="72" rx="18" fill="url(#sd-chat-logo-gradient)"/><text x="40" y="53" font-family="Arial,sans-serif" font-size="42" font-weight="800" text-anchor="middle" fill="#FFFFFF">S</text><circle cx="68" cy="68" r="8" fill="#10B981" stroke="#FFFFFF" stroke-width="3"/></svg>"""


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


def _render_faqs(catalog, show_title=True):
    """Visible question text is also the actual message; no hidden slash command."""
    selected = None
    entries = available_faqs(catalog)
    if not entries:
        return None
    with st.container(key="sd_float_faq"):
        if show_title:
            st.markdown('<div class="sd-chat-faq-title">CÂU HỎI THƯỜNG GẶP</div>', unsafe_allow_html=True)
        for i, (question, _, _) in enumerate(entries[:4]):
            if st.button(question, key=f"sd_faq_{i}", use_container_width=True):
                selected = question
        if len(entries) > 4:
            state = st.session_state
            expanded = bool(state.get(FAQ_MORE_KEY, False))
            with st.container(key="sd_float_faq_toggle"):
                if st.button(
                    "Thu gọn câu hỏi" if expanded else "Xem thêm câu hỏi",
                    key="sd_faq_more_toggle", use_container_width=True,
                ):
                    state[FAQ_MORE_KEY] = not expanded
                    st.rerun()
            if expanded:
                for i, (question, _, _) in enumerate(entries[4:], start=4):
                    if st.button(question, key=f"sd_faq_{i}", use_container_width=True):
                        selected = question
    return selected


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
            left, right = st.columns([8, 1], gap="small")
            with left:
                header_icon = ICON.replace('width="70" height="70"', 'width="38" height="38"').replace('sd-chat-logo-gradient', 'sd-chat-header-gradient')
                st.markdown(
                    f'<div class="sd-chat-brand">{header_icon}<div>'
                    '<div class="sd-chat-brand-title">Trợ lý SmartDoc</div>'
                    '<div class="sd-chat-brand-subtitle">Document Studio · Hỗ trợ sử dụng</div>'
                    '</div></div>', unsafe_allow_html=True,
                )
            with right:
                if st.button("×", key="sd_float_close", help="Đóng trợ lý"):
                    state[OPEN_KEY] = False
                    st.rerun()
        with st.container(height=420, border=False, key="sd_float_body"):
            if not state[HISTORY_KEY]:
                with st.container(key="sd_float_intro"):
                    st.markdown(
                        f'<div class="sd-chat-welcome">{ICON}'
                        '<div class="sd-chat-welcome-title">Bạn cần hỗ trợ gì?</div>'
                        '<div class="sd-chat-welcome-subtitle">Tìm hiểu các tính năng và mở nhanh công cụ xử lý tài liệu.</div>'
                        '</div>', unsafe_allow_html=True,
                    )
                quick = _render_faqs(state.get(CATALOG_KEY, {}))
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
                show_faq = bool(state.get(FAQ_VISIBLE_KEY, False))
                if st.button(
                    "Ẩn câu hỏi thường gặp" if show_faq else "Câu hỏi thường gặp",
                    key="sd_float_faq_visible_toggle", use_container_width=True,
                ):
                    state[FAQ_VISIBLE_KEY] = not show_faq
                    st.rerun()
                if show_faq:
                    faq_choice = _render_faqs(state.get(CATALOG_KEY, {}), show_title=False)
                    if faq_choice:
                        quick = faq_choice
        with st.container(key="sd_float_composer"):
            with st.form("sd_float_form", clear_on_submit=True, border=False):
                c1,c2 = st.columns([5, 1], gap="small")
                with c1:
                    message = st.text_input("Nhập câu hỏi", placeholder="Nhập câu hỏi hoặc /help…", label_visibility="collapsed", max_chars=300)
                with c2:
                    submitted = st.form_submit_button("➤", help="Gửi câu hỏi", type="primary", use_container_width=True)
            if state[HISTORY_KEY]:
                x, y = st.columns([3, 1], gap="small")
                x.caption("Trợ lý local · Không gọi API mặc định")
                with y:
                    with st.container(key="sd_float_clear"):
                        if st.button("Chat mới", key="sd_float_clear_btn", use_container_width=True):
                            state[HISTORY_KEY] = []
                            state[PENDING_KEY] = None
                            state[SUGGEST_KEY] = None
                            state[FAQ_MORE_KEY] = False
                            state[FAQ_VISIBLE_KEY] = False
                            st.rerun()
            else:
                st.caption("Trợ lý local · Không gọi API mặc định")
        request = quick or (message.strip() if submitted else "")
        if request:
            return _handle(request, has_content, threshold, current_page, allow_actions)
    return None
