"""SmartDoc 4.6. Đặt cạnh app.py. Chạy python do_muc_46.py -h."""
import argparse, os, hashlib, statistics, time, math
from pathlib import Path
from datetime import datetime
from collections import Counter
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.chart import LineChart, Reference
ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
except ImportError:
    pass

def sheet(title,cols):
    t=book.create_sheet(title)
    t.append(cols.split('|'))
    t.freeze_panes='B2'
    for c in t[1]:
        c.font=Font(name='Calibri',size=11,bold=True,color='FFFFFF')
        c.fill=PatternFill('solid',fgColor='174664')
    return t

def save():
    for t in book:
        for j,col in enumerate(t.columns,1):
            w=max(len(str(c.value or '')) for c in col)
            t.column_dimensions[get_column_letter(j)].width=min(75,max(13,w+4))
        t.auto_filter.ref=t.dimensions
    tmp=path.with_suffix('.tmp.xlsx')
    book.save(tmp)
    tmp.replace(path)

def batch():
    t=sheet('4.11','Số tài liệu|Lần 1 (s)|Lần 2 (s)|Lần 3 (s)|Trung bình (s)|Hoàn tất / tổng|Trong đó cần duyệt|Lỗi|Trùng|Tài liệu hoàn tất/s')
    runs=sheet('Lượt đo','Cỡ lô|Lần|Giây|Đã phân loại|Cần duyệt|Lỗi|Trùng')
    det=sheet('Chi tiết','Cỡ lô|Lần|Mã tệp|SHA256|Trạng thái|Trang|Cách đọc|Lỗi')
    start=time.perf_counter()
    r=run_batch(files[:1])[0]
    print('Khởi động (loại khỏi trung bình):',round(time.perf_counter()-start,3),'s',r['status'])
    if r['status'] not in ('classified','pending_review'):
        raise SystemExit(r.get('error') or 'Kiểm tra PhoBERT/OCR.')
    for n in sizes:
        times=[]; total=Counter()
        for i in range(1,4):
            print(f'Lô {n}, lần {i}/3...',flush=True)
            start=time.perf_counter()
            rows=run_batch(files[:n])
            dt=time.perf_counter()-start
            counts=Counter(r['status'] for r in rows)
            if len(rows)!=n or set(counts)-{'classified','pending_review','failed','duplicate'}:
                raise SystemExit('Cấu trúc kết quả khác bản hỗ trợ: '+str(counts))
            times.append(dt); total.update(counts)
            runs.append([n,i,round(dt,5),counts['classified'],counts['pending_review'],counts['failed'],counts['duplicate']])
            for k,r in enumerate(rows):
                det.append([n,i,k+1,digests[k],r['status'],r.get('page_count'),r.get('extraction_method'),r.get('error')])
            print(round(dt,3),'s',dict(counts))
            save()
        done=total['classified']+total['pending_review']
        t.append([n,*[round(x,4) for x in times],round(statistics.mean(times),4),f'{done}/{3*n}',total['pending_review'],total['failed'],total['duplicate'],round(done/sum(times),4)])
        save()
    if len(sizes)>1:
        chart=LineChart();chart.title='Thời gian xử lý trung bình';chart.y_axis.title='Giây';chart.x_axis.title='Số tài liệu'
        chart.add_data(Reference(t,min_col=5,min_row=1,max_row=t.max_row),titles_from_data=True)
        chart.set_categories(Reference(t,min_col=1,min_row=2,max_row=t.max_row));chart.legend=None
        chart.series[0].marker.symbol='circle'; t.add_chart(chart,'A8')
    save()

