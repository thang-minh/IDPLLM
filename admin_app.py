# admin_app.py
"""
Ứng dụng Admin Dashboard ĐỘC LẬP cho SmartDoc AI với URL endpoint riêng từng màn hình:
  - /               → Tổng quan hệ thống
  - /usage-matrix   → Thống kê Chức năng theo Tài khoản
  - /accounts       → Quản lý Tài khoản & Phân quyền
  - /logs           → Nhật ký Hoạt động

Cách chạy:
    streamlit run admin_app.py --server.port 8502
"""

import streamlit as st
from dotenv import load_dotenv

st.set_page_config(
    page_title="SmartDoc AI – Admin Console",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

load_dotenv()

from logic.admin_service import (
    create_user_account_as_admin,
    fetch_all_companies_platform,
    fetch_all_company_members_platform,
    fetch_all_feedbacks,
    fetch_all_user_profiles,
    fetch_platform_audit_logs,
    has_any_admin,
    is_admin_service_ready,
)
from logic.supabase_service import get_supabase_config
from ui_modules.admin_dashboard_ui import (
    load_admin_data,
    render_admin_sidebar,
    show_account_management,
    show_activity_logs,
    show_admin_overview,
    show_feature_usage_matrix,
    show_feedback_management,
    show_platform_companies,
    show_platform_company_members,
)
from ui_modules.auth_ui import (
    is_authenticated,
    render_auth_page,
    restore_session_from_cookie,
    scrub_oauth_url_hash,
    sync_auth_cookie,
)
from ui_utils.dark_mode import manage_dark_mode

# Áp dụng Design System Document Studio đồng bộ
manage_dark_mode()


def _render_first_admin_bootstrap() -> None:
    """
    Chỉ hiển thị đúng 1 lần duy nhất khi cơ sở dữ liệu chưa có bất kỳ tài khoản Admin nào.
    Ngay sau khi tạo Admin đầu tiên, màn hình này tự động biến mất vĩnh viễn.
    """
    _, center_col, _ = st.columns([1, 1.35, 1])
    with center_col:
        st.markdown(
            '<div style="text-align: center; margin-top: 1.5rem; margin-bottom: 1.25rem;">'
            '<div style="width: 48px; height: 48px; border-radius: 12px; background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%); '
            'color: #FFFFFF; font-size: 20px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; margin-bottom: 10px;">A</div>'
            '<h2 style="margin: 0 0 6px 0; font-size: 24px; font-weight: 800; color: #0F172A;">Khởi tạo Tài khoản Admin đầu tiên</h2>'
            '<p style="margin: 0; font-size: 13.5px; color: #64748B;">Hệ thống phát hiện chưa có Quản trị viên nào trên Supabase. Hãy tạo tài khoản Admin đầu tiên để bắt đầu quản lý.</p>'
            '</div>',
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            with st.form("bootstrap_first_admin_form"):
                full_name = st.text_input("Họ tên Quản trị viên", placeholder="Admin SmartDoc")
                email = st.text_input("Email Admin", placeholder="admin@congty.com")
                password = st.text_input("Mật khẩu (tối thiểu 6 ký tự)", type="password")
                confirm_pw = st.text_input("Xác nhận mật khẩu", type="password")
                submit = st.form_submit_button("Khởi tạo Admin", type="primary", use_container_width=True)

            if submit:
                if not email.strip() or len(password) < 6:
                    st.warning("Vui lòng nhập email hợp lệ và mật khẩu từ 6 ký tự trở lên.")
                elif password != confirm_pw:
                    st.warning("Mật khẩu xác nhận không khớp.")
                else:
                    with st.spinner("Đang khởi tạo tài khoản Admin trên Supabase..."):
                        ok, msg = create_user_account_as_admin(
                            email=email,
                            password=password,
                            full_name=full_name or "Administrator",
                            role="admin",
                        )
                    if ok:
                        st.success(f"{msg} Bây giờ bạn có thể đăng nhập vào Admin Console.")
                        st.rerun()
                    else:
                        st.error(msg)


# =========================================================
# ROUTE PAGE HANDLERS (4 CLEAN ADMIN ENDPOINTS)
# =========================================================
def page_admin_overview() -> None:
    profiles, stats_rows, logs = load_admin_data()
    show_admin_overview(profiles, stats_rows, logs)


def page_admin_usage_matrix() -> None:
    profiles, stats_rows, _ = load_admin_data()
    show_feature_usage_matrix(profiles, stats_rows)


def page_admin_accounts() -> None:
    user = st.session_state.get("auth_user") or {}
    profiles, _, _ = load_admin_data()
    show_account_management(profiles, current_admin_id=user.get("id", ""))


def page_admin_logs() -> None:
    _, _, logs = load_admin_data()
    show_activity_logs(logs)


def page_admin_feedbacks() -> None:
    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}
    with st.spinner("Đang tải danh sách feedback từ Supabase..."):
        feedbacks = fetch_all_feedbacks(limit=300)
    show_feedback_management(
        feedbacks=feedbacks,
        current_admin_id=user.get("id", ""),
        current_admin_email=profile.get("email") or user.get("email") or "",
    )


def page_platform_companies() -> None:
    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}
    with st.spinner("Đang tải danh sách doanh nghiệp..."):
        companies = fetch_all_companies_platform()
        profiles = fetch_all_user_profiles()
    show_platform_companies(
        companies=companies,
        profiles=profiles,
        current_admin_id=user.get("id", ""),
        current_admin_email=profile.get("email") or user.get("email") or "",
    )


