# logic/redaction_logic.py
"""
Mô-đun Phát hiện & Che Thông tin Nhạy cảm Có Lựa chọn trên PDF (Nhiệm vụ 8):
- Nhận diện bằng biểu thức chính quy (Regex) và quy tắc ngữ cảnh (không phải mô hình NER huấn luyện):
  Email, SĐT Việt Nam, CCCD/CMND, Mã số thuế, Số tài khoản, Ngày sinh, Họ và tên, Địa chỉ.
- Hỗ trợ cả PDF có text layer (PyMuPDF) và PDF quét/scan (Tesseract OCR ánh xạ tọa độ từ).
- Trả về từng vị trí xuất hiện riêng lẻ (id, page, type, label, value, bbox, rects, confidence, source).
- Hỗ trợ xem trước không làm thay đổi tệp gốc (phân biệt vị trí chọn vs bỏ chọn).
- Che thực sự lớp text và pixel ảnh bên dưới bằng PyMuPDF (`PDF_REDACT_IMAGE_PIXELS`) + kiểm tra hậu kiểm.
"""

import io
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import fitz  # PyMuPDF
from PIL import Image, ImageDraw


# =========================================================
# 1. ĐỊNH NGHĨA CÁC LOẠI THÔNG TIN NHẠY CẢM (REGEX / HEURISTIC)
# =========================================================

_NON_PERSON_UPPER_WORDS = {
    "CÔNG TY", "TRÁCH NHIỆM", "HỮU HẠN", "CỔ PHẦN", "TẬP ĐOÀN", "CHI NHÁNH",
    "VIỆT NAM", "CỘNG HÒA", "HỢP ĐỒNG", "LAO ĐỘNG", "BIÊN BẢN", "HÓA ĐƠN",
    "NGÂN HÀNG", "THÀNH PHỐ", "QUẬN", "PHƯỜNG", "ĐỊA CHỈ", "TÀI KHOẢN",
}

