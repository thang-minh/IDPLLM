# ui_modules/company_documents_ui.py
"""
Giao diện Quản lý Tài liệu Doanh nghiệp (Nhiệm vụ 6):
- Kho tài liệu & Tìm kiếm/Lọc đa tiêu chí
- Chi tiết tài liệu, Chỉnh sửa metadata & Tích hợp xử lý AI
- Lịch sử phiên bản (không ghi đè), So sánh & Khôi phục phiên bản
- Quyền truy cập tài liệu 7 quyền (Toàn DN / Phòng ban / Nhóm / Thành viên / Vai trò)
- Quản lý Danh mục tài liệu & Nhóm nhân viên
- Lịch sử xử lý AI (Jobs, OCR, Phân loại, PII, Redaction)
"""

from datetime import datetime, timedelta, timezone
from html import escape
import os
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from logic.ai_pipeline_service import (
    JOB_STATUS_LABELS,
    cancel_ai_job,
    enqueue_ai_pipeline_job,
    execute_ai_pipeline,
    fetch_company_ai_jobs,
    retry_failed_or_cancelled_job,
)
from logic.company_document_service import (
    add_user_to_company_group,
    compare_document_versions,
    create_company_group,
    create_document_category,
    delete_company_group,
    delete_document_category,
    fetch_company_documents_filtered,
    fetch_company_groups,
    fetch_document_categories,
    fetch_document_processing_history,
    fetch_document_types,
    fetch_document_versions,
    fetch_my_company_group_ids,
    remove_user_from_company_group,
    restore_company_document_version,
    revoke_document_permission,
    run_company_document_ai_action,
    seed_default_categories,
    update_company_document_metadata,
    update_document_category,
    upload_new_document_version,
)
from logic.company_service import (
    create_private_document_signed_url,
    delete_company_document,
    download_company_document,
    fetch_company_departments,
    fetch_company_member_permissions,
    fetch_company_members,
    fetch_company_roles,
    fetch_document_permissions,
    grant_document_permission,
    update_document_visibility,
    upload_company_document,
)
from logic.redaction_logic import PII_PATTERNS
from logic.security_service import (
    can_access_company_document,
    evaluate_effective_permissions,
    is_company_enterprise_eligible,
)
from ui_utils.ui_components import render_empty_state, render_page_header


def _fmt_dt(iso_str: Any) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)[:16]


def _fmt_size(num_bytes: Any) -> str:
    try:
        b = int(num_bytes or 0)
    except Exception:
        b = 0
    if b < 1024:
        return f"{b} B"
    if b < 1024 * 1024:
        return f"{b / 1024:.1f} KB"
    return f"{b / (1024 * 1024):.2f} MB"


def _doc_label(doc: Dict[str, Any]) -> str:
    title = doc.get("title") or doc.get("file_name") or "Không tên"
    ver = doc.get("current_version_no") or 1
    dept = (doc.get("departments") or {}).get("name") or "Toàn DN"
    return f"[v{ver}] {title} ({dept})"


def _resolve_doc_by_id(docs: List[Dict[str, Any]], doc_id: str) -> Optional[Dict[str, Any]]:
    for d in docs:
        if str(d.get("id") or "") == str(doc_id):
            return d
    return docs[0] if docs else None


