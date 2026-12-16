"""Unified local document reader. Backward-compatible with RAG V2."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, BadZipFile
import warnings as pywarnings

SUPPORTED_TYPES = ['pdf','jpg','jpeg','png','webp','tif','tiff','docx','txt']
MAX_FILES = 20
MAX_FILE_BYTES = 20 * 1024**2
MAX_TOTAL_BYTES = 100 * 1024**2
MAX_PAGES = 50
MAX_TOTAL_PAGES = 200
MAX_PIXELS = 20_000_000
MAX_TEXT_CHARS = 2_000_000
MAX_DOCX_UNCOMPRESSED = 80 * 1024**2
IMAGE_FORMATS = {'jpg':'JPEG','jpeg':'JPEG','png':'PNG','webp':'WEBP','tif':'TIFF','tiff':'TIFF'}


def _validate(name, data):
    ext = Path(name).suffix.lower().lstrip('.')
    if ext not in SUPPORTED_TYPES:
        raise ValueError('Định dạng file không được hỗ trợ.')
    if not isinstance(data, bytes) or not data or len(data) > MAX_FILE_BYTES:
        raise ValueError('Mỗi file phải có dữ liệu và không vượt 20 MB.')
    return ext


def prepare_files(uploaded_files):
    files = [(str(f.name), f.getvalue()) for f in uploaded_files]
    if not 1 <= len(files) <= MAX_FILES:
        raise ValueError(f'Chọn từ 1 đến {MAX_FILES} tài liệu.')
    for name,data in files:
        _validate(name,data)
    if sum(len(data) for _,data in files)>MAX_TOTAL_BYTES:
        raise ValueError('Tổng dung lượng không vượt 100 MB.')
    return files


def fingerprint(files):
    return tuple(sorted((name,sha256(data).hexdigest()) for name,data in files))


def _count_limit(count, limit=MAX_PAGES):
    if not 1 <= count <= min(limit,MAX_PAGES):
        raise ValueError(f'Tài liệu vượt giới hạn {min(limit,MAX_PAGES)} trang/khung hoặc rỗng.')


def _pdf_image(page, dpi=250, max_pixels=MAX_PIXELS):
    import fitz
    from PIL import Image
    rect=page.rect
    zoom=min(dpi/72,(max_pixels/max(rect.width*rect.height,1))**.5*.98)
    pix=page.get_pixmap(matrix=fitz.Matrix(zoom,zoom),colorspace=fitz.csRGB,alpha=False)
    return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)


def _rgb(image):
    from PIL import Image, ImageOps
    if image.width*image.height>MAX_PIXELS:
        raise ValueError('Ảnh vượt giới hạn 20 megapixel.')
    image=ImageOps.exif_transpose(image)
    rgba=image.convert('RGBA')
    bg=Image.new('RGBA',rgba.size,'white')
    bg.alpha_composite(rgba)
    return bg.convert('RGB')


def _ocr_image(image, language="vie+eng"):
    from .ocr_engine_logic import recognize_image

    result = recognize_image(
        _rgb(image),
        language=language
    )

    return result["text"]

def _ocr_page(page, language='vie+eng'):
    return _ocr_image(_pdf_image(page),language)


def extract_pdf_pages(data, ocr=None, language='vie+eng', max_pages=MAX_PAGES):
    import fitz
    _validate('document.pdf',data)
    ocr=ocr or (lambda page:_ocr_page(page,language))
    pages, warnings=[],[]
    with fitz.open(stream=data,filetype='pdf') as pdf:
        if pdf.needs_pass:
            raise ValueError('PDF có mật khẩu; cần mở khóa trước.')
        _count_limit(len(pdf),max_pages)
        count=len(pdf)
        for i,page in enumerate(pdf,1):
            native=page.get_text(sort=True).strip()
            text,method=native,'native_pdf'
            if len(native)<50:
                try:
                    scanned=ocr(page).strip()
                    if len(scanned)>len(native):
                        text,method=scanned,'ocr'
                except Exception as exc:
                    warnings.append(f'Trang {i}: OCR lỗi ({type(exc).__name__}).')
            if text:
                pages.append({'page':i,'text':text,'extraction_method':method,'location':f'Trang {i}'})
            else:
                warnings.append(f'Trang {i}: không có văn bản.')
    return pages,warnings,count


def _open_image(data, ext):
    from PIL import Image
    with pywarnings.catch_warnings():
        pywarnings.simplefilter('error',Image.DecompressionBombWarning)
        image=Image.open(BytesIO(data))
    if image.format!=IMAGE_FORMATS[ext]:
        image.close()
        raise ValueError('Định dạng ảnh không khớp phần mở rộng.')
    return image


def _image_pages(data,ext,language,max_pages,image_ocr=None):
    pages,warnings=[],[]
    with _open_image(data,ext) as image:
        count=getattr(image,'n_frames',1)
        if count>1 and ext not in {'tif','tiff'}:
            raise ValueError('Ảnh động không được hỗ trợ; dùng ảnh tĩnh hoặc TIFF.')
        _count_limit(count,max_pages)
        for i in range(count):
            try:
                image.seek(i)
                rgb=_rgb(image)
                text=(image_ocr(rgb) if image_ocr else _ocr_image(rgb,language)).strip()
                if text:
                    pages.append({'page':i+1,'text':text,'extraction_method':'ocr','location':f'Ảnh/trang {i+1}'})
                else:
                    warnings.append(f'Ảnh/trang {i+1}: không có văn bản.')
            except Exception as exc:
                warnings.append(f'Ảnh/trang {i+1}: đọc/OCR lỗi ({type(exc).__name__}).')
    return pages,warnings,count


def _docx_text(data):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    try:
        with ZipFile(BytesIO(data)) as z:
            entries=z.infolist()
            if len(entries)>2000 or sum(e.file_size for e in entries)>MAX_DOCX_UNCOMPRESSED:
                raise ValueError('DOCX vượt giới hạn dung lượng giải nén.')
            if 'word/document.xml' not in z.namelist():
                raise ValueError('File không phải DOCX hợp lệ.')
            has_media=any(e.filename.startswith('word/media/') for e in entries)
            has_extra=any(e.filename.startswith(('word/header','word/footer','word/footnotes','word/endnotes')) for e in entries)
    except BadZipFile as exc:
        raise ValueError('DOCX không hợp lệ.') from exc
    doc=Document(BytesIO(data))
    blocks=[]
    def visit(parent, owner):
        for child in parent:
            if child.tag==qn('w:p'):
                text=Paragraph(child,owner).text.strip()
                if text: blocks.append(text)
            elif child.tag==qn('w:tbl'):
                table=Table(child,owner)
                for row in table.rows:
                    seen=set(); values=[]
                    for cell in row.cells:
                        if cell._tc in seen: continue
                        seen.add(cell._tc)
                        values.append(cell.text.strip().replace('\n',' / '))
                    if any(values): blocks.append(' | '.join(values))
                # Nested table contents are not flattened into the outer row.
                if child.xpath('.//w:tbl'):
                    warnings.append('DOCX có bảng lồng; chưa trích xuất nội dung bảng lồng.')
    warnings=[]
    if has_media: warnings.append('DOCX có ảnh nhúng; ảnh chưa được OCR.')
    if has_extra: warnings.append('DOCX có header/footer hoặc chú thích; chỉ trích xuất thân tài liệu.')
    visit(doc.element.body,doc)
    return '\n'.join(blocks),warnings


def _txt_text(data):
    try:
        text=data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    except UnicodeError as exc:
        raise ValueError('TXT phải dùng UTF-8 hoặc UTF-16 có BOM.') from exc
    if any(ord(c)<32 and c not in '\n\r\t' for c in text):
        raise ValueError('TXT chứa dữ liệu nhị phân hoặc ký tự điều khiển không hợp lệ.')
    return text.strip()


def read_document(name,data,language='vie+eng',max_pages=MAX_PAGES,ocr=None,image_ocr=None):
    """Return uniform text, units, warnings, count and content fingerprint."""
    ext=_validate(name,data)
    if ext=='pdf':
        pages,warnings,count=extract_pdf_pages(data,ocr,language,max_pages)
    elif ext in IMAGE_FORMATS:
        pages,warnings,count=_image_pages(data,ext,language,max_pages,image_ocr)
    else:
        _count_limit(1,max_pages)
        text,warnings=_docx_text(data) if ext=='docx' else (_txt_text(data),[])
        count=1
        pages=[{'page':None,'text':text,'extraction_method':f'native_{ext}','location':'Thân DOCX' if ext=='docx' else 'Văn bản TXT'}] if text.strip() else []
        if not pages: warnings.append('Không có văn bản đọc được.')
    text='\n\n'.join(p['text'] for p in pages)
    if len(text)>MAX_TEXT_CHARS:
        raise ValueError('Văn bản vượt giới hạn 2 triệu ký tự; chia nhỏ tài liệu.')
    methods={p['extraction_method'] for p in pages}
    present={p['page'] or 1 for p in pages}
    return {'name':name,'document_id':sha256(data).hexdigest(),'format':ext,'pages':pages,'text':text,
            'page_count':count,'count_kind':'logical' if ext in {'docx','txt'} else 'physical',
            'extraction_method':'hybrid' if len(methods)>1 else next(iter(methods),'none'),
            'empty_pages':[i for i in range(1,count+1) if i not in present],'warnings':warnings}


def extract_documents(files,on_progress=None,ocr=None,language='vie+eng'):
    files=list(files)
    if not 1<=len(files)<=MAX_FILES or sum(len(data) for _,data in files)>MAX_TOTAL_BYTES:
        raise ValueError('Vượt giới hạn số file hoặc tổng dung lượng.')
    docs,reports,seen=[],[],set()
    remaining=MAX_TOTAL_PAGES
    for i,(name,data) in enumerate(files,1):
        digest=sha256(data).hexdigest()
        report={'name':name,'document_id':digest,'status':'failed','warnings':[],'pages':0,'count_kind':'physical'}
        try:
            if digest in seen:
                report['status']='duplicate'
            else:
                seen.add(digest)
                result=read_document(name,data,language,max_pages=remaining,ocr=ocr)
                remaining-=result['page_count']
                report.update(pages=result['page_count'],count_kind=result['count_kind'],warnings=result['warnings'],
                              status='partial' if result['warnings'] and result['text'] else 'indexed' if result['text'] else 'failed')
                if result['text']: docs.append(result)
        except Exception as exc:
            report['warnings'].append(str(exc) if type(exc) is ValueError else f'Không đọc được tài liệu ({type(exc).__name__}).')
        reports.append(report)
        if on_progress: on_progress(i,len(files))
    return docs,reports


def preview_document(name,data,limit=3):
    """Preview is deliberately independent of full-text extraction. No OCR."""
    ext=_validate(name,data)
    limit=max(1,min(int(limit),3))
    images=[]
    if ext=='pdf':
        import fitz
        with fitz.open(stream=data,filetype='pdf') as pdf:
            if pdf.needs_pass: raise ValueError('PDF có mật khẩu; cần mở khóa trước.')
            _count_limit(len(pdf))
            for i in range(min(len(pdf),limit)):
                images.append(_pdf_image(pdf[i],dpi=100,max_pixels=2_000_000))
    elif ext in IMAGE_FORMATS:
        with _open_image(data,ext) as image:
            count=getattr(image,'n_frames',1)
            _count_limit(count)
            if count>1 and ext not in {'tif','tiff'}: raise ValueError('Ảnh động không được hỗ trợ.')
            for i in range(min(count,limit)):
                image.seek(i)
                rgb=_rgb(image); rgb.thumbnail((1000,1200)); images.append(rgb)
    return images
