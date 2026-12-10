"""Feedback page for SmartDoc, synced to local SQLite + Supabase user_feedbacks."""
from datetime import datetime, timedelta, timezone
from html import escape
import logging
import sqlite3

import streamlit as st
from ui_utils.ui_components import render_page_header

from logic.feedback_logic import (
    FEEDBACK_TYPES,
    MIN_CHARS,
    MAX_CHARS,
    MAX_IMAGES,
    MAX_IMAGE_BYTES,
    save_feedback,
    validate_attachment,
)
from logic.supabase_service import fetch_my_feedbacks, submit_user_feedback_to_supabase

LOGGER = logging.getLogger(__name__)

_STATUS_BADGE = {
    "new": ("Chờ xử lý", "badge-soft-warning"),
    "in_progress": ("Đang xem xét", "badge-soft-info"),
    "replied": ("Đã phản hồi", "badge-soft-success"),
    "resolved": ("Đã giải quyết", "badge-soft-success"),
}


def _fmt_vn_time(iso_str: str) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)[:16]


def show_feedback_ui():
    state = st.session_state
    state.setdefault("sd_feedback_revision", 0)
    revision = state["sd_feedback_revision"]

    user = state.get("auth_user") or {}
    profile = state.get("auth_profile") or {}
    access_token = state.get("auth_access_token") or ""
    user_id = user.get("id") or profile.get("id") or ""
    user_email = profile.get("email") or user.get("email") or ""
    user_name = profile.get("full_name") or (user_email.split("@")[0] if user_email else "Người dùng")

    render_page_header(
        title="Gửi phản hồi cho SmartDoc",
        description="Báo cáo lỗi, đóng góp ý tưởng hoặc gửi ảnh minh họa. Phản hồi từ quản trị viên sẽ được gửi trực tiếp về email của bạn.",
        breadcrumb="Hệ thống / Feedback",
        badges=[
            {"text": "User Feedback", "type": "info"},
            {"text": "Supabase Sync", "type": "success"},
        ],
        icon="message",
    )

    with st.container(key="sd_feedback_page"):
        receipt = state.pop("sd_feedback_receipt", None)
        if receipt:
            st.success(f"Cảm ơn bạn! Phản hồi đã được lưu thành công. Mã phản hồi: `{receipt}`")

        with st.container(border=True, key="sd_feedback_card"):
            st.markdown(
                '<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px;">'
                '<span style="font-weight:700; font-size:14.5px; color:#0F172A;">Thông tin phản hồi</span>'
                f'<span class="badge-soft-neutral">Người gửi: {escape(user_name)} ({escape(user_email or "Chưa có email")})</span>'
                '</div>',
                unsafe_allow_html=True,
            )

            feedback_type = st.radio(
                "Loại phản hồi",
                FEEDBACK_TYPES,
                horizontal=True,
                key=f"sd_feedback_type_{revision}",
            )
            content = st.text_area(
                "Nội dung",
                placeholder="Mô tả chi tiết lỗi bạn gặp hoặc tính năng bạn muốn góp ý...",
                height=170,
                max_chars=MAX_CHARS,
                key=f"sd_feedback_content_{revision}",
            )
            st.caption(
                f"{len(content)}/{MAX_CHARS} ký tự · Cần ít nhất {MIN_CHARS} ký tự. "
                "Hãy mô tả màn hình, thao tác và kết quả mong đợi."
            )
            st.divider()
            st.markdown(
                '<div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">'
                '<span style="font-weight:700; font-size:14px; color:#0F172A;">Ảnh đính kèm (tùy chọn)</span>'
                '<span class="badge-soft-neutral">PNG · JPG · WEBP</span></div>',
                unsafe_allow_html=True,
            )
            uploads = (
                st.file_uploader(
                    "Thêm ảnh",
                    type=["png", "jpg", "jpeg", "webp"],
                    accept_multiple_files=True,
                    key=f"sd_feedback_upload_{revision}",
                    help="Tối đa 2 ảnh, 5 MB mỗi ảnh. PNG, JPG, WEBP.",
                )
                or []
            )
            st.caption(f"{len(uploads)}/{MAX_IMAGES} ảnh · Tối đa 5 MB/ảnh")
            st.caption(
                "Không gửi mật khẩu, API key hoặc tài liệu bảo mật chưa được phép chia sẻ. "
                "Phản hồi từ Admin sẽ được gửi về email tài khoản của bạn."
            )

            error = None
            attachments = []
            validated_for_supabase = []
            if len(uploads) > MAX_IMAGES:
                error = "Vui lòng bỏ bớt ảnh: chỉ được đính kèm tối đa 2 ảnh."
            else:
                for uploaded in uploads:
                    if uploaded.size > MAX_IMAGE_BYTES:
                        error = f"Ảnh {uploaded.name} vượt quá 5 MB."
                        break
                    try:
                        data = uploaded.getvalue()
                        clean_name, mime_type, raw_bytes = validate_attachment(uploaded.name, data)
                        attachments.append((uploaded.name, data))
                        validated_for_supabase.append((clean_name, mime_type, raw_bytes))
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
            if st.button(
                "Gửi phản hồi",
                key=f"sd_feedback_submit_{revision}",
                type="primary",
                use_container_width=True,
                disabled=not ready,
            ):
                try:
                    local_id = save_feedback(feedback_type, content, attachments)
                except ValueError as exc:
                    st.error(str(exc))
                except (sqlite3.Error, OSError):
                    LOGGER.exception("Local feedback persistence failed")
                    st.error("Không thể lưu phản hồi cục bộ. Vui lòng thử lại.")
                else:
                    sb_ok, sb_msg, sb_id = True, "", None
                    if user_id:
                        sb_ok, sb_msg, sb_id = submit_user_feedback_to_supabase(
                            user_id=user_id,
                            access_token=access_token,
                            user_name=user_name,
                            user_email=user_email,
                            feedback_type=feedback_type,
                            content=content,
                            attachments=validated_for_supabase,
                            local_feedback_id=local_id,
                        )
                    if user_id and not sb_ok:
                        st.warning(f"Đã lưu cục bộ nhưng đồng bộ Supabase gặp lỗi: {sb_msg}")
                    else:
                        state["sd_feedback_revision"] = revision + 1
                        state["sd_feedback_receipt"] = sb_id or local_id
                        st.rerun()

        # Hiển thị lịch sử feedback đã gửi & phản hồi từ Admin (nếu có)
        if user_id and access_token:
            my_items = fetch_my_feedbacks(user_id=user_id, access_token=access_token, limit=15)
            if my_items:
                st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
                st.markdown("#### Lịch sử phản hồi của bạn")
                for item in my_items:
                    st_label, st_cls = _STATUS_BADGE.get(item.get("status", "new"), ("Chờ xử lý", "badge-soft-neutral"))
                    created_str = _fmt_vn_time(item.get("created_at", ""))
                    with st.container(border=True):
                        st.markdown(
                            '<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:6px;">'
                            f'<span class="badge-soft-indigo">{escape(item.get("feedback_type", "Góp ý"))}</span>'
                            '<div style="display:flex; align-items:center; gap:8px;">'
                            f'<span class="{st_cls}">{st_label}</span>'
                            f'<span style="font-size:12px; color:#64748B;">{created_str}</span>'
                            '</div></div>',
                            unsafe_allow_html=True,
                        )
                        st.markdown(escape(item.get("content", "")))
                        if item.get("admin_reply"):
                            replied_str = _fmt_vn_time(item.get("replied_at", ""))
                            email_note = " · Đã gửi qua email" if item.get("email_sent") else ""
                            st.markdown(
                                '<div style="margin-top:10px; padding:10px 14px; background:#EFF6FF; border:1px solid #BFDBFE; border-radius:8px;">'
                                f'<div style="font-size:12px; font-weight:700; color:#1D4ED8; margin-bottom:4px;">Phản hồi từ Quản trị viên ({replied_str}{email_note})</div>'
                                f'<div style="font-size:13.5px; color:#0F172A; white-space:pre-wrap;">{escape(item.get("admin_reply", ""))}</div>'
                                '</div>',
                                unsafe_allow_html=True,
                            )