def _render_repo_tab(
    ctx: Dict[str, Any],
    docs: List[Dict[str, Any]],
    depts: List[Dict[str, Any]],
    cats: List[Dict[str, Any]],
    doc_types: List[Dict[str, Any]],
    members: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    eff = ctx["eff"]
    can_upload = bool(eff.get("doc_upload") or eff.get("manage_documents"))

    if can_upload:
        _up_notice = st.session_state.pop("cd_upload_notice", None)
        if isinstance(_up_notice, dict) and _up_notice.get("msg"):
            st.success(_up_notice["msg"])
            if _up_notice.get("ai_msg"):
                st.info(_up_notice["ai_msg"]) if _up_notice.get("ai_ok") else st.warning(_up_notice["ai_msg"])

        with st.expander("📤 Tải tài liệu mới lên Kho Doanh nghiệp", expanded=False):
            with st.form("enterprise_upload_doc_form"):
                c1, c2 = st.columns(2)
                with c1:
                    doc_title = st.text_input("Tiêu đề tài liệu *")
                    dept_options = {"": "Toàn doanh nghiệp"}
                    for d in depts:
                        dept_options[str(d["id"])] = d["name"]
                    sel_dept = st.selectbox(
                        "Phòng ban sở hữu",
                        options=list(dept_options.keys()),
                        format_func=lambda k: dept_options.get(k, "—"),
                    )
                    cat_options = {"": "— Chưa chọn danh mục —"}
                    for c in cats:
                        cat_options[str(c["id"])] = c["name"]
                    sel_cat = st.selectbox(
                        "Danh mục tài liệu",
                        options=list(cat_options.keys()),
                        format_func=lambda k: cat_options.get(k, "—"),
                    )
                with c2:
                    type_options = {"": "— Tự nhận diện / Khác —"}
                    for t in doc_types:
                        type_options[str(t["id"])] = t["name"]
                    sel_type = st.selectbox(
                        "Loại tài liệu",
                        options=list(type_options.keys()),
                        format_func=lambda k: type_options.get(k, "—"),
                    )
                    vis_map = {
                        "company": "Toàn doanh nghiệp",
                        "department": "Phòng ban sở hữu",
                        "group": "Nhóm nhân viên (gán ACL sau khi tạo)",
                        "restricted": "Giới hạn (Chỉ người tải & người được cấp quyền)",
                    }
                    sel_vis = st.selectbox(
                        "Phạm vi truy cập mặc định",
                        options=list(vis_map.keys()),
                        format_func=lambda k: vis_map.get(k, k),
                    )
                    up_file = st.file_uploader(
                        "Chọn tệp (PDF, PNG, JPG, TXT, DOCX — tối đa 25MB)",
                        type=["pdf", "png", "jpg", "jpeg", "txt", "docx"],
                    )
                    auto_ai_steps = st.multiselect(
                        "Tùy chọn xử lý sau khi tải lên (Lưu trữ / Bước AI theo quyền)",
                        options=["storage_only", "ocr", "classify", "pii_scan", "summary"],
                        default=["storage_only"],
                        format_func=lambda k: {
                            "storage_only": "Chỉ lưu trữ lên hệ thống (Không chạy chức năng AI)",
                            "ocr": "OCR / Trích xuất văn bản",
                            "classify": "Phân loại tài liệu (PhoBERT)",
                            "pii_scan": "Quét thông tin nhạy cảm (PII)",
                            "summary": "Tóm tắt AI (LLM)",
                        }.get(k, k),
                    )
                if st.form_submit_button("Tải lên Kho Doanh nghiệp", type="primary"):
                    if not up_file:
                        st.error("Vui lòng chọn tệp cần tải lên.")
                    else:
                        cat_name = cat_options.get(sel_cat, "") if sel_cat else ""
                        ok, msg, new_doc_id = upload_company_document(
                            company_id=ctx["company_id"],
                            access_token=ctx["access_token"],
                            user_id=ctx["user_id"],
                            user_email=ctx["user_email"],
                            title=doc_title or up_file.name,
                            file_name=up_file.name,
                            file_bytes=up_file.getvalue(),
                            mime_type=up_file.type or "application/octet-stream",
                            department_id=sel_dept or None,
                            visibility=sel_vis,
                            doc_category=cat_name,
                            category_id=sel_cat or None,
                            document_type_id=sel_type or None,
                        )
                        if ok:
                            notice: Dict[str, Any] = {"msg": msg}
                            effective_ai_steps = [s for s in (auto_ai_steps or []) if s != "storage_only"]
                            if new_doc_id:
                                st.session_state["cd_selected_doc_id"] = str(new_doc_id)
                                if effective_ai_steps:
                                    new_docs = fetch_company_documents_filtered(ctx["company_id"], ctx["access_token"])
                                    new_doc = _resolve_doc_by_id(new_docs, str(new_doc_id))
                                    if new_doc and str(new_doc.get("id")) == str(new_doc_id):
                                        ok_ai, msg_ai, _ = execute_ai_pipeline(
                                            company_id=ctx["company_id"],
                                            doc=new_doc,
                                            membership=ctx["membership"],
                                            job_type="full_pipeline",
                                            access_token=ctx["access_token"],
                                            actor_id=ctx["user_id"],
                                            actor_email=ctx["user_email"],
                                            api_key=ctx["api_key"],
                                            poppler_path=ctx["poppler_path"],
                                            pipeline_steps=effective_ai_steps,
                                        )
                                        notice["ai_ok"] = ok_ai
                                        notice["ai_msg"] = msg_ai
                            st.session_state["cd_upload_notice"] = notice
                            st.rerun()
                        else:
                            st.error(msg)
    else:
        st.info("Vai trò hiện tại không có quyền tải tài liệu mới (`doc_upload`).")

    # Bộ lọc đa tiêu chí
    with st.container(border=True):
        st.markdown("**🔍 Tìm kiếm & Lọc tài liệu**")
        f1, f2, f3 = st.columns([2, 1, 1])
        with f1:
            q = st.text_input("Tìm theo tên, tệp, nhãn AI hoặc nội dung OCR", key="cd_filter_q")
        with f2:
            cat_filter_opts = {"": "Tất cả danh mục"}
            for c in cats:
                cat_filter_opts[str(c["id"])] = c["name"]
            f_cat = st.selectbox("Danh mục", list(cat_filter_opts.keys()), format_func=lambda k: cat_filter_opts.get(k, k), key="cd_filter_cat")
        with f3:
            type_filter_opts = {"": "Tất cả loại"}
            for t in doc_types:
                type_filter_opts[str(t["id"])] = t["name"]
            f_type = st.selectbox("Loại tài liệu", list(type_filter_opts.keys()), format_func=lambda k: type_filter_opts.get(k, k), key="cd_filter_type")

        f4, f5, f6 = st.columns(3)
        with f4:
            dept_filter_opts = {"": "Tất cả phòng ban"}
            for d in depts:
                dept_filter_opts[str(d["id"])] = d["name"]
            f_dept = st.selectbox("Phòng ban", list(dept_filter_opts.keys()), format_func=lambda k: dept_filter_opts.get(k, k), key="cd_filter_dept")
        with f5:
            uploader_opts = {"": "Tất cả người tải lên"}
            for m in members:
                up = m.get("user_profiles") or {}
                uid = str(m.get("user_id") or "")
                if uid:
                    uploader_opts[uid] = up.get("full_name") or up.get("email") or uid[:8]
            f_uploader = st.selectbox("Người tải lên", list(uploader_opts.keys()), format_func=lambda k: uploader_opts.get(k, k), key="cd_filter_uploader")
        with f6:
            vis_filter_opts = {
                "": "Tất cả phạm vi",
                "company": "Toàn doanh nghiệp",
                "department": "Phòng ban",
                "group": "Nhóm nhân viên",
                "restricted": "Giới hạn",
            }
            f_vis = st.selectbox("Phạm vi truy cập", list(vis_filter_opts.keys()), format_func=lambda k: vis_filter_opts.get(k, k), key="cd_filter_vis")

    filtered_docs = fetch_company_documents_filtered(
        company_id=ctx["company_id"],
        access_token=ctx["access_token"],
        search_query=q,
        category_id=f_cat,
        document_type_id=f_type,
        department_id=f_dept,
        uploaded_by=f_uploader,
        visibility=f_vis,
    )

    if not filtered_docs:
        render_empty_state(
            icon="📁",
            title="Không tìm thấy tài liệu phù hợp",
            description="Chưa có tài liệu nào khớp bộ lọc hoặc bạn chưa được phân quyền xem tài liệu nào.",
        )
        return _resolve_doc_by_id(docs, st.session_state.get("cd_selected_doc_id") or "")

    rows = []
    for d in filtered_docs:
        up = d.get("user_profiles") or {}
        rows.append(
            {
                "Tiêu đề": d.get("title") or d.get("file_name"),
                "Tệp": d.get("file_name"),
                "Phiên bản": f"v{d.get('current_version_no') or 1}",
                "Danh mục": (d.get("document_categories") or {}).get("name") or d.get("doc_category") or "—",
                "Loại": (d.get("document_types") or {}).get("name") or d.get("classification_label") or "—",
                "Phòng ban": (d.get("departments") or {}).get("name") or "Toàn DN",
                "Phạm vi": d.get("visibility") or "company",
                "Dung lượng": _fmt_size(d.get("file_size")),
                "Người tải": up.get("full_name") or up.get("email") or "—",
                "Ngày tạo": _fmt_dt(d.get("created_at")),
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    doc_map = {str(d["id"]): d for d in filtered_docs}
    cur_id = str(st.session_state.get("cd_selected_doc_id") or "")
    if cur_id not in doc_map:
        cur_id = str(filtered_docs[0]["id"])
    chosen_id = st.selectbox(
        "Chọn tài liệu đang làm việc (áp dụng cho Chi tiết, Phiên bản, ACL & Lịch sử AI)",
        options=list(doc_map.keys()),
        index=list(doc_map.keys()).index(cur_id),
        format_func=lambda k: _doc_label(doc_map[k]),
        key="cd_repo_doc_picker",
    )
    st.session_state["cd_selected_doc_id"] = chosen_id
    return doc_map[chosen_id]


def _render_detail_and_ai_tab(
    ctx: Dict[str, Any],
    doc: Dict[str, Any],
    depts: List[Dict[str, Any]],
    cats: List[Dict[str, Any]],
    doc_types: List[Dict[str, Any]],
) -> None:
    doc_id = str(doc.get("id") or "")
    doc_perms = fetch_document_permissions(doc_id, ctx["access_token"])
    can_dl = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="download", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])
    can_edit = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="edit", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])
    can_del = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="delete", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])
    can_proc = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="process", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])

    with st.container(border=True):
        c1, c2 = st.columns([2, 1])
        with c1:
            st.markdown(f"### {escape(str(doc.get('title') or doc.get('file_name') or 'Tài liệu'))}")
            st.caption(
                f"Tệp: `{doc.get('file_name')}` • Phiên bản hiện tại: **v{doc.get('current_version_no') or 1}** "
                f"• Dung lượng: **{_fmt_size(doc.get('file_size'))}** • Phạm vi: `{doc.get('visibility')}`"
            )
            cat_name = (doc.get("document_categories") or {}).get("name") or doc.get("doc_category") or "Chưa phân danh mục"
            type_name = (doc.get("document_types") or {}).get("name") or "Chưa gắn loại"
            dept_name = (doc.get("departments") or {}).get("name") or "Toàn doanh nghiệp"
            st.write(f"**Danh mục:** {cat_name} | **Loại:** {type_name} | **Phòng ban:** {dept_name}")
            if doc.get("classification_label"):
                conf = float(doc.get("classification_confidence") or 0.0)
                st.success(f"Nhãn AI: **{doc.get('classification_label')}** (Độ tin cậy: {conf * 100:.1f}%)")
            if doc.get("ocr_preview"):
                with st.expander("Xem trước văn bản OCR đã lưu", expanded=False):
                    st.text(doc.get("ocr_preview"))

        with c2:
            if can_dl:
                if st.button("⬇️ Chuẩn bị tệp tải xuống", key=f"cd_prep_dl_{doc_id}", use_container_width=True):
                    ok_dl, data_bytes, err_dl = download_company_document(str(doc.get("storage_path") or ""), ctx["access_token"], ctx["company_id"])
                    if ok_dl:
                        st.session_state[f"cd_dl_bytes_{doc_id}"] = data_bytes
                    else:
                        st.error(err_dl)
                if f"cd_dl_bytes_{doc_id}" in st.session_state:
                    st.download_button(
                        "💾 Tải về máy",
                        data=st.session_state[f"cd_dl_bytes_{doc_id}"],
                        file_name=doc.get("file_name") or "document.pdf",
                        mime=doc.get("mime_type") or "application/octet-stream",
                        use_container_width=True,
                        key=f"cd_dl_btn_{doc_id}",
                    )
                if st.button("🔗 Tạo Signed URL (120s)", key=f"cd_sign_{doc_id}", use_container_width=True):
                    ok_s, s_url, err_s = create_private_document_signed_url(str(doc.get("storage_path") or ""), ctx["access_token"], ctx["company_id"])
                    if ok_s:
                        st.code(s_url, language="text")
                    else:
                        st.error(err_s)
            else:
                st.info("Bạn không có quyền tải xuống tài liệu này.")

            if can_del:
                if st.button("🗑️ Xóa tài liệu (Soft Delete)", key=f"cd_del_{doc_id}", use_container_width=True):
                    ok_d, msg_d = delete_company_document(
                        ctx["company_id"], doc_id, str(doc.get("storage_path") or ""), ctx["access_token"], ctx["user_id"], ctx["user_email"]
                    )
                    if ok_d:
                        st.success(msg_d)
                        st.session_state.pop("cd_selected_doc_id", None)
                        st.rerun()
                    else:
                        st.error(msg_d)

    # Chỉnh sửa metadata
    with st.expander("✏️ Chỉnh sửa thông tin tài liệu", expanded=False):
        if not can_edit:
            st.warning("⛔ Bạn chưa được cấp quyền chỉnh sửa thông tin (`doc_edit` / ACL `can_edit`).")
        else:
            with st.form(f"cd_edit_meta_{doc_id}"):
                new_title = st.text_input("Tiêu đề *", value=str(doc.get("title") or ""))
                dept_opts = {"": "Toàn doanh nghiệp"}
                for d in depts:
                    dept_opts[str(d["id"])] = d["name"]
                cur_dept = str(doc.get("department_id") or "")
                new_dept = st.selectbox("Phòng ban", list(dept_opts.keys()), index=list(dept_opts.keys()).index(cur_dept) if cur_dept in dept_opts else 0, format_func=lambda k: dept_opts.get(k, k))

                cat_opts = {"": "— Không chọn —"}
                for c in cats:
                    cat_opts[str(c["id"])] = c["name"]
                cur_cat = str(doc.get("category_id") or "")
                new_cat = st.selectbox("Danh mục", list(cat_opts.keys()), index=list(cat_opts.keys()).index(cur_cat) if cur_cat in cat_opts else 0, format_func=lambda k: cat_opts.get(k, k))

                type_opts = {"": "— Không chọn —"}
                for t in doc_types:
                    type_opts[str(t["id"])] = t["name"]
                cur_type = str(doc.get("document_type_id") or "")
                new_type = st.selectbox("Loại tài liệu", list(type_opts.keys()), index=list(type_opts.keys()).index(cur_type) if cur_type in type_opts else 0, format_func=lambda k: type_opts.get(k, k))

                new_summary = st.text_area("Tóm tắt / Ghi chú hồ sơ", value=str(doc.get("ai_summary") or ""))
                if st.form_submit_button("Lưu thay đổi", type="primary"):
                    ok_u, msg_u = update_company_document_metadata(
                        ctx["company_id"],
                        doc,
                        ctx["membership"],
                        {
                            "title": new_title.strip(),
                            "department_id": new_dept or None,
                            "category_id": new_cat or None,
                            "doc_category": cat_opts.get(new_cat, "") if new_cat else None,
                            "document_type_id": new_type or None,
                            "ai_summary": new_summary.strip() or None,
                        },
                        ctx["access_token"],
                        ctx["user_id"],
                        ctx["user_email"],
                    )
                    if ok_u:
                        st.success(msg_u)
                        st.rerun()
                    else:
                        st.error(msg_u)

    # Tích hợp xử lý AI trên tài liệu doanh nghiệp
    with st.container(border=True):
        st.markdown("#### 🤖 Xử lý Tài liệu bằng AI (Tái sử dụng lõi OCR / PhoBERT / EfficientNet / LLM / Redaction)")
        if not can_proc:
            st.warning("⛔ Bạn chưa được cấp quyền xử lý AI trên tài liệu này (`can_process` hoặc quyền AI tương ứng).")
            return

        with st.expander("⚙️ Cấu hình API Key LLM / Poppler (nếu chạy LLM hoặc PDF Scan)", expanded=False):
            cfg_api_key = st.text_input("Groq / OpenRouter API Key", value=ctx["api_key"], type="password", key=f"cd_api_key_{doc_id}")
            cfg_poppler = st.text_input("Đường dẫn Poppler bin (tùy chọn)", value=ctx["poppler_path"], key=f"cd_poppler_{doc_id}")

        col_ai1, col_ai2, col_ai3, col_ai4 = st.columns(4)
        with col_ai1:
            if st.button("📝 Trích xuất OCR / Text", key=f"cd_ai_ocr_{doc_id}", use_container_width=True):
                with st.spinner("Đang đọc văn bản & OCR..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "ocr", ctx["access_token"], ctx["user_id"], ctx["user_email"], poppler_path=cfg_poppler
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with col_ai2:
            cls_engine = st.selectbox("Engine phân loại", ["phobert", "efficientnet"], key=f"cd_cls_eng_{doc_id}")
            if st.button("🏷️ Phân loại Tài liệu", key=f"cd_ai_cls_{doc_id}", use_container_width=True):
                with st.spinner("Đang phân loại tài liệu..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "classify", ctx["access_token"], ctx["user_id"], ctx["user_email"],
                        poppler_path=cfg_poppler, classifier_engine=cls_engine,
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with col_ai3:
            if st.button("📋 Trích xuất Biểu mẫu", key=f"cd_ai_form_{doc_id}", use_container_width=True):
                with st.spinner("Đang trích xuất JSON biểu mẫu..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "form_extract", ctx["access_token"], ctx["user_id"], ctx["user_email"], api_key=cfg_api_key
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with col_ai4:
            if st.button("🔍 Quét PII Nhạy cảm", key=f"cd_ai_pii_{doc_id}", use_container_width=True):
                with st.spinner("Đang quét email, SĐT, CCCD, MST..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "pii_scan", ctx["access_token"], ctx["user_id"], ctx["user_email"]
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)

        c_red, c_qna = st.columns(2)
        with c_red:
            pii_choices = st.multiselect(
                "Loại PII cần che (Redaction PDF -> tạo phiên bản mới)",
                options=list(PII_PATTERNS.keys()),
                default=["email", "phone", "id_card"],
                format_func=lambda k: PII_PATTERNS[k]["label"],
                key=f"cd_pii_sel_{doc_id}",
            )
            if st.button("🛡️ Che PII & Lưu phiên bản mới", key=f"cd_ai_redact_{doc_id}", use_container_width=True):
                with st.spinner("Đang che thông tin nhạy cảm và lưu phiên bản mới..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "redact", ctx["access_token"], ctx["user_id"], ctx["user_email"], pii_types=pii_choices
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with c_qna:
            q_input = st.text_input("Đặt câu hỏi cho tài liệu này (RAG / LLM Q&A)", key=f"cd_qna_q_{doc_id}")
            if st.button("💬 Hỏi đáp Tài liệu", key=f"cd_ai_qna_{doc_id}", use_container_width=True):
                with st.spinner("Đang phân tích và trả lời câu hỏi..."):
                    ok_ai, msg_ai, res_ai = run_company_document_ai_action(
                        ctx["company_id"], doc, ctx["membership"], "qna", ctx["access_token"], ctx["user_id"], ctx["user_email"], api_key=cfg_api_key, question=q_input
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)

        st.markdown("---")
        st.markdown("**🚀 Quy trình AI Toàn diện & Tiện ích LLM Bổ sung**")
        p_steps = st.multiselect(
            "Chọn các bước thực thi trong Pipeline",
            options=["ocr", "classify", "pii_scan", "summary"],
            default=["ocr", "classify", "pii_scan"],
            format_func=lambda k: {"ocr": "Kiểm tra PDF & OCR", "classify": "Phân loại Tài liệu", "pii_scan": "Quét PII", "summary": "Tóm tắt AI"}.get(k, k),
            key=f"cd_pipe_steps_{doc_id}",
        )
        cp1, cp2, cp3, cp4 = st.columns(4)
        with cp1:
            if st.button("⚡ Chạy Pipeline đã chọn", key=f"cd_ai_full_{doc_id}", type="primary", use_container_width=True):
                with st.spinner("Đang chạy Pipeline AI theo từng bước..."):
                    ok_ai, msg_ai, res_ai = execute_ai_pipeline(
                        ctx["company_id"], doc, ctx["membership"], "full_pipeline",
                        ctx["access_token"], ctx["user_id"], ctx["user_email"],
                        api_key=cfg_api_key, poppler_path=cfg_poppler,
                        classifier_engine=cls_engine, pipeline_steps=p_steps,
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with cp2:
            if st.button("🧠 Tóm tắt AI (LLM)", key=f"cd_ai_sum_{doc_id}", use_container_width=True):
                with st.spinner("Đang tóm tắt tài liệu..."):
                    ok_ai, msg_ai, res_ai = execute_ai_pipeline(
                        ctx["company_id"], doc, ctx["membership"], "summary",
                        ctx["access_token"], ctx["user_id"], ctx["user_email"], api_key=cfg_api_key, poppler_path=cfg_poppler,
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with cp3:
            tgt_lang = st.selectbox("Ngôn ngữ dịch", ["English", "Vietnamese", "Japanese", "French"], key=f"cd_tr_lang_{doc_id}")
            if st.button("🌐 Dịch Tài liệu", key=f"cd_ai_tr_{doc_id}", use_container_width=True):
                with st.spinner(f"Đang dịch sang {tgt_lang}..."):
                    ok_ai, msg_ai, res_ai = execute_ai_pipeline(
                        ctx["company_id"], doc, ctx["membership"], "translate",
                        ctx["access_token"], ctx["user_id"], ctx["user_email"], api_key=cfg_api_key, target_language=tgt_lang,
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)
        with cp4:
            if st.button("📈 Phân tích Cảm xúc", key=f"cd_ai_sent_{doc_id}", use_container_width=True):
                with st.spinner("Đang phân tích sắc thái văn bản..."):
                    ok_ai, msg_ai, res_ai = execute_ai_pipeline(
                        ctx["company_id"], doc, ctx["membership"], "sentiment",
                        ctx["access_token"], ctx["user_id"], ctx["user_email"], api_key=cfg_api_key,
                    )
                st.session_state[f"cd_ai_out_{doc_id}"] = (ok_ai, msg_ai, res_ai)

        if st.button("⏳ Đưa Pipeline vào Hàng đợi (Pending)", key=f"cd_ai_enq_{doc_id}"):
            ok_q, msg_q, job_q = enqueue_ai_pipeline_job(
                ctx["company_id"], doc, ctx["membership"], "full_pipeline",
                ctx["access_token"], ctx["user_id"], ctx["user_email"],
            )
            st.success(f"Đã xếp hàng tác vụ `{job_q.get('id')}` ở trạng thái Chờ xử lý.") if ok_q else st.warning(msg_q)

        if f"cd_ai_out_{doc_id}" in st.session_state:
            ok_ai, msg_ai, res_ai = st.session_state[f"cd_ai_out_{doc_id}"]
            if ok_ai:
                st.success(msg_ai)
                if res_ai:
                    st.json(res_ai)
            else:
                st.error(msg_ai)


def _render_versions_tab(ctx: Dict[str, Any], doc: Dict[str, Any]) -> None:
    doc_id = str(doc.get("id") or "")
    doc_perms = fetch_document_permissions(doc_id, ctx["access_token"])
    can_ver = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="upload_version", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])
    can_dl = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="download", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])

    versions = fetch_document_versions(ctx["company_id"], doc_id, ctx["access_token"])
    st.markdown(f"#### 🕒 Lịch sử Phiên bản: {escape(str(doc.get('title') or doc.get('file_name')))}")

    if versions:
        v_rows = []
        for v in versions:
            up = v.get("user_profiles") or {}
            v_rows.append(
                {
                    "Phiên bản": f"v{v.get('version_number')}",
                    "Tên tệp": v.get("file_name"),
                    "Dung lượng": _fmt_size(v.get("file_size")),
                    "Ghi chú thay đổi": v.get("change_note") or "—",
                    "Đã che PII": "Có" if v.get("is_redacted_version") else "Không",
                    "SHA-256": str(v.get("checksum_sha256") or "")[:16],
                    "Người cập nhật": up.get("full_name") or up.get("email") or "—",
                    "Thời gian": _fmt_dt(v.get("created_at")),
                }
            )
        st.dataframe(pd.DataFrame(v_rows), use_container_width=True, hide_index=True)

        v_map = {str(v["id"]): v for v in versions}
        sel_vid = st.selectbox(
            "Chọn phiên bản để tải xuống hoặc khôi phục",
            options=list(v_map.keys()),
            format_func=lambda k: f"v{v_map[k].get('version_number')} — {v_map[k].get('file_name')} ({_fmt_dt(v_map[k].get('created_at'))})",
            key=f"cd_ver_pick_{doc_id}",
        )
        sel_ver = v_map[sel_vid]
        cv1, cv2 = st.columns(2)
        with cv1:
            if can_dl and st.button("⬇️ Chuẩn bị tải phiên bản này", key=f"cd_ver_prep_{doc_id}", use_container_width=True):
                ok_dl, v_bytes, err_dl = download_company_document(str(sel_ver.get("storage_path") or ""), ctx["access_token"], ctx["company_id"])
                if ok_dl:
                    st.session_state[f"cd_ver_bytes_{sel_vid}"] = v_bytes
                else:
                    st.error(err_dl)
            if f"cd_ver_bytes_{sel_vid}" in st.session_state:
                st.download_button(
                    f"💾 Tải v{sel_ver.get('version_number')}",
                    data=st.session_state[f"cd_ver_bytes_{sel_vid}"],
                    file_name=sel_ver.get("file_name") or "version.pdf",
                    mime=sel_ver.get("mime_type") or "application/octet-stream",
                    use_container_width=True,
                    key=f"cd_ver_dl_{sel_vid}",
                )
        with cv2:
            if can_ver and can_dl:
                if st.button("🔄 Khôi phục thành phiên bản mới nhất", key=f"cd_ver_res_{doc_id}", use_container_width=True):
                    ok_r, msg_r = restore_company_document_version(
                        ctx["company_id"], doc, ctx["membership"], sel_ver, ctx["access_token"], ctx["user_id"], ctx["user_email"]
                    )
                    if ok_r:
                        st.success(msg_r)
                        st.rerun()
                    else:
                        st.error(msg_r)

        if len(versions) >= 2:
            with st.expander("⚖️ So sánh 2 phiên bản", expanded=False):
                cc1, cc2 = st.columns(2)
                keys = list(v_map.keys())
                with cc1:
                    va_id = st.selectbox("Phiên bản A (Cũ hơn)", keys, index=min(1, len(keys) - 1), format_func=lambda k: f"v{v_map[k].get('version_number')} ({v_map[k].get('file_name')})", key=f"cd_cmp_a_{doc_id}")
                with cc2:
                    vb_id = st.selectbox("Phiên bản B (Mới hơn)", keys, index=0, format_func=lambda k: f"v{v_map[k].get('version_number')} ({v_map[k].get('file_name')})", key=f"cd_cmp_b_{doc_id}")
                if st.button("So sánh ngay", key=f"cd_cmp_btn_{doc_id}"):
                    cmp_res = compare_document_versions(ctx["company_id"], v_map[va_id], v_map[vb_id], ctx["access_token"] if can_dl else "")
                    st.write(f"**Khớp nội dung (SHA-256):** {'Có' if cmp_res['same_checksum'] else 'Khác nhau'} • **Chênh lệch dung lượng:** {cmp_res['size_delta_bytes']} bytes")
                    if cmp_res.get("text_diff"):
                        st.code(cmp_res["text_diff"], language="diff")
    else:
        st.info("Chưa có lịch sử phiên bản chi tiết cho tài liệu này.")

    with st.container(border=True):
        st.markdown("**➕ Tải lên phiên bản mới (Không ghi đè phiên bản cũ)**")
        if not can_ver:
            st.warning("⛔ Bạn chưa được cấp quyền tải phiên bản mới (`doc_version_manage` / ACL `can_upload_version`).")
        else:
            with st.form(f"cd_new_ver_form_{doc_id}"):
                nv_file = st.file_uploader("Chọn tệp phiên bản mới", type=["pdf", "png", "jpg", "jpeg", "txt", "docx"])
                nv_note = st.text_input("Ghi chú thay đổi *", placeholder="Ví dụ: Bổ sung phụ lục 02, cập nhật điều khoản...")
                if st.form_submit_button("Lưu thành phiên bản mới", type="primary"):
                    if not nv_file:
                        st.error("Vui lòng chọn tệp.")
                    else:
                        ok_nv, msg_nv, _ = upload_new_document_version(
                            company_id=ctx["company_id"],
                            doc=doc,
                            membership=ctx["membership"],
                            file_name=nv_file.name,
                            file_bytes=nv_file.getvalue(),
                            mime_type=nv_file.type or "application/octet-stream",
                            change_note=nv_note,
                            access_token=ctx["access_token"],
                            actor_id=ctx["user_id"],
                            actor_email=ctx["user_email"],
                        )
                        if ok_nv:
                            st.success(msg_nv)
                            st.rerun()
                        else:
                            st.error(msg_nv)


def _render_acl_tab(
    ctx: Dict[str, Any],
    doc: Dict[str, Any],
    depts: List[Dict[str, Any]],
    roles: List[Dict[str, Any]],
    members: List[Dict[str, Any]],
    groups: List[Dict[str, Any]],
) -> None:
    doc_id = str(doc.get("id") or "")
    doc_perms = fetch_document_permissions(doc_id, ctx["access_token"])
    can_share = can_access_company_document(doc, ctx["membership"], ctx["user_id"], action="share", doc_permissions=doc_perms, member_overrides=ctx["overrides"], user_group_ids=ctx["group_ids"])

    if not can_share:
        st.warning("⛔ Bạn chưa được cấp quyền phân quyền/chia sẻ tài liệu (`doc_share` / `manage_documents` / ACL `can_share`).")
        return

    with st.form(f"cd_vis_form_{doc_id}"):
        st.markdown("**1. Phạm vi truy cập tổng thể của tài liệu**")
        vis_opts = ["company", "department", "group", "restricted"]
        vis_labels = {
            "company": "Toàn doanh nghiệp",
            "department": "Theo phòng ban sở hữu",
            "group": "Theo nhóm nhân viên (ACL)",
            "restricted": "Tài liệu cụ thể (Restricted ACL)",
        }
        cur_vis = str(doc.get("visibility") or "company")
        new_vis = st.selectbox("Phạm vi", vis_opts, index=vis_opts.index(cur_vis) if cur_vis in vis_opts else 0, format_func=lambda k: vis_labels.get(k, k))
        dept_opts = {"": "Không gắn phòng ban"}
        for d in depts:
            dept_opts[str(d["id"])] = d["name"]
        cur_dept = str(doc.get("department_id") or "")
        new_dept = st.selectbox("Phòng ban sở hữu", list(dept_opts.keys()), index=list(dept_opts.keys()).index(cur_dept) if cur_dept in dept_opts else 0, format_func=lambda k: dept_opts.get(k, k))
        if st.form_submit_button("Cập nhật phạm vi"):
            ok_v, msg_v = update_document_visibility(
                ctx["company_id"], doc_id, new_vis, new_dept or None, ctx["access_token"], ctx["user_id"], ctx["user_email"]
            )
            st.success(msg_v) if ok_v else st.error(msg_v)
            if ok_v:
                st.rerun()

    st.markdown("**2. Cấp quyền chi tiết 7 hành động (Vai trò / Phòng ban / Nhóm nhân viên / Từng thành viên)**")
    t_type = st.selectbox(
        "Đối tượng áp dụng",
        options=["role", "department", "group", "user"],
        format_func=lambda k: {"role": "Vai trò", "department": "Phòng ban", "group": "Nhóm nhân viên", "user": "Từng thành viên"}.get(k, k),
        key=f"cd_acl_type_{doc_id}",
    )
    target_map: Dict[str, str] = {}
    if t_type == "role":
        target_map = {str(r["id"]): r["name"] for r in roles}
    elif t_type == "department":
        target_map = {str(d["id"]): d["name"] for d in depts}
    elif t_type == "group":
        target_map = {str(g["id"]): g["name"] for g in groups}
    else:
        for m in members:
            up = m.get("user_profiles") or {}
            uid = str(m.get("user_id") or "")
            if uid:
                target_map[uid] = up.get("full_name") or up.get("email") or uid

    if not target_map:
        st.info("Chưa có đối tượng phù hợp trong nhóm đã chọn. Hãy tạo Phòng ban / Nhóm nhân viên / Vai trò trước.")
    else:
        with st.form(f"cd_acl_grant_{doc_id}"):
            t_id = st.selectbox("Chọn đối tượng", list(target_map.keys()), format_func=lambda k: target_map.get(k, k))
            a1, a2, a3, a4 = st.columns(4)
            f_view = a1.checkbox("Xem (view)", value=True)
            f_dl = a2.checkbox("Tải xuống (download)", value=True)
            f_edit = a3.checkbox("Sửa thông tin (edit)", value=False)
            f_ver = a4.checkbox("Tải phiên bản (version)", value=False)
            b1, b2, b3, _ = st.columns(4)
            f_proc = b1.checkbox("Xử lý AI (process)", value=False)
            f_share = b2.checkbox("Chia sẻ ACL (share)", value=False)
            f_del = b3.checkbox("Xóa tài liệu (delete)", value=False)
            if st.form_submit_button("Lưu phân quyền tài liệu", type="primary"):
                ok_g, msg_g = grant_document_permission(
                    company_id=ctx["company_id"],
                    document_id=doc_id,
                    target_type=t_type,
                    target_id=t_id,
                    can_view=f_view,
                    can_process=f_proc,
                    can_download=f_dl,
                    can_delete=f_del,
                    can_edit=f_edit,
                    can_upload_version=f_ver,
                    can_share=f_share,
                    access_token=ctx["access_token"],
                    actor_id=ctx["user_id"],
                    actor_email=ctx["user_email"],
                )
                st.success(msg_g) if ok_g else st.error(msg_g)
                if ok_g:
                    st.rerun()

    if doc_perms:
        role_names = {str(r["id"]): r["name"] for r in roles}
        dept_names = {str(d["id"]): d["name"] for d in depts}
        grp_names = {str(g["id"]): g["name"] for g in groups}
        user_names = {str(m.get("user_id")): ((m.get("user_profiles") or {}).get("full_name") or (m.get("user_profiles") or {}).get("email") or str(m.get("user_id"))) for m in members}
        st.markdown("**Danh sách quyền đang áp dụng trên tài liệu:**")
        for dp in doc_perms:
            tt = dp.get("target_type")
            tid = str(dp.get("target_id") or "")
            label = {"role": role_names, "department": dept_names, "group": grp_names, "user": user_names}.get(tt, {}).get(tid, tid)
            flags = [k.replace("can_", "") for k in ("can_view", "can_download", "can_edit", "can_upload_version", "can_process", "can_share", "can_delete") if dp.get(k)]
            c_left, c_right = st.columns([4, 1])
            c_left.write(f"• **{tt}**: `{label}` → {', '.join(flags) or 'Không có quyền'}")
            if c_right.button("Thu hồi", key=f"cd_rev_{dp['id']}"):
                ok_r, msg_r = revoke_document_permission(ctx["company_id"], doc_id, str(dp["id"]), ctx["access_token"], ctx["user_id"], ctx["user_email"])
                st.success(msg_r) if ok_r else st.error(msg_r)
                if ok_r:
                    st.rerun()


def _render_categories_and_groups_tab(
    ctx: Dict[str, Any],
    cats: List[Dict[str, Any]],
    doc_types: List[Dict[str, Any]],
    groups: List[Dict[str, Any]],
    members: List[Dict[str, Any]],
) -> None:
    eff = ctx["eff"]
    can_cat = bool(eff.get("doc_category_manage") or eff.get("manage_documents"))
    can_grp = bool(eff.get("manage_employees") or eff.get("manage_documents") or eff.get("doc_share"))

    c_cat, c_grp = st.columns(2)
    with c_cat:
        st.markdown("#### 🗂️ Danh mục Tài liệu Doanh nghiệp")
        if can_cat:
            if st.button("✨ Khởi tạo 7 danh mục chuẩn (Nhân sự, Hợp đồng, Kế toán...)", use_container_width=True):
                ok_s, msg_s, _ = seed_default_categories(ctx["company_id"], ctx["access_token"], ctx["user_id"], ctx["user_email"])
                st.success(msg_s) if ok_s else st.error(msg_s)
                if ok_s:
                    st.rerun()
            with st.form("cd_create_cat_form"):
                nc_name = st.text_input("Tên danh mục mới *")
                nc_code = st.text_input("Mã danh mục (tùy chọn)")
                nc_desc = st.text_input("Mô tả")
                if st.form_submit_button("Thêm danh mục", type="primary"):
                    ok_c, msg_c = create_document_category(ctx["company_id"], nc_name, nc_code, nc_desc, ctx["access_token"], ctx["user_id"], ctx["user_email"])
                    st.success(msg_c) if ok_c else st.error(msg_c)
                    if ok_c:
                        st.rerun()
        if cats:
            for c in cats:
                with st.expander(f"{'🟢' if c.get('is_active') else '⚪'} {c.get('name')} ({c.get('code') or '—'})"):
                    st.caption(c.get("description") or "Không có mô tả.")
                    if can_cat:
                        with st.form(f"cd_upd_cat_{c['id']}"):
                            e_name = st.text_input("Tên danh mục", value=str(c.get("name") or ""))
                            e_desc = st.text_input("Mô tả", value=str(c.get("description") or ""))
                            e_act = st.checkbox("Đang hoạt động", value=bool(c.get("is_active", True)))
                            b1, b2 = st.columns(2)
                            if b1.form_submit_button("Lưu"):
                                ok_u, msg_u = update_document_category(ctx["company_id"], str(c["id"]), e_name, e_desc, e_act, ctx["access_token"], ctx["user_id"], ctx["user_email"])
                                st.success(msg_u) if ok_u else st.error(msg_u)
                                if ok_u:
                                    st.rerun()
                            if b2.form_submit_button("Xóa"):
                                ok_d, msg_d = delete_document_category(ctx["company_id"], str(c["id"]), ctx["access_token"], ctx["user_id"], ctx["user_email"])
                                st.success(msg_d) if ok_d else st.error(msg_d)
                                if ok_d:
                                    st.rerun()
        else:
            st.info("Doanh nghiệp chưa có danh mục tài liệu nào.")

        if doc_types:
            with st.expander("📌 Loại tài liệu hệ thống & doanh nghiệp"):
                st.dataframe(pd.DataFrame([{"Mã": t.get("code"), "Tên": t.get("name"), "AI Label": t.get("ai_label") or "—"} for t in doc_types]), use_container_width=True, hide_index=True)

    with c_grp:
        st.markdown("#### 👥 Nhóm Nhân viên (Phân quyền theo Nhóm)")
        if can_grp:
            with st.form("cd_create_grp_form"):
                ng_name = st.text_input("Tên nhóm nhân viên *")
                ng_desc = st.text_input("Mô tả nhóm")
                if st.form_submit_button("Tạo nhóm nhân viên", type="primary"):
                    ok_g, msg_g = create_company_group(ctx["company_id"], ng_name, ng_desc, ctx["access_token"], ctx["user_id"], ctx["user_email"])
                    st.success(msg_g) if ok_g else st.error(msg_g)
                    if ok_g:
                        st.rerun()

        user_map = {
            str(m.get("user_id")): f"{(m.get('user_profiles') or {}).get('full_name') or 'Thành viên'} ({(m.get('user_profiles') or {}).get('email') or ''})"
            for m in members if m.get("user_id")
        }
        if groups:
            for g in groups:
                g_members = g.get("members") or []
                with st.expander(f"👥 {g.get('name')} ({len(g_members)} thành viên)"):
                    st.caption(g.get("description") or "Không có mô tả.")
                    for gm in g_members:
                        uid = str(gm.get("user_id") or "")
                        mc1, mc2 = st.columns([4, 1])
                        mc1.write(f"• {user_map.get(uid, uid)}")
                        if can_grp and mc2.button("Gỡ", key=f"cd_rm_gm_{gm['id']}"):
                            ok_rm, msg_rm = remove_user_from_company_group(ctx["company_id"], str(g["id"]), uid, ctx["access_token"], ctx["user_id"], ctx["user_email"])
                            st.success(msg_rm) if ok_rm else st.error(msg_rm)
                            if ok_rm:
                                st.rerun()
                    if can_grp and user_map:
                        add_uid = st.selectbox("Thêm thành viên vào nhóm", list(user_map.keys()), format_func=lambda k: user_map[k], key=f"cd_add_gm_sel_{g['id']}")
                        ca, cb = st.columns(2)
                        if ca.button("➕ Thêm vào nhóm", key=f"cd_add_gm_btn_{g['id']}", use_container_width=True):
                            ok_ag, msg_ag = add_user_to_company_group(ctx["company_id"], str(g["id"]), add_uid, ctx["access_token"], ctx["user_id"], ctx["user_email"])
                            st.success(msg_ag) if ok_ag else st.error(msg_ag)
                            if ok_ag:
                                st.rerun()
                        if cb.button("🗑️ Xóa nhóm", key=f"cd_del_grp_{g['id']}", use_container_width=True):
                            ok_dg, msg_dg = delete_company_group(ctx["company_id"], str(g["id"]), ctx["access_token"], ctx["user_id"], ctx["user_email"])
                            st.success(msg_dg) if ok_dg else st.error(msg_dg)
                            if ok_dg:
                                st.rerun()
        else:
            st.info("Chưa có nhóm nhân viên nào.")


def _render_ai_history_tab(ctx: Dict[str, Any], doc: Dict[str, Any]) -> None:
    doc_id = str(doc.get("id") or "")
    history = fetch_document_processing_history(ctx["company_id"], doc_id, ctx["access_token"])
    st.markdown(f"#### 📜 Theo dõi Trạng thái & Lịch sử Xử lý AI: {escape(str(doc.get('title') or doc.get('file_name')))}")

    f1, f2, f3 = st.columns(3)
    with f1:
        scope_mode = st.selectbox("Phạm vi theo dõi", ["Tài liệu đang chọn", "Toàn doanh nghiệp (trong quyền)"], key=f"cd_mon_scope_{doc_id}")
    with f2:
        st_filter = st.selectbox(
            "Lọc trạng thái",
            ["", "pending", "processing", "completed", "failed", "cancelled"],
            format_func=lambda k: "Tất cả trạng thái" if not k else f"{JOB_STATUS_LABELS.get(k, k)} ({k})",
            key=f"cd_mon_st_{doc_id}",
        )
    with f3:
        type_filter = st.selectbox(
            "Lọc loại xử lý",
            ["", "ocr", "classify", "extract_form", "pii_scan", "redact", "summary", "translate", "sentiment", "qna_index", "qna", "knowledge_graph", "full_pipeline"],
            format_func=lambda k: "Tất cả loại" if not k else k,
            key=f"cd_mon_type_{doc_id}",
        )

    jobs = fetch_company_ai_jobs(
        ctx["company_id"],
        ctx["access_token"],
        document_id=doc_id if scope_mode == "Tài liệu đang chọn" else "",
        status=st_filter,
        job_type=type_filter,
        limit=100,
    )

    if jobs:
        st.markdown(f"**Danh sách tác vụ AI ({len(jobs)} bản ghi):**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Tài liệu": (j.get("company_documents") or {}).get("title") or (j.get("company_documents") or {}).get("file_name") or str(j.get("document_id"))[:8],
                        "Loại": j.get("job_type"),
                        "Engine": j.get("engine_name"),
                        "Trạng thái": JOB_STATUS_LABELS.get(str(j.get("status") or ""), j.get("status")),
                        "Tiến độ": f"{int(j.get('progress_percent') or 0)}%",
                        "Bước hiện tại": j.get("current_step") or "—",
                        "Thời lượng (ms)": j.get("duration_ms") or 0,
                        "Lỗi": j.get("error_message") or "—",
                        "Thời điểm": _fmt_dt(j.get("created_at")),
                    }
                    for j in jobs
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

        # Điều khiển vòng đời job: Thực thi Pending / Hủy / Thử lại (Retry)
        j_map = {str(j["id"]): j for j in jobs}
        sel_jid = st.selectbox(
            "Chọn tác vụ để điều khiển (Thực thi / Hủy / Thử lại):",
            options=list(j_map.keys()),
            format_func=lambda k: f"[{JOB_STATUS_LABELS.get(str(j_map[k].get('status')), '')}] {j_map[k].get('job_type')} — {_fmt_dt(j_map[k].get('created_at'))}",
            key=f"cd_job_ctrl_{doc_id}",
        )
        sel_job = j_map[sel_jid]
        j_status = str(sel_job.get("status") or "")
        job_doc_id = str(sel_job.get("document_id") or doc_id)
        job_doc = doc if job_doc_id == doc_id else _resolve_doc_by_id(fetch_company_documents_filtered(ctx["company_id"], ctx["access_token"]), job_doc_id)

        jc1, jc2, jc3 = st.columns(3)
        with jc1:
            if j_status == "pending" and job_doc and st.button("▶️ Thực thi tác vụ đang chờ", key=f"cd_job_run_{doc_id}", use_container_width=True):
                with st.spinner("Đang thực thi tác vụ từ hàng đợi..."):
                    ok_r, msg_r, _ = execute_ai_pipeline(
                        ctx["company_id"], job_doc, ctx["membership"], str(sel_job.get("job_type") or "ocr"),
                        ctx["access_token"], ctx["user_id"], ctx["user_email"],
                        api_key=ctx["api_key"], poppler_path=ctx["poppler_path"],
                        existing_job_id=sel_jid,
                    )
                st.success(msg_r) if ok_r else st.error(msg_r)
                st.rerun()
        with jc2:
            if j_status in ("pending", "processing") and st.button("🛑 Hủy tác vụ", key=f"cd_job_cancel_{doc_id}", use_container_width=True):
                ok_c, msg_c = cancel_ai_job(
                    ctx["company_id"], sel_job, job_doc, ctx["membership"], ctx["access_token"], ctx["user_id"], ctx["user_email"]
                )
                st.success(msg_c) if ok_c else st.error(msg_c)
                if ok_c:
                    st.rerun()
        with jc3:
            if j_status in ("failed", "cancelled") and job_doc and st.button("🔄 Thử lại (Retry)", key=f"cd_job_retry_{doc_id}", use_container_width=True):
                with st.spinner("Đang chạy lại tác vụ..."):
                    ok_rt, msg_rt, _ = retry_failed_or_cancelled_job(
                        ctx["company_id"], sel_job, job_doc, ctx["membership"],
                        ctx["access_token"], ctx["user_id"], ctx["user_email"],
                        api_key=ctx["api_key"], poppler_path=ctx["poppler_path"],
                    )
                st.success(msg_rt) if ok_rt else st.error(msg_rt)
                st.rerun()
    else:
        st.info("Chưa có lịch sử xử lý AI nào khớp điều kiện.")

    if history.get("classification_results"):
        with st.expander("🏷️ Kết quả Phân loại AI", expanded=False):
            for c in history["classification_results"]:
                st.write(f"- **{c.get('model_name')}**: `{c.get('predicted_label')}` ({float(c.get('confidence') or 0):.1f}%) — {_fmt_dt(c.get('created_at'))}")
    if history.get("ocr_results"):
        with st.expander("📝 Kết quả OCR", expanded=False):
            for o in history["ocr_results"]:
                st.caption(f"Engine: {o.get('ocr_engine')} • Trang: {o.get('page_count')} • {_fmt_dt(o.get('created_at'))}")
                st.text_area("Nội dung trích xuất", value=str(o.get("extracted_text") or "")[:4000], height=140, key=f"cd_ocr_txt_{o['id']}")
    if history.get("pii_detections"):
        with st.expander("🔍 Kết quả Phát hiện PII", expanded=False):
            st.dataframe(pd.DataFrame([{"Loại PII": p.get("pii_type"), "Số lượng": p.get("match_count"), "Mức độ": p.get("severity"), "Mẫu che": p.get("masked_preview")} for p in history["pii_detections"]]), use_container_width=True, hide_index=True)
    if history.get("redaction_logs"):
        with st.expander("🛡️ Lịch sử Che thông tin PDF (Redaction)", expanded=False):
            st.dataframe(pd.DataFrame([{"Loại đã che": ", ".join(r.get("redacted_types") or []), "Tổng mục che": r.get("total_redacted_items"), "Trạng thái": r.get("status"), "Thời điểm": _fmt_dt(r.get("created_at"))} for r in history["redaction_logs"]]), use_container_width=True, hide_index=True)


def show_company_documents_ui(
    membership: Dict[str, Any],
    api_key: str = "",
    poppler_path: str = "",
) -> None:
    if not membership:
        st.info("Vui lòng chọn hoặc tham gia một Doanh nghiệp đủ điều kiện Enterprise ở Sidebar để sử dụng Kho Tài liệu Doanh nghiệp.")
        return

    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        st.error(f"⛔ {elig_msg}")
        return

    company = membership.get("companies") or {}
    role = membership.get("company_roles") or {}
    company_id = str(membership.get("company_id") or company.get("id") or "")
    access_token = st.session_state.get("auth_access_token") or ""
    auth_user = st.session_state.get("auth_user") or {}
    user_id = str(auth_user.get("id") or "")
    user_email = str(auth_user.get("email") or "")
    member_id = str(membership.get("id") or "")

    overrides = fetch_company_member_permissions(company_id, member_id, access_token) if member_id else []
    eff = evaluate_effective_permissions(membership, member_overrides=overrides)
    group_ids = fetch_my_company_group_ids(company_id, user_id, access_token)

    render_page_header(
        title="Kho Tài liệu Doanh nghiệp",
        description="Lưu trữ tập trung, phân quyền chi tiết 7 cấp độ, quản lý phiên bản không ghi đè và tích hợp xử lý AI.",
        breadcrumb="Doanh nghiệp / Tài liệu & Phiên bản",
        badges=[
            {"text": company.get("name") or "Doanh nghiệp", "type": "indigo"},
            {"text": f"Vai trò: {role.get('name') or 'Thành viên'}", "type": "neutral"},
            {"text": "Private Storage + ACL", "type": "success"},
        ],
        icon="folder",
    )

    if company.get("status") != "active":
        st.warning("Doanh nghiệp hiện đang ở trạng thái tạm khóa hoặc chờ phê duyệt.")
        return

    depts = fetch_company_departments(company_id, access_token)
    roles = fetch_company_roles(company_id, access_token)
    members = fetch_company_members(company_id, access_token)
    cats = fetch_document_categories(company_id, access_token, active_only=False)
    active_cats = [c for c in cats if c.get("is_active", True)]
    doc_types = fetch_document_types(company_id, access_token)
    groups = fetch_company_groups(company_id, access_token)
    docs = fetch_company_documents_filtered(company_id, access_token)

    resolved_api = api_key or st.session_state.get("custom_groq_api_key") or os.getenv("GROQ_API_KEY", "")
    resolved_poppler = poppler_path or os.getenv("POPPLER_PATH", "")

    ctx = {
        "company_id": company_id,
        "access_token": access_token,
        "user_id": user_id,
        "user_email": user_email,
        "membership": membership,
        "overrides": overrides,
        "eff": eff,
        "group_ids": group_ids,
        "api_key": resolved_api,
        "poppler_path": resolved_poppler,
    }

    t_repo, t_detail, t_ver, t_acl, t_cat, t_ai = st.tabs(
        [
            "📚 Kho tài liệu",
            "📄 Chi tiết & Xử lý AI",
            "🕒 Lịch sử phiên bản",
            "🔐 Quyền truy cập tài liệu",
            "🗂️ Danh mục & Nhóm",
            "📜 Lịch sử xử lý AI",
        ]
    )

    with t_repo:
        selected_doc = _render_repo_tab(ctx, docs, depts, active_cats, doc_types, members)

    # Đảm bảo tài liệu đang chọn luôn đồng bộ giữa các tab
    selected_doc = _resolve_doc_by_id(docs, st.session_state.get("cd_selected_doc_id") or "")

    with t_detail:
        if selected_doc:
            _render_detail_and_ai_tab(ctx, selected_doc, depts, active_cats, doc_types)
        else:
            render_empty_state(icon="📄", title="Chưa có tài liệu nào", description="Hãy tải lên tài liệu đầu tiên ở tab Kho tài liệu.")

    with t_ver:
        if selected_doc:
            _render_versions_tab(ctx, selected_doc)
        else:
            render_empty_state(icon="🕒", title="Chưa chọn tài liệu", description="Hãy chọn hoặc tải lên tài liệu để xem phiên bản.")

    with t_acl:
        if selected_doc:
            _render_acl_tab(ctx, selected_doc, depts, roles, members, groups)
        else:
            render_empty_state(icon="🔐", title="Chưa chọn tài liệu", description="Hãy chọn một tài liệu để cấu hình quyền truy cập.")

    with t_cat:
        _render_categories_and_groups_tab(ctx, cats, doc_types, groups, members)

    with t_ai:
        if selected_doc:
            _render_ai_history_tab(ctx, selected_doc)
        else:
            render_empty_state(icon="📜", title="Chưa chọn tài liệu", description="Hãy chọn tài liệu để xem nhật ký OCR, phân loại, PII và Redaction.")
