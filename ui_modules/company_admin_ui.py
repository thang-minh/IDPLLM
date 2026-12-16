# ui_modules/company_admin_ui.py
"""
Giao diện Quản trị Doanh nghiệp (Cấp Doanh nghiệp) trong SmartDoc AI.
Phạm vi được giới hạn chặt chẽ trong doanh nghiệp mà người dùng có quyền quản trị.
"""

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from logic.company_service import (
    CUSTOM_ROLE_PRESETS,
    PERMISSION_CATALOG,
    PERMISSION_GROUPS,
    add_member_by_email,
    check_member_effective_permission,
    clone_company_role,
    create_department,
    delete_company_role,
    delete_department,
    delete_member_permission_override,
    fetch_company_audit_logs,
    fetch_company_departments,
    fetch_company_invitations,
    fetch_company_member_permissions,
    fetch_company_members,
    fetch_company_roles,
    fetch_permissions_catalog,
    get_effective_permissions,
    invite_member_to_company,
    is_company_admin_member,
    remove_company_member,
    require_permission,
    revoke_company_invitation,
    transfer_company_admin_role,
    update_company_info,
    update_company_member,
    update_department,
    upsert_company_role,
    upsert_member_permission_override,
)
from logic.security_service import is_company_enterprise_eligible
from ui_utils.ui_components import render_empty_state, render_page_header


def _fmt_dt(iso_str: Any) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)[:16]


