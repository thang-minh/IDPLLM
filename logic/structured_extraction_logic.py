"""Conservative, local, schema-based extraction from existing OCR text.
No API calls. Missing and ambiguous fields remain null. Human edits are separate.
"""
import re
import unicodedata
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
import json

VERSION = 'rules-v2'
# field: (display name, format, required, aliases)
SCHEMAS = {
    'Hoa_don_GTGT': {
        'so_hoa_don': ('Số hóa đơn', 'text', True, ['Số hóa đơn', 'Invoice No', 'Số phát hành', 'Số']),
        'ngay_lap': ('Ngày lập', 'date', True, ['Ngày lập', 'Ngày hóa đơn', 'Ngày phát hành', 'Ngày']),
        'ten_ben_ban': ('Bên bán', 'text', True, ['Tên bên bán', 'Đơn vị bán', 'Người bán', 'Bên bán', 'Nhà cung cấp', 'Tên nhà bán']),
        'mst_ben_ban': ('MST bên bán', 'tax', False, ['MST bên bán', 'Mã số thuế bên bán', 'Định danh nhà bán']),
        'ten_ben_mua': ('Bên mua', 'text', False, ['Tên bên mua', 'Đơn vị mua', 'Người mua', 'Bên mua', 'Khách hàng', 'Customer']),
        'mst_ben_mua': ('MST bên mua', 'tax', False, ['MST bên mua', 'Mã số thuế bên mua']),
        'tien_truoc_thue': ('Tiền trước thuế', 'amount', False, ['Cộng tiền hàng', 'Tổng tiền hàng', 'Tiền trước thuế', 'Tổng tiền trước thuế', 'Giá trị trước thuế', 'Tổng giá trị tính thuế']),
        'tien_thue_gtgt': ('Tiền thuế GTGT', 'amount', False, ['Tiền thuế GTGT', 'Tiền thuế', 'Số tiền thuế GTGT', 'Thuế GTGT', 'Thuế phát sinh']),
        'tong_thanh_toan': ('Tổng thanh toán', 'amount', True, ['Tổng thanh toán', 'Tổng cộng tiền thanh toán', 'Tổng tiền thanh toán', 'Tổng số tiền thanh toán', 'Số phải trả sau thuế', 'Tổng đã bao gồm VAT', 'Giá trị thanh toán', 'Giá phải thanh toán']),
    },
    'Hop_dong_lao_dong': {
        'so_hop_dong': ('Số hợp đồng', 'text', False, ['Số hợp đồng', 'Số HĐLĐ', 'Số']),
        'ngay_ky': ('Ngày ký', 'date', False, ['Ngày ký', 'Ngày ký hợp đồng']),
        'nguoi_su_dung_lao_dong': ('Người sử dụng lao động', 'text', True, ['Người sử dụng lao động', 'Bên sử dụng lao động', 'Tên công ty', 'Đơn vị sử dụng lao động']),
        'nguoi_lao_dong': ('Người lao động', 'text', True, ['Họ tên người lao động', 'Người lao động', 'Bên lao động']),
        'chuc_vu': ('Chức vụ', 'text', False, ['Chức vụ', 'Vị trí công việc', 'Vị trí', 'Công việc']),
        'muc_luong': ('Mức lương (nguyên văn)', 'text', False, ['Mức lương', 'Tiền lương', 'Lương cơ bản']),
        'thoi_han': ('Thời hạn hợp đồng', 'text', False, ['Thời hạn hợp đồng', 'Thời hạn', 'Loại hợp đồng']),
        'ngay_bat_dau': ('Ngày bắt đầu', 'date', False, ['Ngày bắt đầu', 'Ngày có hiệu lực', 'Hiệu lực từ']),
    },
    'Bien_ban_hop': {
        'ngay_hop': ('Ngày họp', 'date', True, ['Ngày họp', 'Ngày tổ chức', 'Ngày']),
        'thoi_gian': ('Thời gian', 'text', False, ['Thời gian', 'Giờ họp']),
        'dia_diem': ('Địa điểm', 'text', False, ['Địa điểm', 'Nơi họp', 'Địa điểm họp']),
        'chu_tri': ('Chủ trì', 'text', False, ['Chủ trì', 'Chủ tọa', 'Người chủ trì']),
        'thu_ky': ('Thư ký', 'text', False, ['Thư ký', 'Người ghi biên bản']),
        'thanh_vien': ('Thành viên', 'section', False, ['Thành phần tham dự', 'Thành phần', 'Thành viên', 'Người tham gia', 'Danh sách tham dự']),
        'noi_dung': ('Nội dung', 'section', True, ['Nội dung cuộc họp', 'Nội dung', 'Nội dung họp', 'Nội dung trình bày']),
        'ket_luan': ('Kết luận', 'section', False, ['Kết luận', 'Kết luận cuộc họp', 'Quyết định', 'Kết quả cuộc họp']),
    },
    'cv': {
        'ho_ten': ('Họ tên', 'text', True, ['Họ và tên', 'Họ tên', 'Full name', 'Tên ứng viên']),
        'email': ('Email', 'email', False, ['Email', 'E-mail', 'Địa chỉ email']),
        'so_dien_thoai': ('Điện thoại', 'phone', False, ['Số điện thoại', 'Điện thoại', 'SĐT', 'Phone', 'Mobile']),
        'vi_tri': ('Vị trí ứng tuyển', 'text', False, ['Vị trí ứng tuyển', 'Ứng tuyển', 'Vị trí mong muốn', 'Vai trò mong muốn']),
        'ky_nang': ('Kỹ năng', 'section', False, ['Kỹ năng', 'Kỹ năng chuyên môn', 'Công cụ và kỹ năng', 'Skills']),
        'hoc_van': ('Học vấn', 'section', False, ['Học vấn', 'Trình độ học vấn', 'Đào tạo', 'Education']),
        'kinh_nghiem': ('Kinh nghiệm', 'section', False, ['Kinh nghiệm', 'Kinh nghiệm làm việc', 'Kinh nghiệm liên quan', 'Experience']),
    },
    'khac': {
        'tieu_de': ('Tiêu đề', 'text', True, ['Tiêu đề', 'Tên văn bản', 'Tên tài liệu', 'Chủ đề']),
        'so_van_ban': ('Số văn bản', 'text', False, ['Số văn bản', 'Số hiệu', 'Số']),
        'ngay_ban_hanh': ('Ngày ban hành', 'date', False, ['Ngày ban hành', 'Ngày lập', 'Ngày']),
        'don_vi_ban_hanh': ('Đơn vị ban hành', 'text', False, ['Đơn vị ban hành', 'Cơ quan ban hành', 'Đơn vị phát hành']),
        'noi_dung': ('Nội dung ghi rõ', 'section', False, ['Nội dung chính', 'Nội dung', 'Tóm tắt', 'Trích yếu']),
    },
}
# Extraction subtype, not a new PhoBERT label.
SCHEMAS['Hoa_don_ban_hang'] = {
    'so_hoa_don': ('Số hóa đơn', 'text', False, ['Số hóa đơn', 'Số', 'SO', 'Receipt No']),
    'ngay_lap': ('Ngày lập', 'date', False, ['Ngày lập', 'Ngày', 'Ngay', 'Date']),
    'ten_ben_ban': ('Tên cửa hàng / bên bán', 'text', True, ['Tên cửa hàng', 'Bên bán', 'Đơn vị bán', 'Người bán']),
    'dia_chi_ben_ban': ('Địa chỉ bên bán', 'text', False, ['Địa chỉ bên bán', 'Địa chỉ', 'Dia chi', 'Address']),
    'so_dien_thoai_ben_ban': ('Điện thoại bên bán', 'phone', False, ['Điện thoại', 'SĐT', 'SDT', 'Phone', 'Tel']),
    'ten_ben_mua': ('Khách hàng', 'text', False, ['Khách hàng', 'Người mua', 'Tên bên mua']),
    'tong_thanh_toan': ('Tổng thanh toán', 'amount', True, ['Tổng thanh toán', 'Tổng cộng', 'Tổng tiền', 'Tong cong', 'Tong tien', 'Total']),
}
RECEIPT_LABEL = 'Hoa_don_ban_hang'
SCHEMA_NAMES = {'Hoa_don_GTGT':'Hóa đơn GTGT', 'Hop_dong_lao_dong':'Hợp đồng lao động', 'Bien_ban_hop':'Biên bản họp', 'cv':'CV', 'khac':'Khác', RECEIPT_LABEL:'Hóa đơn bán hàng'}
SHEET_NAMES = {'Hoa_don_GTGT':'Hoa don', 'Hop_dong_lao_dong':'Hop dong', 'Bien_ban_hop':'Bien ban', 'cv':'CV', 'khac':'Khac', RECEIPT_LABEL:'Hoa don ban hang'}
MAX_TEXT = 2_000_000
MAX_FIELD = 4000
EMAIL = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,63}')


