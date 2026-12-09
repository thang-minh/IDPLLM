# ui_modules/admin_dashboard_ui.py
"""
Giao diện Admin Dashboard tách biệt hoàn toàn cho SmartDoc AI.
Không phụ thuộc vào bất kỳ module xử lý tài liệu / OCR / AI nào.
"""

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List

import altair as alt
import pandas as pd
import streamlit as st

from logic.admin_service import (
    create_user_account_as_admin,
    delete_user_account,
    fetch_all_user_feature_counts,
    fetch_all_user_profiles,
    fetch_recent_usage_logs,
    update_user_active_status,
    update_user_role,
)
from ui_utils.ui_components import render_empty_state, render_page_header


def _fmt_dt(iso_str: Any) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        local_dt = dt.astimezone(timezone(timedelta(hours=7)))
        return local_dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)[:16]


def _render_kpi_card(label: str, value: str, subtext: str, badge_cls: str = "badge-soft-indigo") -> None:
    st.markdown(
        f"""
        <div style="background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 16px 18px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);">
            <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #64748B; margin-bottom: 6px;">
                {escape(label)}
            </div>
            <div style="font-size: 26px; font-weight: 800; color: #0F172A; line-height: 1.15; margin-bottom: 8px;">
                {escape(value)}
            </div>
            <span class="{badge_cls}">{escape(subtext)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def show_admin_overview(profiles: List[Dict[str, Any]], stats_rows: List[Dict[str, Any]], logs: List[Dict[str, Any]]) -> None:
    render_page_header(
        title="Tổng quan Quản trị (Admin Overview)",
        description="Theo dõi tăng trưởng người dùng, phương thức đăng nhập và tần suất sử dụng từng tính năng trên toàn hệ thống.",
        breadcrumb="ADMIN CONSOLE / OVERVIEW",
        badges=[{"text": "● Live Supabase Sync", "type": "success"}],
    )

    total_users = len(profiles)
    active_users = sum(1 for p in profiles if p.get("is_active", True))
    admin_users = sum(1 for p in profiles if p.get("role") == "admin")
    google_users = sum(1 for p in profiles if (p.get("auth_provider") or "").lower() == "google")
    email_users = total_users - google_users
    total_uses = sum(int(p.get("total_feature_uses") or 0) for p in profiles)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        _render_kpi_card("Tổng tài khoản", f"{total_users:,}", f"{active_users} đang hoạt động", "badge-soft-success")
    with c2:
        _render_kpi_card("Tổng lượt dùng chức năng", f"{total_uses:,}", "Cộng dồn thời gian thực", "badge-soft-indigo")
    with c3:
        _render_kpi_card("Đăng nhập Google / Email", f"{google_users} / {email_users}", "OAuth & Password", "badge-soft-info")
    with c4:
        _render_kpi_card("Quản trị viên (Admin)", f"{admin_users}", f"{total_users - admin_users} người dùng thường", "badge-soft-neutral")

    st.markdown("<div style='height: 1.25rem;'></div>", unsafe_allow_html=True)

    col_left, col_right = st.columns([1.35, 1])

    with col_left:
        with st.container(border=True):
            st.markdown("#### 🔥 Top Chức năng được sử dụng nhiều nhất")
            feature_rows = [r for r in stats_rows if r.get("feature_name")]
            if not feature_rows:
                render_empty_state(
                    icon="📊",
                    title="Chưa có dữ liệu sử dụng chức năng",
                    description="Khi người dùng truy cập và sử dụng các công cụ trong SmartDoc AI, thống kê sẽ tự động hiển thị tại đây.",
                )
            else:
                df_feat = pd.DataFrame(feature_rows)
                agg = (
                    df_feat.groupby("feature_name", as_index=False)["usage_count"]
                    .sum()
                    .sort_values("usage_count", ascending=False)
                    .head(12)
                )
                chart = (
                    alt.Chart(agg)
                    .mark_bar(cornerRadiusEnd=6, color="#4F46E5")
                    .encode(
                        x=alt.X("usage_count:Q", title="Số lượt sử dụng"),
                        y=alt.Y("feature_name:N", sort="-x", title=None),
                        tooltip=[
                            alt.Tooltip("feature_name:N", title="Chức năng"),
                            alt.Tooltip("usage_count:Q", title="Tổng lượt dùng"),
                        ],
                    )
                    .properties(height=320)
                )
                st.altair_chart(chart, use_container_width=True)

    with col_right:
        with st.container(border=True):
            st.markdown("#### 🏆 Top Tài khoản hoạt động tích cực")
            if not profiles:
                render_empty_state(
                    icon="👥",
                    title="Chưa có tài khoản nào",
                    description="Hệ thống chưa ghi nhận tài khoản đăng ký.",
                )
            else:
                top_df = pd.DataFrame(
                    [
                        {
                            "Email": p.get("email", ""),
                            "Tên": p.get("full_name") or "—",
                            "Nguồn": "Google" if (p.get("auth_provider") or "").lower() == "google" else "Email",
                            "Lượt dùng": int(p.get("total_feature_uses") or 0),
                        }
                        for p in sorted(profiles, key=lambda x: int(x.get("total_feature_uses") or 0), reverse=True)[:10]
                    ]
                )
                st.dataframe(top_df, use_container_width=True, hide_index=True, height=320)

    # Biểu đồ lượt sử dụng theo ngày
    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("#### 📅 Xu hướng sử dụng theo ngày")
        if not logs:
            st.caption("Chưa có nhật ký hoạt động để vẽ biểu đồ theo ngày.")
        else:
            df_logs = pd.DataFrame(logs)
            df_logs["day"] = pd.to_datetime(df_logs["created_at"], errors="coerce", utc=True).dt.tz_convert("Asia/Ho_Chi_Minh").dt.strftime("%Y-%m-%d")
            daily = df_logs.groupby("day", as_index=False).size().rename(columns={"size": "uses"})
            line_chart = (
                alt.Chart(daily)
                .mark_area(
                    line={"color": "#4F46E5", "strokeWidth": 2.5},
                    color=alt.Gradient(
                        gradient="linear",
                        stops=[
                            alt.GradientStop(color="rgba(79, 70, 229, 0.28)", offset=0),
                            alt.GradientStop(color="rgba(79, 70, 229, 0.02)", offset=1),
                        ],
                        x1=1, x2=1, y1=0, y2=1,
                    ),
                )
                .encode(
                    x=alt.X("day:N", title="Ngày"),
                    y=alt.Y("uses:Q", title="Lượt sử dụng"),
                    tooltip=[alt.Tooltip("day:N", title="Ngày"), alt.Tooltip("uses:Q", title="Lượt dùng")],
                )
                .properties(height=230)
            )
            st.altair_chart(line_chart, use_container_width=True)


def show_feature_usage_matrix(profiles: List[Dict[str, Any]], stats_rows: List[Dict[str, Any]]) -> None:
    render_page_header(
        title="Thống kê Chức năng theo Tài khoản",
        description="Ma trận chi tiết cho biết mỗi tài khoản đã sử dụng từng chức năng bao nhiêu lần.",
        breadcrumb="ADMIN CONSOLE / USAGE MATRIX",
        badges=[{"text": "Account × Feature Matrix", "type": "indigo"}],
    )

    if not profiles:
        render_empty_state(
            icon="📈",
            title="Chưa có dữ liệu tài khoản",
            description="Sau khi có người dùng đăng ký và sử dụng hệ thống, bảng ma trận sẽ hiển thị tại đây.",
        )
        return

    # Bộ lọc
    f1, f2, f3 = st.columns([1.4, 1, 1])
    with f1:
        search_email = st.text_input("Tìm kiếm tài khoản (Email hoặc Tên)", placeholder="vd: nguyenvana@gmail.com", key="matrix_search")
    with f2:
        all_groups = sorted({r.get("feature_group") for r in stats_rows if r.get("feature_group")})
        selected_group = st.selectbox("Nhóm chức năng", ["Tất cả"] + all_groups, key="matrix_group_filter")
    with f3:
        role_filter = st.selectbox("Vai trò", ["Tất cả", "user", "admin"], key="matrix_role_filter")

    # Lọc danh sách tài khoản
    filtered_profiles = []
    q = search_email.strip().lower()
    for p in profiles:
        if role_filter != "Tất cả" and p.get("role") != role_filter:
            continue
        if q and q not in (p.get("email") or "").lower() and q not in (p.get("full_name") or "").lower():
            continue
        filtered_profiles.append(p)

    # Xây dựng ma trận Tài khoản × Chức năng
    filtered_ids = {p["id"] for p in filtered_profiles}
    valid_stats = [
        r for r in stats_rows
        if r.get("user_id") in filtered_ids
        and r.get("feature_name")
        and (selected_group == "Tất cả" or r.get("feature_group") == selected_group)
    ]

    all_features = sorted({r["feature_name"] for r in valid_stats})

    # Map (user_id, feature_name) -> usage_count
    count_map: Dict[tuple, int] = {}
    for r in valid_stats:
        count_map[(r["user_id"], r["feature_name"])] = int(r.get("usage_count") or 0)

    matrix_records = []
    for p in filtered_profiles:
        row: Dict[str, Any] = {
            "Email": p.get("email", ""),
            "Họ tên": p.get("full_name") or "—",
            "Đăng nhập": "Google" if (p.get("auth_provider") or "").lower() == "google" else "Email",
            "Vai trò": (p.get("role") or "user").upper(),
            "Tổng lượt dùng": int(p.get("total_feature_uses") or 0),
        }
        for feat in all_features:
            row[feat] = count_map.get((p["id"], feat), 0)
        matrix_records.append(row)

    df_matrix = pd.DataFrame(matrix_records)

    with st.container(border=True):
        hdr_l, hdr_r = st.columns([3, 1])
        with hdr_l:
            st.markdown(f"#### 📋 Bảng tổng hợp ({len(df_matrix)} tài khoản × {len(all_features)} chức năng)")
        with hdr_r:
            csv_bytes = df_matrix.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "⬇ Xuất CSV",
                data=csv_bytes,
                file_name=f"smartdoc_usage_matrix_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        st.dataframe(df_matrix, use_container_width=True, hide_index=True)

    # Chi tiết từng tài khoản
    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("#### 🔍 Xem chi tiết theo từng tài khoản")
        email_options = [p["email"] for p in filtered_profiles]
        if email_options:
            chosen_email = st.selectbox("Chọn tài khoản cần kiểm tra chi tiết:", email_options, key="detail_user_select")
            chosen_profile = next(p for p in filtered_profiles if p["email"] == chosen_email)
            user_rows = [r for r in stats_rows if r.get("user_id") == chosen_profile["id"] and r.get("feature_name")]

            if not user_rows:
                st.info(f"Tài khoản **{chosen_email}** chưa sử dụng chức năng nào.")
            else:
                df_user_detail = pd.DataFrame(
                    [
                        {
                            "Chức năng": r["feature_name"],
                            "Nhóm": r.get("feature_group", "GENERAL"),
                            "Số lần sử dụng": int(r.get("usage_count") or 0),
                            "Lần dùng gần nhất": _fmt_dt(r.get("last_used_at")),
                        }
                        for r in sorted(user_rows, key=lambda x: int(x.get("usage_count") or 0), reverse=True)
                    ]
                )
                d1, d2 = st.columns([1.15, 1])
                with d1:
                    st.dataframe(df_user_detail, use_container_width=True, hide_index=True)
                with d2:
                    u_chart = (
                        alt.Chart(df_user_detail)
                        .mark_bar(cornerRadiusEnd=5, color="#0D9488")
                        .encode(
                            x=alt.X("Số lần sử dụng:Q"),
                            y=alt.Y("Chức năng:N", sort="-x", title=None),
                            tooltip=["Chức năng", "Nhóm", "Số lần sử dụng", "Lần dùng gần nhất"],
                        )
                        .properties(height=240)
                    )
                    st.altair_chart(u_chart, use_container_width=True)


def show_account_management(profiles: List[Dict[str, Any]], current_admin_id: str) -> None:
    render_page_header(
        title="Quản lý Tài khoản Người dùng",
        description="Xem danh sách tài khoản Email & Google, cấp/thu hồi quyền Admin, khóa hoặc tạo tài khoản mới.",
        breadcrumb="ADMIN CONSOLE / ACCOUNTS",
        badges=[{"text": f"{len(profiles)} Accounts", "type": "neutral"}],
    )

    tab_list, tab_create = st.tabs(["Danh sách & Phân quyền", "Tạo tài khoản mới"])

    with tab_list:
        search = st.text_input("Tìm tài khoản theo Email hoặc Họ tên", placeholder="Nhập từ khóa tìm kiếm...", key="acc_search")
        q = search.strip().lower()
        shown = [
            p for p in profiles
            if not q or q in (p.get("email") or "").lower() or q in (p.get("full_name") or "").lower()
        ]

        if not shown:
            render_empty_state(icon="👤", title="Không tìm thấy tài khoản phù hợp", description="Thử xóa bộ lọc tìm kiếm.")
        else:
            df_acc = pd.DataFrame(
                [
                    {
                        "Email": p.get("email", ""),
                        "Họ tên": p.get("full_name") or "—",
                        "Phương thức": "Google" if (p.get("auth_provider") or "").lower() == "google" else "Email",
                        "Vai trò": (p.get("role") or "user").upper(),
                        "Trạng thái": "Hoạt động" if p.get("is_active", True) else "Đã khóa",
                        "Tổng lượt dùng": int(p.get("total_feature_uses") or 0),
                        "Đăng nhập cuối": _fmt_dt(p.get("last_login_at")),
                        "Ngày tạo": _fmt_dt(p.get("created_at")),
                    }
                    for p in shown
                ]
            )
            st.dataframe(df_acc, use_container_width=True, hide_index=True)

            st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
            with st.container(border=True):
                st.markdown("#### ⚙️ Thao tác trên tài khoản")
                target_email = st.selectbox("Chọn tài khoản cần thao tác:", [p["email"] for p in shown], key="manage_acc_select")
                target = next(p for p in shown if p["email"] == target_email)
                is_self = target["id"] == current_admin_id

                col_r, col_s, col_d = st.columns(3)

                with col_r:
                    new_role = st.selectbox(
                        "Vai trò",
                        ["user", "admin"],
                        index=0 if target.get("role") == "user" else 1,
                        disabled=is_self,
                        key="manage_acc_role",
                    )
                    if st.button("Lưu vai trò", type="primary", disabled=is_self, use_container_width=True):
                        ok, msg = update_user_role(target["id"], new_role)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                with col_s:
                    currently_active = bool(target.get("is_active", True))
                    st.write(f"Trạng thái hiện tại: **{'Hoạt động' if currently_active else 'Đã khóa'}**")
                    btn_label = "🔒 Khóa tài khoản" if currently_active else "🔓 Mở khóa tài khoản"
                    if st.button(btn_label, disabled=is_self, use_container_width=True):
                        ok, msg = update_user_active_status(target["id"], not currently_active)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                with col_d:
                    st.write("Xóa vĩnh viễn tài khoản & log")
                    confirm_del = st.checkbox("Xác nhận xóa tài khoản này", key="confirm_delete_acc", disabled=is_self)
                    if st.button("🗑️ Xóa tài khoản", disabled=(is_self or not confirm_del), use_container_width=True):
                        ok, msg = delete_user_account(target["id"])
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                if is_self:
                    st.caption("ℹ️ Bạn không thể tự hạ quyền, khóa hoặc xóa chính tài khoản Admin đang đăng nhập.")

    with tab_create:
        with st.container(border=True):
            st.markdown("#### ➕ Tạo tài khoản mới trực tiếp (Email)")
            st.caption("Tài khoản tạo từ Admin Console được xác nhận email sẵn và có thể đăng nhập ngay.")
            with st.form("admin_create_user_form", clear_on_submit=True):
                c_name = st.text_input("Họ và tên", placeholder="Nguyễn Văn A")
                c_email = st.text_input("Email", placeholder="user@congty.com")
                c_pw = st.text_input("Mật khẩu (tối thiểu 6 ký tự)", type="password")
                c_role = st.selectbox("Vai trò", ["user", "admin"])
                submitted = st.form_submit_button("Tạo tài khoản", type="primary")

            if submitted:
                if not c_email.strip() or len(c_pw) < 6:
                    st.warning("Vui lòng nhập email hợp lệ và mật khẩu từ 6 ký tự trở lên.")
                else:
                    with st.spinner("Đang tạo tài khoản trên Supabase..."):
                        ok, msg = create_user_account_as_admin(c_email, c_pw, c_name, c_role)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)


def show_activity_logs(logs: List[Dict[str, Any]]) -> None:
    render_page_header(
        title="Nhật ký Sử dụng Chức năng (Activity Logs)",
        description="Theo dõi chi tiết lịch sử từng lượt truy cập và thực thi chức năng của các tài khoản.",
        breadcrumb="ADMIN CONSOLE / ACTIVITY LOGS",
        badges=[{"text": f"Latest {len(logs)} Events", "type": "neutral"}],
    )

    if not logs:
        render_empty_state(
            icon="🧾",
            title="Chưa có nhật ký hoạt động nào",
            description="Hệ thống sẽ tự động ghi lại khi người dùng sử dụng các chức năng trên SmartDoc AI.",
        )
        return

    flat_rows = []
    for log in logs:
        prof = log.get("user_profiles") or {}
        flat_rows.append(
            {
                "Thời gian": _fmt_dt(log.get("created_at")),
                "Email": prof.get("email", log.get("user_id", "")),
                "Họ tên": prof.get("full_name") or "—",
                "Chức năng": log.get("feature_name", ""),
                "Nhóm": log.get("feature_group", ""),
                "Hành động": log.get("action_type", "use"),
                "Trạng thái": log.get("status", "success"),
            }
        )

    df = pd.DataFrame(flat_rows)

    f1, f2, f3 = st.columns([1.4, 1, 1])
    with f1:
        email_q = st.text_input("Lọc theo Email", placeholder="Nhập email...", key="log_filter_email")
    with f2:
        feat_opts = ["Tất cả"] + sorted(df["Chức năng"].dropna().unique().tolist())
        feat_sel = st.selectbox("Chức năng", feat_opts, key="log_filter_feat")
    with f3:
        grp_opts = ["Tất cả"] + sorted(df["Nhóm"].dropna().unique().tolist())
        grp_sel = st.selectbox("Nhóm", grp_opts, key="log_filter_grp")

    filtered = df.copy()
    if email_q.strip():
        filtered = filtered[filtered["Email"].str.contains(email_q.strip(), case=False, na=False)]
    if feat_sel != "Tất cả":
        filtered = filtered[filtered["Chức năng"] == feat_sel]
    if grp_sel != "Tất cả":
        filtered = filtered[filtered["Nhóm"] == grp_sel]

    csv_data = filtered.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇ Tải Nhật ký CSV",
        data=csv_data,
        file_name=f"smartdoc_activity_logs_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        mime="text/csv",
    )

    st.dataframe(filtered, use_container_width=True, hide_index=True, height=480)


def load_admin_data():
    """Tải đồng bộ dữ liệu quản trị thời gian thực từ Supabase."""
    with st.spinner("Đang đồng bộ dữ liệu quản trị từ Supabase..."):
        profiles = fetch_all_user_profiles()
        stats_rows = fetch_all_user_feature_counts()
        logs = fetch_recent_usage_logs(limit=500)
    return profiles, stats_rows, logs


def render_admin_sidebar(admin_nav_items: List[Dict[str, Any]], active_key: str) -> None:
    """Sidebar quản trị gọn gàng, điều hướng qua URL endpoint thật của st.navigation."""
    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}

    with st.sidebar:
        brand_html = (
            '<div style="display: flex; align-items: center; gap: 11px; padding: 2px 4px 12px 4px; '
            'border-bottom: 1px solid #E2E8F0; margin-bottom: 12px;">'
            '<div style="background: linear-gradient(135deg, #0F172A 0%, #2563EB 100%); width: 36px; height: 36px; '
            'border-radius: 9px; display: flex; align-items: center; justify-content: center; color: #FFFFFF; '
            'font-weight: 800; font-size: 16px; flex-shrink: 0;">A</div>'
            '<div>'
            '<div style="font-weight: 800; font-size: 15.5px; color: #0F172A; line-height: 1.2;">SmartDoc Admin</div>'
            '<div style="font-size: 11.5px; color: #2563EB; font-weight: 600;">Control Plane</div>'
            '</div></div>'
        )
        st.markdown(brand_html, unsafe_allow_html=True)
        st.markdown('<div class="sd-nav-group-label">Quản trị hệ thống</div>', unsafe_allow_html=True)

        for item in admin_nav_items:
            is_active = item["key"] == active_key
            if st.button(
                item["label"],
                key=f"admin_nav_btn_{item['key']}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if not is_active:
                    st.switch_page(item["page"])

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        if st.button("Làm mới dữ liệu", key="admin_refresh_btn", use_container_width=True):
            st.rerun()

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        email = escape(profile.get("email") or user.get("email") or "")
        full_name = escape(profile.get("full_name") or "Administrator")
        admin_card_html = (
            '<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 10px 12px; margin-bottom: 10px;">'
            '<div style="font-size: 11px; font-weight: 700; color: #2563EB; text-transform: uppercase;">Admin đang đăng nhập</div>'
            f'<div style="font-size: 13px; font-weight: 700; color: #0F172A; margin-top: 2px;">{full_name}</div>'
            f'<div style="font-size: 11.5px; color: #64748B; word-break: break-all;">{email}</div>'
            '</div>'
        )
        st.markdown(admin_card_html, unsafe_allow_html=True)

        from ui_modules.auth_ui import clear_auth_session

        if st.button("Đăng xuất Admin", key="admin_logout_btn", use_container_width=True):
            clear_auth_session(require_admin=True)
            st.rerun()


def render_admin_dashboard() -> None:
    """Backward-compatible wrapper nếu được gọi trực tiếp."""
    user = st.session_state.get("auth_user") or {}
    profiles, stats_rows, logs = load_admin_data()
    show_admin_overview(profiles, stats_rows, logs)