PII_PATTERNS: Dict[str, Dict[str, Any]] = {
    "id_card": {
        "label": "CCCD / CMND",
        "method": "regex",
        "confidence": 0.94,
        "group": 0,
        "pattern": r"\b(?:\d{9}|\d{12})\b",
    },
    "phone": {
        "label": "Số điện thoại",
        "method": "regex",
        "confidence": 0.95,
        "group": 0,
        "pattern": r"(?<!\d)(?:\+84|0)(?:3|5|7|8|9)(?:[\s.\-]?\d){8}(?!\d)",
    },
    "email": {
        "label": "Email",
        "method": "regex",
        "confidence": 0.98,
        "group": 0,
        "pattern": r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
    },
    "tax_code": {
        "label": "Mã số thuế",
        "method": "regex",
        "confidence": 0.84,
        "group": 0,
        "pattern": r"\b\d{10}(?:-\d{3})?\b",
    },
    "bank_account": {
        "label": "Số tài khoản ngân hàng",
        "method": "regex",
        "confidence": 0.78,
        "group": 0,
        "pattern": r"\b\d{8,16}\b",
    },
    "date_of_birth": {
        "label": "Ngày sinh / Ngày tháng",
        "method": "regex",
        "confidence": 0.90,
        "group": 0,
        "pattern": r"\b(?:0?[1-9]|[12]\d|3[01])[/\-](?:0?[1-9]|1[0-2])[/\-](?:19|20)\d{2}\b",
    },
    "full_name": {
        "label": "Họ và tên (Gợi ý theo ngữ cảnh)",
        "method": "heuristic_regex",
        "confidence": 0.74,
        "group": 1,
        "flags": 0,
        # Yêu cầu ranh giới từ + tiền tố ngữ cảnh (không phân biệt hoa/thường chỉ ở phần tiền tố)
        # và tên riêng viết hoa từng chữ trên cùng 1 dòng ([ \t]+, tránh dính sang dòng kế)
        "pattern": (
            r"\b(?i:H[oọ][ \t]+(?:v[aà][ \t]+)?t[eê]n|Ng[uư][oờ]i[ \t]+(?:[đd][aạ]i[ \t]+di[eệ]n|n[oộ]p|k[yý]|khai|nh[aậ]n|g[uử]i|li[eê]n[ \t]+h[eệ])|"
            r"B[eê]n[ \t]+[AB]|[UƯỨ][n]g[ \t]+vi[eê]n|Kh[aá]ch[ \t]+h[aà]ng|Nh[aâ]n[ \t]+vi[eê]n|Full[ \t]+name|[ÔO]ng|B[aà])[ \t]*[:\-][ \t]*"
            r"([A-ZÀ-Ỹ][a-zà-ỹA-ZÀ-Ỹ]+(?:[ \t]+[A-ZÀ-Ỹ][a-zà-ỹA-ZÀ-Ỹ]+){1,4})"
        ),
    },
    "address": {
        "label": "Địa chỉ (Gợi ý theo ngữ cảnh)",
        "method": "heuristic_regex",
        "confidence": 0.72,
        "group": 1,
        # Yêu cầu tiền tố nhãn địa chỉ rõ ràng (có dấu hoặc không dấu từ OCR)
        "pattern": (
            r"\b(?:[ĐD][iị]a[ \t]+ch[iỉ](?:[ \t]+(?:li[eê]n[ \t]+h[eệ]|th[uư][oờ]ng[ \t]+tr[uú]|t[aạ]m[ \t]+tr[uú]|c[oô]ng[ \t]+ty|nh[aà]))?|"
            r"N[oơ]i[ \t]+(?:th[uư][oờ]ng[ \t]+tr[uú]|[đd][aă]ng[ \t]+k[yý][ \t]+h[oộ][ \t]+kh[aẩ]u|c[uư][ \t]+tr[uú])|Ch[oỗ][ \t]+[oở][ \t]+hi[eệ]n[ \t]+nay|Tr[uụ][ \t]+s[oở]|Address)[ \t]*[:\-][ \t]*"
            r"([^\n;]{8,140})"
        ),
    },
}

DEFAULT_PII_ORDER: List[str] = [
    "id_card",
    "phone",
    "email",
    "address",
    "tax_code",
    "bank_account",
    "date_of_birth",
    "full_name",
]


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def mask_value(value: str) -> str:
    """Mask giá trị nhạy cảm trong report/nhật ký, không lưu toàn văn PII."""
    value = str(value or "")
    if len(value) <= 4:
        return "*" * len(value)
    return value[:2] + "*" * max(3, len(value) - 4) + value[-2:]