def now():
    return datetime.now(timezone.utc).isoformat()


def normalize(value, kind):
    """Return canonical strings (including amounts for lossless JSON), or None."""
    s = unicodedata.normalize('NFC', str(value if value is not None else '')).strip()
    if not s:
        return None
    if len(s) > MAX_FIELD:
        raise ValueError('Giá trị vượt giới hạn ký tự')
    if kind == 'date':
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y'):
            # Require four-digit year, not implicit current year.
            try:
                return datetime.strptime(s, fmt).date().isoformat()
            except ValueError:
                pass
        m = re.fullmatch(r'(?:ngày\s+)?(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})', s, re.I)
        if m:
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        raise ValueError('Ngày không hợp lệ hoặc không rõ định dạng')
    if kind == 'amount':
        # MVP: non-negative whole amounts only; do not guess decimals/currency.
        s = re.sub(r'\s*(?:VND|VNĐ|đồng|₫|đ)\s*$', '', s, flags=re.I).strip()
        if re.fullmatch(r'\d{1,15}', s, re.ASCII):
            return str(int(s))
        if re.fullmatch(r'\d{1,3}([., ])\d{3}(?:\1\d{3})*', s, re.ASCII):
            digits = re.sub(r'[., ]', '', s)
            if len(digits) <= 15:
                return str(int(digits))
        raise ValueError('Chỉ hỗ trợ số tiền nguyên; kiểm tra dấu phân cách và đơn vị')
    if kind == 'tax':
        if not re.fullmatch(r'\d{10}(?:-\d{3})?', s, re.ASCII):
            raise ValueError('MST phải có 10 chữ số hoặc 10-3 chữ số')
    if kind == 'email' and not EMAIL.fullmatch(s):
        raise ValueError('Email không hợp lệ')
    if kind == 'phone':
        s = re.sub(r'[ .()\-]', '', s)
        if not re.fullmatch(r'(?:0\d{9}|\+84\d{9})', s, re.ASCII):
            raise ValueError('Chỉ hỗ trợ số điện thoại Việt Nam 10 chữ số hoặc +84')
    return s


