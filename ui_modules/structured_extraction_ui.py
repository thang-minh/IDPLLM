"""Hybrid extraction panel for Batch Processing. No changes to routing/auth."""
import os
from uuid import uuid4
from hashlib import sha256
import pandas as pd
import streamlit as st
from logic.structured_extraction_logic import (
    SCHEMAS, SCHEMA_NAMES, MAX_FIELD, effective_label, extract_record, sync_records,
    save_review, export_json, export_structured_excel, check_values,
)
from logic.hybrid_extraction_logic import (
    DEFAULT_MODEL, MAX_AI_CHARS, MAX_AI_CALLS, MAX_CALLS_PER_RUN, AIError,
    target_fields, groq_extract, apply_ai, needs_attention, bulk_eligible,
)

MODES = {'smart':'Smart · Quy tắc + AI bổ sung', 'fast':'Fast · Chỉ local', 'deep':'Deep · AI kiểm tra toàn bộ schema'}
FIELD_STATUS = {'found':'Tìm thấy', 'missing':'Thiếu', 'ambiguous':'Mâu thuẫn', 'invalid':'Sai định dạng'}
REVIEW_STATUS = {'pending':'Chưa xác minh', 'draft':'Bản nháp', 'validated':'Đã xác minh'}


def _review_keys(rec):
    schema = SCHEMAS[rec['document_type']]
    current = rec['draft_data'] if rec['draft_data'] is not None else rec['original']
    _, errors = check_values(rec['document_type'], current, require_complete=True)
    return [k for k,f in rec['fields'].items() if k in errors or f['status'] in ('invalid','ambiguous') or f.get('needs_review')]


