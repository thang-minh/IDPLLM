
# ui_utils/fun_meme.py

import streamlit as st


# ==================================================
# PROFESSIONAL PROCESSING FEEDBACK
# SmartDoc - Enterprise Document Processing
# ==================================================

STATUS_TITLES = {
    "success": "Xử lý thành công",
    "warning": "Cần xác minh",
    "error": "Xử lý thất bại",
    "info": "Thông tin hệ thống",
}

STATUS_MESSAGES = {
    "success": "Quá trình xử lý đã hoàn tất.",
    "warning": "Vui lòng kiểm tra lại kết quả trước khi tiếp tục.",
    "error": "Không thể hoàn tất quá trình xử lý. Vui lòng thử lại.",
    "info": "Thông tin về quá trình xử lý tài liệu.",
}


def render_processing_feedback(
    title=None,
    message=None,
    status="success",
    metrics=None
):
    """
    Hiển thị thông báo xử lý chuyên nghiệp.

    status: success, warning, error, info
    metrics: Dictionary chứa các chỉ số xử lý.
    """

    renderers = {
        "success": st.success,
        "warning": st.warning,
        "error": st.error,
        "info": st.info,
    }

    if status not in renderers:
        raise ValueError("Trạng thái xử lý không hợp lệ.")

    title = title or STATUS_TITLES[status]
    message = message or STATUS_MESSAGES[status]

    renderers[status](f"**{title}**\n\n{message}")

    if metrics:
        with st.container(border=True):
            st.markdown("**Thông tin xử lý**")

            items = list(metrics.items())

            for start in range(0, len(items), 3):
                group = items[start:start + 3]
                columns = st.columns(len(group))

                for col, (label, value) in zip(columns, group):
                    col.metric(
                        label=str(label),
                        value=str(value)
                    )


def render_success(title=None, message=None, metrics=None):
    render_processing_feedback(
        title=title,
        message=message,
        status="success",
        metrics=metrics
    )


def render_warning(title=None, message=None, metrics=None):
    render_processing_feedback(
        title=title,
        message=message,
        status="warning",
        metrics=metrics
    )


def render_error(title=None, message=None):
    render_processing_feedback(
        title=title,
        message=message,
        status="error"
    )


def render_info(title=None, message=None):
    render_processing_feedback(
        title=title,
        message=message,
        status="info"
    )


# ==================================================
# BACKWARD COMPATIBILITY
# Giữ tương thích với các module cũ
# ==================================================

def get_random_meme_path():
    return None


def get_meme_message():
    return STATUS_MESSAGES["success"]


def display_random_meme(width=350):
    """
    Hàm tương thích với source code cũ.
    Không còn hiển thị ảnh meme.
    Tham số width được giữ lại để tránh lỗi lời gọi cũ.
    """
    render_success()
