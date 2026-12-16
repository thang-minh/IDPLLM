# ui_modules/pdf_redaction_ui.py
"""
Giao diện Phát hiện & Che Thông tin Nhạy cảm Có Lựa chọn trên PDF (Nhiệm vụ 8):
- Hỗ trợ cả tệp tải lên cục bộ và Tài liệu từ Kho Doanh nghiệp (kiểm tra quyền + lưu phiên bản mới).
- Hỗ trợ 8 nhóm PII (Email, SĐT, CCCD/CMND, Địa chỉ, MST, STK, Ngày sinh, Họ và tên).
- Hỗ trợ cả PDF text layer và PDF quét/scan qua Tesseract OCR ánh xạ tọa độ từng từ.
- Cho phép chọn/bỏ chọn theo nhóm VÀ từng vị trí xuất hiện riêng lẻ, chỉnh sửa text mơ hồ.
- Xem trước bản đánh dấu (Đỏ = sẽ che, Vàng = bỏ qua) trước khi thực thi.
- Che thực sự lớp text + pixel ảnh, hậu kiểm tính không thể khôi phục & lưu log vị trí.
"""

import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from logic.ai_pipeline_service import (
    apply_selective_redaction_for_enterprise_doc,
    filter_authorized_documents,
    scan_enterprise_pdf_for_pii,
)
from logic.company_document_service import (
    fetch_company_documents_filtered,
    fetch_my_company_group_ids,
)
from logic.company_service import (
    download_company_document,
    fetch_company_member_permissions,
    has_permission,
)
from logic.security_service import is_company_enterprise_eligible
from logic.redaction_logic import (
    DEFAULT_PII_ORDER,
    PII_PATTERNS,
    detect_pii_in_pdf,
    mask_value,
    normalize_spaces,
    redact_pdf_by_findings,
    relocate_finding_on_page,
    render_pdf_page_to_png_bytes,
    render_preview_with_redaction_boxes,
    save_redaction_report,
)
from ui_utils.ui_components import render_empty_state, render_page_header


