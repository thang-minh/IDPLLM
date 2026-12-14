"""Local batch processing. No LLM API and no global UI state."""
from hashlib import sha256
from io import BytesIO
from math import isfinite
from time import perf_counter
from uuid import uuid4
from datetime import datetime, timezone

LABELS = {"Bien_ban_hop": "Biên bản họp", "Hoa_don_GTGT": "Hóa đơn GTGT",
          "Hop_dong_lao_dong": "Hợp đồng lao động", "cv": "CV", "khac": "Khác"}
REVIEW_THRESHOLD = 0.70
HIGH_THRESHOLD = 0.90
MAX_FILES = 20
MAX_FILE_BYTES = 20 * 1024**2
MAX_TOTAL_BYTES = 100 * 1024**2
MAX_PAGES = 50
MAX_IMAGE_PIXELS = 20_000_000


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def extract_document(filename, data, language="vie+eng"):
    """Legacy tuple API, retained for other callers."""
    from .document_extraction_logic import read_document
    result = read_document(filename, data, language)
    return result['text'], result['extraction_method'], result['page_count'], result['empty_pages']


def prepare_inputs(files):
    """files: iterable of (filename, bytes). Validate before inference."""
    files = list(files)
    if not 1 <= len(files) <= MAX_FILES:
        raise ValueError(f"Chọn từ 1 đến {MAX_FILES} file mỗi đợt.")
    if sum(len(data) for _, data in files) > MAX_TOTAL_BYTES:
        raise ValueError("Tổng dung lượng vượt 100 MB.")
    if any(len(data) > MAX_FILE_BYTES for _, data in files):
        raise ValueError("Có file vượt 20 MB.")
    return files


def validate_prediction(result):
    if not isinstance(result, dict) or result.get("error"):
        raise ValueError("PhoBERT không trả về kết quả hợp lệ; kiểm tra model và log máy chủ.")
    p = result.get("probabilities")
    label = result.get("label")
    if not isinstance(p, dict) or set(p) != set(LABELS) or label not in LABELS:
        raise ValueError("Nhãn model không khớp 5 nhãn PhoBERT V3.")
    p = {k: float(v) for k, v in p.items()}
    c = float(result["confidence"])
    if not all(isfinite(v) and 0 <= v <= 1 for v in [c, *p.values()]):
        raise ValueError("Xác suất không hợp lệ.")
    if abs(sum(p.values()) - 1) > 0.01 or abs(c - p[label]) > 0.001 or c < max(p.values()) - 0.001:
        raise ValueError("Xác suất không nhất quán.")
    return label, c, p


def run_batch(files, on_progress=None, classifier=None, extractor=None, language="vie+eng"):
    files = prepare_inputs(files)
    if classifier is None:
        from logic.document_classifier_logic import classify_document_phobert
        classifier = classify_document_phobert
    from .document_extraction_logic import read_document
    rows, seen = [], set()
    for i, (name, data) in enumerate(files, 1):
        started = perf_counter()
        digest = sha256(data).hexdigest()
        row = dict(id=uuid4().hex, filename=name, file_hash=digest, file_size=len(data),
                   status="failed", predicted_label=None, confirmed_label=None, confidence=None,
                   probabilities={}, text="", extraction_method=None, page_count=None,
                   empty_pages=[], extraction_warnings=[], count_kind="physical", error=None, reviews=[], created_at=utc_now())
        if digest in seen:
            row.update(status="duplicate", error="Trùng nội dung trong đợt xử lý.")
        else:
            seen.add(digest)
            try:
                if extractor is None:
                    result = read_document(name, data, language)
                    text, method, pages, empty = (result['text'], result['extraction_method'], result['page_count'], result['empty_pages'])
                    row.update(extraction_warnings=result['warnings'], count_kind=result['count_kind'])
                else:
                    text, method, pages, empty = extractor(name, data, language)
                row.update(text=text, extraction_method=method, page_count=pages, empty_pages=empty)
                if not text.strip():
                    raise ValueError("Không trích xuất được văn bản.")
                label, confidence, probabilities = validate_prediction(classifier(text))
                row.update(predicted_label=label, confidence=confidence, probabilities=probabilities,
                           status="pending_review" if confidence < REVIEW_THRESHOLD or empty or row["extraction_warnings"] else "classified")
            except Exception as exc:
                # No source text or credentials in the UI; known validation errors are safe.
                if type(exc) is ValueError and str(exc) in {"Không trích xuất được văn bản.", "PDF có mật khẩu; cần mở khóa trước.", "Nhãn model không khớp 5 nhãn PhoBERT V3.", "PhoBERT không trả về kết quả hợp lệ; kiểm tra model và log máy chủ.", "Xác suất không hợp lệ.", "Xác suất không nhất quán.", "Định dạng file không được hỗ trợ.", "Định dạng ảnh không hợp lệ.", "Ảnh vượt giới hạn 25 megapixel.", f"PDF phải có từ 1 đến {MAX_PAGES} trang."}:
                    row["error"] = str(exc)
                else:
                    row["error"] = f"Không thể xử lý file ({type(exc).__name__}); kiểm tra file, Tesseract và model."
        row["processing_time_ms"] = round((perf_counter() - started) * 1000)
        rows.append(row)
        if on_progress:
            on_progress(i, len(files), row)
    return rows


def confirm_label(row, label, reviewer_id):
    if row["status"] not in {"classified", "pending_review", "reviewed"} or label not in row["probabilities"]:
        raise ValueError("Không thể xác minh kết quả này.")
    if row["confirmed_label"] == label:
        return False
    row["reviews"].append({"id": uuid4().hex, "reviewer_id": reviewer_id,
                           "confirmed_label": label, "is_corrected": label != row["predicted_label"],
                           "created_at": utc_now()})
    row.update(confirmed_label=label, status="reviewed")
    return True


STATUS = {"classified": "Đã phân loại (chưa xác minh)", "pending_review": "Chờ xác minh",
          "reviewed": "Đã xác minh", "failed": "Thất bại", "duplicate": "Trùng lặp"}


def summary_rows(rows):
    return [{"Tài liệu": r["filename"], "Nhãn AI": LABELS.get(r["predicted_label"], ""),
             "Nhãn xác nhận": LABELS.get(r["confirmed_label"], ""),
             "Xác suất (%)": round(r["confidence"] * 100, 2) if r["confidence"] is not None else None,
             "Trạng thái": STATUS[r["status"]], "Phương pháp": r["extraction_method"],
             "Số trang/đơn vị": r["page_count"], "Trang không đọc được": ", ".join(map(str, r["empty_pages"])),
             "Thời gian (ms)": r["processing_time_ms"], "Lỗi": r["error"], "SHA-256": r["file_hash"], "Cảnh báo đọc file": "; ".join(r.get("extraction_warnings", [])), "Kiểu đếm": r.get("count_kind", "physical")} for r in rows]


def export_excel(rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    records = summary_rows(rows)
    if not records:
        raise ValueError("Chưa có dữ liệu để xuất.")
    wb = Workbook()
    ws = wb.active
    ws.title = "Batch Results"
    ws.append(list(records[0]))
    for record in records:
        ws.append(list(record.values()))
        # File names are user-provided; prevent formula execution in Excel.
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, width in enumerate([35, 25, 25, 17, 32, 18, 18, 26, 17, 55, 66, 65, 18], 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