def effective_label(row):
    if row.get('status') not in {'classified', 'reviewed'}:
        return None
    label = row.get('confirmed_label') or row.get('predicted_label')
    if row.get('status') == 'reviewed' and not row.get('confirmed_label'):
        return None
    return label if label in SCHEMAS and label != RECEIPT_LABEL and str(row.get('text') or '').strip() else None


def _fold(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.casefold().replace('đ','d')) if unicodedata.category(c) != 'Mn')


def extraction_schema(row):
    label = effective_label(row)
    # Only refine the generic class; never override confirmed GTGT or other labels.
    if label == 'khac':
        lines = [_fold(x.strip()) for x in row['text'].splitlines() if x.strip()][:15]
        if any(re.fullmatch(r'(?:hoa [db]on ban hang|phieu thanh toan|sales receipt|receipt)', x) for x in lines):
            return RECEIPT_LABEL
    return label


def source_signature(row):
    label = effective_label(row)
    if not label:
        raise ValueError('Cần phân loại và xác minh nhãn nếu được yêu cầu')
    return sha256((VERSION + '\0' + label + '\0' + extraction_schema(row) + '\0' + row['text']).encode('utf-8')).hexdigest()


def _match_lines(text, schema):
    # Match only explicit field names at start of line. No guess from nearby names.
    aliases = {a.casefold(): k for k, spec in schema.items() for a in spec[3]}
    pattern = '|'.join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
    rx = re.compile(r'^\s*(?:\d+[.)]\s+)?(' + pattern + r')\s*(?:(?:[:;|=]|\s[-–—]\s)\s*(.*))?\s*$', re.I)
    lines = text.splitlines()
    result = {k: [] for k in schema}
    for i, line in enumerate(lines):
        m = rx.fullmatch(line)
        if not m:
            continue
        key = aliases[m[1].casefold()]
        raw = (m[2] or '').strip()
        evidence = line
        # For an explicit section heading, include adjacent bullet/paragraph lines
        # until a blank, recognized next field or another probable heading.
        if not raw and schema[key][1] == 'section':
            following = []
            for nextline in lines[i+1:i+9]:
                if not nextline.strip() or rx.fullmatch(nextline) or re.match(r'^\s*[^:]{1,45}:', nextline) or (nextline.isupper() and len(nextline.strip()) < 70):
                    break
                following.append(nextline.strip())
            raw = '\n'.join(following)
            evidence += '\n' + raw
        if raw:
            result[key].append((raw, evidence))
    return result