def get_selected_patterns(items_to_redact: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    return {
        key: PII_PATTERNS[key]
        for key in items_to_redact
        if key in PII_PATTERNS
    }


def _is_valid_heuristic_match(pii_type: str, clean_value: str) -> bool:
    """Kiểm tra điều kiện chặt chẽ hơn cho các trường dễ nhiễu (full_name, address, bank_account)."""
    if not clean_value or len(clean_value) < 3:
        return False
    if pii_type == "full_name":
        upper = clean_value.upper()
        for stop in _NON_PERSON_UPPER_WORDS:
            if stop in upper:
                return False
        words = clean_value.split()
        return 2 <= len(words) <= 6 and not any(ch.isdigit() for ch in clean_value)
    if pii_type == "address":
        # Địa chỉ cần có chữ số/dấu phẩy hoặc từ khóa hành chính (cả có dấu và không dấu)
        lower = clean_value.lower()
        has_geo_cue = any(
            kw in lower
            for kw in (
                "đường", "duong", "phố", "pho", "ngõ", "ngo", "số ", "so ",
                "phường", "phuong", "xã", "xa", "quận", "quan", "huyện", "huyen",
                "tỉnh", "tinh", "tp", "thành phố", "thanh pho", "street", "ward", "district", ","
            )
        )
        return len(clean_value) >= 10 and has_geo_cue
    if pii_type == "bank_account":
        # Tránh trùng hoàn toàn chuỗi 9 hoặc 12 số nếu đang giống CCCD thuần túy không có ngữ cảnh khác
        return 8 <= len(clean_value) <= 16
    return True


def _round_rect_key(rect: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    return (round(rect[0], 1), round(rect[1], 1), round(rect[2], 1), round(rect[3], 1))


def _find_rects_for_text(page: fitz.Page, value: str) -> List[List[float]]:
    """Tìm tọa độ từng vị trí xuất hiện trên trang PDF có lớp văn bản."""
    variants = list(
        dict.fromkeys(
            [
                value,
                normalize_spaces(value),
                value.replace(" ", ""),
                value.replace(".", ""),
                value.replace("-", ""),
            ]
        )
    )
    found: List[List[float]] = []
    seen = set()
    for variant in variants:
        if not variant:
            continue
        rects = page.search_for(variant)
        if rects:
            for r in rects:
                tup = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                rk = _round_rect_key(tup)
                if rk not in seen:
                    seen.add(rk)
                    found.append([tup[0], tup[1], tup[2], tup[3]])
            if found:
                return found

    # Fallback cho chuỗi dài có dấu phẩy bị ngắt dòng (ví dụ địa chỉ)
    if "," in value and len(value) >= 12:
        parts = [p.strip() for p in value.split(",") if len(p.strip()) >= 4]
        part_rects: List[List[float]] = []
        for p in parts:
            for r in page.search_for(p):
                tup = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                rk = _round_rect_key(tup)
                if rk not in seen:
                    seen.add(rk)
                    part_rects.append([tup[0], tup[1], tup[2], tup[3]])
        if part_rects:
            return part_rects
    return found


def _run_ocr_word_boxes(page: fitz.Page, lang: str = "vie+eng", dpi: int = 200) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    """
    Chuyển trang PDF scan thành ảnh bằng PyMuPDF và chạy Tesseract OCR lấy từng từ + tọa độ PDF points.
    Không phụ thuộc Poppler.
    """
    try:
        import pytesseract
    except ImportError:
        return "", [], "Chưa cài đặt thư viện pytesseract."

    try:
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        scale_x = float(page.rect.width) / max(1, pix.width)
        scale_y = float(page.rect.height) / max(1, pix.height)

        ocr_data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    except Exception as exc:
        return "", [], f"OCR không khả dụng trên trang {page.number + 1}: {exc}"

    parts: List[str] = []
    word_spans: List[Dict[str, Any]] = []
    cursor = 0
    n_items = len(ocr_data.get("text", []))
    prev_line_key = None

    for i in range(n_items):
        word = str(ocr_data["text"][i] or "").strip()
        if not word:
            continue
        line_key = (ocr_data["block_num"][i], ocr_data["par_num"][i], ocr_data["line_num"][i])
        sep = "\n" if (prev_line_key is not None and line_key != prev_line_key) else (" " if parts else "")
        if sep:
            parts.append(sep)
            cursor += len(sep)
        prev_line_key = line_key

        start = cursor
        parts.append(word)
        cursor += len(word)

        left = float(ocr_data["left"][i]) * scale_x
        top = float(ocr_data["top"][i]) * scale_y
        width = float(ocr_data["width"][i]) * scale_x
        height = float(ocr_data["height"][i]) * scale_y
        try:
            raw_conf = float(ocr_data["conf"][i])
        except (TypeError, ValueError):
            raw_conf = 70.0
        conf = max(0.0, min(1.0, raw_conf / 100.0)) if raw_conf >= 0 else 0.7

        word_spans.append(
            {
                "start": start,
                "end": cursor,
                "bbox": [left, top, left + width, top + height],
                "line_key": line_key,
                "conf": conf,
            }
        )

    return "".join(parts), word_spans, None


def _map_span_to_ocr_rects(word_spans: List[Dict[str, Any]], m_start: int, m_end: int) -> Tuple[List[List[float]], float]:
    """Ánh xạ khoảng ký tự match từ văn bản OCR về các bounding box theo dòng trên trang PDF."""
    matched_words = [w for w in word_spans if w["end"] > m_start and w["start"] < m_end]
    if not matched_words:
        return [], 0.7

    by_line: Dict[Any, List[List[float]]] = {}
    confs: List[float] = []
    for w in matched_words:
        by_line.setdefault(w["line_key"], []).append(w["bbox"])
        confs.append(float(w.get("conf") or 0.7))

    rects: List[List[float]] = []
    for boxes in by_line.values():
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[2] for b in boxes)
        y1 = max(b[3] for b in boxes)
        rects.append([x0, y0, x1, y1])

    avg_conf = round(sum(confs) / len(confs), 2) if confs else 0.7
    return rects, avg_conf


# =========================================================
# 2. PHÁT HIỆN PII THEO TỪNG VỊ TRÍ (TEXT LAYER + OCR)
# =========================================================

def detect_pii_in_pdf(
    input_path: str,
    items_to_redact: Sequence[str],
    *,
    enable_ocr_for_scanned: bool = True,
    ocr_lang: str = "vie+eng",
) -> Dict[str, Any]:
    """
    Quét PDF (cả trang text layer lẫn trang scan qua Tesseract OCR nếu bật)
    và trả về từng vị trí xuất hiện riêng lẻ kèm tọa độ, nguồn phát hiện và độ tin cậy.
    """
    selected_patterns = get_selected_patterns(items_to_redact)
    doc = fitz.open(input_path)

    findings: List[Dict[str, Any]] = []
    summary: Dict[str, int] = {key: 0 for key in selected_patterns.keys()}
    warnings: List[str] = []
    page_sources: Dict[str, str] = {}
    finding_idx = 0

    try:
        for page_index, page in enumerate(doc):
            page_no = page_index + 1
            raw_text = page.get_text("text") or ""
            word_spans: List[Dict[str, Any]] = []
            source = "text_layer"

            if len(raw_text.strip()) >= 20:
                scan_text = raw_text
                page_sources[str(page_no)] = "text_layer"
            elif enable_ocr_for_scanned:
                source = "ocr"
                scan_text, word_spans, ocr_err = _run_ocr_word_boxes(page, lang=ocr_lang)
                if ocr_err:
                    warnings.append(ocr_err)
                page_sources[str(page_no)] = "ocr" if scan_text.strip() else "empty_or_ocr_unavailable"
            else:
                scan_text = ""
                page_sources[str(page_no)] = "scanned_no_text"
                warnings.append(f"Trang {page_no} không có lớp văn bản gốc.")

            if not scan_text.strip():
                continue

            seen_on_page = set()
            for pii_type, config in selected_patterns.items():
                pattern = config["pattern"]
                grp_idx = int(config.get("group", 0))
                base_conf = float(config.get("confidence", 0.85))
                method = str(config.get("method", "regex"))
                regex_flags = int(config.get("flags", re.IGNORECASE))

                for match in re.finditer(pattern, scan_text, flags=regex_flags):
                    try:
                        val = match.group(grp_idx)
                        m_start, m_end = match.span(grp_idx)
                    except IndexError:
                        val = match.group(0)
                        m_start, m_end = match.span(0)

                    clean_value = normalize_spaces(val).strip(" ,.;")
                    if not _is_valid_heuristic_match(pii_type, clean_value):
                        continue

                    if source == "text_layer":
                        rect_list = _find_rects_for_text(page, clean_value)
                        if not rect_list:
                            # Nếu không định vị được rect thì vẫn ghi nhận 1 mục để người dùng kiểm tra
                            rect_groups = [[]]
                        else:
                            # Mỗi lần xuất hiện tại 1 tọa độ trên trang là 1 item riêng biệt (chọn từng vị trí!)
                            rect_groups = [[r] for r in rect_list]
                        item_conf = base_conf
                        detect_method = method
                    else:
                        ocr_rects, ocr_conf = _map_span_to_ocr_rects(word_spans, m_start, m_end)
                        rect_groups = [ocr_rects] if ocr_rects else [[]]
                        item_conf = round(min(base_conf, max(0.35, ocr_conf * base_conf + 0.15)), 2)
                        detect_method = f"ocr+{method}"

                    for rects in rect_groups:
                        bbox = rects[0] if rects else None
                        dedup_tup = (
                            pii_type,
                            clean_value.lower(),
                            _round_rect_key(tuple(bbox)) if bbox else ("no_bbox", m_start),
                        )
                        if dedup_tup in seen_on_page:
                            continue
                        seen_on_page.add(dedup_tup)

                        finding_idx += 1
                        findings.append(
                            {
                                "id": f"pii_{page_no}_{finding_idx}",
                                "page": page_no,
                                "type": pii_type,
                                "label": config["label"],
                                "value": clean_value,
                                "masked_value": mask_value(clean_value),
                                "bbox": bbox,
                                "rects": rects,
                                "confidence": item_conf,
                                "source": source,
                                "method": detect_method,
                                "selected": True,
                            }
                        )
                        summary[pii_type] += 1

        return {
            "total": len(findings),
            "page_count": len(doc),
            "page_sources": page_sources,
            "summary": summary,
            "findings": findings,
            "warnings": warnings,
        }
    finally:
        doc.close()


def relocate_finding_on_page(input_path: str, page_number: int, custom_text: str) -> List[List[float]]:
    """Tìm lại tọa độ mới trên trang PDF nếu người dùng chỉnh sửa nội dung nhạy cảm (tên, địa chỉ...)."""
    clean = normalize_spaces(custom_text)
    if not clean:
        return []
    doc = fitz.open(input_path)
    try:
        idx = max(0, min(int(page_number) - 1, len(doc) - 1))
        return _find_rects_for_text(doc[idx], clean)
    finally:
        doc.close()


# =========================================================
# 3. XEM TRƯỚC TRƯỚC KHI CHE (KHÔNG SỬA TỆP GỐC)
# =========================================================

def render_preview_with_redaction_boxes(
    pdf_path: str,
    page_number: int = 1,
    findings: Optional[List[Dict[str, Any]]] = None,
    zoom: float = 1.6,
) -> bytes:
    """
    Render trang PDF thành ảnh PNG có đánh dấu khung dự kiến che trên bản sao ảnh:
    - Màu Đỏ: Vị trí ĐÃ CHỌN để che (`selected=True`).
    - Màu Cam nhạt: Vị trí CHƯA CHỌN (`selected=False`).
    Không sửa đổi tệp PDF gốc.
    """
    doc = fitz.open(pdf_path)
    try:
        page_index = max(0, min(int(page_number) - 1, len(doc) - 1))
        page = doc.load_page(page_index)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        base_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples).convert("RGBA")
        overlay = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        page_findings = [f for f in (findings or []) if int(f.get("page") or 1) == page_index + 1]
        for idx, item in enumerate(page_findings, start=1):
            is_sel = bool(item.get("selected", True))
            rects = item.get("rects") or ([item["bbox"]] if item.get("bbox") else [])
            if not rects:
                continue
            fill_rgba = (220, 38, 38, 70) if is_sel else (245, 158, 11, 35)
            stroke_rgba = (220, 38, 38, 235) if is_sel else (217, 119, 6, 200)
            for r in rects:
                if len(r) != 4:
                    continue
                x0, y0, x1, y1 = [c * zoom for c in r]
                if x1 <= x0 or y1 <= y0:
                    continue
                draw.rectangle([x0, y0, x1, y1], fill=fill_rgba, outline=stroke_rgba, width=3 if is_sel else 2)
                tag_y = max(0.0, y0 - 14.0)
                draw.rectangle([x0, tag_y, x0 + 36, y0], fill=stroke_rgba)
                draw.text((x0 + 4, tag_y + 2), f"#{idx}", fill=(255, 255, 255, 255))

        composed = Image.alpha_composite(base_img, overlay).convert("RGB")
        buf = io.BytesIO()
        composed.save(buf, format="PNG")
        return buf.getvalue()
    finally:
        doc.close()