def page_platform_company_members() -> None:
    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}
    with st.spinner("Đang tải nhân viên và nhật ký doanh nghiệp..."):
        companies = fetch_all_companies_platform()
        members = fetch_all_company_members_platform()
        profiles = fetch_all_user_profiles()
        audit_logs = fetch_platform_audit_logs(limit=300)
    show_platform_company_members(
        companies=companies,
        members=members,
        profiles=profiles,
        audit_logs=audit_logs,
        current_admin_id=user.get("id", ""),
        current_admin_email=profile.get("email") or user.get("email") or "",
    )


# Đăng ký toàn bộ endpoint Admin trước cổng Auth để deep-link không bị 404
p_overview = st.Page(page_admin_overview, title="Tổng quan – SmartDoc Admin", url_path="overview", default=True)
p_matrix = st.Page(page_admin_usage_matrix, title="Thống kê Tài khoản – SmartDoc Admin", url_path="usage-matrix")
p_accounts = st.Page(page_admin_accounts, title="Quản lý Tài khoản – SmartDoc Admin", url_path="accounts")
p_feedbacks = st.Page(page_admin_feedbacks, title="Phản hồi Feedback – SmartDoc Admin", url_path="feedbacks")
p_logs = st.Page(page_admin_logs, title="Nhật ký Hoạt động – SmartDoc Admin", url_path="logs")
p_companies = st.Page(page_platform_companies, title="Quản lý Doanh nghiệp – SmartDoc Admin", url_path="companies")
p_company_members = st.Page(page_platform_company_members, title="Nhân viên Doanh nghiệp – SmartDoc Admin", url_path="company-members")

ADMIN_NAV_ITEMS = [
    {"key": "overview", "group": "system", "label": "Tổng quan hệ thống", "url_path": "", "page": p_overview},
    {"key": "usage-matrix", "group": "system", "label": "Thống kê theo Tài khoản", "url_path": "usage-matrix", "page": p_matrix},
    {"key": "accounts", "group": "system", "label": "Quản lý Tài khoản", "url_path": "accounts", "page": p_accounts},
    {"key": "feedbacks", "group": "system", "label": "Phản hồi Feedback", "url_path": "feedbacks", "page": p_feedbacks},
    {"key": "logs", "group": "system", "label": "Nhật ký Hoạt động", "url_path": "logs", "page": p_logs},
    {"key": "companies", "group": "enterprise", "label": "Quản lý Doanh nghiệp", "url_path": "companies", "page": p_companies},
    {"key": "company-members", "group": "enterprise", "label": "Nhân viên & Nhật ký DN", "url_path": "company-members", "page": p_company_members},
]

active_admin_page = st.navigation(
    [p_overview, p_matrix, p_accounts, p_feedbacks, p_logs, p_companies, p_company_members],
    position="hidden",
)

# =========================================================
# AUTH & ROLE GUARD
# =========================================================
if not is_admin_service_ready():
    st.error("Thiếu cấu hình SUPABASE_URL hoặc SUPABASE_SECRET_KEY trong file .env.")
    st.stop()

if not has_any_admin():
    _render_first_admin_bootstrap()
    st.stop()

restore_session_from_cookie(require_admin=True)

if not is_authenticated():
    cfg = get_supabase_config()
    render_auth_page(require_admin=True, redirect_to=cfg["admin_app_base_url"])
    st.stop()

sync_auth_cookie(require_admin=True)
scrub_oauth_url_hash()

profile = st.session_state.get("auth_profile") or {}
if profile.get("role") != "admin":
    st.error("Tài khoản hiện tại không có quyền truy cập Admin Console.")
    st.stop()

if not profile.get("is_active", True):
    st.error("Tài khoản Admin này hiện đang bị khóa.")
    st.stop()

# Xác định route hiện tại và hiển thị Sidebar + màn hình tương ứng
url_to_key = {item["url_path"]: item["key"] for item in ADMIN_NAV_ITEMS}
active_key = url_to_key.get(active_admin_page.url_path, "overview")

render_admin_sidebar(ADMIN_NAV_ITEMS, active_key=active_key)
active_admin_page.run()