def extract_record(row):
    label = extraction_schema(row)
    signature = source_signature(row)
    schema = SCHEMAS[label]
    text = unicodedata.normalize('NFC', row['text'])
    if len(text) > MAX_TEXT:
        raise ValueError('Văn bản quá dài cho bộ trích xuất MVP')
    candidates = _match_lines(text, schema)
    fields = {}
    for key, spec in schema.items():
        vals = []
        invalid = False
        evidence = []
        for raw, source in candidates[key]:
            evidence.append(source[:MAX_FIELD])
            try:
                value = normalize(raw, spec[1])
                if value is not None and value not in vals:
                    vals.append(value)
            except (ValueError, OverflowError):
                invalid = True
        status = 'ambiguous' if len(vals) > 1 else 'invalid' if invalid else 'found' if vals else 'missing'
        fields[key] = {'value': vals[0] if status == 'found' else None,
                       'status': status, 'evidence': evidence[:10]}
    # Receipt header may omit explicit seller/phone prefixes. Conservative
    # contextual heuristics, always marked as needing source comparison.
    if label == RECEIPT_LABEL:
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        heading = next((i for i,x in enumerate(lines[:15]) if re.fullmatch(r'(?:hoa [db]on ban hang|phieu thanh toan|sales receipt|receipt)', _fold(x))), None)
        if heading is not None:
            header = lines[:heading]
            def propose(key, raw):
                if fields[key]['status'] != 'missing':
                    return
                try:
                    value = normalize(raw, schema[key][1])
                except ValueError:
                    return
                if value:
                    fields[key] = {'value':value, 'status':'found', 'evidence':[raw], 'method':'header-heuristic', 'needs_review':True}
            if header and re.search(r'[A-Za-zÀ-ỹ]', header[0]) and not re.search(r'[:@]|\d{5,}', header[0]):
                propose('ten_ben_ban', header[0])
            phones = [x for x in header[1:] if re.fullmatch(r'(?:0|\+84)[\d .()-]{8,15}', x)]
            if len(phones) == 1:
                propose('so_dien_thoai_ben_ban', phones[0])
            addresses = [x for x in header[1:] if re.match(r'^\d{1,5}\s+[^:]+', x) and re.search(r'[A-Za-zÀ-ỹ]', x)]
            if len(addresses) == 1:
                propose('dia_chi_ben_ban', addresses[0])
    original = {k: field['value'] for k, field in fields.items()}
    return dict(document_id=row['id'], filename=row['filename'], document_type=label,
                source_signature=signature, classification_label=effective_label(row), schema_inferred=(label != effective_label(row)), method=VERSION, original=original, fields=fields,
                validated_data=None, draft_data=None, validation_status='pending',
                validated_by=None, validated_at=None, created_at=now(),
                empty_pages=list(row.get('empty_pages') or []),
                label_verified=bool(row.get('confirmed_label')))