def ai():
    from logic import hybrid_extraction_logic as h
    from logic.structured_extraction_logic import SCHEMAS,effective_label,extract_record
    key=os.getenv('GROQ_API_KEY','').strip()
    model=os.getenv('SMARTDOC_EXTRACTION_MODEL','').strip() or h.DEFAULT_MODEL
    cap=min(10,h.MAX_CALLS_PER_RUN,h.MAX_AI_CALLS//2)
    if len(files)>cap:raise SystemExit(f'Chọn tối đa {cap} tệp cho mỗi nhóm so sánh.')
    if args.send and not key:raise SystemExit('Thiếu GROQ_API_KEY trong .env.')
    if args.send:import groq
    selected=[]
    for i,r in enumerate(run_batch(files)):
        if not effective_label(r) or len(r['text'])>h.MAX_AI_CHARS:
            print('Loại tệp',i+1,r['status'],r.get('error') or 'Kiểm tra nhãn/độ dài.')
            continue
        rec=extract_record(r)
        schema=SCHEMAS[rec['document_type']]
        selected.append((i,r,schema,h.target_fields(rec,'smart')))
    if not selected:raise SystemExit('Không có tài liệu đủ điều kiện. Kiểm tra trạng thái và model.')
    planned=len(selected)+sum(bool(x[-1]) for x in selected)
    print('Tệp đủ điều kiện:',len(selected),'/',len(files),'| Model:',model,'| Dự kiến',planned,'lượt gọi.')
    if args.send:
        print('Các tệp sẽ gửi văn bản đến Groq:',[files[i][0] for i,_,_,_ in selected])
    if not args.send:
        print('Chỉ kiểm tra, chưa gửi Groq. Thêm --send nếu đồng ý gửi văn bản OCR và sử dụng hạn mức.')
        return
    if not hasattr(h,'_request_groq'):raise SystemExit('Phiên bản Groq khác. Chưa gửi yêu cầu.')
    t=sheet('4.12','Phương pháp|Tệp so sánh|Lượt gọi thử|Input token ghi nhận|Output token ghi nhận|USD ước tính|Lỗi|Thiếu usage|Model|Trạng thái')
    det=sheet('Nhật ký API','Phương pháp|Mã tệp|SHA256|Trường yêu cầu|Lượt gọi thử|Input|Output|Kết quả')
    rates=sheet('Đơn giá','USD / triệu input|USD / triệu output|Ngày chạy')
    rates.append([args.pin,args.pout,datetime.now().isoformat(timespec='seconds')])
    for cell in ('A2','B2'):
        rates[cell].fill=PatternFill('solid',fgColor='FFEFBC')
        rates[cell].font=Font(color='224DC7')
    original=h._request_groq
    for mode in ('Local-only','LLM-only','Hybrid'):
        calls=bad=unknown=ti=to=0
        for i,r,schema,smart in selected:
            targets={'Local-only':[],'LLM-only':list(schema),'Hybrid':smart}[mode]
            state='Không gọi'; usage={}; attempts=[]
            def measure(*a,**kw):
                attempts.append(1)
                body=original(*a,**kw)
                usage.update(body.get('usage') or {})
                return body
            if targets:
                h._request_groq=measure
                try:
                    h.groq_extract(r['text'],schema,targets,key,model)
                    state='Phản hồi hợp lệ'
                except Exception as e:
                    state=type(e).__name__;bad+=1
                    print('Lỗi',mode,i+1,state,str(e) if isinstance(e,h.AIError) else '')
                finally:
                    h._request_groq=original
            a,b=usage.get('prompt_tokens'),usage.get('completion_tokens')
            if attempts:
                calls+=len(attempts)
                if not all(type(x)==int and x>=0 for x in (a,b)):unknown+=1
                else:ti+=a;to+=b
            det.append([mode,i+1,digests[i],len(targets),len(attempts),a,b,state])
            save()
            if state not in ('Không gọi','Phản hồi hợp lệ'):
                raise SystemExit('Dừng để tránh tốn thêm lượt gọi. Nhật ký đã lưu, chưa đủ dữ liệu so sánh.')
        cost=0 if not calls else None
        if not unknown and calls:
            j=t.max_row+1
            cost=f"""=IF(COUNT('Đơn giá'!$A$2:$B$2)=2,(D{j}*'Đơn giá'!$A$2+E{j}*'Đơn giá'!$B$2)/1000000,"")"""
        t.append([mode,len(selected),calls,ti if not unknown else None,to if not unknown else None,cost,bad,unknown,model if calls else '—','Thiếu usage' if unknown else 'Đủ'])
        t.cell(t.max_row,6).number_format='0.00000000'
        save()
        print(mode,calls,'lượt gọi, thiếu usage:',unknown)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['batch','ai'])
    ap.add_argument('--folder',default='mau_46')
    ap.add_argument('--n',type=int,help='Số tệp tối đa. Nếu bỏ trống, batch cần 20, ai dùng tối đa 10.')
    ap.add_argument('--send',action='store_true',help='Đồng ý gửi văn bản tới Groq và sử dụng quota, chỉ áp dụng cho ai.')
    ap.add_argument('--pin',type=float,help='USD/triệu token vào')
    ap.add_argument('--pout',type=float,help='USD/triệu token ra')
    args=ap.parse_args()
    if (args.pin is None)!=(args.pout is None) or any(not math.isfinite(x) or x<0 for x in (args.pin,args.pout) if x is not None):ap.error('Cần cả hai đơn giá không âm.')
    if not (ROOT/'logic/batch_processing_logic.py').exists():ap.error('Đặt file Python cạnh app.py của SmartDoc.')
    from logic.batch_processing_logic import run_batch,prepare_inputs,MAX_FILES
    folder=Path(args.folder)
    if not folder.is_dir():ap.error('Thiếu thư mục mẫu: '+str(folder))
    paths=sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in {'.pdf','.png','.jpeg','.jpg','.webp','.tiff','.tif','.docx','.txt'}),key=lambda p:p.name.lower())
    n=args.n if args.n is not None else (20 if args.mode=='batch' else min(10,len(paths)))
    if not 1<=n<=MAX_FILES or n>len(paths):ap.error(f'Có {len(paths)} tệp. Chọn --n từ 1 đến {min(MAX_FILES,len(paths))} hoặc bổ sung dữ liệu.')
    print('Thư mục đầu vào:',folder.resolve())
    sizes=sorted({x for x in (1,5,10,20,n) if x<=n})
    files=prepare_inputs([(p.name,p.read_bytes()) for p in paths[:n]])
    digests=[hashlib.sha256(b).hexdigest() for _,b in files]
    if len(set(digests))!=n:ap.error('Có tệp trùng nội dung. Thay bằng tài liệu khác.')
    book=Workbook();book.remove(book.active)
    path=ROOT/'reports'/'chapter4'/f'{args.mode}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx'
    path.parent.mkdir(exist_ok=True,parents=True)
    try:
        batch() if args.mode=='batch' else ai()
    finally:
        if path.exists(): print('Excel:',path)
