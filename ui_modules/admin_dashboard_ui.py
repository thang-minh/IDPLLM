# ui_modules/admin_dashboard_ui.py
"""
Giao diện Admin Dashboard tách biệt hoàn toàn cho SmartDoc AI.
Không phụ thuộc vào bất kỳ module xử lý tài liệu / OCR / AI nào.
"""

import base64
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List

import altair as alt
import pandas as pd
import streamlit as st

from logic.admin_service import (
    approve_or_reject_company_platform,
    assign_or_update_member_platform,
    create_company_platform,
    create_user_account_as_admin,
    delete_feedback_record,
    delete_user_account,
    fetch_all_companies_platform,
    fetch_all_company_members_platform,
    fetch_all_feedbacks,
    fetch_all_user_feature_counts,
    fetch_all_user_profiles,
    fetch_company_departments_platform,
    fetch_company_roles_platform,
    fetch_feedback_attachments,
    fetch_platform_audit_logs,
    fetch_recent_usage_logs,
    fetch_user_activity_history_platform,
    remove_member_platform,
    review_company_cancellation_platform,
    set_company_enterprise_access_platform,
    toggle_company_status_platform,
    update_company_platform,
    update_feedback_status_and_reply,
    update_user_active_status,
    update_user_role,
)
from logic.email_service import (
    get_smtp_config,
    is_email_configured,
    save_smtp_config_to_env,
    send_feedback_reply_email,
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
                        ok, msg = update_user_role(target["id"], new_role, actor_id=current_admin_id)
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
                        ok, msg = update_user_active_status(target["id"], not currently_active, actor_id=current_admin_id)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                with col_d:
                    st.write("Xóa vĩnh viễn tài khoản & log")
                    confirm_del = st.checkbox("Xác nhận xóa tài khoản này", key="confirm_delete_acc", disabled=is_self)
                    if st.button("🗑️ Xóa tài khoản", disabled=(is_self or not confirm_del), use_container_width=True):
                        ok, msg = delete_user_account(target["id"], actor_id=current_admin_id)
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
                        ok, msg = create_user_account_as_admin(c_email, c_pw, c_name, c_role, actor_id=current_admin_id)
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


def show_feedback_management(
    feedbacks: List[Dict[str, Any]],
    current_admin_id: str,
    current_admin_email: str,
) -> None:
    smtp_overrides = st.session_state.get("_admin_smtp_overrides")
    smtp_ready = is_email_configured(smtp_overrides)
    smtp_cfg = get_smtp_config(smtp_overrides)

    render_page_header(
        title="Quản lý & Phản hồi Feedback",
        description="Xem góp ý, báo lỗi từ người dùng (tên, email, user ID, ảnh đính kèm) và gửi email phản hồi trực tiếp về hộp thư của họ.",
        breadcrumb="ADMIN CONSOLE / FEEDBACK",
        badges=[
            {"text": f"{len(feedbacks)} Feedback", "type": "indigo"},
            {
                "text": f"SMTP Ready ({smtp_cfg['from_email']})" if smtp_ready else "Chưa cấu hình SMTP",
                "type": "success" if smtp_ready else "warning",
            },
        ],
        icon="message",
    )

    total_fb = len(feedbacks)
    new_fb = sum(1 for f in feedbacks if f.get("status") == "new")
    replied_fb = sum(1 for f in feedbacks if f.get("status") in ("replied", "resolved"))
    emailed_fb = sum(1 for f in feedbacks if f.get("email_sent"))

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        _render_kpi_card("Tổng Feedback", f"{total_fb:,}", "Đồng bộ từ Supabase", "badge-soft-indigo")
    with k2:
        _render_kpi_card("Chờ xử lý", f"{new_fb:,}", "Trạng thái mới", "badge-soft-warning" if new_fb else "badge-soft-success")
    with k3:
        _render_kpi_card("Đã phản hồi", f"{replied_fb:,}", "Replied / Resolved", "badge-soft-success")
    with k4:
        _render_kpi_card("Đã gửi Email", f"{emailed_fb:,}", "Gửi thẳng tới user", "badge-soft-info")

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    # Cấu hình SMTP gửi mail trực tiếp
    with st.expander("⚙️ Cấu hình Email gửi phản hồi (Gmail / SMTP)", expanded=not smtp_ready):
        st.caption(
            "Để gửi phản hồi thẳng về Gmail/Email người dùng, nhập thông tin SMTP bên dưới. "
            "Nếu dùng **Gmail**, hãy bật **Xác minh 2 bước (2FA)** trên tài khoản Google và tạo **Mật khẩu ứng dụng (App Password 16 ký tự)**."
        )
        with st.form("admin_smtp_config_form"):
            sc1, sc2 = st.columns([1.4, 0.6])
            with sc1:
                in_host = st.text_input("SMTP Host", value=smtp_cfg["host"] or "smtp.gmail.com")
            with sc2:
                in_port = st.text_input("SMTP Port", value=smtp_cfg["port"] or "587")

            sc3, sc4 = st.columns(2)
            with sc3:
                in_user = st.text_input("Email gửi (SMTP User)", value=smtp_cfg["user"], placeholder="support@gmail.com")
            with sc4:
                in_pw = st.text_input("Mật khẩu ứng dụng (App Password)", value=smtp_cfg["password"], type="password", placeholder="xxxx xxxx xxxx xxxx")

            in_name = st.text_input("Tên người gửi hiển thị", value=smtp_cfg["from_name"] or "SmartDoc AI Support")
            b1, b2 = st.columns(2)
            with b1:
                save_env_btn = st.form_submit_button("💾 Lưu cấu hình vào .env", type="primary", use_container_width=True)
            with b2:
                use_session_btn = st.form_submit_button("Áp dụng cho phiên hiện tại", use_container_width=True)

        if save_env_btn or use_session_btn:
            if not in_user.strip() or not in_pw.strip():
                st.warning("Vui lòng nhập đầy đủ Email gửi và App Password.")
            else:
                st.session_state["_admin_smtp_overrides"] = {
                    "host": in_host.strip() or "smtp.gmail.com",
                    "port": in_port.strip() or "587",
                    "user": in_user.strip(),
                    "password": in_pw.strip(),
                    "from_email": in_user.strip(),
                    "from_name": in_name.strip() or "SmartDoc AI Support",
                }
                if save_env_btn:
                    ok, msg = save_smtp_config_to_env(in_host, in_port, in_user, in_pw, in_name)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
                else:
                    st.success("Đã áp dụng cấu hình SMTP cho phiên Admin hiện tại.")
                    st.rerun()

    if not feedbacks:
        render_empty_state(
            icon="message",
            title="Chưa có feedback nào từ người dùng",
            description="Khi người dùng gửi phản hồi ở trang Feedback bên ứng dụng chính, dữ liệu sẽ tự động xuất hiện tại đây.",
        )
        return

    # Bộ lọc danh sách feedback
    f1, f2, f3 = st.columns([1.4, 1, 1])
    with f1:
        q = st.text_input("Tìm kiếm (Tên, Email, Nội dung, User ID)", placeholder="Nhập từ khóa...", key="fb_filter_q").strip().lower()
    with f2:
        st_filter = st.selectbox("Trạng thái", ["Tất cả", "new", "in_progress", "replied", "resolved"], key="fb_filter_status")
    with f3:
        type_filter = st.selectbox("Loại feedback", ["Tất cả", "Báo lỗi", "Góp ý", "Khác"], key="fb_filter_type")

    filtered_fbs = []
    for fb in feedbacks:
        if st_filter != "Tất cả" and fb.get("status") != st_filter:
            continue
        if type_filter != "Tất cả" and fb.get("feedback_type") != type_filter:
            continue
        if q:
            haystack = " ".join([
                str(fb.get("user_name") or ""),
                str(fb.get("user_email") or ""),
                str(fb.get("user_id") or ""),
                str(fb.get("content") or ""),
                str(fb.get("id") or ""),
            ]).lower()
            if q not in haystack:
                continue
        filtered_fbs.append(fb)

    if not filtered_fbs:
        render_empty_state(icon="message", title="Không có feedback phù hợp bộ lọc", description="Thử thay đổi từ khóa hoặc bộ lọc trạng thái.")
        return

    status_vn = {
        "new": "Chờ xử lý",
        "in_progress": "Đang xem xét",
        "replied": "Đã phản hồi",
        "resolved": "Đã giải quyết",
    }

    df_fb = pd.DataFrame(
        [
            {
                "ID": str(fb.get("id", ""))[:8],
                "Tên người dùng": fb.get("user_name") or "—",
                "Email": fb.get("user_email") or "—",
                "User ID": str(fb.get("user_id") or "—"),
                "Loại": fb.get("feedback_type") or "—",
                "Nội dung": (fb.get("content") or "")[:90] + ("..." if len(fb.get("content") or "") > 90 else ""),
                "Ảnh": int(fb.get("attachments_count") or 0),
                "Trạng thái": status_vn.get(fb.get("status", "new"), fb.get("status", "")),
                "Đã gửi mail": "✓ Đã gửi" if fb.get("email_sent") else "Chưa",
                "Thời gian": _fmt_dt(fb.get("created_at")),
            }
            for fb in filtered_fbs
        ]
    )

    with st.container(border=True):
        hl, hr = st.columns([3, 1])
        with hl:
            st.markdown(f"#### 📋 Danh sách Feedback ({len(filtered_fbs)})")
        with hr:
            csv_bytes = df_fb.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "⬇ Xuất CSV",
                data=csv_bytes,
                file_name=f"smartdoc_feedbacks_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        st.dataframe(df_fb, use_container_width=True, hide_index=True)

    # Chi tiết & Phản hồi qua Email
    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
    options = {
        f"[{status_vn.get(fb.get('status', 'new'), 'Mới')}] {fb.get('user_name') or 'User'} ({fb.get('user_email')}) — {fb.get('feedback_type')} · {_fmt_dt(fb.get('created_at'))} · #{str(fb.get('id', ''))[:8]}": fb
        for fb in filtered_fbs
    }
    selected_label = st.selectbox("Chọn một feedback để xem chi tiết & phản hồi về email:", list(options.keys()), key="fb_selected_item")
    sel = options[selected_label]
    fb_id = str(sel["id"])

    col_detail, col_reply = st.columns([1.05, 1], gap="large")

    with col_detail:
        with st.container(border=True):
            st.markdown("#### 📩 Chi tiết Feedback")
            st.markdown(
                f"""
                <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; padding:12px 14px; margin-bottom:12px; font-size:13px;">
                    <div><strong>Người gửi:</strong> {escape(sel.get('user_name') or '—')}</div>
                    <div><strong>Email:</strong> {escape(sel.get('user_email') or '—')}</div>
                    <div><strong>User ID:</strong> <code>{escape(str(sel.get('user_id') or '—'))}</code></div>
                    <div><strong>Feedback ID:</strong> <code>{escape(fb_id)}</code></div>
                    <div><strong>Loại:</strong> {escape(sel.get('feedback_type') or '—')} &nbsp;·&nbsp; <strong>Thời gian:</strong> {_fmt_dt(sel.get('created_at'))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown("**Nội dung phản ánh:**")
            st.info(sel.get("content") or "")

            if int(sel.get("attachments_count") or 0) > 0:
                atts = fetch_feedback_attachments(fb_id)
                if atts:
                    st.markdown(f"**Ảnh đính kèm ({len(atts)}):**")
                    img_cols = st.columns(min(len(atts), 2))
                    for idx, att in enumerate(atts):
                        try:
                            raw = base64.b64decode(att["image_base64"])
                            img_cols[idx % len(img_cols)].image(raw, caption=att.get("filename", "image"), use_container_width=True)
                        except Exception:
                            img_cols[idx % len(img_cols)].warning(f"Không giải mã được ảnh {att.get('filename', '')}")

            if sel.get("admin_reply"):
                st.markdown("**Phản hồi gần nhất của Admin:**")
                email_tag = "✅ Đã gửi email" if sel.get("email_sent") else "⚠️ Chưa gửi được email"
                st.success(f"({email_tag} · {_fmt_dt(sel.get('replied_at'))})\n\n{sel.get('admin_reply')}")
                if sel.get("email_error"):
                    st.caption(f"Lỗi email trước đó: {sel.get('email_error')}")

    with col_reply:
        with st.container(border=True):
            st.markdown("#### ✉️ Phản hồi về Email người dùng")
            target_email = sel.get("user_email") or ""
            target_name = sel.get("user_name") or ""
            st.caption(f"Người nhận: **{target_name}** (`{target_email}`)")

            with st.form(f"reply_feedback_form_{fb_id}"):
                default_subject = f"[SmartDoc AI] Phản hồi {str(sel.get('feedback_type', 'góp ý')).lower()} #{fb_id[:8]}"
                mail_subject = st.text_input("Tiêu đề email", value=default_subject)
                reply_text = st.text_area(
                    "Nội dung phản hồi gửi tới người dùng",
                    value=sel.get("admin_reply") or "",
                    placeholder="Xin chào, cảm ơn bạn đã phản hồi. Đội ngũ SmartDoc AI đã kiểm tra và...",
                    height=180,
                )
                next_status = st.selectbox(
                    "Cập nhật trạng thái sau khi phản hồi",
                    ["replied", "resolved", "in_progress"],
                    index=0,
                    format_func=lambda s: status_vn.get(s, s),
                )
                send_email_flag = st.checkbox("Gửi email trực tiếp về hộp thư người dùng", value=True)
                submit_reply = st.form_submit_button("Gửi phản hồi & Lưu", type="primary", use_container_width=True)

            if submit_reply:
                if not reply_text.strip():
                    st.warning("Vui lòng nhập nội dung phản hồi.")
                else:
                    email_ok = False
                    email_msg = ""
                    email_err = ""
                    if send_email_flag:
                        with st.spinner(f"Đang gửi email tới {target_email}..."):
                            email_ok, email_msg = send_feedback_reply_email(
                                to_email=target_email,
                                user_name=target_name,
                                feedback_type=sel.get("feedback_type") or "Góp ý",
                                original_content=sel.get("content") or "",
                                reply_content=reply_text,
                                feedback_id=fb_id,
                                admin_email=current_admin_email,
                                subject=mail_subject,
                                overrides=smtp_overrides,
                            )
                        if not email_ok:
                            email_err = email_msg

                    db_ok, db_msg = update_feedback_status_and_reply(
                        feedback_id=fb_id,
                        status=next_status,
                        admin_reply=reply_text,
                        replied_by=current_admin_id or None,
                        replied_by_email=current_admin_email or None,
                        email_sent=email_ok if send_email_flag else bool(sel.get("email_sent")),
                        email_error=email_err if send_email_flag else "",
                    )

                    if send_email_flag and email_ok and db_ok:
                        st.success(f"{email_msg} Đã lưu trạng thái trên Supabase.")
                        st.rerun()
                    elif send_email_flag and not email_ok:
                        st.error(f"Gửi email thất bại: {email_msg}")
                        if db_ok:
                            st.info("Nội dung phản hồi vẫn đã được lưu trên Supabase để bạn thử gửi lại email sau.")
                    elif db_ok:
                        st.success(db_msg)
                        st.rerun()
                    else:
                        st.error(db_msg)

            st.divider()
            c_del1, c_del2 = st.columns([1.4, 1])
            with c_del1:
                confirm_fb_del = st.checkbox("Xác nhận xóa feedback này", key=f"confirm_del_fb_{fb_id}")
            with c_del2:
                if st.button("🗑️ Xóa Feedback", key=f"btn_del_fb_{fb_id}", disabled=not confirm_fb_del, use_container_width=True):
                    ok_del, msg_del = delete_feedback_record(fb_id)
                    if ok_del:
                        st.success(msg_del)
                        st.rerun()
                    else:
                        st.error(msg_del)


_COMPANY_STATUS_LABELS = {
    "pending": "Chờ xác nhận",
    "active": "Đang hoạt động",
    "locked": "Tạm khóa",
    "inactive": "Ngừng hoạt động",
}


def show_platform_companies(
    companies: List[Dict[str, Any]],
    profiles: List[Dict[str, Any]],
    current_admin_id: str,
    current_admin_email: str,
) -> None:
    """Quản trị viên hệ thống: Quản lý tất cả doanh nghiệp đăng ký trên nền tảng."""
    render_page_header(
        title="Quản lý Doanh nghiệp (Toàn nền tảng)",
        description="Xem, tìm kiếm, phê duyệt yêu cầu đăng ký, chỉnh sửa thông tin, khóa/mở khóa và theo dõi hoạt động các doanh nghiệp.",
        breadcrumb="PLATFORM ADMIN / ENTERPRISES",
        badges=[
            {"text": f"{len(companies)} Doanh nghiệp", "type": "indigo"},
            {"text": "Platform Scope", "type": "success"},
        ],
        icon="layers",
    )

    total_co = len(companies)
    pending_co = sum(1 for c in companies if c.get("status") == "pending")
    pending_cancel_co = sum(1 for c in companies if c.get("cancel_request_status") == "pending")
    active_co = sum(1 for c in companies if c.get("status") == "active")
    locked_co = sum(1 for c in companies if c.get("status") in ("locked", "inactive"))
    total_members = sum(
        (c.get("company_members") or [{}])[0].get("count", 0)
        if isinstance(c.get("company_members"), list) and c.get("company_members")
        else 0
        for c in companies
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        _render_kpi_card("Tổng doanh nghiệp", f"{total_co:,}", f"{total_members:,} nhân sự toàn nền tảng", "badge-soft-indigo")
    with k2:
        _render_kpi_card("Đang hoạt động", f"{active_co:,}", "Trạng thái active", "badge-soft-success")
    with k3:
        _render_kpi_card("Chờ duyệt / Yêu cầu hủy", f"{pending_co:,} / {pending_cancel_co:,}", "Đăng ký mới / Hủy DN", "badge-soft-warning" if (pending_co or pending_cancel_co) else "badge-soft-neutral")
    with k4:
        _render_kpi_card("Tạm khóa / Ngừng", f"{locked_co:,}", "locked / inactive", "badge-soft-danger" if locked_co else "badge-soft-neutral")

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    tab_list, tab_detail, tab_create = st.tabs([
        "Danh sách Doanh nghiệp",
        "Chi tiết, Phê duyệt & Điều hành",
        "Tạo Doanh nghiệp mới",
    ])

    with tab_list:
        if not companies:
            render_empty_state(
                icon="layers",
                title="Chưa có doanh nghiệp nào trên nền tảng",
                description="Bạn có thể tạo doanh nghiệp mới ở tab bên cạnh hoặc để người dùng gửi yêu cầu đăng ký từ ứng dụng chính.",
            )
        else:
            f1, f2 = st.columns([1.8, 1])
            with f1:
                q = st.text_input(
                    "Tìm kiếm doanh nghiệp (Tên, Mã DN, MST, Người đại diện, Email)",
                    placeholder="Nhập từ khóa...",
                    key="plat_co_search",
                ).strip().lower()
            with f2:
                inv_opts = {
                    "Tất cả trạng thái": None,
                    "Chờ xác nhận (pending)": "pending",
                    "Chờ duyệt hủy": "__cancel_pending__",
                    "Đang hoạt động (active)": "active",
                    "Tạm khóa (locked)": "locked",
                    "Ngừng hoạt động (inactive)": "inactive",
                }
                sel_st_lbl = st.selectbox("Lọc trạng thái", list(inv_opts.keys()), key="plat_co_status_filter")
                sel_st = inv_opts[sel_st_lbl]

            shown = [
                c for c in companies
                if (
                    sel_st is None
                    or (sel_st == "__cancel_pending__" and c.get("cancel_request_status") == "pending")
                    or (sel_st != "__cancel_pending__" and c.get("status") == sel_st)
                )
                and (
                    not q
                    or q in " ".join([
                        str(c.get("name") or ""),
                        str(c.get("company_code") or ""),
                        str(c.get("slug") or ""),
                        str(c.get("tax_code") or ""),
                        str(c.get("representative_name") or ""),
                        str(c.get("contact_email") or ""),
                        str(c.get("industry") or ""),
                    ]).lower()
                )
            ]

            if not shown:
                render_empty_state(icon="layers", title="Không tìm thấy doanh nghiệp phù hợp", description="Thử đổi bộ lọc hoặc xóa từ khóa tìm kiếm.")
            else:
                df_co = pd.DataFrame(
                    [
                        {
                            "Tên doanh nghiệp": c.get("name", ""),
                            "Mã DN": c.get("company_code") or c.get("slug") or "—",
                            "Mã số thuế": c.get("tax_code") or "—",
                            "Người đại diện": c.get("representative_name") or "—",
                            "Email liên hệ": c.get("contact_email") or "—",
                            "Nhân viên": (c.get("company_members") or [{}])[0].get("count", 0) if c.get("company_members") else 0,
                            "Tài liệu": (c.get("company_documents") or [{}])[0].get("count", 0) if c.get("company_documents") else 0,
                            "Giới hạn": int(c.get("max_members") or 50),
                            "Enterprise (VIP)": "Đã bật VIP" if c.get("enterprise_enabled") else "Chưa bật",
                            "Trạng thái": _COMPANY_STATUS_LABELS.get(c.get("status", "active"), c.get("status", "")),
                            "Yêu cầu hủy": (
                                "Chờ duyệt hủy"
                                if c.get("cancel_request_status") == "pending"
                                else ("Đã duyệt hủy" if c.get("cancel_request_status") == "approved" else ("Từ chối" if c.get("cancel_request_status") == "rejected" else "—"))
                            ),
                            "Ngày tạo": _fmt_dt(c.get("created_at")),
                        }
                        for c in shown
                    ]
                )
                st.dataframe(df_co, use_container_width=True, hide_index=True)

    with tab_detail:
        if not companies:
            st.info("Chưa có doanh nghiệp nào để xem chi tiết.")
        else:
            co_options = {
                (
                    f"{c['name']} [{_COMPANY_STATUS_LABELS.get(c.get('status', 'active'), c.get('status'))}"
                    + (" | Chờ duyệt hủy" if c.get("cancel_request_status") == "pending" else "")
                    + f"] — {c['id'][:8]}"
                ): c
                for c in companies
            }
            chosen_label = st.selectbox("Chọn doanh nghiệp để xem chi tiết & điều hành:", list(co_options.keys()), key="plat_co_select")
            target = co_options[chosen_label]
            cid = target["id"]
            cur_status = target.get("status") or "active"

            mem_cnt = (target.get("company_members") or [{}])[0].get("count", 0) if target.get("company_members") else 0
            doc_cnt = (target.get("company_documents") or [{}])[0].get("count", 0) if target.get("company_documents") else 0

            cur_ent_enabled = bool(target.get("enterprise_enabled", False))
            with st.container(border=True):
                st.markdown(f"#### 🏢 {escape(target.get('name') or '')}")
                dc1, dc2, dc3, dc4 = st.columns(4)
                dc1.metric("Trạng thái", _COMPANY_STATUS_LABELS.get(cur_status, cur_status))
                dc2.metric("Quyền Enterprise (VIP)", "Đã kích hoạt" if cur_ent_enabled else "Chưa bật")
                dc3.metric("Số nhân viên", f"{mem_cnt} / {int(target.get('max_members') or 50)}")
                dc4.metric("Số tài liệu", f"{doc_cnt:,}")
                st.caption(
                    f"**Mã DN:** `{target.get('company_code') or '—'}` · **Slug:** `{target.get('slug') or '—'}` · "
                    f"**MST:** {target.get('tax_code') or '—'} · **Đại diện:** {target.get('representative_name') or '—'} · "
                    f"**Địa chỉ:** {target.get('address') or '—'}"
                )

            if target.get("cancel_request_status") == "pending":
                with st.container(border=True):
                    st.markdown("#### 🚫 Yêu cầu Hủy đăng ký Doanh nghiệp (Chờ duyệt & hủy quyền)")
                    st.error(
                        f"Doanh nghiệp **{target.get('name', '')}** đã gửi yêu cầu hủy đăng ký vào lúc **{_fmt_dt(target.get('cancel_requested_at'))}**. "
                        "Khi phê duyệt hủy, hệ thống sẽ **thu hồi quyền Enterprise (VIP)**, chuyển doanh nghiệp sang **Ngừng hoạt động (`inactive`)** và khóa toàn bộ thành viên doanh nghiệp."
                    )
                    if target.get("cancel_request_reason"):
                        st.write(f"**Lý do từ doanh nghiệp:** {target.get('cancel_request_reason')}")
                    cancel_review_note = st.text_input("Ghi chú duyệt / từ chối hủy (tùy chọn)", key=f"plat_cancel_note_{cid}")
                    cc1, cc2 = st.columns(2)
                    with cc1:
                        if st.button("✅ Duyệt hủy & Hủy quyền", type="primary", use_container_width=True, key=f"plat_app_cancel_btn_{cid}"):
                            ok, msg = review_company_cancellation_platform(cid, "approve", current_admin_id, current_admin_email, cancel_review_note)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    with cc2:
                        if st.button("❌ Từ chối yêu cầu hủy", use_container_width=True, key=f"plat_rej_cancel_btn_{cid}"):
                            ok, msg = review_company_cancellation_platform(cid, "reject", current_admin_id, current_admin_email, cancel_review_note)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

            if cur_status == "pending":
                with st.container(border=True):
                    st.markdown("#### ✅ Phê duyệt yêu cầu đăng ký Doanh nghiệp")
                    st.warning("Doanh nghiệp này đang ở trạng thái **Chờ xác nhận**. Khi được phê duyệt, doanh nghiệp sẽ kích hoạt và người tạo nắm vai trò Quản trị viên doanh nghiệp.")
                    approve_note = st.text_input("Ghi chú phê duyệt / lý do từ chối (tùy chọn)", key=f"plat_app_note_{cid}")
                    ap1, ap2 = st.columns(2)
                    with ap1:
                        if st.button("✅ Phê duyệt & Kích hoạt", type="primary", use_container_width=True, key=f"plat_app_btn_{cid}"):
                            ok, msg = approve_or_reject_company_platform(cid, "approve", current_admin_id, current_admin_email, approve_note)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    with ap2:
                        if st.button("❌ Từ chối yêu cầu", use_container_width=True, key=f"plat_rej_btn_{cid}"):
                            ok, msg = approve_or_reject_company_platform(cid, "reject", current_admin_id, current_admin_email, approve_note)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

            col_edit, col_lock = st.columns([1.35, 1], gap="medium")
            with col_edit:
                with st.container(border=True):
                    st.markdown("#### ✏️ Chỉnh sửa thông tin doanh nghiệp")
                    with st.form(f"plat_edit_co_form_{cid}"):
                        e_name = st.text_input("Tên doanh nghiệp", value=target.get("name") or "")
                        ec1, ec2 = st.columns(2)
                        with ec1:
                            e_code = st.text_input("Mã doanh nghiệp", value=target.get("company_code") or "")
                            e_tax = st.text_input("Mã số thuế", value=target.get("tax_code") or "")
                            e_email = st.text_input("Email liên hệ", value=target.get("contact_email") or "")
                        with ec2:
                            e_rep = st.text_input("Người đại diện", value=target.get("representative_name") or "")
                            e_ind = st.text_input("Ngành nghề", value=target.get("industry") or "")
                            e_phone = st.text_input("Số điện thoại", value=target.get("contact_phone") or "")
                        e_addr = st.text_input("Địa chỉ", value=target.get("address") or "")
                        e_logo = st.text_input("URL Logo (tùy chọn)", value=target.get("logo_url") or "")
                        e_max = st.number_input("Giới hạn số nhân viên", min_value=1, max_value=10000, value=int(target.get("max_members") or 50))
                        save_co = st.form_submit_button("Lưu thông tin", type="primary", use_container_width=True)

                    if save_co:
                        ok, msg = update_company_platform(
                            cid,
                            {
                                "name": e_name.strip(),
                                "company_code": e_code.strip().upper() or None,
                                "tax_code": e_tax.strip() or None,
                                "representative_name": e_rep.strip() or None,
                                "industry": e_ind.strip() or None,
                                "address": e_addr.strip() or None,
                                "logo_url": e_logo.strip() or None,
                                "contact_email": e_email.strip() or None,
                                "contact_phone": e_phone.strip() or None,
                                "max_members": int(e_max),
                            },
                            actor_id=current_admin_id,
                            actor_email=current_admin_email,
                        )
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

            with col_lock:
                with st.container(border=True):
                    st.markdown("#### 🔐 Điều chỉnh trạng thái & Enterprise (VIP)")
                    st.write(f"Doanh nghiệp: **{target.get('name')}**")
                    st.write(f"Trạng thái hiện tại: **{_COMPANY_STATUS_LABELS.get(cur_status, cur_status)}**")
                    st.write(
                        f"Quyền Enterprise (VIP): **{'Đã mở khóa' if cur_ent_enabled else 'Chưa kích hoạt'}**"
                        + (f" (từ {_fmt_dt(target.get('enterprise_enabled_at'))})" if cur_ent_enabled and target.get("enterprise_enabled_at") else "")
                    )
                    if cur_ent_enabled:
                        if st.button("⛔ Thu hồi quyền Enterprise (VIP)", key=f"plat_revoke_ent_{cid}", use_container_width=True):
                            ok, msg = set_company_enterprise_access_platform(cid, False, current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    elif cur_status == "active":
                        if st.button("⭐ Kích hoạt quyền Enterprise (VIP)", key=f"plat_enable_ent_{cid}", type="primary", use_container_width=True):
                            ok, msg = set_company_enterprise_access_platform(cid, True, current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    else:
                        st.caption("Doanh nghiệp cần được phê duyệt (active) trước khi bật Enterprise (VIP).")
                    st.divider()
                    st.caption("Khi tạm khóa hoặc ngừng hoạt động, toàn bộ nhân viên và quản trị viên doanh nghiệp này không thể truy cập dữ liệu công ty.")
                    if cur_status != "active":
                        if st.button("🔓 Kích hoạt / Mở khóa", key=f"plat_unlock_co_{cid}", type="primary", use_container_width=True):
                            ok, msg = toggle_company_status_platform(cid, "active", current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    if cur_status != "locked":
                        if st.button("🔒 Tạm khóa doanh nghiệp", key=f"plat_lock_co_{cid}", use_container_width=True):
                            ok, msg = toggle_company_status_platform(cid, "locked", current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    if cur_status != "inactive":
                        if st.button("⛔ Ngừng hoạt động", key=f"plat_inact_co_{cid}", use_container_width=True):
                            ok, msg = toggle_company_status_platform(cid, "inactive", current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

            # Hoạt động & nhân sự gần đây của doanh nghiệp đang xem
            with st.container(border=True):
                st.markdown("#### 📋 Nhân sự & Nhật ký hoạt động của Doanh nghiệp")
                co_members = fetch_all_company_members_platform(company_id=cid)
                co_logs = fetch_platform_audit_logs(company_id=cid, limit=100)
                st.caption(f"Nhân viên trực thuộc ({len(co_members)}) · Nhật ký gần nhất ({len(co_logs)})")
                if co_members:
                    st.dataframe(
                        pd.DataFrame([
                            {
                                "Email": (m.get("user_profiles") or {}).get("email", "—"),
                                "Họ tên": (m.get("user_profiles") or {}).get("full_name") or "—",
                                "Phòng ban": (m.get("departments") or {}).get("name") or "Chưa gán",
                                "Vai trò DN": (m.get("company_roles") or {}).get("name", "—"),
                                "Trạng thái": m.get("status", "active"),
                            }
                            for m in co_members
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )
                if co_logs:
                    st.dataframe(
                        pd.DataFrame([
                            {
                                "Thời gian": _fmt_dt(l.get("created_at")),
                                "Người thực hiện": l.get("actor_email") or "—",
                                "Hành động": l.get("action") or "",
                                "Trạng thái": l.get("status") or "success",
                                "Đối tượng": l.get("target_type") or "—",
                            }
                            for l in co_logs
                        ]),
                        use_container_width=True,
                        hide_index=True,
                    )

    with tab_create:
        with st.container(border=True):
            st.markdown("#### ➕ Tạo Doanh nghiệp mới trên nền tảng")
            st.caption("Hệ thống tự động khởi tạo phòng ban mặc định và 4 vai trò chuẩn (Quản trị viên doanh nghiệp, Nhân viên xử lý hồ sơ nhân sự, Nhân viên phân tích tài liệu, Người xem).")
            owner_choices = {"— Chưa gán quản trị viên —": None}
            for p in profiles:
                owner_choices[f"{p.get('full_name') or p['email']} ({p['email']})"] = p["id"]

            with st.form("plat_create_co_form", clear_on_submit=True):
                c_name = st.text_input("Tên doanh nghiệp *", placeholder="Công ty TNHH Giải pháp Tài liệu ABC")
                c1, c2 = st.columns(2)
                with c1:
                    c_code = st.text_input("Mã doanh nghiệp", placeholder="ABC-CORP")
                    c_tax = st.text_input("Mã số thuế", placeholder="0101234567")
                    c_email = st.text_input("Email liên hệ", placeholder="contact@abc.vn")
                with c2:
                    c_rep = st.text_input("Người đại diện", placeholder="Nguyễn Văn A")
                    c_ind = st.text_input("Ngành nghề", placeholder="Tài chính / Nhân sự / Công nghệ")
                    c_phone = st.text_input("Số điện thoại", placeholder="0901234567")
                c_addr = st.text_input("Địa chỉ trụ sở", placeholder="Quận 1, TP. Hồ Chí Minh")
                c_max = st.number_input("Số nhân viên tối đa", min_value=1, max_value=10000, value=50)
                c_ent_vip = st.checkbox("Kích hoạt sẵn quyền Enterprise (VIP) ngay khi tạo", value=False)
                c_owner = st.selectbox("Chỉ định Quản trị viên doanh nghiệp đầu tiên", list(owner_choices.keys()))
                submitted = st.form_submit_button("Tạo Doanh nghiệp", type="primary")

            if submitted:
                ok, msg = create_company_platform(
                    name=c_name,
                    company_code=c_code,
                    tax_code=c_tax,
                    representative_name=c_rep,
                    address=c_addr,
                    industry=c_ind,
                    contact_email=c_email,
                    contact_phone=c_phone,
                    max_members=int(c_max),
                    owner_user_id=owner_choices[c_owner],
                    actor_id=current_admin_id,
                    actor_email=current_admin_email,
                    enterprise_enabled=bool(c_ent_vip),
                )
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def show_platform_company_members(
    companies: List[Dict[str, Any]],
    members: List[Dict[str, Any]],
    profiles: List[Dict[str, Any]],
    audit_logs: List[Dict[str, Any]],
    current_admin_id: str,
    current_admin_email: str,
) -> None:
    """Quản trị viên hệ thống: Quản lý nhân viên thuộc mọi doanh nghiệp & giám sát Audit Logs."""
    render_page_header(
        title="Nhân viên & Nhật ký Doanh nghiệp",
        description="Tra cứu nhân viên thuộc tất cả doanh nghiệp, xem chi tiết tài khoản, khóa/mở khóa, xem lịch sử hoạt động và giám sát audit toàn hệ thống.",
        breadcrumb="PLATFORM ADMIN / ENTERPRISE MEMBERS",
        badges=[
            {"text": f"{len(members)} Thành viên", "type": "indigo"},
            {"text": f"{len(audit_logs)} Audit Events", "type": "neutral"},
        ],
        icon="shield",
    )

    tab_mem, tab_assign, tab_audit = st.tabs(["Nhân viên các Doanh nghiệp", "Gán tài khoản vào Doanh nghiệp", "Nhật ký Doanh nghiệp"])

    with tab_mem:
        co_filter_opts = {"Tất cả doanh nghiệp": None}
        for c in companies:
            co_filter_opts[c["name"]] = c["id"]

        fc1, fc2 = st.columns([1, 1.4])
        with fc1:
            sel_co_name = st.selectbox("Lọc theo Doanh nghiệp", list(co_filter_opts.keys()), key="plat_mem_co_filter")
            sel_co_id = co_filter_opts[sel_co_name]
        with fc2:
            mem_q = st.text_input("Tìm nhân viên (Tên, Email, Doanh nghiệp, Vai trò)", placeholder="Nhập từ khóa...", key="plat_mem_search").strip().lower()

        filtered_m = []
        for m in members:
            if sel_co_id and m.get("company_id") != sel_co_id:
                continue
            up = m.get("user_profiles") or {}
            cr = m.get("company_roles") or {}
            dp = m.get("departments") or {}
            co = m.get("companies") or {}
            if mem_q:
                hay = f"{up.get('email','')} {up.get('full_name','')} {cr.get('name','')} {dp.get('name','')} {co.get('name','')}".lower()
                if mem_q not in hay:
                    continue
            filtered_m.append(m)

        if not filtered_m:
            render_empty_state(icon="shield", title="Chưa có nhân viên nào phù hợp", description="Hãy gán tài khoản vào doanh nghiệp hoặc đổi bộ lọc.")
        else:
            df_m = pd.DataFrame(
                [
                    {
                        "Doanh nghiệp": (m.get("companies") or {}).get("name", "—"),
                        "Email": (m.get("user_profiles") or {}).get("email", "—"),
                        "Họ tên": (m.get("user_profiles") or {}).get("full_name") or "—",
                        "Phòng ban": (m.get("departments") or {}).get("name") or "Chưa gán",
                        "Vai trò DN": (m.get("company_roles") or {}).get("name", "—"),
                        "Trạng thái TV": m.get("status", "active"),
                        "Tài khoản": "Hoạt động" if (m.get("user_profiles") or {}).get("is_active", True) else "Đã khóa",
                        "Ngày tham gia": _fmt_dt(m.get("joined_at")),
                    }
                    for m in filtered_m
                ]
            )
            st.dataframe(df_m, use_container_width=True, hide_index=True)

            st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
            m_opts = {
                f"[{(m.get('companies') or {}).get('name', '')}] {(m.get('user_profiles') or {}).get('email', '')} — {(m.get('company_roles') or {}).get('name', '')}": m
                for m in filtered_m
            }
            chosen_m_lbl = st.selectbox("Chọn nhân viên để xem chi tiết & điều chỉnh:", list(m_opts.keys()), key="plat_edit_mem_select")
            chosen_m = m_opts[chosen_m_lbl]
            m_cid = chosen_m["company_id"]
            target_uid = chosen_m["user_id"]
            target_profile = next((p for p in profiles if p.get("id") == target_uid), chosen_m.get("user_profiles") or {})
            user_companies = [m for m in members if m.get("user_id") == target_uid]

            col_detail, col_edit_mem = st.columns([1.05, 1.15], gap="medium")
            with col_detail:
                with st.container(border=True):
                    st.markdown("#### 👤 Chi tiết Tài khoản & Doanh nghiệp tham gia")
                    acc_active = bool(target_profile.get("is_active", True))
                    st.write(f"**Họ tên:** {target_profile.get('full_name') or '—'}")
                    st.write(f"**Email:** {target_profile.get('email') or '—'}")
                    st.write(
                        f"**Quyền hệ thống (`user_profiles.role`):** `{target_profile.get('role', 'user')}` · "
                        f"**Trạng thái TK:** {'Hoạt động' if acc_active else 'Đã khóa'}"
                    )
                    st.caption(
                        f"Tổng lượt dùng AI: **{int(target_profile.get('total_feature_uses') or 0):,}** · "
                        f"Đăng nhập gần nhất: **{_fmt_dt(target_profile.get('last_login_at'))}**"
                    )

                    is_self_acc = target_uid == current_admin_id
                    if st.button(
                        "🔒 Khóa tài khoản toàn hệ thống" if acc_active else "🔓 Mở khóa tài khoản toàn hệ thống",
                        disabled=is_self_acc,
                        key=f"plat_mem_toggle_acc_{target_uid}",
                        use_container_width=True,
                    ):
                        ok, msg = update_user_active_status(
                            target_uid,
                            not acc_active,
                            actor_id=current_admin_id,
                            actor_email=current_admin_email,
                        )
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

                    st.markdown(f"**Doanh nghiệp đang tham gia ({len(user_companies)}):**")
                    for uc in user_companies:
                        st.caption(
                            f"• **{(uc.get('companies') or {}).get('name', '—')}** — "
                            f"Vai trò: {(uc.get('company_roles') or {}).get('name', '—')} "
                            f"({uc.get('status', 'active')})"
                        )

            with col_edit_mem:
                with st.container(border=True):
                    st.markdown("#### ⚙️ Điều chỉnh vai trò / phòng ban / trạng thái tại Doanh nghiệp")
                    roles = fetch_company_roles_platform(m_cid)
                    depts = fetch_company_departments_platform(m_cid)

                    role_map = {r["name"]: r["id"] for r in roles}
                    dept_map = {"— Không thuộc phòng ban —": None}
                    for d in depts:
                        dept_map[d["name"]] = d["id"]

                    cur_role_name = next((r["name"] for r in roles if r["id"] == chosen_m.get("role_id")), next(iter(role_map), ""))
                    cur_dept_name = next((d["name"] for d in depts if d["id"] == chosen_m.get("department_id")), "— Không thuộc phòng ban —")

                    new_role_name = st.selectbox("Vai trò trong doanh nghiệp", list(role_map.keys()), index=list(role_map.keys()).index(cur_role_name) if cur_role_name in role_map else 0, key="plat_mem_role")
                    new_dept_name = st.selectbox("Phòng ban", list(dept_map.keys()), index=list(dept_map.keys()).index(cur_dept_name) if cur_dept_name in dept_map else 0, key="plat_mem_dept")
                    status_opts = ["active", "suspended", "inactive"]
                    cur_st_idx = status_opts.index(chosen_m.get("status")) if chosen_m.get("status") in status_opts else 0
                    new_status = st.selectbox("Trạng thái thành viên", status_opts, index=cur_st_idx, key="plat_mem_status")

                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button("💾 Lưu thay đổi", type="primary", use_container_width=True, key="plat_save_mem_btn"):
                            ok, msg = assign_or_update_member_platform(
                                company_id=m_cid,
                                user_id=target_uid,
                                role_id=role_map[new_role_name],
                                department_id=dept_map[new_dept_name],
                                status=new_status,
                                actor_id=current_admin_id,
                                actor_email=current_admin_email,
                            )
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    with b2:
                        if st.button("🗑️ Gỡ khỏi doanh nghiệp", use_container_width=True, key="plat_del_mem_btn"):
                            ok, msg = remove_member_platform(m_cid, chosen_m["id"], current_admin_id, current_admin_email)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

            with st.container(border=True):
                st.markdown("#### 📜 Lịch sử hoạt động của tài khoản đang chọn")
                u_hist = fetch_user_activity_history_platform(target_uid, limit=50)
                h1, h2 = st.columns(2)
                with h1:
                    st.caption(f"Sử dụng tính năng AI ({len(u_hist['feature_logs'])})")
                    if u_hist["feature_logs"]:
                        st.dataframe(
                            pd.DataFrame([
                                {
                                    "Thời gian": _fmt_dt(x.get("created_at")),
                                    "Tính năng": x.get("feature_name", ""),
                                    "Doanh nghiệp": (x.get("companies") or {}).get("name") or "Cá nhân",
                                    "Trạng thái": x.get("status", "success"),
                                }
                                for x in u_hist["feature_logs"]
                            ]),
                            use_container_width=True,
                            hide_index=True,
                        )
                    else:
                        st.caption("Chưa có lượt sử dụng AI nào.")
                with h2:
                    st.caption(f"Thao tác quản trị / tài liệu ({len(u_hist['audit_logs'])})")
                    if u_hist["audit_logs"]:
                        st.dataframe(
                            pd.DataFrame([
                                {
                                    "Thời gian": _fmt_dt(x.get("created_at")),
                                    "Doanh nghiệp": (x.get("companies") or {}).get("name") or "Nền tảng",
                                    "Hành động": x.get("action", ""),
                                    "Trạng thái": x.get("status", "success"),
                                }
                                for x in u_hist["audit_logs"]
                            ]),
                            use_container_width=True,
                            hide_index=True,
                        )
                    else:
                        st.caption("Chưa có thao tác audit nào.")

    with tab_assign:
        with st.container(border=True):
            st.markdown("#### ➕ Gán tài khoản người dùng vào Doanh nghiệp")
            if not companies or not profiles:
                st.info("Cần có ít nhất 1 doanh nghiệp và 1 tài khoản người dùng.")
            else:
                co_map = {c["name"]: c["id"] for c in companies}
                sel_co_assign = st.selectbox("Chọn Doanh nghiệp", list(co_map.keys()), key="plat_assign_co")
                assign_cid = co_map[sel_co_assign]
                assign_roles = fetch_company_roles_platform(assign_cid)
                assign_depts = fetch_company_departments_platform(assign_cid)

                user_map = {f"{p.get('full_name') or p['email']} ({p['email']})": p["id"] for p in profiles}
                r_map = {r["name"]: r["id"] for r in assign_roles}
                d_map = {"— Không thuộc phòng ban —": None}
                for d in assign_depts:
                    d_map[d["name"]] = d["id"]

                sel_u = st.selectbox("Chọn tài khoản người dùng", list(user_map.keys()), key="plat_assign_user")
                sel_r = st.selectbox("Chọn vai trò", list(r_map.keys()), key="plat_assign_role") if r_map else None
                sel_d = st.selectbox("Chọn phòng ban", list(d_map.keys()), key="plat_assign_dept")

                if st.button("Gán vào Doanh nghiệp", type="primary", disabled=not sel_r, key="plat_assign_submit"):
                    ok, msg = assign_or_update_member_platform(
                        company_id=assign_cid,
                        user_id=user_map[sel_u],
                        role_id=r_map[sel_r],
                        department_id=d_map[sel_d],
                        status="active",
                        actor_id=current_admin_id,
                        actor_email=current_admin_email,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    with tab_audit:
        if not audit_logs:
            render_empty_state(icon="shield", title="Chưa có nhật ký quản trị doanh nghiệp", description="Mọi thao tác tạo doanh nghiệp, phân quyền, tải/xóa tài liệu sẽ được ghi lại tại đây.")
        else:
            df_audit = pd.DataFrame(
                [
                    {
                        "Thời gian": _fmt_dt(a.get("created_at")),
                        "Doanh nghiệp": (a.get("companies") or {}).get("name", "Nền tảng"),
                        "Người thực hiện": a.get("actor_email") or str(a.get("actor_user_id") or "—"),
                        "Hành động": a.get("action", ""),
                        "Trạng thái": a.get("status", "success"),
                        "Đối tượng": a.get("target_type", ""),
                        "Chi tiết": str(a.get("details") or {}),
                    }
                    for a in audit_logs
                ]
            )
            st.dataframe(df_audit, use_container_width=True, hide_index=True, height=460)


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
        st.markdown('<div class="sd-nav-group-label">Quản trị Hệ thống</div>', unsafe_allow_html=True)

        for item in admin_nav_items:
            if item.get("group") == "enterprise":
                continue
            is_active = item["key"] == active_key
            if st.button(
                item["label"],
                key=f"admin_nav_btn_{item['key']}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if not is_active:
                    st.switch_page(item["page"])

        enterprise_items = [item for item in admin_nav_items if item.get("group") == "enterprise"]
        if enterprise_items:
            st.markdown('<div class="sd-nav-group-label">Quản trị Doanh nghiệp</div>', unsafe_allow_html=True)
            for item in enterprise_items:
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
