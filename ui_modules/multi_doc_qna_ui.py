# """Document Studio UI for Advanced RAG; compatible with existing app route."""
# import asyncio
# from hashlib import sha256
# import streamlit as st
# import asyncio
# from logic.document_extraction_logic import SUPPORTED_TYPES
# from logic.multi_doc_qna_logic import SUPPORTED_TYPES
# from logic.multi_doc_qna_logic import (
#     extract_text_from_uploaded_files,
#     get_text_chunks,
#     get_embedding_model,
#     create_vector_store_from_chunks,
#     search_similar_chunks,
#     get_answer_from_llm_with_context
# )
# from ui_utils.fun_meme import display_random_meme
# from ui_utils.ui_components import render_page_header, render_pipeline_stepper

# # =========================================================
# # HELPER FUNCTIONS & STATE
# # =========================================================

# def init_session_state_mdqna():
#     defaults = {
#         "mdqna_vector_store": None,
#         "mdqna_embedding_model": None,
#         "mdqna_processed_files": set(),
#         "mdqna_retrieved_chunks": [],
#         "mdqna_llm_answer": "",
#         "mdqna_total_chunks": 0,
#     }
#     for key, value in defaults.items():
#         if key not in st.session_state:
#             st.session_state[key] = value

# def render_pipeline_tracker(current_step: int):
#     steps = [
#         ("Nạp Tài liệu PDF", 1),
#         ("Xây dựng Vector FAISS", 2),
#         ("Hỏi đáp RAG", 3),
#     ]
#     render_pipeline_stepper(steps, current_step)

# # =========================================================
# # MAIN MULTI-DOC Q&A UI (RAG ENGINE)
# # =========================================================

# def show_multi_doc_qna_ui(api_key, poppler_path_env=None):
#     init_session_state_mdqna()

#     render_page_header(
#         title="Hỏi đáp & Tìm kiếm Đa Tài liệu",
#         description="Lập chỉ mục vector FAISS trên nhiều tệp PDF cùng lúc và đặt câu hỏi ngữ nghĩa có trích dẫn đoạn nguồn.",
#         breadcrumb="Tri thức & Hỏi đáp / FAISS RAG",
#         badges=[
#             {"text": "FAISS Vector Search", "type": "success"},
#             {"text": "LLM Ready" if api_key else "Thiếu LLM Key", "type": "info" if api_key else "warning"},
#         ],
#         icon="message",
#     )

#     # Xác định step hiện tại cho Tracker
#     step = 1
#     if st.session_state.mdqna_vector_store is not None:
#         step = 3
#     render_pipeline_tracker(step)

#     # =========================================================
#     # SPLIT VIEW 2 CỘT NGANG HÀNG
#     # CỘT TRÁI: QUẢN LÝ TẬP TIN & INDEXING VECTOR
#     # CỘT PHẢI: TRUY VẤN NGỮ NGHĨA & HỎI ĐÁP RAG
#     # =========================================================
#     col_files, col_chat = st.columns([1, 1.25], gap="large")

