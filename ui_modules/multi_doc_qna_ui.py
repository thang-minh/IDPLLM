# ui_modules/multi_doc_qna_ui.py
import streamlit as st
import asyncio

from logic.ai_pipeline_service import (
    build_tenant_rag_index,
    filter_authorized_documents,
    query_tenant_rag,
)
from logic.company_document_service import (
    fetch_company_documents_filtered,
    fetch_my_company_group_ids,
)
from logic.company_service import fetch_company_member_permissions, has_permission
from logic.security_service import is_company_enterprise_eligible
from logic.multi_doc_qna_logic import (
    extract_text_from_uploaded_files,
    get_text_chunks,
    get_embedding_model,
    create_vector_store_from_chunks,
    search_similar_chunks,
    get_answer_from_llm_with_context
)
from ui_utils.fun_meme import display_random_meme
from ui_utils.ui_components import render_page_header, render_pipeline_stepper

# =========================================================
# HELPER FUNCTIONS & STATE
# =========================================================

def init_session_state_mdqna():
    defaults = {
        "mdqna_vector_store": None,
        "mdqna_embedding_model": None,
        "mdqna_processed_files": set(),
        "mdqna_retrieved_chunks": [],
        "mdqna_llm_answer": "",
        "mdqna_total_chunks": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

def render_pipeline_tracker(current_step: int):
    steps = [
        ("Nạp Tài liệu PDF", 1),
        ("Xây dựng Vector FAISS", 2),
        ("Hỏi đáp RAG", 3),
    ]
    render_pipeline_stepper(steps, current_step)

# =========================================================
# MAIN MULTI-DOC Q&A UI (RAG ENGINE)
# =========================================================

def _render_enterprise_rag_tab(membership, api_key, poppler_path_env=None):
    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        st.warning(f"🔒 Tính năng Hỏi đáp Kho Tài liệu Doanh nghiệp yêu cầu Enterprise (VIP): {elig_msg}")
        return

    company = membership.get("companies") or {}
    company_id = str(membership.get("company_id") or company.get("id") or "")
    access_token = st.session_state.get("auth_access_token") or ""
    auth_user = st.session_state.get("auth_user") or {}
    user_id = str(auth_user.get("id") or "")
    user_email = str(auth_user.get("email") or "")
    member_id = str(membership.get("id") or "")

    if not (has_permission(membership, "doc_qna_graph") or has_permission(membership, "manage_documents")):
        st.warning("⛔ Vai trò của bạn chưa được cấp quyền Hỏi đáp & Tri thức tài liệu doanh nghiệp (`doc_qna_graph`).")
        return

    overrides = fetch_company_member_permissions(company_id, member_id, access_token) if member_id else []
    group_ids = fetch_my_company_group_ids(company_id, user_id, access_token)
    all_docs = fetch_company_documents_filtered(company_id, access_token)
    auth_docs = filter_authorized_documents(
        all_docs, company_id, membership, user_id, access_token,
        required_action="view", group_ids=group_ids, overrides=overrides,
    )
    if not auth_docs:
        st.info("Chưa có tài liệu doanh nghiệp nào thuộc phạm vi quyền truy cập của bạn để đánh chỉ mục FAISS.")
        return

    doc_map = {str(d["id"]): d for d in auth_docs}
    sel_ids = st.multiselect(
        "Chọn tài liệu doanh nghiệp bạn được cấp quyền để lập chỉ mục FAISS:",
        options=list(doc_map.keys()),
        default=list(doc_map.keys())[:5],
        format_func=lambda k: f"[v{doc_map[k].get('current_version_no') or 1}] {doc_map[k].get('title') or doc_map[k].get('file_name')}",
        key=f"ent_rag_docs_{company_id}",
    )

    if st.button("⚡ Lập chỉ mục FAISS Kho Doanh nghiệp", type="primary", key=f"ent_rag_build_{company_id}", disabled=not sel_ids):
        with st.spinner("Đang nạp mô hình Sentence Transformers & xây dựng FAISS Index cô lập..."):
            try:
                if st.session_state.mdqna_embedding_model is None:
                    st.session_state.mdqna_embedding_model = get_embedding_model(
                        model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
                    )
                selected_docs = [doc_map[i] for i in sel_ids]
                ok_b, msg_b, vs, info = build_tenant_rag_index(
                    company_id=company_id,
                    docs=selected_docs,
                    membership=membership,
                    user_id=user_id,
                    user_email=user_email,
                    access_token=access_token,
                    poppler_path=poppler_path_env or "",
                    embedding_model=st.session_state.mdqna_embedding_model,
                    group_ids=group_ids,
                    overrides=overrides,
                )
                if ok_b:
                    st.session_state["ent_rag_vs"] = vs
                    st.session_state["ent_rag_info"] = info
                    st.session_state["ent_rag_company_id"] = company_id
                    st.success(msg_b)
                else:
                    st.error(msg_b)
            except Exception as exc:
                st.error(f"Lỗi xây dựng chỉ mục FAISS doanh nghiệp: {exc}")

    if st.session_state.get("ent_rag_vs") is not None and st.session_state.get("ent_rag_company_id") == company_id:
        q_ent = st.text_input(
            "Đặt câu hỏi trên các tài liệu doanh nghiệp đã đánh chỉ mục:",
            key=f"ent_rag_query_{company_id}",
            placeholder="Ví dụ: Điều khoản thanh toán hoặc trách nhiệm các bên được quy định thế nào?",
        )
        if st.button("🤖 Truy vấn & Trả lời có trích dẫn nguồn", type="primary", key=f"ent_rag_ask_{company_id}", disabled=not q_ent.strip() or not api_key):
            with st.spinner("Đang truy xuất FAISS & kiểm tra ACL phía máy chủ..."):
                info = st.session_state.get("ent_rag_info") or {}
                ok_q, msg_q, res_q = query_tenant_rag(
                    question=q_ent,
                    vector_store=st.session_state["ent_rag_vs"],
                    company_id=company_id,
                    membership=membership,
                    user_id=user_id,
                    user_email=user_email,
                    access_token=access_token,
                    api_key=api_key,
                    doc_map=info.get("doc_map") or doc_map,
                    group_ids=group_ids,
                    overrides=overrides,
                )
                st.session_state["ent_rag_result"] = (ok_q, msg_q, res_q)

        if "ent_rag_result" in st.session_state:
            ok_q, msg_q, res_q = st.session_state["ent_rag_result"]
            if ok_q:
                st.markdown(f"**🤖 Câu trả lời AI:**\n\n{res_q.get('answer', '')}")
                cites = res_q.get("citations") or []
                if cites:
                    st.markdown("**Nguồn tài liệu tham chiếu (đã xác thực quyền ACL):**")
                    for c in cites:
                        with st.expander(f"📄 {c.get('title')} (v{c.get('version_no')}) — Score: {c.get('score', 0):.3f}"):
                            st.write(c.get("excerpt"))
            else:
                st.warning(msg_q)


def show_multi_doc_qna_ui(api_key, poppler_path_env=None):
    init_session_state_mdqna()

    render_page_header(
        title="Hỏi đáp & Tìm kiếm Đa Tài liệu",
        description="Lập chỉ mục vector FAISS trên nhiều tệp PDF cùng lúc và đặt câu hỏi ngữ nghĩa có trích dẫn đoạn nguồn.",
        breadcrumb="Tri thức & Hỏi đáp / FAISS RAG",
        badges=[
            {"text": "FAISS Vector Search", "type": "success"},
            {"text": "LLM Ready" if api_key else "Thiếu LLM Key", "type": "info" if api_key else "warning"},
        ],
        icon="message",
    )

    membership = st.session_state.get("active_company_membership")
    if isinstance(membership, dict) and membership.get("company_id"):
        t_ent, t_local = st.tabs(["🏢 Kho Tài liệu Doanh nghiệp (FAISS + ACL)", "📤 Tải PDF Cục bộ"])
        with t_ent:
            _render_enterprise_rag_tab(membership, api_key, poppler_path_env)
        with t_local:
            _show_local_multi_doc_qna_body(api_key, poppler_path_env)
        return

    _show_local_multi_doc_qna_body(api_key, poppler_path_env)


def _show_local_multi_doc_qna_body(api_key, poppler_path_env=None):

    # Xác định step hiện tại cho Tracker
    step = 1
    if st.session_state.mdqna_vector_store is not None:
        step = 3
    render_pipeline_tracker(step)

    # =========================================================
    # SPLIT VIEW 2 CỘT NGANG HÀNG
    # CỘT TRÁI: QUẢN LÝ TẬP TIN & INDEXING VECTOR
    # CỘT PHẢI: TRUY VẤN NGỮ NGHĨA & HỎI ĐÁP RAG
    # =========================================================
    col_files, col_chat = st.columns([1, 1.25], gap="large")

    with col_files:
        with st.container(border=True):
            st.markdown("""
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <span style="font-weight: 700; font-size: 14px;">1. Kho Tài liệu PDF Nguồn</span>
                <span class="saas-badge saas-badge-indigo">Multi-PDF</span>
            </div>
            """, unsafe_allow_html=True)

            uploaded_files = st.file_uploader(
                "Tải lên một hoặc nhiều file PDF:",
                type="pdf",
                accept_multiple_files=True,
                key="mdqna_file_uploader",
                help="Chọn nhiều tập tin PDF để tạo chỉ mục vector dùng chung."
            )

            new_files_to_process = []
            if uploaded_files:
                current_file_names = {f.name for f in uploaded_files}
                if not st.session_state.mdqna_processed_files.issuperset(current_file_names) or not st.session_state.mdqna_vector_store:
                    new_files_to_process = uploaded_files

                # Danh sách file đã chọn
                st.markdown("**Danh sách tài liệu đã nạp:**")
                for f in uploaded_files:
                    is_indexed = f.name in st.session_state.mdqna_processed_files
                    badge_status = '<span class="saas-badge saas-badge-success">Đã index</span>' if is_indexed else '<span class="saas-badge saas-badge-warning">Chờ index</span>'
                    st.markdown(f"""
                    <div style="display: flex; justify-content: space-between; align-items: center; padding: 6px 10px; background: rgba(0,0,0,0.02); border: 1px solid #E2E8F0; border-radius: 6px; margin-bottom: 4px; font-size: 13px;">
                        <span>📄 <b>{f.name}</b> ({len(f.getvalue())/1024:.1f} KB)</span>
                        {badge_status}
                    </div>
                    """, unsafe_allow_html=True)

                if new_files_to_process:
                    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)
                    if st.button("⚡ Xây dựng Chỉ mục Vector (FAISS)", type="primary", use_container_width=True, key="mdqna_process_button"):
                        with st.status("Đang xây dựng cơ sở tri thức vector...", expanded=True) as status:
                            try:
                                status.write("1/4 Trích xuất nội dung văn bản từ các tệp PDF...")
                                docs_data = extract_text_from_uploaded_files(new_files_to_process, poppler_path_env)
                                if not docs_data:
                                    st.warning("Không có nội dung văn bản hợp lệ để xử lý.")
                                    return

                                status.write("2/4 Phân rã văn bản thành các đoạn (Text Chunking)...")
                                text_chunks_with_metadata = get_text_chunks(docs_data)
                                if not text_chunks_with_metadata:
                                    st.warning("Không thể phân rã thành các chunk.")
                                    return

                                st.session_state.mdqna_total_chunks = len(text_chunks_with_metadata)

                                status.write("3/4 Nạp mô hình Embedding Sentence-Transformers...")
                                if st.session_state.mdqna_embedding_model is None:
                                    st.session_state.mdqna_embedding_model = get_embedding_model(
                                        model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
                                    )

                                status.write(f"4/4 Tính toán vector và lưu vào FAISS Index ({len(text_chunks_with_metadata)} chunks)...")
                                st.session_state.mdqna_vector_store = create_vector_store_from_chunks(
                                    text_chunks_with_metadata,
                                    st.session_state.mdqna_embedding_model
                                )

                                if st.session_state.mdqna_vector_store:
                                    st.session_state.mdqna_processed_files.update(current_file_names)
                                    status.update(label=f"✓ Đã index thành công {len(new_files_to_process)} tài liệu!", state="complete", expanded=False)
                                    st.rerun()
                                else:
                                    st.error("Không thể khởi tạo FAISS vector store.")
                            except Exception as e:
                                st.error(f"Lỗi xây dựng index: {e}")
            else:
                st.caption("Hãy tải lên ít nhất một file PDF để bắt đầu xây dựng cơ sở tri thức.")

        # Thống kê Vector Store
        if st.session_state.mdqna_vector_store:
            with st.container(border=True):
                st.markdown("""
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                    <span style="font-weight: 700; font-size: 14px;">📊 Trạng thái Cơ sở Tri thức</span>
                    <span class="saas-badge saas-badge-success">Ready</span>
                </div>
                """, unsafe_allow_html=True)
                m1, m2 = st.columns(2)
                with m1:
                    st.metric("Tài liệu đã nạp", len(st.session_state.mdqna_processed_files))
                with m2:
                    st.metric("Vector Chunks", st.session_state.mdqna_total_chunks or "Ready")

    with col_chat:
        with st.container(border=True):
            st.markdown("""
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                <span style="font-weight: 700; font-size: 14px;">2. Truy vấn Ngữ nghĩa & Hỏi đáp RAG</span>
                <span class="saas-badge saas-badge-indigo">Interactive</span>
            </div>
            """, unsafe_allow_html=True)

            if not st.session_state.mdqna_vector_store:
                st.markdown("""
                <div style="background: rgba(79, 70, 229, 0.03); border: 1px dashed #CBD5E1; border-radius: 10px; padding: 2.5rem 1.5rem; text-align: center;">
                    <div style="font-size: 28px; margin-bottom: 8px;">💬</div>
                    <div style="font-weight: 600; color: #0F172A; font-size: 14px;">Chờ xây dựng cơ sở tri thức</div>
                    <div style="color: #64748B; font-size: 12.5px; max-width: 380px; margin: 4px auto 0 auto;">
                        Sau khi nạp PDF và tạo index vector ở cột bên trái, bạn có thể đặt câu hỏi hoặc tra cứu văn bản theo ngữ nghĩa tại đây.
                    </div>
                </div>
                """, unsafe_allow_html=True)
                return

            query = st.text_input(
                "Nhập câu hỏi hoặc nội dung cần tra cứu:",
                key="mdqna_query_input",
                placeholder="Ví dụ: Nghĩa vụ của bên A trong hợp đồng là gì? Số tiền thanh toán đợt 1 bao nhiêu?"
            )

            btn_c1, btn_c2 = st.columns(2)
            with btn_c1:
                run_search = st.button("🔍 Tìm Đoạn liên quan (FAISS)", use_container_width=True, disabled=not query.strip())
            with btn_c2:
                run_rag = st.button("🤖 Hỏi Đáp Bằng AI (RAG)", type="primary", use_container_width=True, disabled=not query.strip() or not api_key)

            if run_search:
                with st.spinner("Đang truy vấn các đoạn văn bản tương đồng cao nhất..."):
                    st.session_state.mdqna_llm_answer = ""
                    try:
                        st.session_state.mdqna_retrieved_chunks = search_similar_chunks(
                            query, st.session_state.mdqna_vector_store, top_k=5
                        )
                        if not st.session_state.mdqna_retrieved_chunks:
                            st.warning("Không tìm thấy đoạn văn bản phù hợp.")
                    except Exception as e:
                        st.error(f"Lỗi tìm kiếm: {e}")

            if run_rag:
                if not api_key:
                    st.error("Chưa cấu hình API Key trong file .env!")
                else:
                    with st.spinner("Đang tìm ngữ cảnh và sinh câu trả lời..."):
                        st.session_state.mdqna_retrieved_chunks = []
                        context_chunks = search_similar_chunks(query, st.session_state.mdqna_vector_store, top_k=3)
                        if not context_chunks:
                            st.session_state.mdqna_llm_answer = "Không tìm thấy thông tin phù hợp trong các tài liệu đã nạp."
                        else:
                            try:
                                ans = asyncio.run(get_answer_from_llm_with_context(api_key, query, context_chunks))
                                st.session_state.mdqna_llm_answer = ans
                                st.session_state.mdqna_retrieved_chunks = context_chunks
                            except Exception as e:
                                st.error(f"Lỗi AI trả lời: {e}")

        # Hiển thị Kết quả Phản hồi
        if st.session_state.mdqna_llm_answer or st.session_state.mdqna_retrieved_chunks:
            with st.container(border=True):
                st.markdown("""
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                    <span style="font-weight: 700; font-size: 14px;">3. Kết quả Phản hồi & Nguồn trích dẫn</span>
                    <span class="saas-badge saas-badge-success">Answer & Context</span>
                </div>
                """, unsafe_allow_html=True)

                if st.session_state.mdqna_llm_answer:
                    st.markdown(f"""
                    <div style="background: rgba(79, 70, 229, 0.05); border-left: 3px solid #4F46E5; border-radius: 0 8px 8px 0; padding: 12px 14px; margin-bottom: 12px; font-size: 14px; line-height: 1.6;">
                        <b>🤖 Câu trả lời từ AI:</b><br/>
                        {st.session_state.mdqna_llm_answer}
                    </div>
                    """, unsafe_allow_html=True)

                if st.session_state.mdqna_retrieved_chunks:
                    st.markdown("**Các đoạn trích dẫn nguồn liên quan nhất:**")
                    for i, chunk in enumerate(st.session_state.mdqna_retrieved_chunks):
                        src_name = chunk.get("metadata", {}).get("source", "PDF Document")
                        score = chunk.get("score", 0.0)
                        with st.expander(f"Trích dẫn #{i+1} — Nguồn: {src_name} (Độ khớp: {score:.3f})", expanded=(i == 0)):
                            st.markdown(chunk["text"])

            st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
            display_random_meme()
