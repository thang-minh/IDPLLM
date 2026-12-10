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
    create_user_account_as_admin,
    delete_feedback_record,
    delete_user_account,
    fetch_all_feedbacks,
    fetch_all_user_feature_counts,
    fetch_all_user_profiles,
    fetch_feedback_attachments,
    fetch_recent_usage_logs,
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