def render_structured_extraction(batch, owner):
    if not owner or batch.get('owner') != owner:
        return
    rows = batch['rows']
    by_id = {r['id']:r for r in rows}
    records = sync_records(batch.setdefault('structured_records', {}), rows)
    eligible = [r for r in rows if effective_label(r)]
    blocked = sum(r['status']=='pending_review' for r in rows)
    bid = batch['batch_id']
    if batch.get('hybrid_usage', {}).get('batch_id') != bid:
        batch['hybrid_usage'] = {'batch_id':bid,'attempts':0,'success':0,'prompt_tokens':0,'completion_tokens':0,'total_tokens':0,'unknown_usage':0}
    stats = batch['hybrid_usage']
    key = lambda s: f'sd_hybrid_{bid}_{s}'
    api_key = os.getenv('GROQ_API_KEY','').strip()
    model = os.getenv('SMARTDOC_EXTRACTION_MODEL','').strip() or DEFAULT_MODEL
    with st.container(border=True):
        st.markdown('#### 4. Trích xuất dữ liệu thông minh')
        st.caption('Hybrid V2 · 6 schema trích xuất / 5 nhãn PhoBERT · Quy tắc trước, AI hỗ trợ khi được phép.')
        a,b,c=st.columns(3)
        a.metric('Đủ điều kiện',len(eligible)); b.metric('Đã trích xuất',len(records)); c.metric('Đã xác minh',sum(r['validation_status']=='validated' for r in records.values()))
        if blocked:
            st.warning(f'{blocked} tài liệu phải xác minh nhãn ở bước 3 trước khi trích xuất.')
        mode=st.radio('Chế độ',list(MODES),format_func=MODES.get,horizontal=True,key=key('mode'))
        consent=False
        if mode!='fast':
            st.caption(f'Groq: {model} · Tối đa {MAX_AI_CHARS:,} ký tự OCR/file · {MAX_CALLS_PER_RUN} lần gọi/lượt, {MAX_AI_CALLS} lần thử/đợt. Không tự gửi file ảnh/PDF.')
            if not api_key:
                st.info('Chưa có GROQ_API_KEY. Bạn vẫn có thể chạy quy tắc local.')
            consent=st.checkbox('Tôi có quyền gửi văn bản OCR (có thể chứa dữ liệu cá nhân) tới Groq và đồng ý chi phí/hạn mức API.',key=key('consent')) if api_key else False
            st.caption('Không đồng ý = chỉ chạy local. AI có thể nhận sai ngữ cảnh dù dẫn chứng đúng; cần xác minh dữ liệu.')
        use_ai=mode!='fast' and consent and bool(api_key)
        retry=st.checkbox('Cho phép thử AI lại trên tài liệu đã gọi trước đó (tốn thêm token)',key=key('retry')) if use_ai else False
        st.caption(f"API: {stats['attempts']}/{MAX_AI_CALLS} lần thử · {stats['success']} phản hồi hợp lệ · {stats['total_tokens']:,} token được báo cáo · {stats['unknown_usage']} lần không rõ usage")
        if st.button('Trích xuất thông minh' if use_ai else 'Trích xuất local',type='primary',use_container_width=True,disabled=not eligible,key=key('run')):
            bar=st.progress(0.0,text='Đang trích xuất...')
            failures=[]; filled=0; calls=0; skipped=0; local_count=0
            for i,row in enumerate(eligible,1):
                rid=row['id']
                try:
                    if rid not in records:
                        records[rid]=extract_record(row); local_count+=1
                    rec=records[rid]
                    targets=target_fields(rec,mode) if use_ai else []
                    if targets and (retry or mode not in rec.get('ai_attempted_modes',[])):
                        if len(row['text'])>MAX_AI_CHARS or calls>=MAX_CALLS_PER_RUN or stats['attempts']>=MAX_AI_CALLS:
                            skipped+=1
                        else:
                            calls+=1; stats['attempts']+=1
                            rec.setdefault('ai_attempted_modes',[]).append(mode)
                            try:
                                data,usage=groq_extract(row['text'],SCHEMAS[rec['document_type']],targets,api_key,model)
                                for k in ('prompt_tokens','completion_tokens','total_tokens'):
                                    stats[k]+=usage.get(k,0)
                                if 'total_tokens' not in usage: stats['unknown_usage']+=1
                            except AIError:
                                stats['unknown_usage']+=1
                                raise
                            stats['success']+=1
                            new,n=apply_ai(rec,row,data,targets,model)
                            new['ui_revision']=uuid4().hex
                            new.setdefault('ai_usage_history',[]).append({'model':model,'mode':mode,'usage':usage})
                            records[rid]=new; filled+=n
                except (AIError,ValueError,OverflowError) as exc:
                    failures.append(f"{row['filename']}: {exc}")
                bar.progress(i/len(eligible),text=f'Đã xử lý {i}/{len(eligible)} tài liệu')
            batch['structured_notice']=(f'Local mới: {local_count} · AI bổ sung: {filled} trường · API: {calls} lần · Bỏ qua AI do giới hạn: {skipped}.',failures)
            st.rerun()
        notice=batch.pop('structured_notice',None)
        if notice:
            st.info(notice[0])
            for error in notice[1]: st.warning(error)
        if not records:
            st.info('Chưa có kết quả. Nhấn trích xuất để bắt đầu.'); return
        st.dataframe(pd.DataFrame([{'Tài liệu':r['filename'],'Schema':SCHEMA_NAMES[r['document_type']],
            'Trường tìm thấy':f"{sum(f['status']=='found' for f in r['fields'].values())}/{len(r['fields'])}",
            'Cần kiểm tra': 'Có' if needs_attention(r) and r['validation_status']!='validated' else 'Không',
            'Trạng thái':REVIEW_STATUS[r['validation_status']]} for r in records.values()]),hide_index=True,use_container_width=True)
        st.markdown('##### Xác minh hàng loạt')
        clean=[rid for rid,r in records.items() if bulk_eligible(r,by_id[rid])]
        if clean:
            st.caption('Chỉ hiện kết quả quy tắc đủ trường bắt buộc, không có mâu thuẫn, không thiếu trang và nhãn đã xác minh hoặc xác suất ≥90%. Không tự động xác nhận.')
            chosen=st.multiselect('Chọn tài liệu đã đối chiếu',clean,format_func=lambda i:f"{records[i]['filename']} · {i[:6]}",key=key('bulk'))
            if chosen:
                st.dataframe(pd.DataFrame([{'Tài liệu':records[i]['filename'],'Schema':SCHEMA_NAMES[records[i]['document_type']],**{SCHEMAS[records[i]['document_type']][k][0]:v for k,v in records[i]['original'].items()}} for i in chosen]),hide_index=True,use_container_width=True)
                checked=st.checkbox('Tôi đã đối chiếu nhãn và các dữ liệu đã chọn với tài liệu gốc.',key=key('bulk_ack_'+sha256('|'.join(sorted(chosen)).encode()).hexdigest()[:12]))
                if st.button('Xác nhận các tài liệu đã chọn',disabled=not checked,key=key('bulk_submit')):
                    n=0
                    for i in chosen:
                        if bulk_eligible(records[i],by_id[i]) and not save_review(records[i],records[i]['original'],owner,approve=True): n+=1
                    batch['structured_notice']=(f'Đã xác nhận {n} tài liệu.',[]); st.rerun()
        else:
            st.caption('Không có tài liệu đủ điều kiện xác minh hàng loạt.')
        st.markdown('##### Kiểm tra và chỉnh sửa dữ liệu')
        filt=st.selectbox('Lọc tài liệu',['Chưa xác minh','Cần kiểm tra','Tất cả','Đã xác minh'],key=key('filter'))
        ids=[i for i,r in records.items() if filt=='Tất cả' or (filt=='Chưa xác minh' and r['validation_status']!='validated') or (filt=='Cần kiểm tra' and r['validation_status']!='validated' and needs_attention(r)) or (filt=='Đã xác minh' and r['validation_status']=='validated')]
        if ids:
            rid=st.selectbox('Tài liệu cần đối chiếu',ids,format_func=lambda i:f"{records[i]['filename']} · {SCHEMA_NAMES[records[i]['document_type']]} · {i[:6]}",key=key('doc'))
            rec=records[rid]; row=by_id[rid]; schema=SCHEMAS[rec['document_type']]
            if rec.get('schema_inferred'):
                st.info('Nhận diện tiêu đề hóa đơn bán hàng từ OCR. Đây là schema trích xuất riêng; nhãn PhoBERT vẫn giữ nguyên. Kiểm tra đúng loại trước khi xác nhận.')
            elif not rec['label_verified']:
                st.caption('Schema dựa trên nhãn AI. Sửa nhãn ở bước 3 nếu cần.')
            if rec['empty_pages']: st.warning('OCR thiếu trang: '+', '.join(map(str,rec['empty_pages'])))
            if st.checkbox('Xem văn bản OCR nguồn',key=key('source_'+rid)):
                st.text(row['text'][:30000])
            current=rec['draft_data'] if rec['draft_data'] is not None else rec['original']
            st.dataframe(pd.DataFrame([{'Trường':spec[0],'Giá trị':current.get(k),'Nguồn':('AI' if rec['fields'][k].get('method')=='llm' else 'Heuristic OCR' if rec['fields'][k].get('method')=='header-heuristic' else 'Quy tắc / OCR'), 'Trạng thái':FIELD_STATUS[rec['fields'][k]['status']]+(' · Kiểm tra' if rec['fields'][k].get('needs_review') else '')} for k,spec in schema.items()]),hide_index=True,use_container_width=True)
            all_fields=st.checkbox('Hiện tất cả trường để chỉnh sửa (kể cả trường không bắt buộc)',key=key('all_'+rid))
            edit_keys=list(schema) if all_fields else _review_keys(rec)
            if not edit_keys: st.caption('Không có trường bắt buộc hoặc nghi ngờ cần sửa. Đối chiếu bảng trên rồi xác nhận; nếu sai hãy bật hiện tất cả trường.')
            form_id=key('form_'+rid+'_'+rec.get('ui_revision','0')+'_'+str(all_fields))
            with st.form(form_id):
                values=dict(current)
                for k in edit_keys:
                    title,kind,required,_=schema[k]; f=rec['fields'][k]; default=current.get(k) or ''
                    label=title+(' *' if required else '')
                    if kind=='section': values[k]=st.text_area(label,value=default,height=100,max_chars=MAX_FIELD,key=form_id+k)
                    else: values[k]=st.text_input(label,value=default,max_chars=MAX_FIELD,key=form_id+k)
                    st.caption(FIELD_STATUS[f['status']]+(' · Cần đối chiếu nguồn' if f.get('needs_review') else ''))
                    for evidence in f['evidence'][:2]: st.text('Nguồn: '+evidence[:600])
                    if f.get('conflict'): st.warning('AI đề xuất giá trị khác; chưa ghi đè kết quả: '+str(f['ai_candidate']['value']))
                ack=st.checkbox('Tôi đã kiểm tra loại tài liệu và các trường dữ liệu với nguồn gốc.',key=form_id+'ack')
                a,b=st.columns(2)
                with a: draft=st.form_submit_button('Lưu bản nháp',use_container_width=True)
                with b: approve=st.form_submit_button('Xác nhận dữ liệu',type='primary',use_container_width=True)
            if draft or approve:
                if approve and not ack: st.warning('Cần xác nhận đã đối chiếu dữ liệu trước khi lưu.')
                else:
                    errors=save_review(rec,values,owner,approve=approve)
                    if approve and errors:
                        for err in errors.values(): st.error(err)
                    else:
                        rec['ui_revision']=uuid4().hex
                        batch['structured_notice']=('Đã xác nhận dữ liệu.' if approve else 'Đã lưu bản nháp.',list(errors.values())); st.rerun()
        else: st.caption('Không có tài liệu phù hợp bộ lọc.')
        st.markdown('##### Xuất dữ liệu có cấu trúc')
        verified=st.checkbox('Chỉ xuất tài liệu đã xác minh',value=True,key=key('verified'))
        selected=[r for r in records.values() if not verified or r['validation_status']=='validated']
        if selected:
            a,b=st.columns(2)
            with a: st.download_button('Tải Excel',export_structured_excel(selected),file_name=f'smartdoc_structured_{bid[:8]}.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',use_container_width=True,key=key('xlsx'))
            with b: st.download_button('Tải JSON',export_json(selected),file_name=f'smartdoc_structured_{bid[:8]}.json',mime='application/json',use_container_width=True,key=key('json'))
        st.caption('Excel dùng dữ liệu xác minh hoặc dữ liệu máy trích xuất; JSON giữ bản quy tắc gốc và dẫn chứng. Kết quả lưu trong session, không lưu Supabase. Chỉ chia sẻ dữ liệu khi có quyền.')
