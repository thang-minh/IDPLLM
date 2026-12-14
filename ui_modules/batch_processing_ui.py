"""Document Studio batch page; uses existing shared design components."""
import streamlit as st
import pandas as pd
from uuid import uuid4
from collections import Counter
from logic.batch_processing_logic import (
    LABELS, STATUS, MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, HIGH_THRESHOLD,
    run_batch, confirm_label, summary_rows, export_excel,
)
from ui_utils.ui_components import render_page_header, render_empty_state
from ui_modules.structured_extraction_ui import render_structured_extraction

STATE_KEY = "sd_batch_data"


def show_batch_processing_ui():
    render_page_header(title="Xử lý tài liệu hàng loạt",
        description="OCR và phân loại nhiều tài liệu bằng PhoBERT V3, xác minh nhãn và xuất Excel.",
        breadcrumb="AI Tài liệu / Batch Processing", icon="layers",
        badges=[{"text": "PhoBERT Local", "type": "success"}, {"text": "Human-in-the-loop", "type": "info"}])
    state = st.session_state
    owner = (state.get("auth_user") or {}).get("id")
    if not owner:
        st.warning("Cần đăng nhập để sử dụng chức năng này.")
        return
    if state.get(STATE_KEY, {}).get("owner") != owner:
        state[STATE_KEY] = {"owner": owner, "rows": [], "revision": uuid4().hex}
    batch = state[STATE_KEY]
    with st.container(border=True):
        st.markdown("#### 1. Nạp tài liệu")
        st.caption(f"Tối đa {MAX_FILES} file · {MAX_FILE_BYTES // 1024**2} MB/file · {MAX_TOTAL_BYTES // 1024**2} MB/đợt · 50 trang/PDF")
        files = st.file_uploader("Chọn nhiều tài liệu", type=["pdf", "jpg", "jpeg", "png"],
            accept_multiple_files=True, key=f"sd_batch_upload_{batch['revision']}")
        language = st.selectbox("Ngôn ngữ OCR", ["vie+eng", "vie", "eng"], key="sd_batch_language")
        if batch["rows"]:
            st.caption("Kết quả của đợt trước vẫn còn. Bắt đầu đợt mới sẽ thay thế kết quả đó.")
            replace = st.checkbox("Tôi đã lưu kết quả cần giữ và đồng ý thay thế đợt trước", key=f"sd_batch_replace_{batch['revision']}")
        else:
            replace = True
        if st.button("Bắt đầu xử lý", type="primary", use_container_width=True, disabled=not files or not replace, key="sd_batch_run"):
            bar = st.progress(0.0, text="Đang chuẩn bị tài liệu...")
            current = st.empty()
            def update(i, total, row):
                bar.progress(i / total, text=f"Đã xử lý {i}/{total} file")
                current.text(f"{row['filename']} — {STATUS[row['status']]}")
            try:
                rows = run_batch([(f.name, f.getvalue()) for f in files], on_progress=update, language=language)
            except (ValueError, ImportError) as exc:
                st.error(str(exc))
            else:
                batch.update(rows=rows, batch_id=uuid4().hex, revision=uuid4().hex, structured_records={})
                batch.pop("structured_notice", None)
                st.success("Đã chạy xong đợt xử lý. Kiểm tra kết quả và các tài liệu cần xác minh.")
                st.rerun()
    rows = batch["rows"]
    if not rows:
        render_empty_state(icon="upload", title="Chưa có đợt xử lý nào", description="Chọn nhiều tài liệu rồi nhấn Bắt đầu xử lý.")
        return
    st.markdown("#### 2. Kết quả xử lý")
    counts = Counter(r["status"] for r in rows)
    for col, (label, value) in zip(st.columns(5), [("Tổng file", len(rows)), ("Đã phân loại / xác minh", counts["classified"] + counts["reviewed"]), ("Chờ xác minh", counts["pending_review"]), ("Thất bại", counts["failed"]), ("Trùng lặp", counts["duplicate"])]):
        col.metric(label, value)
    selected_status = st.selectbox("Lọc theo trạng thái", ["all", *STATUS], format_func=lambda s: "Tất cả" if s == "all" else STATUS[s], key="sd_batch_filter")
    filtered = [r for r in rows if selected_status == "all" or r["status"] == selected_status]
    frame = pd.DataFrame(summary_rows(filtered))
    if not frame.empty:
        st.dataframe(frame.drop(columns=["SHA-256"]), hide_index=True, use_container_width=True)
    else:
        st.info("Không có tài liệu phù hợp bộ lọc.")
    st.caption("Đã phân loại không đồng nghĩa với nhãn đúng. Xác suất Softmax chưa được hiệu chỉnh trên tài liệu thực tế.")
    with st.container(border=True):
        st.markdown("#### 3. Xác minh kết quả (HITL)")
        candidates = [r for r in rows if r["predicted_label"] is not None]
        candidates.sort(key=lambda r: (r["status"] != "pending_review", r["confidence"]))
        if candidates:
            by_id = {r["id"]: r for r in candidates}
            rid = st.selectbox("Chọn tài liệu", list(by_id), format_func=lambda k: f"{by_id[k]['filename']} · {STATUS[by_id[k]['status']]} · {k[:6]}", key=f"sd_batch_doc_{batch['batch_id']}")
            r = by_id[rid]
            st.write(f"Nhãn AI: **{LABELS[r['predicted_label']]}** · Xác suất: **{r['confidence']:.2%}**")
            if r["status"] == "pending_review":
                st.warning("Cần xác minh nhãn trước khi coi kết quả là đã kiểm tra.")
            elif r["confidence"] < HIGH_THRESHOLD:
                st.info("Nên kiểm tra lại nhãn dự đoán.")
            if r["empty_pages"]:
                st.warning("Trang không đọc được: " + ", ".join(map(str, r["empty_pages"])) + ". Xác minh nhãn không khắc phục lỗi OCR.")
            st.text_area("Văn bản OCR để đối chiếu (tối đa 12.000 ký tự hiển thị)", value=r["text"][:12000], height=180, disabled=True, key=f"sd_batch_text_{rid}")
            options = list(LABELS)
            label = st.selectbox("Nhãn xác nhận", options, index=options.index(r["confirmed_label"] or r["predicted_label"]), format_func=LABELS.get, key=f"sd_batch_label_{rid}")
            if st.button("Lưu xác minh", type="primary", key=f"sd_batch_confirm_{rid}"):
                confirm_label(r, label, owner)
                st.rerun()
            if r["confirmed_label"]:
                st.success("Nhãn đã xác nhận: " + LABELS[r["confirmed_label"]])
        else:
            st.info("Chưa có kết quả phân loại hợp lệ để xác minh.")
    render_structured_extraction(batch, owner)
    st.markdown("#### 5. Xuất kết quả phân loại")
    st.download_button("Tải Excel toàn bộ đợt xử lý", data=export_excel(rows), file_name=f"smartdoc_batch_{batch['batch_id'][:8]}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
    st.caption("MVP lưu kết quả trong phiên Streamlit, chưa ghi Supabase. Excel không chứa toàn văn OCR. Các nhãn chưa xác minh được đánh dấu riêng.")
    if st.button("Xóa kết quả đợt này", key="sd_batch_clear"):
        state[STATE_KEY] = {"owner": owner, "rows": [], "revision": uuid4().hex}
        st.rerun()