#     with col_files:
#         with st.container(border=True):
#             st.markdown('**1. Kho tài liệu nguồn**')
#             uploads=st.file_uploader('Tải lên tài liệu',type=SUPPORTED_TYPES,accept_multiple_files=True,key=prefix+'uploads',
#                 help='Tối đa 20 file, 20 MB/file, 100 MB tổng; 50 trang/khung mỗi file và 200 đơn vị/đợt; DOCX/TXT tính 1 đơn vị.')
#             files=[]
#             if uploads:
#                 try:
#                     files=prepare_files(uploads)
#                 except ValueError as e:
#                     st.warning(str(e))
#             current=fingerprint(files) if files else None
#             if w['fingerprint']!=current:
#                 _clear(w)
#             if st.button('Xây dựng lại chỉ mục',type='primary',use_container_width=True,key=prefix+'build',disabled=not files):
#                 _clear(w)
#                 started=perf_counter()
#                 bar=st.progress(0.0)
#                 try:
#                     with st.spinner('OCR từng trang và lập chỉ mục local...'):
#                         docs,reports=extract_documents(files,on_progress=lambda i,n:bar.progress(.5*i/n))
#                         w['reports']=reports
#                         w['fingerprint']=current
#                         if docs:
#                             model=get_embedding_model()
#                             chunks=get_text_chunks(docs,model)
#                             bar.progress(.7)
#                             w['index']=create_vector_store_from_chunks(chunks,model)
#                         bar.progress(1.0)
#                     w['latency']=perf_counter()-started
#                     if w['index'] is None:
#                         st.warning('Không có nội dung phù hợp để lập chỉ mục.')
#                 except Exception as e:
#                     w['index']=None
#                     st.error(f'Không thể xây dựng index ({type(e).__name__}). Kiểm tra model, thư viện và OCR.')
#             if w['reports']:
#                 labels={'indexed':'Đã đọc','partial':'Đọc một phần','failed':'Lỗi','duplicate':'Trùng nội dung'}
#                 for r in w['reports']:
#                     st.text(f"{r['name']} · {labels[r['status']]} · {r['pages']} {'đơn vị' if r.get('count_kind') == 'logical' else 'trang/khung'}")
#                     for warning in r['warnings']:
#                         st.caption(warning)
#                 if w['index'] is not None:
#                     st.caption(f"{len(w['index'].chunks)} chunks · {w['latency'] or 0:.1f}s lập chỉ mục")
#             if w['index'] is not None and st.button('Xóa chỉ mục và kết quả',key=prefix+'clear',use_container_width=True):
#                 _clear(w)
#                 st.rerun()
#         with st.container(border=True):
#             st.markdown('**2. Cấu hình tìm kiếm**')
#             mode=st.radio('Chế độ',['fast','smart','deep'],index=1,key=prefix+'mode',format_func=lambda m:{'fast':'Fast — FAISS','smart':'Smart — FAISS + BM25','deep':'Deep — Hybrid + Reranker'}[m])
#             top_k=st.slider('Số đoạn kết quả',3,10,5,key=prefix+'topk')
#             threshold=st.slider('Ngưỡng cosine (vector)',0.0,1.0,DEFAULT_THRESHOLD,.05,key=prefix+'threshold',help='Ngưỡng thử nghiệm, không phải xác suất đúng. Smart/Deep còn có nhánh BM25.')
#             st.caption('E5 chạy CPU; Deep tải thêm BGE reranker, có thể chậm. Lần đầu cần tải model Hugging Face.')
#     with right:
#         render_pipeline_stepper([('Nạp tài liệu',1),('Lập chỉ mục',2),('Hỏi đáp',3)],3 if w['index'] else 1)
#         with st.container(border=True):
#             st.markdown('**3. Hỏi đáp tài liệu**')
#             if not w['index']:
#                 render_empty_state(icon='message',title='Chưa có chỉ mục tài liệu',description='Tải tài liệu và xây dựng chỉ mục trước khi tìm kiếm.')
#                 return
#             query=st.text_area('Câu hỏi',key=prefix+'query',height=100,max_chars=1000,placeholder='Ví dụ: Hợp đồng HD-2026-001 quy định mức lương bao nhiêu?')
#             if w['question'] and query.strip()!=w['question']:
#                 w.update(results=[],answer='',sent_sources=False,question='')
#             consent=st.checkbox('Cho phép gửi câu hỏi và đoạn OCR truy xuất đến API LLM đã cấu hình.',key=prefix+'consent')
#             c1,c2=st.columns(2)
#             with c1:
#                 search=st.button('Tìm đoạn liên quan',key=prefix+'search',use_container_width=True,disabled=not query.strip())
#             with c2:
#                 ask=st.button('Hỏi AI',key=prefix+'ask',type='primary',use_container_width=True,disabled=not query.strip() or not api_key or not consent)
#             if search or ask:
#                 w.update(results=[],answer='',question=query.strip(),sent_sources=False)
#                 started=perf_counter()
#                 try:
#                     with st.spinner('Truy xuất các đoạn liên quan...'):
#                         rows=search_similar_chunks(query,w['index'],top_k,mode,threshold)
#                     w['results']=rows
#                     if ask:
#                         _,sent=build_context(rows)
#                         w['results']=sent
#                         w['sent_sources']=True
#                         if sent:
#                             with st.spinner('Đang tạo câu trả lời có trích dẫn...'):
#                                 w['answer']=asyncio.run(get_answer_from_llm_with_context(api_key,query.strip(),rows))
#                         else:
#                             w['answer']=NO_ANSWER
#                     elif not rows:
#                         st.info('Không tìm thấy đoạn đạt điều kiện tìm kiếm.')
#                     st.caption(f'Thời gian truy vấn: {perf_counter()-started:.2f}s')
#                 except Exception as e:
#                     st.error(f'Truy vấn không hoàn tất ({type(e).__name__}). Kiểm tra model/API hoặc thử Smart Search.')
#         if w['answer'] or w['results']:
#             with st.container(border=True):
#                 st.markdown('**4. Kết quả và đoạn nguồn**')
#                 st.caption('Câu hỏi: '+w['question'])
#                 if w['answer']:
#                     st.text(w['answer'])
#                     st.caption('ID trích dẫn được kiểm tra; nội dung vẫn cần đối chiếu với nguồn.')
#                 st.caption('Các đoạn đã gửi AI' if w['sent_sources'] else 'Các đoạn truy xuất local')
#                 for i,row in enumerate(w['results'],1):
#                     meta=row['metadata']; num=row.get('citation_id',i)
#                     location=meta.get('location') or (f"Trang {meta['page']}" if meta.get('page') else 'Văn bản')
#                     with st.expander(f"[{num}] {meta.get('source','Tài liệu')} — {location}",expanded=i==1):
#                         sim=row.get('cosine_similarity')
#                         if sim is not None:
#                             st.caption(f'Cosine: {sim:.3f} (không phải xác suất đúng)')
#                         if row.get('bm25_score') is not None:
#                             st.caption(f"BM25: {row['bm25_score']:.3f}")
#                         st.caption('Phương thức: '+meta.get('extraction_method','unknown'))
#                         st.text(row['text'])


