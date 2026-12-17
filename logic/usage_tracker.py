# logic/usage_tracker.py
"""
Bộ ghi nhận lượt sử dụng chức năng gọn nhẹ, tách biệt hoàn toàn với logic AI/OCR/PDF.
Đảm bảo không ghi trùng khi Streamlit rerun bên trong cùng một màn hình chức năng.
"""

from typing import Any, Dict, Optional
import streamlit as st

from logic.supabase_service import insert_feature_usage_log

# Các trang tổng quan hệ thống không tính là lượt sử dụng công cụ tài liệu
EXCLUDED_FEATURES = {"System Status"}


def track_feature_navigation(feature_name: str, feature_group: str) -> bool:
    """
    Tự động ghi nhận 1 lượt sử dụng khi người dùng mở hoặc chuyển sang một chức năng mới.
    Không ghi lặp khi người dùng chỉ tương tác/rerun trên cùng màn hình đó.
    """
    if not feature_name or feature_name in EXCLUDED_FEATURES:
        st.session_state["_last_tracked_feature"] = feature_name
        return False

    user = st.session_state.get("auth_user")
    access_token = st.session_state.get("auth_access_token")
    if not user or not user.get("id"):
        return False

    last_tracked = st.session_state.get("_last_tracked_feature")
    active_company_id = st.session_state.get("active_company_id")
    track_key = f"{active_company_id or 'personal'}::{feature_name}"
    if last_tracked == track_key:
        return False

    st.session_state["_last_tracked_feature"] = track_key
    meta: Dict[str, Any] = {"source": "app_router"}
    if active_company_id:
        meta["company_id"] = active_company_id

    return insert_feature_usage_log(
        user_id=user["id"],
        access_token=access_token or "",
        feature_name=feature_name,
        feature_group=feature_group,
        action_type="open_feature",
        status="success",
        metadata=meta,
    )


def track_feature_action(
    feature_name: str,
    feature_group: str = "GENERAL",
    action_type: str = "execute",
    status: str = "success",
    metadata: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Hàm tiện ích để ghi nhận trực tiếp 1 hành động xử lý cụ thể (nếu cần gọi từ bất kỳ module nào).
    """
    user = st.session_state.get("auth_user")
    access_token = st.session_state.get("auth_access_token")
    if not user or not user.get("id"):
        return False

    meta = dict(metadata or {})
    if st.session_state.get("active_company_id") and "company_id" not in meta:
        meta["company_id"] = st.session_state.get("active_company_id")

    return insert_feature_usage_log(
        user_id=user["id"],
        access_token=access_token or "",
        feature_name=feature_name,
        feature_group=feature_group,
        action_type=action_type,
        status=status,
        metadata=meta,
    )
