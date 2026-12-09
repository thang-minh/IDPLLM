# """Feedback page for SmartDoc, with native Streamlit widgets."""
# import logging
# import sqlite3

# import streamlit as st

# from logic.feedback_logic import (
#     FEEDBACK_TYPES, MIN_CHARS, MAX_CHARS, MAX_IMAGES, MAX_IMAGE_BYTES,
#     save_feedback, validate_attachment,
# )

# LOGGER = logging.getLogger(__name__)

# CSS = '''
# <style>
# .st-key-sd_feedback_page {max-width: 1080px; margin: 0 auto;}
# .st-key-sd_feedback_card {padding: 22px 24px; border-radius: 18px !important;}
# .st-key-sd_feedback_page [data-testid="stRadio"] [role="radiogroup"] {gap: 8px; flex-wrap: wrap;}
# .st-key-sd_feedback_page [data-testid="stRadio"] [role="radiogroup"] label {
#     padding: 7px 14px; border: 1px solid rgba(125,135,155,.35); border-radius: 999px; margin: 0;
# }
# .st-key-sd_feedback_page [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
#     background: rgba(79,70,229,.1); border-color: #6366f1;
# }
# .st-key-sd_feedback_page [data-testid="stTextArea"] textarea {border-radius: 12px;}
# .st-key-sd_feedback_page [data-testid="stFileUploaderDropzone"] {border: 1px dashed #a5a5b9; border-radius: 14px; padding: 22px;}
# @media (max-width: 640px) {.st-key-sd_feedback_card {padding: 12px;}}
# </style>
# '''


# def show_feedback_ui():
#     state = st.session_state
#     state.setdefault('sd_feedback_revision', 0)
#     revision = state['sd_feedback_revision']
#     st.markdown(CSS, unsafe_allow_html=True)
#     with st.container(key='sd_feedback_page'):
#         st.caption('SYSTEM / PHẢN HỒI')
#         st.markdown('''<h1 style="margin:0;letter-spacing:-0.035em;font-weight:800;">Gửi phản hồi <span style="color:#6366f1">cho SmartDoc</span></h1>''', unsafe_allow_html=True)
#         st.write('Gặp lỗi hoặc có ý tưởng giúp SmartDoc tốt hơn? Hãy cho chúng tôi biết.')
#         receipt = state.pop('sd_feedback_receipt', None)
#         if receipt:
#             st.success('Cảm ơn bạn! Phản hồi đã được lưu thành công. Mã phản hồi: ' + receipt)
#         with st.container(border=True, key='sd_feedback_card'):
#             feedback_type = st.radio('Loại phản hồi', FEEDBACK_TYPES, horizontal=True, key=f'sd_feedback_type_{revision}')
#             content = st.text_area('Nội dung', placeholder='Mô tả lỗi hoặc góp ý của bạn...', height=180, max_chars=MAX_CHARS, key=f'sd_feedback_content_{revision}')
#             st.caption(f'{len(content)}/{MAX_CHARS} ký tự · Cần ít nhất {MIN_CHARS} ký tự. Hãy mô tả màn hình, thao tác và kết quả mong đợi.')
#             st.markdown('**Ảnh đính kèm (tùy chọn)**')
#             uploads = st.file_uploader('Thêm ảnh', type=['png','jpg','jpeg','webp'], accept_multiple_files=True, key=f'sd_feedback_upload_{revision}', help='Tối đa 2 ảnh, 5 MB mỗi ảnh. PNG, JPG, WEBP.') or []
#             st.caption(f'{len(uploads)}/{MAX_IMAGES} ảnh · Tối đa 5 MB/ảnh')
#             st.caption('Không gửi mật khẩu, API key, thông tin cá nhân hoặc tài liệu doanh nghiệp chưa được phép chia sẻ. Phản hồi và ảnh được lưu trên máy chủ SmartDoc.')
#             error = None
#             attachments = []
#             if len(uploads) > MAX_IMAGES:
#                 error = 'Vui lòng bỏ bớt ảnh: chỉ được đính kèm tối đa 2 ảnh.'
#             else:
#                 for uploaded in uploads:
#                     if uploaded.size > MAX_IMAGE_BYTES:
#                         error = f'Ảnh {uploaded.name} vượt quá 5 MB.'
#                         break
#                     try:
#                         data = uploaded.getvalue()
#                         validate_attachment(uploaded.name, data)
#                         attachments.append((uploaded.name, data))
#                     except ValueError as exc:
#                         error = str(exc)
#                         break
#             if error:
#                 st.warning(error)
#             elif attachments:
#                 cols = st.columns(MAX_IMAGES)
#                 for col, (name, data) in zip(cols, attachments):
#                     with col:
#                         st.image(data, caption=name, use_container_width=True)
#             ready = MIN_CHARS <= len(content.strip()) <= MAX_CHARS and not error
#             if st.button('Gửi phản hồi', key=f'sd_feedback_submit_{revision}', type='primary', use_container_width=True, disabled=not ready):
#                 try:
#                     feedback_id = save_feedback(feedback_type, content, attachments)
#                 except ValueError as exc:
#                     st.error(str(exc))
#                 except (sqlite3.Error, OSError):
#                     LOGGER.exception('Feedback persistence failed')
#                     st.error('Không thể lưu phản hồi. Vui lòng thử lại hoặc liên hệ người quản trị.')
#                 else:
#                     # New widget keys clear the draft and upload only after a committed write.
#                     state['sd_feedback_revision'] = revision + 1
#                     state['sd_feedback_receipt'] = feedback_id
#                     st.rerun()
"""Feedback page for SmartDoc, with native Streamlit widgets."""
import logging
import sqlite3