# =========================================================
# 4. CHE THÔNG TIN THỰC SỰ & HẬU KIỂM TÍNH KHÔNG THỂ KHÔI PHỤC
# =========================================================

def verify_redacted_pdf(output_path: str, selected_findings: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Kiểm tra lại PDF sau khi che:
    - Kiểm tra trích xuất text toàn trang (`get_text("text")`)
    - Kiểm tra tìm kiếm (`page.search_for`) từng chuỗi đã che ở trang tương ứng
    - Kiểm tra trạng thái metadata PDF
    """
    doc = fitz.open(output_path)
    remaining_matches: List[Dict[str, Any]] = []
    try:
        for item in selected_findings:
            val = normalize_spaces(item.get("value") or "")
            if not val or len(val) < 3:
                continue
            page_no = int(item.get("page") or 1)
            if 1 <= page_no <= len(doc):
                page = doc[page_no - 1]
                page_txt = normalize_spaces(page.get_text("text") or "")
                found_rects = page.search_for(val)
                if found_rects or (val.lower() in page_txt.lower()):
                    remaining_matches.append(
                        {
                            "id": item.get("id"),
                            "page": page_no,
                            "type": item.get("type"),
                            "masked_value": mask_value(val),
                            "search_hits": len(found_rects),
                        }
                    )

        meta = doc.metadata or {}
        non_empty_meta_keys = [
            k for k, v in meta.items()
            if k not in ("format", "encryption", "trapped") and v is not None and str(v).strip()
        ]
        return {
            "verified_text_layer_clean": len(remaining_matches) == 0,
            "remaining_text_matches": remaining_matches,
            "checked_items": len(selected_findings),
            "pages_checked": len(doc),
            "metadata_cleared": len(non_empty_meta_keys) == 0,
            "remaining_metadata_keys": non_empty_meta_keys,
            "notes": [
                "Đã áp dụng xóa lớp văn bản vector và ghi đè pixel vùng ảnh (`PDF_REDACT_IMAGE_PIXELS`).",
                "Kiểm tra hậu kiểm chỉ xác nhận các vị trí đã chọn không còn trong text trích xuất/tìm kiếm; "
                "tệp đính kèm nhúng hoặc nội dung viết tay ngoài vùng chọn cần kiểm tra thủ công thêm nếu có.",
            ],
        }
    finally:
        doc.close()


def redact_pdf_by_findings(
    input_path: str,
    output_path: str,
    selected_findings: Sequence[Dict[str, Any]],
    fill_color: Tuple[float, float, float] = (0, 0, 0),
    *,
    scrub_metadata: bool = True,
) -> Dict[str, Any]:
    """
    Che CHÍNH XÁC các vị trí người dùng đã chọn trên PDF.
    Xóa vĩnh viễn nội dung văn bản và ghi đè pixel hình ảnh bên dưới (`PDF_REDACT_IMAGE_PIXELS`).
    """
    active_items = [dict(f) for f in (selected_findings or []) if f.get("selected", True)]
    doc = fitz.open(input_path)

    report: Dict[str, Any] = {
        "total_redacted": 0,
        "selected_count": len(active_items),
        "pages": {},
        "items": [],
        "selected_positions": [],
        "warnings": [],
    }

    by_page: Dict[int, List[Dict[str, Any]]] = {}
    for item in active_items:
        pno = max(1, min(int(item.get("page") or 1), len(doc)))
        by_page.setdefault(pno, []).append(item)

    img_redact_mode = getattr(fitz, "PDF_REDACT_IMAGE_PIXELS", 2)

    try:
        for page_index, page in enumerate(doc):
            pno = page_index + 1
            page_items = by_page.get(pno, [])
            page_count = 0

            for item in page_items:
                rects = item.get("rects") or ([item["bbox"]] if item.get("bbox") else [])
                val = normalize_spaces(item.get("value") or "")
                if not rects and val:
                    rects = _find_rects_for_text(page, val)

                added = 0
                for r in rects:
                    if len(r) != 4:
                        continue
                    rect_obj = fitz.Rect(float(r[0]) - 0.5, float(r[1]) - 0.5, float(r[2]) + 0.5, float(r[3]) + 0.5)
                    if rect_obj.is_empty or rect_obj.width <= 0 or rect_obj.height <= 0:
                        continue
                    annot = page.add_redact_annot(rect_obj, fill=fill_color)
                    annot.update()
                    added += 1

                if added > 0:
                    page_count += added
                    report["total_redacted"] += added
                    report["items"].append(
                        {
                            "id": item.get("id"),
                            "page": pno,
                            "type": item.get("type"),
                            "label": item.get("label"),
                            "value_masked": mask_value(val),
                            "positions": added,
                            "source": item.get("source", "text_layer"),
                        }
                    )
                    report["selected_positions"].append(
                        {
                            "id": item.get("id"),
                            "page": pno,
                            "type": item.get("type"),
                            "bbox": rects[0] if rects else None,
                            "source": item.get("source", "text_layer"),
                            "value_masked": mask_value(val),
                        }
                    )

            if page_count > 0:
                page.apply_redactions(images=img_redact_mode)

            report["pages"][str(pno)] = page_count

        if scrub_metadata:
            try:
                doc.set_metadata({})
                if hasattr(doc, "del_xml_metadata"):
                    doc.del_xml_metadata()
            except Exception:
                pass

        doc.save(output_path, garbage=4, deflate=True, clean=True)
    finally:
        doc.close()

    report["verification"] = verify_redacted_pdf(output_path, active_items)
    return report


def add_redaction_for_match(page: fitz.Page, match_text: str, fill_color=(0, 0, 0)) -> int:
    """Giữ hàm tương thích cũ: tìm tọa độ match_text trên page và thêm redaction annotation."""
    rects = _find_rects_for_text(page, match_text)
    count = 0
    for r in rects:
        annot = page.add_redact_annot(fitz.Rect(r), fill=fill_color)
        annot.update()
        count += 1
    return count


def redact_pdf(
    input_path: str,
    output_path: str,
    items_to_redact: List[str],
    fill_color=(0, 0, 0),
    replacement_text: str = "",
) -> Dict[str, Any]:
    """
    Hàm tương thích cũ: tự động quét (cả text layer lẫn OCR nếu scan) rồi che toàn bộ loại đã chọn.
    """
    _ = replacement_text
    scan_report = detect_pii_in_pdf(input_path, items_to_redact, enable_ocr_for_scanned=True)
    final_report = redact_pdf_by_findings(
        input_path=input_path,
        output_path=output_path,
        selected_findings=scan_report.get("findings") or [],
        fill_color=fill_color,
        scrub_metadata=True,
    )
    if scan_report.get("warnings"):
        final_report["warnings"].extend(scan_report["warnings"])
    return final_report


def save_redaction_report(report: Dict[str, Any], output_json_path: str):
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=4)


def render_pdf_page_to_png_bytes(pdf_path: str, page_number: int = 1, zoom: float = 1.5) -> bytes:
    """Render một trang PDF sang PNG bytes để preview Streamlit."""
    doc = fitz.open(pdf_path)
    try:
        page_index = max(0, min(int(page_number) - 1, len(doc) - 1))
        page = doc.load_page(page_index)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()