"""SmartDoc: Enterprise RAG (main) + Advanced Local RAG (AI branch)."""
import asyncio
import json
from time import perf_counter
from hashlib import sha256
import streamlit as st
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
from logic.document_extraction_logic import prepare_files, fingerprint, extract_documents, SUPPORTED_TYPES
from logic.multi_doc_qna_logic import (get_embedding_model,get_text_chunks,create_vector_store_from_chunks,
    search_similar_chunks,get_answer_from_llm_with_context,build_context,DEFAULT_MODEL,DEFAULT_THRESHOLD,NO_ANSWER)
from ui_utils.ui_components import render_page_header,render_pipeline_stepper,render_empty_state

STATE='mdqna_v2_workspace'

ENT_STATE = 'ent_rag_v2_workspace'


def _scope():
    user = st.session_state.get('auth_user') or {}
    membership = st.session_state.get('active_company_membership') or {}
    # Only a digest is retained. Switching user, session, tenant or member clears indexes.
    parts = (user.get('id') or user.get('email'),
             st.session_state.get('auth_session_id'),
             st.session_state.get('auth_access_token'),
             membership.get('company_id'), membership.get('id'))
    return sha256(repr(parts).encode()).hexdigest()[:24]


def _workspace():
    scope = _scope()
    w = st.session_state.get(STATE)
    if not isinstance(w, dict) or w.get('scope') != scope:
        for key in list(st.session_state.keys()):
            if key.startswith(('mdqna_', 'ent_rag_')):
                del st.session_state[key]
        w = {'scope': scope, 'fingerprint': None, 'index': None,
             'reports': [], 'results': [], 'answer': '', 'question': '',
             'sent_sources': False, 'latency': None}
        st.session_state[STATE] = w
    return w


def _reset_enterprise():
    st.session_state.pop(ENT_STATE, None)


def _clear(w):
    w.update(fingerprint=None,index=None,reports=[],results=[],answer='',question='',sent_sources=False,latency=None)


def show_multi_doc_qna_ui(api_key, poppler_path_env=None):
    # Public entry point used by app.py. Initialize scope BEFORE rendering either tab.
    w = _workspace()
    render_page_header(
        title='Hỏi đáp & Tìm kiếm Đa Tài liệu',
        description='Tìm kiếm tài liệu doanh nghiệp theo ACL và Advanced RAG trên tài liệu cục bộ.',
        breadcrumb='Tri thức & Hỏi đáp / Advanced RAG', icon='message',
        badges=[{'text':'FAISS + BM25 (Local)', 'type':'success'},
                {'text':'Multilingual E5 (Local)', 'type':'info'},
                {'text':'LLM Ready' if api_key else 'Chỉ tìm kiếm local',
                 'type':'info' if api_key else 'warning'}],
    )
    membership = st.session_state.get('active_company_membership')
    if isinstance(membership, dict) and membership.get('company_id'):
        t_ent, t_local = st.tabs(['🏢 Kho Tài liệu Doanh nghiệp (ACL)',
                                  '📤 Tài liệu cục bộ (Advanced RAG)'])
        with t_ent:
            _render_enterprise_rag_tab(membership, api_key, poppler_path_env)
        with t_local:
            _show_local_multi_doc_qna_body(api_key, w)
    else:
        _reset_enterprise()
        _show_local_multi_doc_qna_body(api_key, w)