import streamlit as st
from ui_utils.ui_components import render_page_header

from logic.feedback_logic import (
    FEEDBACK_TYPES, MIN_CHARS, MAX_CHARS, MAX_IMAGES, MAX_IMAGE_BYTES,
    save_feedback, validate_attachment,
)

LOGGER = logging.getLogger(__name__)

def show_feedback_ui():
    state = st.session_state
    state.setdefault('sd_feedback_revision', 0)
    revision = state['sd_feedback_revision']
    render_page_header(
        title="Gửi phản hồi cho SmartDoc",
        description="Báo cáo lỗi, đóng góp ý tưởng hoặc gửi ảnh minh họa để cải thiện hệ thống xử lý tài liệu.",
        breadcrumb="Hệ thống / Feedback",
        badges=[
            {"text": "User Feedback", "type": "info"},
            {"text": "Local Storage", "type": "neutral"},
        ],
        icon="message",
    )
    with st.container(key='sd_feedback_page'):
        receipt = state.pop('sd_feedback_receipt', None)
        if receipt:
            st.success('Cảm ơn bạn! Phản hồi đã được lưu thành công. Mã phản hồi: ' + receipt)
        with st.container(border=True, key='sd_feedback_card'):
            st.markdown(
                '<div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px;">'
                '<span style="font-weight:700; font-size:14px; color:#0F172A;">Thông tin phản hồi</span>'
                '<span class="badge-soft-neutral">Feedback Form</span></div>',
                unsafe_allow_html=True,
            )
            feedback_type = st.radio('Loại phản hồi', FEEDBACK_TYPES, horizontal=True, key=f'sd_feedback_type_{revision}')
            content = st.text_area('Nội dung', placeholder='Mô tả lỗi hoặc góp ý của bạn...', height=180, max_chars=MAX_CHARS, key=f'sd_feedback_content_{revision}')
            st.caption(f'{len(content)}/{MAX_CHARS} ký tự · Cần ít nhất {MIN_CHARS} ký tự. Hãy mô tả màn hình, thao tác và kết quả mong đợi.')
            st.divider()
            st.markdown(
                '<div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">'
                '<span style="font-weight:700; font-size:14px; color:#0F172A;">Ảnh đính kèm (tùy chọn)</span>'
                '<span class="badge-soft-neutral">PNG · JPG · WEBP</span></div>',
                unsafe_allow_html=True,
            )
            uploads = st.file_uploader('Thêm ảnh', type=['png','jpg','jpeg','webp'], accept_multiple_files=True, key=f'sd_feedback_upload_{revision}', help='Tối đa 2 ảnh, 5 MB mỗi ảnh. PNG, JPG, WEBP.') or []
            st.caption(f'{len(uploads)}/{MAX_IMAGES} ảnh · Tối đa 5 MB/ảnh')
            st.caption('Không gửi mật khẩu, API key, thông tin cá nhân hoặc tài liệu doanh nghiệp chưa được phép chia sẻ. Phản hồi và ảnh được lưu trên máy chủ SmartDoc.')
            error = None
            attachments = []
            if len(uploads) > MAX_IMAGES:
                error = 'Vui lòng bỏ bớt ảnh: chỉ được đính kèm tối đa 2 ảnh.'
            else:
                for uploaded in uploads:
                    if uploaded.size > MAX_IMAGE_BYTES:
                        error = f'Ảnh {uploaded.name} vượt quá 5 MB.'
                        break
                    try:
                        data = uploaded.getvalue()
                        validate_attachment(uploaded.name, data)
                        attachments.append((uploaded.name, data))
                    except ValueError as exc:
                        error = str(exc)
                        break
            if error:
                st.warning(error)
            elif attachments:
                cols = st.columns(MAX_IMAGES)
                for col, (name, data) in zip(cols, attachments):
                    with col:
                        st.image(data, caption=name, use_container_width=True)
            ready = MIN_CHARS <= len(content.strip()) <= MAX_CHARS and not error
            if st.button('Gửi phản hồi', key=f'sd_feedback_submit_{revision}', type='primary', use_container_width=True, disabled=not ready):
                try:
                    feedback_id = save_feedback(feedback_type, content, attachments)
                except ValueError as exc:
                    st.error(str(exc))
                except (sqlite3.Error, OSError):
                    LOGGER.exception('Feedback persistence failed')
                    st.error('Không thể lưu phản hồi. Vui lòng thử lại hoặc liên hệ người quản trị.')
                else:
                    # New widget keys clear the draft and upload only after a committed write.
                    state['sd_feedback_revision'] = revision + 1
                    state['sd_feedback_receipt'] = feedback_id
                    st.rerun()