def init_redaction_state() -> None:
    defaults = {
        "redaction_detect_report": None,
        "redaction_findings": [],
        "redaction_final_report": None,
        "redaction_output_path": None,
        "redaction_report_path": None,
        "redaction_input_path": None,
        "redaction_last_source_key": None,
        "redaction_last_filename": None,
        "redaction_enterprise_doc": None,
        "redaction_saved_version": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def reset_redaction_state(source_key: Optional[str] = None, filename: Optional[str] = None) -> None:
    st.session_state.redaction_detect_report = None
    st.session_state.redaction_findings = []
    st.session_state.redaction_final_report = None
    st.session_state.redaction_output_path = None
    st.session_state.redaction_report_path = None
    st.session_state.redaction_input_path = None
    st.session_state.redaction_last_source_key = source_key
    st.session_state.redaction_last_filename = filename
    st.session_state.redaction_enterprise_doc = None
    st.session_state.redaction_saved_version = None


def _fmt_bbox(bbox: Any) -> str:
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        return f"({bbox[0]:.0f}, {bbox[1]:.0f}, {bbox[2]:.0f}, {bbox[3]:.0f})"
    return "Theo chuỗi"


def _set_all_findings_selected(flag: bool, pii_type_filter: Optional[str] = None) -> None:
    updated: List[Dict[str, Any]] = []
    for item in st.session_state.get("redaction_findings") or []:
        cp = dict(item)
        if not pii_type_filter or cp.get("type") == pii_type_filter:
            cp["selected"] = flag
        updated.append(cp)
    st.session_state.redaction_findings = updated


def _render_findings_selector(input_path: str, show_raw_values: bool) -> None:
    findings: List[Dict[str, Any]] = st.session_state.get("redaction_findings") or []
    report: Optional[Dict[str, Any]] = st.session_state.get("redaction_detect_report")
    if not report:
        return

    with st.container(border=True):
        st.markdown(
            """
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                <span style="font-weight: 700; font-size: 15px; color: #0F172A;">2. Kết quả Quét & Lựa chọn Từng Vị trí Che</span>
                <span class="badge-soft-indigo">Per-Occurrence Selection</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if report.get("warnings"):
            for w in report["warnings"][:5]:
                st.warning(w)

        if not findings:
            st.info("Không phát hiện thông tin nhạy cảm nào khớp các nhóm đã chọn.")
            return

        summary = report.get("summary") or {}
        selected_count = sum(1 for f in findings if f.get("selected", True))
        st.caption(
            f"Tổng phát hiện: **{len(findings)}** vị trí • Đang chọn che: **{selected_count}** / {len(findings)} "
            "(Phương pháp: Regex & quy tắc ngữ cảnh / OCR tọa độ)."
        )

        # Thanh chọn nhanh theo nhóm & toàn bộ
        b1, b2, b3, b4 = st.columns([1, 1, 1.5, 1.5])
        with b1:
            if st.button("✅ Chọn tất cả", use_container_width=True, key="red_sel_all"):
                _set_all_findings_selected(True)
                st.rerun()
        with b2:
            if st.button("⬜ Bỏ chọn tất cả", use_container_width=True, key="red_desel_all"):
                _set_all_findings_selected(False)
                st.rerun()
        detected_types = [k for k, cnt in summary.items() if cnt > 0]
        with b3:
            grp_pick = st.selectbox(
                "Bật/tắt nhanh nhóm:",
                options=detected_types or ["email"],
                format_func=lambda k: f"{PII_PATTERNS.get(k, {}).get('label', k)} ({summary.get(k, 0)})",
                key="red_grp_toggle_pick",
            )
        with b4:
            g1, g2 = st.columns(2)
            if g1.button("Chọn nhóm", key="red_grp_on", use_container_width=True):
                _set_all_findings_selected(True, pii_type_filter=grp_pick)
                st.rerun()
            if g2.button("Bỏ nhóm", key="red_grp_off", use_container_width=True):
                _set_all_findings_selected(False, pii_type_filter=grp_pick)
                st.rerun()

        # Bộ lọc bảng hiển thị
        fc1, fc2 = st.columns(2)
        with fc1:
            filter_type = st.selectbox(
                "Lọc danh sách theo loại:",
                options=["ALL"] + detected_types,
                format_func=lambda k: "Tất cả loại" if k == "ALL" else PII_PATTERNS.get(k, {}).get("label", k),
                key="red_tbl_type_filter",
            )
        with fc2:
            pages_avail = sorted({int(f.get("page") or 1) for f in findings})
            filter_page = st.selectbox(
                "Lọc theo trang:",
                options=[0] + pages_avail,
                format_func=lambda p: "Tất cả trang" if p == 0 else f"Trang {p}",
                key="red_tbl_page_filter",
            )

        visible_indices: List[int] = []
        rows: List[Dict[str, Any]] = []
        for idx, item in enumerate(findings):
            if filter_type != "ALL" and item.get("type") != filter_type:
                continue
            if filter_page != 0 and int(item.get("page") or 1) != filter_page:
                continue
            visible_indices.append(idx)
            display_text = item.get("value") or "" if show_raw_values else (item.get("masked_value") or mask_value(item.get("value") or ""))
            rows.append(
                {
                    "Chọn": bool(item.get("selected", True)),
                    "STT": f"#{idx + 1}",
                    "Loại": PII_PATTERNS.get(item.get("type", ""), {}).get("label", item.get("type")),
                    "Nội dung": display_text,
                    "Trang": int(item.get("page") or 1),
                    "Tọa độ (pt)": _fmt_bbox(item.get("bbox")),
                    "Tin cậy": f"{int(float(item.get('confidence') or 0) * 100)}%",
                    "Nguồn": "OCR" if item.get("source") == "ocr" else "Text PDF",
                }
            )

        if rows:
            df_in = pd.DataFrame(rows)
            disabled_cols = ["STT", "Loại", "Trang", "Tọa độ (pt)", "Tin cậy", "Nguồn"]
            if not show_raw_values:
                disabled_cols.append("Nội dung")
            edited_df = st.data_editor(
                df_in,
                use_container_width=True,
                hide_index=True,
                disabled=disabled_cols,
                column_config={
                    "Chọn": st.column_config.CheckboxColumn("Che?", default=True),
                    "Nội dung": st.column_config.TextColumn("Nội dung phát hiện (chỉnh sửa được khi bật hiện text)"),
                },
                key="redaction_per_item_editor",
            )
            if st.button("💾 Cập nhật Lựa chọn & Nội dung đã chỉnh", key="red_apply_table_btn", type="primary"):
                updated = [dict(x) for x in findings]
                for row_pos, orig_idx in enumerate(visible_indices):
                    updated[orig_idx]["selected"] = bool(edited_df.iloc[row_pos]["Chọn"])
                    if show_raw_values:
                        new_val = normalize_spaces(str(edited_df.iloc[row_pos]["Nội dung"] or ""))
                        if new_val and new_val != updated[orig_idx].get("value"):
                            updated[orig_idx]["value"] = new_val
                            updated[orig_idx]["masked_value"] = mask_value(new_val)
                            new_rects = relocate_finding_on_page(input_path, int(updated[orig_idx].get("page") or 1), new_val)
                            if new_rects:
                                updated[orig_idx]["rects"] = new_rects
                                updated[orig_idx]["bbox"] = new_rects[0]
                st.session_state.redaction_findings = updated
                st.success("Đã cập nhật lựa chọn từng vị trí & làm mới khung xem trước.")
                st.rerun()

        # Thêm thủ công nội dung cần che (hữu ích cho họ tên/địa chỉ mơ hồ)
        with st.expander("➕ Thêm vị trí / Chuỗi văn bản cần che thủ công", expanded=False):
            m1, m2, m3 = st.columns([2, 1, 1])
            man_text = m1.text_input("Chuỗi chính xác cần che trên PDF:", key="red_manual_text")
            man_type = m2.selectbox(
                "Loại thông tin:",
                options=["full_name", "address", "id_card", "phone", "email", "bank_account"],
                format_func=lambda k: PII_PATTERNS.get(k, {}).get("label", k),
                key="red_manual_type",
            )
            man_page = m3.number_input("Trang:", min_value=1, max_value=max(1, int(report.get("page_count") or 1)), value=1, key="red_manual_page")
            if st.button("Tìm tọa độ & Thêm vào danh sách che", key="red_manual_add_btn"):
                clean_man = normalize_spaces(man_text)
                if not clean_man:
                    st.warning("Vui lòng nhập nội dung cần che.")
                else:
                    rects = relocate_finding_on_page(input_path, int(man_page), clean_man)
                    if not rects:
                        st.warning(f"Không tìm thấy text '{clean_man}' trên trang {man_page}.")
                    else:
                        updated = list(st.session_state.redaction_findings)
                        for r in rects:
                            updated.append(
                                {
                                    "id": f"manual_{man_page}_{len(updated) + 1}",
                                    "page": int(man_page),
                                    "type": man_type,
                                    "label": f"{PII_PATTERNS[man_type]['label']} (Thủ công)",
                                    "value": clean_man,
                                    "masked_value": mask_value(clean_man),
                                    "bbox": r,
                                    "rects": [r],
                                    "confidence": 1.0,
                                    "source": "manual",
                                    "method": "manual",
                                    "selected": True,
                                }
                            )
                        st.session_state.redaction_findings = updated
                        st.success(f"Đã thêm {len(rects)} vị trí trên trang {man_page}.")
                        st.rerun()


def _render_pre_redaction_preview(input_path: str, page_count: int) -> int:
    findings: List[Dict[str, Any]] = st.session_state.get("redaction_findings") or []
    with st.container(border=True):
        st.markdown(
            """
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <span style="font-weight: 700; font-size: 15px; color: #0F172A;">3. Xem trước Vị trí Dự kiến Che (Trước khi Xuất PDF)</span>
                <span class="badge-soft-warning">Non-Destructive Preview</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        p_col1, p_col2 = st.columns([1, 3])
        with p_col1:
            preview_page = int(
                st.number_input(
                    "Chọn trang xem trước:",
                    min_value=1,
                    max_value=max(1, int(page_count or 1)),
                    value=1,
                    step=1,
                    key="redaction_preview_page_num",
                )
            )
        with p_col2:
            st.info("🔴 **Khung Đỏ**: Vị trí **ĐƯỢC CHỌN** sẽ bị xóa vĩnh viễn. 🟠 **Khung Vàng**: Vị trí **BỎ QUA** (giữ nguyên). Tệp PDF gốc không bị thay đổi khi xem trước.")

        try:
            preview_png = render_preview_with_redaction_boxes(
                input_path, page_number=preview_page, findings=findings
            )
            st.image(preview_png, caption=f"Bản xem trước trang {preview_page}/{page_count}", use_container_width=True)
        except Exception as exc:
            st.caption(f"Không thể tạo ảnh xem trước: {exc}")
        return preview_page


def show_final_report(report: Optional[Dict[str, Any]], saved_version: Optional[Dict[str, Any]] = None) -> None:
    if not report:
        return
    total = int(report.get("total_redacted") or 0)
    verification = report.get("verification") or {}

    with st.container(border=True):
        st.markdown(
            """
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <span style="font-weight: 700; font-size: 15px; color: #0F172A;">4. Kết quả Che Vĩnh viễn & Hậu kiểm Bảo mật</span>
                <span class="badge-soft-success">Redacted & Verified</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if total == 0:
            st.warning("Không có vị trí nào được che.")
            return

        st.success(f"✓ Đã xóa dữ liệu vùng chọn và áp dụng che **{total}** khung nội dung trên PDF.")
        if saved_version:
            st.info(f"📦 Đã lưu thành **phiên bản mới v{saved_version.get('version_number')}** trên Kho Doanh nghiệp (`{saved_version.get('storage_path')}`), giữ nguyên phiên bản gốc.")

        if verification:
            v1, v2, v3 = st.columns(3)
            v1.metric("Kiểm tra Text Layer", "Sạch (0 khớp còn sót)" if verification.get("verified_text_layer_clean") else f"Còn {len(verification.get('remaining_text_matches', []))} khớp")
            v2.metric("Metadata PDF", "Đã xóa sạch" if verification.get("metadata_cleared") else f"Còn {len(verification.get('remaining_metadata_keys', []))} trường")
            v3.metric("Trang đã kiểm tra", verification.get("pages_checked", 0))
            for note in verification.get("notes") or []:
                st.caption(f"ℹ️ {note}")


def show_pdf_redaction_ui() -> None:
    init_redaction_state()

    render_page_header(
        title="Che Thông tin Nhạy cảm Có Lựa chọn (PDF Redaction)",
        description="Phát hiện theo từng vị trí (hỗ trợ cả PDF text layer và PDF quét OCR), xem trước trực quan, chọn từng mục cần che và xóa vĩnh viễn nội dung khỏi PDF.",
        breadcrumb="Bảo mật PII / Selective Deep Redaction",
        badges=[
            {"text": "Text Layer + Tesseract OCR", "type": "indigo"},
            {"text": "Chọn Từng Vị trí", "type": "success"},
            {"text": "Privacy Guard", "type": "info"},
        ],
        icon="shield",
    )

    active_membership = st.session_state.get("active_company_membership")
    is_ent, _ = is_company_enterprise_eligible(active_membership)
    can_detect_pii = True if not is_ent else (has_permission(active_membership, "doc_pii_detect") or has_permission(active_membership, "doc_pii_redact") or has_permission(active_membership, "manage_documents"))
    can_redact_pii = True if not is_ent else (has_permission(active_membership, "doc_pii_redact") or has_permission(active_membership, "manage_documents"))

    if is_ent and not can_detect_pii:
        st.error("⛔ Vai trò hiện tại chưa được cấp quyền phát hiện hoặc che thông tin nhạy cảm (`doc_pii_detect` / `doc_pii_redact`).")
        return

    # 0. Chọn nguồn PDF: Tải lên cục bộ hoặc từ Kho Tài liệu Doanh nghiệp
    uploaded_file = None
    chosen_ent_doc: Optional[Dict[str, Any]] = None
    company_id = str((active_membership or {}).get("company_id") or "")
    access_token = st.session_state.get("auth_access_token") or ""
    auth_user = st.session_state.get("auth_user") or {}
    user_id = str(auth_user.get("id") or "")
    user_email = str(auth_user.get("email") or "")

    if is_ent:
        src_mode = st.radio(
            "Nguồn tài liệu PDF cần kiểm tra & che:",
            options=["enterprise", "local"],
            format_func=lambda m: "🏢 Tài liệu trong Kho Doanh nghiệp (lưu phiên bản mới lên Cloud)" if m == "enterprise" else "📤 Tải PDF cục bộ (tải về máy)",
            horizontal=True,
            key="red_source_mode_radio",
        )
    else:
        src_mode = "local"

    if src_mode == "enterprise" and is_ent:
        overrides = fetch_company_member_permissions(company_id, str(active_membership.get("id") or ""), access_token)
        group_ids = fetch_my_company_group_ids(company_id, user_id, access_token)
        pdf_docs = [
            d for d in filter_authorized_documents(
                fetch_company_documents_filtered(company_id, access_token),
                company_id, active_membership, user_id, access_token,
                required_action="process", group_ids=group_ids, overrides=overrides,
            )
            if str(d.get("file_name") or "").lower().endswith(".pdf")
        ]
        if not pdf_docs:
            render_empty_state(icon="🏢", title="Không có tài liệu PDF doanh nghiệp hợp lệ", description="Chưa có tệp PDF nào thuộc quyền xử lý AI của bạn hoặc hãy chuyển sang tải PDF cục bộ.")
            return
        dmap = {str(d["id"]): d for d in pdf_docs}
        sel_did = st.selectbox(
            "Chọn tài liệu PDF doanh nghiệp:",
            options=list(dmap.keys()),
            format_func=lambda k: f"[v{dmap[k].get('current_version_no') or 1}] {dmap[k].get('title') or dmap[k].get('file_name')}",
            key=f"red_ent_doc_pick_{company_id}",
        )
        chosen_ent_doc = dmap[sel_did]
        src_key = f"ent:{sel_did}:v{chosen_ent_doc.get('current_version_no') or 1}"
        if src_key != st.session_state.redaction_last_source_key:
            ok_dl, ent_bytes, err_dl = download_company_document(str(chosen_ent_doc.get("storage_path") or ""), access_token, company_id)
            if not ok_dl or not ent_bytes:
                st.error(err_dl or "Không tải được tệp PDF từ kho doanh nghiệp.")
                return
            reset_redaction_state(source_key=src_key, filename=chosen_ent_doc.get("file_name") or "document.pdf")
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_in:
                tmp_in.write(ent_bytes)
                st.session_state.redaction_input_path = tmp_in.name
            st.session_state.redaction_enterprise_doc = chosen_ent_doc
    else:
        uploaded_file = st.file_uploader(
            "Tải lên tập tin PDF cần bảo vệ:",
            type=["pdf"],
            key="redaction_pdf_uploader",
            help="Hỗ trợ cả PDF văn bản gốc và PDF quét (scan) có nhiều trang.",
        )
        if not uploaded_file:
            render_empty_state(
                icon="shield",
                title="Chưa có tài liệu PDF nào được tải lên",
                description="Tải lên một tệp PDF để hệ thống quét từng vị trí, cho phép lựa chọn và xóa vĩnh viễn thông tin nhạy cảm.",
            )
            return
        src_key = f"local:{uploaded_file.name}:{uploaded_file.size}"
        if src_key != st.session_state.redaction_last_source_key:
            reset_redaction_state(source_key=src_key, filename=uploaded_file.name)
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_in:
                tmp_in.write(uploaded_file.getvalue())
                st.session_state.redaction_input_path = tmp_in.name

    input_path = st.session_state.redaction_input_path
    if not input_path or not os.path.exists(input_path):
        st.error("Lỗi phiên làm việc với tệp PDF. Vui lòng chọn lại tài liệu.")
        return

    # 1. Chọn nhóm PII & Quét tài liệu
    with st.container(border=True):
        st.markdown(
            """
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                <span style="font-weight: 700; font-size: 14px; color: #0F172A;">1. Lựa chọn Nhóm Thông tin Cần Quét</span>
                <span class="badge-soft-neutral">Regex / OCR Rules</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        c1, c2, c3, c4 = st.columns(4)
        checks: Dict[str, bool] = {}
        cols = [c1, c2, c3, c4]
        defaults_on = {"id_card", "phone", "email", "tax_code"}
        for idx, p_key in enumerate(DEFAULT_PII_ORDER):
            with cols[idx % 4]:
                checks[p_key] = st.checkbox(PII_PATTERNS[p_key]["label"], value=(p_key in defaults_on), key=f"red_grp_{p_key}")

        selected_groups = [k for k, v in checks.items() if v]

        o1, o2, o3 = st.columns(3)
        with o1:
            enable_ocr = st.checkbox("Bật Tesseract OCR cho trang scan", value=True, key="red_opt_ocr")
        with o2:
            show_raw_values = st.checkbox("Hiển thị giá trị gốc để kiểm tra/chỉnh sửa", value=True, key="red_opt_raw")
        with o3:
            fill_option = st.selectbox("Màu vùng che:", ["Đen", "Trắng", "Xám"], index=0, key="red_opt_fill")

        color_map = {"Đen": (0, 0, 0), "Trắng": (1, 1, 1), "Xám": (0.5, 0.5, 0.5)}
        fill_color = color_map[fill_option]

        if not selected_groups:
            st.warning("Vui lòng chọn ít nhất một nhóm thông tin để quét.")
            return

        if st.button("🔍 Quét Thông tin Nhạy cảm Theo Từng Vị trí", type="primary", disabled=not can_detect_pii, use_container_width=True, key="red_scan_btn"):
            with st.spinner("Đang phân tích text layer / chạy OCR từng trang và ánh xạ tọa độ..."):
                if src_mode == "enterprise" and chosen_ent_doc:
                    ok_s, msg_s, report, _ = scan_enterprise_pdf_for_pii(
                        company_id, chosen_ent_doc, active_membership, selected_groups,
                        access_token, user_id, user_email, enable_ocr_for_scanned=enable_ocr,
                    )
                    if ok_s:
                        st.session_state.redaction_detect_report = report
                        st.session_state.redaction_findings = [dict(x) for x in report.get("findings") or []]
                    else:
                        st.error(msg_s)
                else:
                    report = detect_pii_in_pdf(input_path, selected_groups, enable_ocr_for_scanned=enable_ocr)
                    st.session_state.redaction_detect_report = report
                    st.session_state.redaction_findings = [dict(x) for x in report.get("findings") or []]

    # 2. Lựa chọn từng vị trí & 3. Xem trước trực quan
    if st.session_state.redaction_detect_report:
        _render_findings_selector(input_path, show_raw_values=show_raw_values)
        page_cnt = int((st.session_state.redaction_detect_report or {}).get("page_count") or 1)
        preview_page = _render_pre_redaction_preview(input_path, page_cnt)

        selected_items = [f for f in (st.session_state.redaction_findings or []) if f.get("selected", True)]
        if is_ent and not can_redact_pii:
            st.info("ℹ️ Vai trò hiện tại chỉ có quyền quét và xem trước (`doc_pii_detect`), chưa có quyền thực hiện che/xuất PDF (`doc_pii_redact`).")
        else:
            scrub_meta = st.checkbox("Xóa siêu dữ liệu PDF (Author/Title/XML Metadata) khi xuất", value=True, key="red_scrub_meta")
            if st.button(
                f"🚀 Thực hiện Che Vĩnh viễn ({len(selected_items)} vị trí đã chọn)",
                type="primary",
                disabled=(not can_redact_pii or len(selected_items) == 0),
                use_container_width=True,
                key="red_commit_btn",
            ):
                with st.spinner("Đang xóa lớp văn bản & ghi đè pixel ảnh các vị trí đã chọn..."):
                    try:
                        output_path = input_path.replace(".pdf", "_redacted.pdf")
                        report_path = input_path.replace(".pdf", "_redaction_report.json")
                        if src_mode == "enterprise" and chosen_ent_doc:
                            with open(input_path, "rb") as fp_in:
                                in_bytes = fp_in.read()
                            ok_r, msg_r, final_report, out_bytes, new_ver = apply_selective_redaction_for_enterprise_doc(
                                company_id, chosen_ent_doc, active_membership, selected_items, fill_color,
                                access_token, user_id, user_email, input_pdf_bytes=in_bytes, scrub_metadata=scrub_meta,
                            )
                            if not ok_r:
                                st.error(msg_r)
                            else:
                                with open(output_path, "wb") as fp_out:
                                    fp_out.write(out_bytes)
                                save_redaction_report(final_report, report_path)
                                st.session_state.redaction_output_path = output_path
                                st.session_state.redaction_report_path = report_path
                                st.session_state.redaction_final_report = final_report
                                st.session_state.redaction_saved_version = new_ver
                        else:
                            final_report = redact_pdf_by_findings(
                                input_path=input_path,
                                output_path=output_path,
                                selected_findings=selected_items,
                                fill_color=fill_color,
                                scrub_metadata=scrub_meta,
                            )
                            save_redaction_report(final_report, report_path)
                            st.session_state.redaction_output_path = output_path
                            st.session_state.redaction_report_path = report_path
                            st.session_state.redaction_final_report = final_report
                            st.session_state.redaction_saved_version = None
                    except Exception as exc:
                        st.error(f"Lỗi thực hiện che PDF: {exc}")

        show_final_report(st.session_state.redaction_final_report, st.session_state.redaction_saved_version)

        if st.session_state.redaction_output_path and os.path.exists(st.session_state.redaction_output_path):
            out_name = st.session_state.redaction_last_filename or "document.pdf"
            col_pdf, col_json = st.columns(2)
            with col_pdf:
                with open(st.session_state.redaction_output_path, "rb") as f:
                    st.download_button(
                        "📥 Tải xuống PDF Đã Bảo mật",
                        f,
                        file_name=f"redacted_{out_name}",
                        mime="application/pdf",
                        type="primary",
                        use_container_width=True,
                    )
            with col_json:
                if st.session_state.redaction_report_path and os.path.exists(st.session_state.redaction_report_path):
                    with open(st.session_state.redaction_report_path, "rb") as f:
                        st.download_button(
                            "🧾 Tải Báo cáo Kiểm toán JSON",
                            f,
                            file_name=f"audit_redaction_{Path(out_name).stem}.json",
                            mime="application/json",
                            use_container_width=True,
                        )

            try:
                before_img = render_pdf_page_to_png_bytes(input_path, page_number=preview_page)
                after_img = render_pdf_page_to_png_bytes(st.session_state.redaction_output_path, page_number=preview_page)
                col_b, col_a = st.columns(2, gap="medium")
                with col_b:
                    st.markdown(f"**Bản gốc (Trang {preview_page}):**")
                    st.image(before_img, use_container_width=True)
                with col_a:
                    st.markdown(f"**Sau khi che mật (Trang {preview_page}):**")
                    st.image(after_img, use_container_width=True)
            except Exception as exc:
                st.caption(f"Xem trước đối chiếu không khả dụng: {exc}")