def _render_enterprise_rag_tab(membership, api_key, poppler_path_env=None):
    # Keep main's permission checks and service calls. Do not replace them with local retrieval.
    try:
        eligible, elig_msg = is_company_enterprise_eligible(membership)
        if not eligible:
            _reset_enterprise()
            st.warning(f'Chức năng kho doanh nghiệp yêu cầu Enterprise (VIP): {elig_msg}')
            return
        company = membership.get('companies') or {}
        company_id = str(membership.get('company_id') or company.get('id') or '')
        access_token = st.session_state.get('auth_access_token') or ''
        auth_user = st.session_state.get('auth_user') or {}
        user_id = str(auth_user.get('id') or '')
        user_email = str(auth_user.get('email') or '')
        member_id = str(membership.get('id') or '')
        if not (company_id and access_token and user_id and member_id):
            _reset_enterprise()
            st.warning('Phiên đăng nhập hoặc thông tin thành viên không hợp lệ.')
            return
        if not (has_permission(membership, 'doc_qna_graph') or
                has_permission(membership, 'manage_documents')):
            _reset_enterprise()
            st.warning('Vai trò hiện tại chưa được cấp quyền hỏi đáp tài liệu doanh nghiệp.')
            return
        overrides = fetch_company_member_permissions(company_id, member_id, access_token)
        group_ids = fetch_my_company_group_ids(company_id, user_id, access_token)
        all_docs = fetch_company_documents_filtered(company_id, access_token)
        auth_docs = filter_authorized_documents(
            all_docs, company_id, membership, user_id, access_token,
            required_action='view', group_ids=group_ids, overrides=overrides,
        )
        if not auth_docs:
            _reset_enterprise()
            st.info('Không có tài liệu doanh nghiệp thuộc phạm vi quyền truy cập.')
            return
        doc_map = {str(d['id']): d for d in auth_docs}
    except Exception as exc:
        _reset_enterprise()
        st.error(f'Không thể xác minh quyền tài liệu ({type(exc).__name__}).')
        return

    prefix = 'ent_rag_v2_' + _scope() + '_'
    # Recompute current authorization context on every rerun. A change invalidates cached results.
    auth_signature = sha256(json.dumps(
        {'docs': doc_map, 'membership': membership, 'groups': group_ids, 'overrides': overrides},
        sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    sel_ids = st.multiselect(
        'Chọn tài liệu doanh nghiệp được cấp quyền để lập chỉ mục:',
        options=list(doc_map), default=list(doc_map)[:5],
        format_func=lambda k: f"[v{doc_map[k].get('current_version_no') or 1}] "
                              f"{doc_map[k].get('title') or doc_map[k].get('file_name')}",
        key=prefix+'docs_'+auth_signature[:16],
    )
    signature = sha256(repr((auth_signature, sorted(sel_ids))).encode()).hexdigest()
    ent = st.session_state.get(ENT_STATE)
    if not isinstance(ent, dict) or ent.get('signature') != signature:
        ent = {'signature': signature, 'vs': None, 'info': {}, 'result': None, 'question': ''}
        st.session_state[ENT_STATE] = ent

    if st.button('Lập chỉ mục kho doanh nghiệp', type='primary',
                 key=prefix+'build', disabled=not sel_ids):
        ent.update(vs=None, info={}, result=None, question='')
        with st.spinner('Đang xây dựng chỉ mục tài liệu được cấp quyền...'):
            try:
                # Use the same E5 embedding as the local AI branch for newly built indexes.
                # The tenant service must support the RAGIndex API; verify it separately.
                embedding_model = get_embedding_model()
                selected_docs = [doc_map[i] for i in sel_ids]
                ok_b, msg_b, vs, info = build_tenant_rag_index(
                    company_id=company_id, docs=selected_docs, membership=membership,
                    user_id=user_id, user_email=user_email, access_token=access_token,
                    poppler_path=poppler_path_env or '', embedding_model=embedding_model,
                    group_ids=group_ids, overrides=overrides,
                )
                if ok_b and vs is not None:
                    ent.update(vs=vs, info=info or {})
                    st.success(msg_b)
                else:
                    st.error(msg_b)
            except Exception as exc:
                st.error(f'Không thể xây dựng chỉ mục doanh nghiệp ({type(exc).__name__}).')

    if ent['vs'] is None:
        return
    if st.button('Xóa chỉ mục doanh nghiệp', key=prefix+'clear'):
        _reset_enterprise()
        st.rerun()
        return
    question = st.text_input('Đặt câu hỏi trên tài liệu doanh nghiệp:',
                             key=prefix+'query', max_chars=1000)
    if ent['question'] != question.strip():
        ent.update(result=None, question=question.strip())
    consent = st.checkbox('Cho phép gửi câu hỏi và ngữ cảnh tài liệu doanh nghiệp đến API LLM đã cấu hình.',
                          key=prefix+'consent_'+signature[:16])
    if not consent:
        ent['result'] = None
    if st.button('Truy vấn & trả lời có trích dẫn', type='primary', key=prefix+'ask',
                 disabled=not question.strip() or not api_key or not consent):
        ent['result'] = None
        try:
            with st.spinner('Đang truy xuất và kiểm tra quyền ACL...'):
                # Pass only currently selected, authorized documents to the service.
                selected_map = {i: doc_map[i] for i in sel_ids}
                ent['result'] = query_tenant_rag(
                    question=question.strip(), vector_store=ent['vs'], company_id=company_id,
                    membership=membership, user_id=user_id, user_email=user_email,
                    access_token=access_token, api_key=api_key, doc_map=selected_map,
                    group_ids=group_ids, overrides=overrides,
                )
        except Exception as exc:
            st.error(f'Truy vấn doanh nghiệp không hoàn tất ({type(exc).__name__}).')
    if ent['result'] is not None:
        ok_q, msg_q, res_q = ent['result']
        if ok_q:
            st.markdown('**Câu trả lời AI:**')
            st.text(res_q.get('answer', ''))
            cites = res_q.get('citations') or []
            if cites:
                st.markdown('**Nguồn tài liệu tham chiếu:**')
                for c in cites:
                    with st.expander(f"{c.get('title')} (v{c.get('version_no')}) — Score: {c.get('score', 0) or 0:.3f}"):
                        st.text(c.get('excerpt') or '')
        else:
            st.warning(msg_q)


def _show_local_multi_doc_qna_body(api_key, w):
    prefix = 'mdqna_v2_' + w['scope'] + '_'
    left,right=st.columns([1,1.3],gap='large')
    with left:
        with st.container(border=True):
            st.markdown('**1. Kho tài liệu nguồn**')
            uploads=st.file_uploader('Tải lên tài liệu',type=SUPPORTED_TYPES,accept_multiple_files=True,key=prefix+'uploads',
                help='Tối đa 20 file, 20 MB/file, 100 MB tổng; 50 trang/khung mỗi file và 200 đơn vị/đợt; DOCX/TXT tính 1 đơn vị.')
            files=[]
            if uploads:
                try:
                    files=prepare_files(uploads)
                except ValueError as e:
                    st.warning(str(e))
            current=fingerprint(files) if files else None
            if w['fingerprint']!=current:
                _clear(w)
            if st.button('Xây dựng lại chỉ mục',type='primary',use_container_width=True,key=prefix+'build',disabled=not files):
                _clear(w)
                started=perf_counter()
                bar=st.progress(0.0)
                try:
                    with st.spinner('OCR từng trang và lập chỉ mục local...'):
                        docs,reports=extract_documents(files,on_progress=lambda i,n:bar.progress(.5*i/n))
                        w['reports']=reports
                        w['fingerprint']=current
                        if docs:
                            model=get_embedding_model()
                            chunks=get_text_chunks(docs,model)
                            bar.progress(.7)
                            w['index']=create_vector_store_from_chunks(chunks,model)
                        bar.progress(1.0)
                    w['latency']=perf_counter()-started
                    if w['index'] is None:
                        st.warning('Không có nội dung phù hợp để lập chỉ mục.')
                except Exception as e:
                    w['index']=None
                    st.error(f'Không thể xây dựng index ({type(e).__name__}). Kiểm tra model, thư viện và OCR.')
            if w['reports']:
                labels={'indexed':'Đã đọc','partial':'Đọc một phần','failed':'Lỗi','duplicate':'Trùng nội dung'}
                for r in w['reports']:
                    st.text(f"{r['name']} · {labels[r['status']]} · {r['pages']} {'đơn vị' if r.get('count_kind') == 'logical' else 'trang/khung'}")
                    for warning in r['warnings']:
                        st.caption(warning)
                if w['index'] is not None:
                    st.caption(f"{len(w['index'].chunks)} chunks · {w['latency'] or 0:.1f}s lập chỉ mục")
            if w['index'] is not None and st.button('Xóa chỉ mục và kết quả',key=prefix+'clear',use_container_width=True):
                _clear(w)
                st.rerun()
        with st.container(border=True):
            st.markdown('**2. Cấu hình tìm kiếm**')
            mode=st.radio('Chế độ',['fast','smart','deep'],index=1,key=prefix+'mode',format_func=lambda m:{'fast':'Fast — FAISS','smart':'Smart — FAISS + BM25','deep':'Deep — Hybrid + Reranker'}[m])
            top_k=st.slider('Số đoạn kết quả',3,10,5,key=prefix+'topk')
            threshold=st.slider('Ngưỡng cosine (vector)',0.0,1.0,DEFAULT_THRESHOLD,.05,key=prefix+'threshold',help='Ngưỡng thử nghiệm, không phải xác suất đúng. Smart/Deep còn có nhánh BM25.')
            st.caption('E5 chạy CPU; Deep tải thêm BGE reranker, có thể chậm. Lần đầu cần tải model Hugging Face.')
    with right:
        render_pipeline_stepper([('Nạp tài liệu',1),('Lập chỉ mục',2),('Hỏi đáp',3)],3 if w['index'] else 1)
        with st.container(border=True):
            st.markdown('**3. Hỏi đáp tài liệu**')
            if not w['index']:
                render_empty_state(icon='message',title='Chưa có chỉ mục tài liệu',description='Tải tài liệu và xây dựng chỉ mục trước khi tìm kiếm.')
                return
            query=st.text_area('Câu hỏi',key=prefix+'query',height=100,max_chars=1000,placeholder='Ví dụ: Hợp đồng HD-2026-001 quy định mức lương bao nhiêu?')
            if w['question'] and query.strip()!=w['question']:
                w.update(results=[],answer='',sent_sources=False,question='')
            consent=st.checkbox('Cho phép gửi câu hỏi và đoạn OCR truy xuất đến API LLM đã cấu hình.',key=prefix+'consent')
            c1,c2=st.columns(2)
            with c1:
                search=st.button('Tìm đoạn liên quan',key=prefix+'search',use_container_width=True,disabled=not query.strip())
            with c2:
                ask=st.button('Hỏi AI',key=prefix+'ask',type='primary',use_container_width=True,disabled=not query.strip() or not api_key or not consent)
            if search or ask:
                w.update(results=[],answer='',question=query.strip(),sent_sources=False)
                started=perf_counter()
                try:
                    with st.spinner('Truy xuất các đoạn liên quan...'):
                        rows=search_similar_chunks(query,w['index'],top_k,mode,threshold)
                    w['results']=rows
                    if ask:
                        _,sent=build_context(rows)
                        w['results']=sent
                        if sent:
                            with st.spinner('Đang tạo câu trả lời có trích dẫn...'):
                                w['answer']=asyncio.run(get_answer_from_llm_with_context(api_key,query.strip(),rows))
                            w['sent_sources']=True
                        else:
                            w['answer']=NO_ANSWER
                    elif not rows:
                        st.info('Không tìm thấy đoạn đạt điều kiện tìm kiếm.')
                    st.caption(f'Thời gian truy vấn: {perf_counter()-started:.2f}s')
                except Exception as e:
                    st.error(f'Truy vấn không hoàn tất ({type(e).__name__}). Kiểm tra model/API hoặc thử Smart Search.')
        if w['answer'] or w['results']:
            with st.container(border=True):
                st.markdown('**4. Kết quả và đoạn nguồn**')
                st.caption('Câu hỏi: '+w['question'])
                if w['answer']:
                    st.text(w['answer'])
                    st.caption('ID trích dẫn được kiểm tra; nội dung vẫn cần đối chiếu với nguồn.')
                st.caption('Các đoạn đã gửi AI' if w['sent_sources'] else 'Các đoạn truy xuất local')
                for i,row in enumerate(w['results'],1):
                    meta=row['metadata']; num=row.get('citation_id',i)
                    location=meta.get('location') or (f"Trang {meta['page']}" if meta.get('page') else 'Văn bản')
                    with st.expander(f"[{num}] {meta.get('source','Tài liệu')} — {location}",expanded=i==1):
                        sim=row.get('cosine_similarity')
                        if sim is not None:
                            st.caption(f'Cosine: {sim:.3f} (không phải xác suất đúng)')
                        if row.get('bm25_score') is not None:
                            st.caption(f"BM25: {row['bm25_score']:.3f}")
                        st.caption('Phương thức: '+meta.get('extraction_method','unknown'))
                        st.text(row['text'])