def show_company_admin_ui(membership: Dict[str, Any]) -> None:
    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        st.error(f"⛔ {elig_msg}")
        return
    if not membership or not is_company_admin_member(membership):
        st.error("Bạn không có quyền Quản trị doanh nghiệp trong không gian làm việc hiện tại.")
        return

    company = membership.get("companies") or {}
    company_id = membership.get("company_id") or company.get("id")
    company_name = company.get("name", "Doanh nghiệp")
    perms = get_effective_permissions(membership)

    user = st.session_state.get("auth_user") or {}
    profile = st.session_state.get("auth_profile") or {}
    access_token = st.session_state.get("auth_access_token") or ""
    actor_id = user.get("id") or ""
    actor_email = profile.get("email") or user.get("email") or ""

    render_page_header(
        title=f"Quản trị Doanh nghiệp · {company_name}",
        description="Quản lý phòng ban, mời nhân viên, thiết lập vai trò tùy chỉnh và theo dõi nhật ký hoạt động trong phạm vi doanh nghiệp.",
        breadcrumb="QUẢN TRỊ DOANH NGHIỆP / WORKSPACE ADMIN",
        badges=[
            {"text": company.get("status", "active").upper(), "type": "success" if company.get("status") == "active" else "danger"},
            {"text": (membership.get("company_roles") or {}).get("name", "Admin"), "type": "indigo"},
        ],
        icon="shield",
    )

    if company.get("status") != "active":
        st.error("Doanh nghiệp này hiện đang bị Quản trị viên nền tảng khóa. Vui lòng liên hệ Quản trị viên hệ thống.")
        return

    departments = fetch_company_departments(company_id, access_token)
    roles = fetch_company_roles(company_id, access_token)
    members = fetch_company_members(company_id, access_token)
    invitations = fetch_company_invitations(company_id, access_token)

    tab_titles: List[str] = []
    if perms.get("manage_departments") or perms.get("manage_members"):
        tab_titles.append("Phòng ban")
    if any(perms.get(k) for k in ("manage_members", "member_invite", "member_suspend", "role_assign")):
        tab_titles.append("Nhân viên & Lời mời")
    if any(perms.get(k) for k in ("role_view", "role_create", "role_edit", "role_delete", "manage_roles", "manage_company")):
        tab_titles.append("Vai trò & Quyền hạn (RBAC)")
    if any(perms.get(k) for k in ("view_company_logs", "view_processing_history", "view_company_reports")):
        tab_titles.append("Nhật ký hoạt động")
    if perms.get("company_edit") or perms.get("manage_company") or perms.get("company_view"):
        tab_titles.append("Thông tin doanh nghiệp")

    if not tab_titles:
        st.info("Vai trò hiện tại không có mục quản trị khả dụng.")
        return

    tabs = st.tabs(tab_titles)
    tab_map = dict(zip(tab_titles, tabs))

    member_user_map = {"— Chưa chỉ định —": None}
    for m in members:
        up_m = m.get("user_profiles") or {}
        if up_m.get("id"):
            member_user_map[f"{up_m.get('full_name') or up_m.get('email', '')} ({up_m.get('email', '')})"] = up_m["id"]

    # =========================================================
    # TAB 1: QUẢN LÝ PHÒNG BAN
    # =========================================================
    if "Phòng ban" in tab_map:
        with tab_map["Phòng ban"]:
            col_dlist, col_dform = st.columns([1.25, 1], gap="medium")
            user_name_by_id = {
                (m.get("user_profiles") or {}).get("id"): ((m.get("user_profiles") or {}).get("full_name") or (m.get("user_profiles") or {}).get("email", "—"))
                for m in members
                if (m.get("user_profiles") or {}).get("id")
            }

            with col_dlist:
                with st.container(border=True):
                    st.markdown(f"#### 🏢 Danh sách Phòng ban ({len(departments)})")
                    if not departments:
                        render_empty_state(icon="layers", title="Chưa có phòng ban nào", description="Tạo phòng ban đầu tiên để phân nhóm nhân viên và tài liệu.")
                    else:
                        df_d = pd.DataFrame(
                            [
                                {
                                    "Tên phòng ban": d["name"],
                                    "Mã PB": d.get("code") or "—",
                                    "Quản lý": user_name_by_id.get(d.get("manager_user_id"), "—"),
                                    "Trạng thái": "Hoạt động" if d.get("status", "active") == "active" else "Ngừng",
                                    "Mô tả": d.get("description") or "—",
                                }
                                for d in departments
                            ]
                        )
                        st.dataframe(df_d, use_container_width=True, hide_index=True)

            with col_dform:
                if perms.get("manage_departments"):
                    with st.container(border=True):
                        st.markdown("#### ➕ Tạo Phòng ban mới")
                        with st.form(f"co_add_dept_{company_id}", clear_on_submit=True):
                            d_name = st.text_input("Tên phòng ban *", placeholder="Ví dụ: Phòng Nhân sự (HR)")
                            d_code = st.text_input("Mã phòng ban", placeholder="HR")
                            d_mgr = st.selectbox("Người quản lý phòng ban", list(member_user_map.keys()))
                            d_desc = st.text_input("Mô tả ngắn", placeholder="Xử lý hợp đồng & hồ sơ ứng viên")
                            if st.form_submit_button("Tạo phòng ban", type="primary", use_container_width=True):
                                ok, msg = create_department(
                                    company_id,
                                    access_token,
                                    d_name,
                                    d_desc,
                                    actor_id,
                                    actor_email,
                                    code=d_code,
                                    manager_user_id=member_user_map[d_mgr],
                                )
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

                    if departments:
                        with st.container(border=True):
                            st.markdown("#### ✏️ Chỉnh sửa Phòng ban")
                            edit_d_map = {d["name"]: d for d in departments}
                            sel_d_name = st.selectbox("Chọn phòng ban", list(edit_d_map.keys()), key="co_edit_dept_sel")
                            sel_d_obj = edit_d_map[sel_d_name]
                            cur_mgr_lbl = next(
                                (lbl for lbl, uid in member_user_map.items() if uid == sel_d_obj.get("manager_user_id")),
                                "— Chưa chỉ định —",
                            )
                            with st.form(f"co_edit_dept_form_{sel_d_obj['id']}"):
                                ed_name = st.text_input("Tên phòng ban *", value=sel_d_obj.get("name") or "")
                                ed_code = st.text_input("Mã phòng ban", value=sel_d_obj.get("code") or "")
                                ed_mgr = st.selectbox("Người quản lý", list(member_user_map.keys()), index=list(member_user_map.keys()).index(cur_mgr_lbl))
                                ed_status = st.selectbox("Trạng thái", ["active", "inactive"], index=0 if sel_d_obj.get("status", "active") == "active" else 1)
                                ed_desc = st.text_input("Mô tả", value=sel_d_obj.get("description") or "")
                                save_dept = st.form_submit_button("Lưu phòng ban", type="primary", use_container_width=True)

                            if save_dept:
                                ok, msg = update_department(
                                    company_id=company_id,
                                    dept_id=sel_d_obj["id"],
                                    access_token=access_token,
                                    name=ed_name,
                                    description=ed_desc,
                                    code=ed_code,
                                    manager_user_id=member_user_map[ed_mgr],
                                    status=ed_status,
                                    actor_id=actor_id,
                                    actor_email=actor_email,
                                )
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

                            if len(departments) > 1:
                                if st.button("🗑️ Xóa phòng ban này", key=f"co_del_dept_{sel_d_obj['id']}", use_container_width=True):
                                    ok, msg = delete_department(company_id, sel_d_obj["id"], access_token, actor_id, actor_email)
                                    if ok:
                                        st.success(msg)
                                        st.rerun()
                                    else:
                                        st.error(msg)
                else:
                    st.info("Vai trò của bạn chỉ có quyền xem danh sách phòng ban.")

    # =========================================================
    # TAB 2: NHÂN VIÊN & LỜI MỜI
    # =========================================================
    if "Nhân viên & Lời mời" in tab_map:
        with tab_map["Nhân viên & Lời mời"]:
            role_opts = {r["name"]: r["id"] for r in roles}
            dept_opts = {"— Không gán phòng ban —": None}
            for d in departments:
                if d.get("status", "active") == "active":
                    dept_opts[d["name"]] = d["id"]

            col_add, col_invs = st.columns([1.05, 1.15], gap="medium")
            can_invite = perms.get("member_invite") or perms.get("manage_members")
            can_assign_role = perms.get("role_assign") or perms.get("manage_members")
            can_suspend = perms.get("member_suspend") or perms.get("manage_members")

            with col_add:
                with st.container(border=True):
                    st.markdown("#### ✉️ Thêm hoặc Mời Nhân viên")
                    if not can_invite:
                        st.info("Vai trò của bạn chưa được cấp quyền mời/thêm nhân viên (`member_invite`).")
                    else:
                        with st.form(f"co_invite_member_{company_id}", clear_on_submit=True):
                            inv_mode = st.radio(
                                "Hình thức thêm nhân sự",
                                ["Gửi lời mời (nhân viên tự xác nhận)", "Thêm trực tiếp (email đã có tài khoản)"],
                                horizontal=False,
                            )
                            inv_email = st.text_input("Email nhân viên *", placeholder="nhanvien@congty.com")
                            inv_role = st.selectbox("Vai trò được cấp", list(role_opts.keys())) if role_opts else None
                            inv_dept = st.selectbox("Phòng ban", list(dept_opts.keys()))
                            if st.form_submit_button("Thực hiện", type="primary", use_container_width=True):
                                if not inv_role:
                                    st.warning("Chưa có vai trò nào trong doanh nghiệp.")
                                elif inv_mode.startswith("Thêm trực tiếp"):
                                    ok, msg = add_member_by_email(
                                        company_id=company_id,
                                        access_token=access_token,
                                        email=inv_email,
                                        role_id=role_opts[inv_role],
                                        department_id=dept_opts[inv_dept],
                                        actor_id=actor_id,
                                        actor_email=actor_email,
                                    )
                                    if ok:
                                        st.success(msg)
                                        st.rerun()
                                    else:
                                        st.error(msg)
                                else:
                                    ok, msg = invite_member_to_company(
                                        company_id=company_id,
                                        access_token=access_token,
                                        email=inv_email,
                                        role_id=role_opts[inv_role],
                                        department_id=dept_opts[inv_dept],
                                        actor_id=actor_id,
                                        actor_email=actor_email,
                                    )
                                    if ok:
                                        st.success(msg)
                                        st.rerun()
                                    else:
                                        st.error(msg)

            with col_invs:
                with st.container(border=True):
                    st.markdown(f"#### 📬 Theo dõi Lời mời ({len(invitations)})")
                    if not invitations:
                        st.caption("Chưa có lời mời nào được gửi.")
                    else:
                        inv_status_map = {"pending": "Chờ xác nhận", "accepted": "Đã tham gia", "revoked": "Đã thu hồi/Từ chối"}
                        st.dataframe(
                            pd.DataFrame([
                                {
                                    "Email": i.get("email", ""),
                                    "Vai trò": (i.get("company_roles") or {}).get("name", "—"),
                                    "Phòng ban": (i.get("departments") or {}).get("name") or "—",
                                    "Trạng thái": inv_status_map.get(i.get("status", ""), i.get("status", "")),
                                    "Hết hạn": _fmt_dt(i.get("expires_at")),
                                }
                                for i in invitations
                            ]),
                            use_container_width=True,
                            hide_index=True,
                        )
                        pending_invs = [i for i in invitations if i.get("status") == "pending"]
                        if pending_invs:
                            rev_opts = {f"{i['email']} ({(i.get('company_roles') or {}).get('name', '')})": i["id"] for i in pending_invs}
                            rc1, rc2 = st.columns([1.8, 1])
                            with rc1:
                                sel_rev = st.selectbox("Thu hồi lời mời đang chờ", list(rev_opts.keys()), key="co_rev_inv_sel")
                            with rc2:
                                st.markdown("<div style='height: 27px;'></div>", unsafe_allow_html=True)
                                if st.button("Thu hồi", key="co_rev_inv_btn", use_container_width=True):
                                    ok, msg = revoke_company_invitation(company_id, rev_opts[sel_rev], access_token, actor_id, actor_email)
                                    if ok:
                                        st.success(msg)
                                        st.rerun()
                                    else:
                                        st.error(msg)

            st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
            with st.container(border=True):
                max_m = int(company.get("max_members") or 50)
                st.markdown(f"#### 👥 Danh sách Nhân viên ({len(members)} / {max_m})")
                if not members:
                    render_empty_state(icon="shield", title="Chưa có nhân viên nào", description="Hãy thêm hoặc mời nhân viên ở khung phía trên.")
                else:
                    mem_q = st.text_input("Tìm nhân viên theo tên, email hoặc phòng ban", placeholder="Nhập từ khóa...", key="co_mem_search").strip().lower()
                    filtered_members = [
                        m for m in members
                        if not mem_q or mem_q in " ".join([
                            str((m.get("user_profiles") or {}).get("full_name") or ""),
                            str((m.get("user_profiles") or {}).get("email") or ""),
                            str((m.get("departments") or {}).get("name") or ""),
                            str((m.get("company_roles") or {}).get("name") or ""),
                        ]).lower()
                    ]
                    df_mem = pd.DataFrame(
                        [
                            {
                                "Họ tên": (m.get("user_profiles") or {}).get("full_name") or "—",
                                "Email": (m.get("user_profiles") or {}).get("email", "—"),
                                "Phòng ban": (m.get("departments") or {}).get("name") or "Chưa gán",
                                "Vai trò": (m.get("company_roles") or {}).get("name", "—"),
                                "Trạng thái": m.get("status", "active"),
                                "Ngày tham gia": _fmt_dt(m.get("joined_at")),
                            }
                            for m in filtered_members
                        ]
                    )
                    st.dataframe(df_mem, use_container_width=True, hide_index=True)

                    if filtered_members:
                        st.markdown("**Điều chỉnh vai trò / Chuyển phòng ban / Vô hiệu hóa nhân viên:**")
                        mem_opts = {
                            f"{(m.get('user_profiles') or {}).get('full_name') or ''} ({(m.get('user_profiles') or {}).get('email', '')})": m
                            for m in filtered_members
                        }
                        sel_mem_lbl = st.selectbox("Chọn nhân viên", list(mem_opts.keys()), key="co_edit_mem_sel")
                        sel_mem = mem_opts[sel_mem_lbl]
                        is_self = sel_mem["user_id"] == actor_id

                        r_map = {r["name"]: r["id"] for r in roles}
                        d_map = {"— Không gán phòng ban —": None}
                        for d in departments:
                            d_map[d["name"]] = d["id"]

                        cur_r = next((r["name"] for r in roles if r["id"] == sel_mem.get("role_id")), next(iter(r_map), ""))
                        cur_d = next((d["name"] for d in departments if d["id"] == sel_mem.get("department_id")), "— Không gán phòng ban —")
                        st_list = ["active", "suspended", "inactive"]
                        cur_st_idx = st_list.index(sel_mem.get("status")) if sel_mem.get("status") in st_list else 0

                        mc1, mc2, mc3 = st.columns(3)
                        with mc1:
                            new_r = st.selectbox("Vai trò", list(r_map.keys()), index=list(r_map.keys()).index(cur_r) if cur_r in r_map else 0, disabled=(is_self or not can_assign_role), key="co_mem_role_in")
                        with mc2:
                            new_d = st.selectbox("Chuyển phòng ban", list(d_map.keys()), index=list(d_map.keys()).index(cur_d) if cur_d in d_map else 0, key="co_mem_dept_in")
                        with mc3:
                            new_st = st.selectbox("Trạng thái", st_list, index=cur_st_idx, disabled=(is_self or not can_suspend), key="co_mem_st_in")

                        mb1, mb2 = st.columns(2)
                        with mb1:
                            if st.button("💾 Lưu thay đổi", type="primary", use_container_width=True, key="co_save_mem_btn"):
                                target_role_id = sel_mem["role_id"] if (is_self or not can_assign_role) else r_map[new_r]
                                target_status = sel_mem["status"] if (is_self or not can_suspend) else new_st
                                ok, msg = update_company_member(
                                    company_id=company_id,
                                    member_id=sel_mem["id"],
                                    access_token=access_token,
                                    role_id=target_role_id,
                                    department_id=d_map[new_d],
                                    status=target_status,
                                    actor_id=actor_id,
                                    actor_email=actor_email,
                                )
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                        with mb2:
                            if st.button("Gỡ khỏi doanh nghiệp", disabled=(is_self or not can_suspend), use_container_width=True, key="co_del_mem_btn"):
                                ok_p, err_p = require_permission(membership, "member_suspend", "Gỡ nhân viên")
                                if not ok_p and not perms.get("manage_members"):
                                    st.error(err_p)
                                else:
                                    ok, msg = remove_company_member(company_id, sel_mem["id"], access_token, actor_id, actor_email)
                                    if ok:
                                        st.success(msg)
                                        st.rerun()
                                    else:
                                        st.error(msg)

                        if is_self:
                            st.caption("ℹ️ Bạn không thể tự đổi vai trò, tự khóa hoặc tự gỡ chính mình.")

    # =========================================================
    # TAB 3: VAI TRÒ & QUYỀN HẠN (RBAC CHI TIẾT 5 NHÓM)
    # =========================================================
    if "Vai trò & Quyền hạn (RBAC)" in tab_map:
        with tab_map["Vai trò & Quyền hạn (RBAC)"]:
            can_role_create = perms.get("role_create") or perms.get("manage_roles")
            can_role_edit = perms.get("role_edit") or perms.get("manage_roles")
            can_role_delete = perms.get("role_delete") or perms.get("manage_roles")
            can_manage_member_perms = perms.get("manage_roles")
            can_transfer_admin = perms.get("manage_company")

            sub_rlist, sub_redit, sub_pcat, sub_inspect, sub_transfer = st.tabs([
                "Danh sách & Chi tiết vai trò",
                "Tạo / Chỉnh sửa vai trò",
                "Danh sách quyền (5 nhóm)",
                "Quyền riêng & Kiểm tra thành viên",
                "Chuyển giao Quản trị DN",
            ])

            # 1. Danh sách & Chi tiết vai trò + Sao chép vai trò
            with sub_rlist:
                c_rl, c_rd = st.columns([1, 1.25], gap="large")
                role_member_counts: Dict[str, int] = {}
                for m in members:
                    rid = m.get("role_id")
                    if rid:
                        role_member_counts[rid] = role_member_counts.get(rid, 0) + 1

                with c_rl:
                    with st.container(border=True):
                        st.markdown(f"#### 🛡️ Danh sách Vai trò ({len(roles)})")
                        for r in roles:
                            r_perms = r.get("permissions") if isinstance(r.get("permissions"), dict) else {}
                            granted_count = len([p for p in PERMISSION_CATALOG if r.get("is_company_admin") or r_perms.get(p["key"])])
                            kind = "Mặc định" if r.get("is_system") else "Tùy chỉnh"
                            cnt_m = role_member_counts.get(r["id"], 0)
                            badge_cls = "badge-soft-indigo" if r.get("is_company_admin") else "badge-soft-neutral"
                            st.markdown(
                                f'<div style="padding:10px 12px; border:1px solid #E2E8F0; border-radius:8px; margin-bottom:8px; background:#F8FAFC;">'
                                f'<div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">'
                                f'<strong style="color:#0F172A; font-size:13.5px;">{escape(r["name"])}</strong>'
                                f'<span class="{badge_cls}">{escape("Quản trị DN" if r.get("is_company_admin") else f"{granted_count} quyền")}</span>'
                                f'</div>'
                                f'<div style="font-size:11.5px; color:#475569; margin-top:3px;">{escape(kind)} · {cnt_m} thành viên · Mã: <code>{escape(r.get("code", ""))}</code></div>'
                                f'<div style="font-size:12px; color:#64748B; margin-top:4px;">{escape(r.get("description") or "Không có mô tả")}</div>'
                                f'</div>',
                                unsafe_allow_html=True,
                            )

                with c_rd:
                    with st.container(border=True):
                        st.markdown("#### 🔍 Chi tiết Vai trò & Sao chép")
                        if not roles:
                            st.info("Chưa có vai trò nào.")
                        else:
                            det_map = {f"{r['name']} ({'Mặc định' if r.get('is_system') else 'Tùy chỉnh'})": r for r in roles}
                            sel_det = st.selectbox("Chọn vai trò xem chi tiết", list(det_map.keys()), key="co_role_detail_sel")
                            det_r = det_map[sel_det]
                            det_perms = det_r.get("permissions") if isinstance(det_r.get("permissions"), dict) else {}
                            st.caption(f"**Mô tả:** {det_r.get('description') or '—'}")
                            assigned_emails = [
                                (m.get("user_profiles") or {}).get("email", "—")
                                for m in members
                                if m.get("role_id") == det_r["id"]
                            ]
                            st.caption(f"**Nhân viên đang giữ vai trò ({len(assigned_emails)}):** {', '.join(assigned_emails) if assigned_emails else 'Chưa có'}")

                            for grp in PERMISSION_GROUPS:
                                grp_items = [p for p in PERMISSION_CATALOG if p["group"] == grp]
                                allowed_labels = [
                                    p["label"] for p in grp_items
                                    if det_r.get("is_company_admin") or det_perms.get(p["key"])
                                ]
                                st.markdown(f"**{grp}** ({len(allowed_labels)}/{len(grp_items)}):")
                                st.caption(", ".join(allowed_labels) if allowed_labels else "Không có quyền nào trong nhóm này.")

                            st.divider()
                            st.markdown("**Sao chép thành vai trò tùy chỉnh mới:**")
                            if not can_role_create:
                                st.caption("Cần quyền 'Tạo vai trò' (`role_create`) để sao chép.")
                            else:
                                with st.form(f"clone_role_form_{det_r['id']}", clear_on_submit=True):
                                    cl_name = st.text_input("Tên vai trò mới *", value=f"{det_r['name']} (Bản sao)")
                                    cl_desc = st.text_input("Mô tả mới", value=det_r.get("description") or "")
                                    if st.form_submit_button("📋 Sao chép vai trò", type="primary", use_container_width=True):
                                        ok, msg = clone_company_role(
                                            company_id=company_id,
                                            source_role_id=det_r["id"],
                                            new_name=cl_name,
                                            new_description=cl_desc,
                                            access_token=access_token,
                                            actor_id=actor_id,
                                            actor_email=actor_email,
                                        )
                                        if ok:
                                            st.success(msg)
                                            st.rerun()
                                        else:
                                            st.error(msg)

            # 2. Tạo / Chỉnh sửa vai trò tùy chỉnh theo 5 nhóm quyền
            with sub_redit:
                with st.container(border=True):
                    st.markdown("#### ✏️ Tạo / Chỉnh sửa Vai trò theo 5 nhóm quyền")
                    mode_choices: Dict[str, Any] = {}
                    if can_role_create:
                        mode_choices["➕ Tạo vai trò tùy chỉnh mới"] = ("new", None)
                        for idx, preset in enumerate(CUSTOM_ROLE_PRESETS):
                            mode_choices[f"✨ Tạo từ mẫu: {preset['name']}"] = (f"preset_{idx}", preset)
                    if can_role_edit:
                        for r in roles:
                            mode_choices[f"✏️ Chỉnh sửa: {r['name']}"] = (f"edit_{r['id']}", r)

                    if not mode_choices:
                        st.warning("Vai trò của bạn chưa được cấp quyền tạo (`role_create`) hoặc chỉnh sửa vai trò (`role_edit`).")
                    else:
                        sel_mode_lbl = st.selectbox("Chọn chế độ", list(mode_choices.keys()), key="co_role_mode_sel")
                        mode_tag, mode_obj = mode_choices[sel_mode_lbl]
                        is_editing = mode_tag.startswith("edit_")
                        edit_role_obj = mode_obj if is_editing else None
                        template_obj = mode_obj if mode_obj else {}
                        existing_perms = (template_obj.get("permissions") or {}) if template_obj else {}

                        with st.form(f"co_role_form_{mode_tag}"):
                            r_name = st.text_input(
                                "Tên vai trò *",
                                value=template_obj.get("name", "") if template_obj else "",
                                placeholder="Ví dụ: Nhân viên xử lý hồ sơ nhân sự",
                            )
                            r_desc = st.text_input(
                                "Mô tả chức năng",
                                value=template_obj.get("description") or "" if template_obj else "",
                                placeholder="Phạm vi công việc, dữ liệu được phép và bị giới hạn",
                            )
                            r_is_admin = st.checkbox(
                                "Cấp toàn quyền Quản trị viên Doanh nghiệp (không bao gồm quản trị toàn hệ thống)",
                                value=bool(template_obj.get("is_company_admin")) if template_obj else False,
                                disabled=(not perms.get("manage_company")) or bool(edit_role_obj and edit_role_obj.get("is_system")),
                            )

                            st.markdown("**Chọn chi tiết quyền được phép sử dụng (theo 5 nhóm):**")
                            selected_perms: Dict[str, bool] = {}
                            for grp_label in PERMISSION_GROUPS:
                                with st.expander(f"Nhóm: {grp_label}", expanded=(grp_label in ("Quản lý tài liệu", "Xử lý AI"))):
                                    g_cols = st.columns(2)
                                    grp_perms = [p for p in PERMISSION_CATALOG if p["group"] == grp_label]
                                    for idx, p_item in enumerate(grp_perms):
                                        default_val = bool(existing_perms.get(p_item["key"], False)) if template_obj else False
                                        with g_cols[idx % 2]:
                                            selected_perms[p_item["key"]] = st.checkbox(
                                                p_item["label"],
                                                value=default_val,
                                                help=p_item.get("desc", ""),
                                                key=f"perm_{mode_tag}_{p_item['key']}",
                                            )

                            submitted_role = st.form_submit_button(
                                "Lưu thay đổi vai trò" if is_editing else "Tạo vai trò mới",
                                type="primary",
                                use_container_width=True,
                            )

                        if submitted_role:
                            ok, msg = upsert_company_role(
                                company_id=company_id,
                                access_token=access_token,
                                name=r_name,
                                description=r_desc,
                                permissions=selected_perms,
                                is_company_admin=r_is_admin,
                                actor_id=actor_id,
                                actor_email=actor_email,
                                role_id=edit_role_obj["id"] if edit_role_obj else None,
                            )
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

                        if edit_role_obj and not edit_role_obj.get("is_system"):
                            if st.button("🗑️ Xóa vai trò tùy chỉnh này", disabled=not can_role_delete, key=f"del_role_{edit_role_obj['id']}", use_container_width=True):
                                ok, msg = delete_company_role(company_id, edit_role_obj["id"], access_token, actor_id, actor_email)
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

            # 3. Danh sách quyền chuẩn 5 nhóm
            with sub_pcat:
                with st.container(border=True):
                    st.markdown("#### 📜 Danh mục Quyền hạn Chi tiết (5 nhóm)")
                    cat_rows = fetch_permissions_catalog(access_token)
                    st.dataframe(
                        pd.DataFrame([
                            {
                                "Nhóm chức năng": r.get("module_group", ""),
                                "Mã quyền": r.get("code", ""),
                                "Tên quyền": r.get("name", ""),
                                "Mô tả chi tiết": r.get("description") or "—",
                            }
                            for r in cat_rows
                        ]),
                        use_container_width=True,
                        hide_index=True,
                        height=480,
                    )

            # 4. Quyền riêng theo thành viên & Công cụ kiểm tra quyền thực tế
            with sub_inspect:
                all_overrides = fetch_company_member_permissions(company_id, access_token)
                ov_by_member: Dict[str, List[Dict[str, Any]]] = {}
                for ov in all_overrides:
                    ov_by_member.setdefault(ov["member_id"], []).append(ov)

                if not members:
                    st.info("Chưa có nhân viên nào trong doanh nghiệp.")
                else:
                    mem_sel_map = {
                        f"{(m.get('user_profiles') or {}).get('full_name') or ''} ({(m.get('user_profiles') or {}).get('email', '')}) — {(m.get('company_roles') or {}).get('name', '')}": m
                        for m in members
                    }
                    chosen_mem_lbl = st.selectbox("Chọn nhân viên để kiểm tra / cấp quyền riêng:", list(mem_sel_map.keys()), key="rbac_inspect_mem")
                    insp_m = mem_sel_map[chosen_mem_lbl]
                    insp_m_full = {
                        **insp_m,
                        "companies": company,
                        "company_roles": next((r for r in roles if r["id"] == insp_m.get("role_id")), insp_m.get("company_roles") or {}),
                    }
                    insp_overrides = ov_by_member.get(insp_m["id"], [])

                    col_insp, col_ov = st.columns([1.25, 1], gap="medium")
                    with col_insp:
                        with st.container(border=True):
                            st.markdown("#### 🔎 Kiểm tra quyền thực tế của thành viên")
                            p_labels = {f"[{p['group']}] {p['label']} ({p['key']})": p["key"] for p in PERMISSION_CATALOG}
                            sel_check_lbl = st.selectbox("Kiểm tra nhanh một quyền cụ thể:", list(p_labels.keys()), key="rbac_check_single_perm")
                            sel_check_key = p_labels[sel_check_lbl]
                            allowed_one, reason_one = check_member_effective_permission(
                                insp_m_full,
                                sel_check_key,
                                member_overrides=insp_overrides,
                                user_profile=insp_m.get("user_profiles"),
                            )
                            if allowed_one:
                                st.success(f"ĐƯỢC PHÉP: {reason_one}")
                            else:
                                st.error(f"BỊ TỪ CHỐI: {reason_one}")

                            st.dataframe(
                                pd.DataFrame([
                                    {
                                        "Nhóm": p["group"],
                                        "Quyền": p["label"],
                                        "Kết quả": "✅ Cho phép" if check_member_effective_permission(insp_m_full, p["key"], insp_overrides, insp_m.get("user_profiles"))[0] else "⛔ Từ chối",
                                        "Giải thích": check_member_effective_permission(insp_m_full, p["key"], insp_overrides, insp_m.get("user_profiles"))[1],
                                    }
                                    for p in PERMISSION_CATALOG
                                ]),
                                use_container_width=True,
                                hide_index=True,
                                height=340,
                            )

                    with col_ov:
                        with st.container(border=True):
                            st.markdown("#### 🎛️ Quyền tùy chỉnh riêng (Allow / Deny)")
                            if not can_manage_member_perms:
                                st.info("Cần quyền 'Quản lý quyền tùy chỉnh' (`manage_roles`) để thiết lập ghi đè.")
                            else:
                                is_insp_self = insp_m.get("user_id") == actor_id
                                with st.form(f"member_override_form_{insp_m['id']}", clear_on_submit=True):
                                    ov_perm_lbl = st.selectbox("Chọn quyền", list(p_labels.keys()), key="ov_perm_sel")
                                    ov_eff = st.selectbox("Chính sách ghi đè", ["allow", "deny"], format_func=lambda x: "Cho phép riêng (ALLOW)" if x == "allow" else "Từ chối tường minh (DENY)")
                                    ov_reason = st.text_input("Lý do (tùy chọn)", placeholder="Ví dụ: Chỉ được xem, không được xóa tài liệu")
                                    if st.form_submit_button("Lưu quy tắc ghi đè", type="primary", use_container_width=True):
                                        if is_insp_self and ov_eff == "allow" and not perms.get("manage_company"):
                                            st.error("Không được phép tự cấp thêm quyền cho chính mình.")
                                        else:
                                            ok, msg = upsert_member_permission_override(
                                                company_id=company_id,
                                                member_id=insp_m["id"],
                                                permission_code=p_labels[ov_perm_lbl],
                                                effect=ov_eff,
                                                access_token=access_token,
                                                actor_id=actor_id,
                                                actor_email=actor_email,
                                                reason=ov_reason,
                                            )
                                            if ok:
                                                st.success(msg)
                                                st.rerun()
                                            else:
                                                st.error(msg)

                            if insp_overrides:
                                st.markdown("**Quy tắc đang áp dụng cho thành viên này:**")
                                for ov in insp_overrides:
                                    oc1, oc2 = st.columns([2.2, 1])
                                    with oc1:
                                        st.caption(f"• `{ov['permission_code']}` → **{ov['effect'].upper()}** ({ov.get('reason') or 'Không ghi chú'})")
                                    with oc2:
                                        if can_manage_member_perms and st.button("Gỡ", key=f"del_ov_{ov['id']}", use_container_width=True):
                                            ok, msg = delete_member_permission_override(company_id, ov["id"], access_token, actor_id, actor_email)
                                            if ok:
                                                st.rerun()
                                            else:
                                                st.error(msg)

            # 5. Quy trình chuyển giao quyền Quản trị viên / Chủ doanh nghiệp
            with sub_transfer:
                with st.container(border=True):
                    st.markdown("#### 🤝 Chuyển giao quyền Quản trị Doanh nghiệp")
                    st.caption(
                        "Hệ thống không cho phép xóa hoặc hạ quyền Quản trị viên cuối cùng của doanh nghiệp. "
                        "Hãy dùng quy trình chuyển giao dưới đây để trao quyền cho thành viên active khác trước khi hạ quyền."
                    )
                    if not can_transfer_admin:
                        st.info("Chỉ Chủ doanh nghiệp hoặc Quản trị viên doanh nghiệp mới được thực hiện chuyển giao.")
                    else:
                        other_active = [m for m in members if m.get("status") == "active" and m.get("user_id") != actor_id]
                        non_admin_roles = [r for r in roles if not r.get("is_company_admin")]
                        if not other_active:
                            st.warning("Cần ít nhất 1 thành viên đang hoạt động khác trong doanh nghiệp để nhận bàn giao.")
                        elif not non_admin_roles:
                            st.warning("Chưa có vai trò thường nào để chuyển xuống sau bàn giao.")
                        else:
                            t_map = {
                                f"{(m.get('user_profiles') or {}).get('full_name') or ''} ({(m.get('user_profiles') or {}).get('email', '')})": m["id"]
                                for m in other_active
                            }
                            down_map = {r["name"]: r["id"] for r in non_admin_roles}
                            my_member_id = membership.get("id")
                            with st.form(f"transfer_admin_form_{company_id}"):
                                sel_succ = st.selectbox("Chọn thành viên nhận quyền Quản trị DN *", list(t_map.keys()))
                                step_down = st.checkbox("Hạ quyền của tôi sau khi bàn giao thành công", value=False)
                                sel_down_role = st.selectbox("Vai trò mới của tôi (nếu hạ quyền)", list(down_map.keys()))
                                confirm_tr = st.checkbox("Tôi xác nhận chuyển giao quyền Quản trị doanh nghiệp")
                                if st.form_submit_button("Thực hiện chuyển giao", type="primary"):
                                    if not confirm_tr:
                                        st.warning("Vui lòng tích xác nhận chuyển giao.")
                                    else:
                                        ok, msg = transfer_company_admin_role(
                                            company_id=company_id,
                                            target_member_id=t_map[sel_succ],
                                            outgoing_member_id=my_member_id if step_down else None,
                                            outgoing_new_role_id=down_map[sel_down_role] if step_down else None,
                                            access_token=access_token,
                                            actor_id=actor_id,
                                            actor_email=actor_email,
                                        )
                                        if ok:
                                            st.success(msg)
                                            st.rerun()
                                        else:
                                            st.error(msg)

    # =========================================================
    # TAB 3: NHẬT KÝ HOẠT ĐỘNG DOANH NGHIỆP
    # =========================================================
    if "Nhật ký hoạt động" in tab_map:
        with tab_map["Nhật ký hoạt động"]:
            logs = fetch_company_audit_logs(company_id, access_token, limit=300)
            if not logs:
                render_empty_state(icon="shield", title="Chưa có nhật ký nào", description="Các thao tác trong phạm vi doanh nghiệp sẽ được ghi lại tại đây.")
            else:
                df_logs = pd.DataFrame(
                    [
                        {
                            "Thời gian": _fmt_dt(l.get("created_at")),
                            "Người thực hiện": l.get("actor_email") or str(l.get("actor_user_id") or "—"),
                            "Hành động": l.get("action", ""),
                            "Đối tượng": l.get("target_type", ""),
                            "Chi tiết": str(l.get("details") or {}),
                        }
                        for l in logs
                    ]
                )
                csv_data = df_logs.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "⬇ Xuất Nhật ký CSV",
                    data=csv_data,
                    file_name=f"company_audit_{company.get('slug', 'logs')}.csv",
                    mime="text/csv",
                )
                st.dataframe(df_logs, use_container_width=True, hide_index=True, height=440)

    # =========================================================
    # TAB 4: THÔNG TIN DOANH NGHIỆP (CHỈ CẤP DOANH NGHIỆP ĐƯỢC PHÉP)
    # =========================================================
    if "Thông tin doanh nghiệp" in tab_map:
        with tab_map["Thông tin doanh nghiệp"]:
            with st.container(border=True):
                st.markdown("#### ⚙️ Thông tin Doanh nghiệp")
                st.caption(
                    f"Slug: `{company.get('slug', '—')}` · Giới hạn nhân sự: **{int(company.get('max_members') or 50)}** thành viên · "
                    f"Trạng thái: **{company.get('status', 'active')}**"
                )
                can_co_edit = perms.get("company_edit") or perms.get("manage_company")
                if not can_co_edit:
                    st.info("Vai trò của bạn chỉ có quyền xem thông tin doanh nghiệp (`company_view`).")
                else:
                    with st.form(f"co_settings_{company_id}"):
                        c_name = st.text_input("Tên doanh nghiệp *", value=company.get("name") or "")
                        sc1, sc2 = st.columns(2)
                        with sc1:
                            c_code = st.text_input("Mã doanh nghiệp", value=company.get("company_code") or "")
                            c_tax = st.text_input("Mã số thuế", value=company.get("tax_code") or "")
                            c_email = st.text_input("Email liên hệ", value=company.get("contact_email") or "")
                        with sc2:
                            c_rep = st.text_input("Người đại diện", value=company.get("representative_name") or "")
                            c_ind = st.text_input("Ngành nghề", value=company.get("industry") or "")
                            c_phone = st.text_input("Số điện thoại", value=company.get("contact_phone") or "")
                        c_addr = st.text_input("Địa chỉ", value=company.get("address") or "")
                        c_logo = st.text_input("URL Logo", value=company.get("logo_url") or "")
                        if st.form_submit_button("Lưu thông tin doanh nghiệp", type="primary"):
                            ok, msg = update_company_info(
                                company_id=company_id,
                                access_token=access_token,
                                updates={
                                    "name": c_name.strip(),
                                    "company_code": c_code.strip().upper() or None,
                                    "tax_code": c_tax.strip() or None,
                                    "representative_name": c_rep.strip() or None,
                                    "industry": c_ind.strip() or None,
                                    "address": c_addr.strip() or None,
                                    "logo_url": c_logo.strip() or None,
                                    "contact_email": c_email.strip() or None,
                                    "contact_phone": c_phone.strip() or None,
                                },
                                actor_user_id=actor_id,
                                actor_email=actor_email,
                            )
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
