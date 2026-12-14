"""Document Studio UI for Advanced RAG; compatible with existing app route."""
import asyncio
from hashlib import sha256
import streamlit as st
from logic.document_extraction_logic import prepare_files, fingerprint, extract_documents, SUPPORTED_TYPES
from logic.multi_doc_qna_logic import (get_embedding_model,get_text_chunks,create_vector_store_from_chunks,
    search_similar_chunks,get_answer_from_llm_with_context,build_context,DEFAULT_MODEL,DEFAULT_THRESHOLD,NO_ANSWER)
from ui_utils.ui_components import render_page_header,render_pipeline_stepper,render_empty_state

STATE='mdqna_v2_workspace'

def _workspace():
    # Reset on auth user/session change; do not cache any document/index globally.
    user=st.session_state.get('auth_user') or {}
    scope=sha256(str((user.get('id') or user.get('email'),st.session_state.get('auth_session_id'))).encode()).hexdigest()[:20]
    w=st.session_state.get(STATE)
    if not isinstance(w,dict) or w.get('scope')!=scope:
        for key in list(st.session_state.keys()):
            if key.startswith('mdqna_'):
                del st.session_state[key]
        w={'scope':scope,'fingerprint':None,'index':None,'reports':[],'results':[],'answer':'','question':'','sent_sources':False,'latency':None}
        st.session_state[STATE]=w
    return w


def _clear(w):
    w.update(fingerprint=None,index=None,reports=[],results=[],answer='',question='',sent_sources=False,latency=None)


def show_multi_doc_qna_ui(api_key,poppler_path_env=None):
    from time import perf_counter
    w=_workspace()
    prefix='mdqna_v2_'+w['scope']+'_'
    render_page_header(title='Hỏi đáp & Tìm kiếm Đa Tài liệu',
        description='Hybrid Search tiếng Việt, trích dẫn theo trang và tìm kiếm local trước khi hỏi AI.',
        breadcrumb='Tri thức & Hỏi đáp / Advanced RAG',icon='message',badges=[
            {'text':'FAISS + BM25','type':'success'}, {'text':'Multilingual E5','type':'info'},
            {'text':'LLM Ready' if api_key else 'Chỉ tìm kiếm local','type':'info' if api_key else 'warning'}])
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
                        w['sent_sources']=True
                        if sent:
                            with st.spinner('Đang tạo câu trả lời có trích dẫn...'):
                                w['answer']=asyncio.run(get_answer_from_llm_with_context(api_key,query.strip(),rows))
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