def sync_records(records, rows):
    """Discard records when OCR/label changes; update metadata if label is confirmed."""
    by_id = {r['id']: r for r in rows if effective_label(r)}
    for rid in list(records):
        row = by_id.get(rid)
        if row is None or records[rid]['source_signature'] != source_signature(row):
            del records[rid]
        else:
            records[rid]['label_verified'] = bool(row.get('confirmed_label'))
            records[rid]['empty_pages'] = list(row.get('empty_pages') or [])
    return records


def check_values(label, values, require_complete=False):
    schema = SCHEMAS[label]
    if set(values) != set(schema):
        raise ValueError('Dữ liệu không khớp schema')
    cleaned, errors = {}, {}
    for key, (title, kind, required, _) in schema.items():
        try:
            cleaned[key] = normalize(values[key], kind)
            if require_complete and required and cleaned[key] is None:
                errors[key] = f'{title}: bắt buộc khi xác nhận.'
        except (ValueError, OverflowError) as e:
            errors[key] = f'{title}: {e}'
    if label == 'Hoa_don_GTGT' and all(cleaned.get(k) is not None for k in ('tien_truoc_thue','tien_thue_gtgt','tong_thanh_toan')):
        if int(cleaned['tien_truoc_thue']) + int(cleaned['tien_thue_gtgt']) != int(cleaned['tong_thanh_toan']):
            errors['tong_thanh_toan'] = 'Tiền trước thuế + tiền thuế không bằng tổng thanh toán; kiểm tra các khoản điều chỉnh.'
    return cleaned, errors


def save_review(record, values, reviewer_id, approve=False):
    if not reviewer_id:
        raise ValueError('Cần đăng nhập')
    # Draft retains raw input (including invalid data) so user can fix it.
    cleaned, errors = check_values(record['document_type'], values, require_complete=approve)
    if approve and errors:
        return errors
    record['draft_data'] = {k: str(v if v is not None else '') for k,v in values.items()}
    record.update(validation_status='validated' if approve else 'draft',
                  validated_data=cleaned if approve else None,
                  validated_by=reviewer_id if approve else None,
                  validated_at=now() if approve else None)
    return errors


def export_json(records):
    return json.dumps(list(records), ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')


def export_structured_excel(records):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    records = list(records)
    if not records:
        raise ValueError('Chưa có kết quả trích xuất')
    wb = Workbook()
    wb.remove(wb.active)
    for label, schema in SCHEMAS.items():
        matching = [r for r in records if r['document_type'] == label]
        if not matching:
            continue
        ws = wb.create_sheet(SHEET_NAMES[label])
        ws.append(['Tên file', 'ID tài liệu', 'Trạng thái dữ liệu', 'Nhãn đã xác minh', *[spec[0] for spec in schema.values()]])
        for rec in matching:
            values = rec['validated_data'] if rec['validation_status'] == 'validated' else rec['original']
            cells = [rec['filename'], rec['document_id'], rec['validation_status'], 'Có' if rec['label_verified'] else 'Chưa', *[int(values[k]) if schema[k][1] == 'amount' and values.get(k) is not None else values.get(k) for k in schema]]
            ws.append([ILLEGAL_CHARACTERS_RE.sub('', v) if isinstance(v, str) else v for v in cells])
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = 's'  # prevent spreadsheet formula injection; preserve leading zeros
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='2563EB')
        ws.freeze_panes = 'E2'
        ws.auto_filter.ref = ws.dimensions
        for i in range(1, ws.max_column+1):
            ws.column_dimensions[get_column_letter(i)].width = 33 if i <= 4 else 27
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
