# logic/ai_pipeline_service.py
"""
Dịch vụ Quy trình Xử lý Tài liệu bằng AI & RAG Cô lập theo Doanh nghiệp (Nhiệm vụ 7):
- Tái sử dụng 100% các mô hình/mô-đun AI hiện có: PhoBERT, EfficientNetV2B0, Tesseract OCR,
  PyMuPDF, Groq/OpenRouter, FAISS + Sentence Transformers + LangChain RAG, Knowledge Graph,
  Form Extractor, Redaction PII, Sentiment & Translator.
- Quản lý vòng đời job 5 trạng thái: pending, processing, completed, failed, cancelled.
- Chống xử lý trùng lặp (dedup_key), hỗ trợ hủy và thử lại (retry), không ghi PII nhạy cảm vào nhật ký.
- Cô lập dữ liệu RAG & Knowledge Graph theo doanh nghiệp và kiểm tra ACL phía máy chủ.
"""

import asyncio
from datetime import datetime, timezone
import hashlib
import os
import tempfile
import time
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import requests

from logic.company_document_service import (
    _check_doc_action_allowed,
    fetch_document_versions,
    upload_new_document_version,
)
from logic.company_service import (
    download_company_document,
    fetch_company_member_permissions,
    fetch_document_permissions,
    record_company_audit_log,
)
from logic.security_service import (
    can_access_company_document,
    evaluate_effective_permissions,
    is_company_enterprise_eligible,
    mask_sensitive_text,
)
from logic.supabase_service import DEFAULT_TIMEOUT, _public_headers, get_supabase_config


JOB_STATUSES: Tuple[str, ...] = ("pending", "processing", "completed", "failed", "cancelled")

JOB_STATUS_LABELS: Dict[str, str] = {
    "pending": "Chờ xử lý",
    "processing": "Đang xử lý",
    "completed": "Hoàn thành",
    "failed": "Thất bại",
    "cancelled": "Đã hủy",
}

PIPELINE_ACTION_PERMISSIONS: Dict[str, Tuple[str, ...]] = {
    "ocr": ("doc_ocr_extract", "manage_documents"),
    "classify": ("doc_classify", "doc_image_classify", "manage_documents"),
    "extract_form": ("doc_form_extract", "manage_documents"),
    "pii_scan": ("doc_pii_detect", "doc_pii_redact", "manage_documents"),
    "redact": ("doc_pii_redact", "manage_documents"),
    "summary": ("doc_classify", "doc_ocr_extract", "doc_qna_graph", "manage_documents"),
    "translate": ("doc_translate_sentiment", "manage_documents"),
    "sentiment": ("doc_translate_sentiment", "manage_documents"),
    "knowledge_graph": ("doc_qna_graph", "manage_documents"),
    "qna_index": ("doc_qna_graph", "manage_documents"),
    "qna": ("doc_qna_graph", "manage_documents"),
    "full_pipeline": (
        "doc_ocr_extract",
        "doc_classify",
        "doc_image_classify",
        "doc_pii_detect",
        "doc_pii_redact",
        "doc_qna_graph",
        "manage_documents",
    ),
}

# Cache FAISS vector store theo khóa cô lập (company_id + user_id + danh sách phiên bản tài liệu được phép)
_TENANT_FAISS_CACHE: Dict[str, Any] = {}


def clear_tenant_rag_cache(company_id: Optional[str] = None, user_id: Optional[str] = None) -> None:
    """Xóa cache FAISS cục bộ khi chuyển doanh nghiệp hoặc khi quyền thay đổi."""
    if not company_id and not user_id:
        _TENANT_FAISS_CACHE.clear()
        return
    prefix = f"{company_id or ''}:{user_id or ''}"
    for key in list(_TENANT_FAISS_CACHE.keys()):
        if key.startswith(prefix):
            _TENANT_FAISS_CACHE.pop(key, None)


def build_job_dedup_key(
    company_id: str,
    document_id: str,
    version_id: Optional[str],
    job_type: str,
    extra: str = "",
) -> str:
    raw = f"{company_id}:{document_id}:{version_id or 'latest'}:{job_type}:{extra}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _normalize_confidence_pct(raw_conf: Any) -> float:
    """Chuẩn hóa độ tin cậy về thang [0, 100] khớp CHECK trên document_classification_results."""
    try:
        val = float(raw_conf or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if 0.0 <= val <= 1.0:
        val *= 100.0
    return round(max(0.0, min(100.0, val)), 2)


def _normalize_confidence_unit(raw_conf: Any) -> float:
    """Chuẩn hóa độ tin cậy về [0, 1] cho company_documents.classification_confidence."""
    return round(_normalize_confidence_pct(raw_conf) / 100.0, 4)


def inspect_pdf_text_layer(file_bytes: bytes) -> Dict[str, Any]:
    """
    Kiểm tra PDF có lớp văn bản gốc hay là PDF quét (scan) bằng PyMuPDF.
    Không huấn luyện lại hay thay thế công cụ hiện có.
    """
    if not file_bytes:
        return {"page_count": 0, "is_scanned": True, "needs_ocr": True, "native_text": ""}
    import fitz

    pdf_doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        pages_text: List[str] = []
        pages_with_text = 0
        for page in pdf_doc:
            t = (page.get_text("text") or "").strip()
            pages_text.append(t)
            if len(t) >= 20:
                pages_with_text += 1
        combined = "\n".join(pages_text).strip()
        page_count = len(pdf_doc)
        is_scanned = page_count > 0 and (len(combined) < 40 or pages_with_text == 0)
        return {
            "page_count": page_count,
            "pages_with_text": pages_with_text,
            "is_scanned": is_scanned,
            "needs_ocr": is_scanned,
            "native_text": combined,
        }
    finally:
        pdf_doc.close()


# =========================================================
# 1. QUẢN LÝ TRẠNG THÁI JOB, CHỐNG TRÙNG LẶP, HỦY & THỬ LẠI
# =========================================================

def find_active_duplicate_job(
    company_id: str,
    dedup_key: str,
    access_token: str,
) -> Optional[Dict[str, Any]]:
    if not company_id or not dedup_key or not access_token:
        return None
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "dedup_key": f"eq.{dedup_key}",
                "status": "in.(pending,processing)",
                "select": "*",
                "limit": 1,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200 and resp.json():
            return resp.json()[0]
    except requests.RequestException:
        pass
    return None


def create_ai_job(
    company_id: str,
    document_id: str,
    version_id: Optional[str],
    actor_id: str,
    job_type: str,
    engine_name: str,
    access_token: str,
    *,
    status: str = "processing",
    dedup_key: Optional[str] = None,
    retried_from_job_id: Optional[str] = None,
    current_step: str = "Đang khởi tạo tác vụ AI",
    progress_percent: int = 5,
    metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Tạo job xử lý AI với cơ chế chống trùng lặp (dedup_key)."""
    if status not in ("pending", "processing"):
        status = "processing"

    if dedup_key:
        existing = find_active_duplicate_job(company_id, dedup_key, access_token)
        if existing:
            return (
                False,
                f"Tác vụ `{job_type}` cho tài liệu này đang ở trạng thái `{JOB_STATUS_LABELS.get(existing.get('status'), existing.get('status'))}` (tránh xử lý trùng lặp).",
                existing,
            )

    cfg = get_supabase_config()
    payload: Dict[str, Any] = {
        "company_id": company_id,
        "document_id": document_id,
        "version_id": version_id or None,
        "triggered_by": actor_id or None,
        "job_type": job_type,
        "engine_name": engine_name,
        "status": status,
        "dedup_key": dedup_key,
        "progress_percent": max(0, min(100, int(progress_percent))),
        "current_step": current_step,
        "retried_from_job_id": retried_from_job_id or None,
        "metadata": metadata or {},
    }
    if status == "processing":
        payload["started_at"] = datetime.now(timezone.utc).isoformat()

    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201) and resp.json():
            return True, "", resp.json()[0]
        if resp.status_code == 409:
            return False, "Yêu cầu trùng lặp: tác vụ AI tương ứng đang được xử lý.", None
        return False, f"Không thể khởi tạo tác vụ AI (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}", None
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}", None


def update_ai_job(
    company_id: str,
    job_id: Optional[str],
    access_token: str,
    *,
    status: Optional[str] = None,
    progress_percent: Optional[int] = None,
    current_step: Optional[str] = None,
    duration_ms: Optional[int] = None,
    error_message: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    result_summary: Optional[Dict[str, Any]] = None,
) -> bool:
    if not job_id or not company_id or not access_token:
        return False
    patch_body: Dict[str, Any] = {}
    if status in JOB_STATUSES:
        patch_body["status"] = status
        if status == "processing":
            patch_body.setdefault("started_at", datetime.now(timezone.utc).isoformat())
        if status in ("completed", "failed", "cancelled"):
            patch_body["completed_at"] = datetime.now(timezone.utc).isoformat()
    if progress_percent is not None:
        patch_body["progress_percent"] = max(0, min(100, int(progress_percent)))
    if current_step is not None:
        patch_body["current_step"] = str(current_step)[:200]
    if duration_ms is not None:
        patch_body["duration_ms"] = max(0, int(duration_ms))
    if error_message is not None:
        patch_body["error_message"] = mask_sensitive_text(error_message)[:500] if error_message else None
    if metadata is not None:
        patch_body["metadata"] = metadata
    if result_summary is not None:
        patch_body["result_summary"] = result_summary
    if not patch_body:
        return True

    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{job_id}", "company_id": f"eq.{company_id}"},
            json=patch_body,
            timeout=DEFAULT_TIMEOUT,
        )
        return resp.status_code in (200, 204)
    except requests.RequestException:
        return False


def is_ai_job_cancelled(company_id: str, job_id: Optional[str], access_token: str) -> bool:
    if not company_id or not job_id or not access_token:
        return False
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers=_public_headers(access_token),
            params={"id": f"eq.{job_id}", "company_id": f"eq.{company_id}", "select": "status", "limit": 1},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200 and resp.json():
            return resp.json()[0].get("status") == "cancelled"
    except requests.RequestException:
        pass
    return False


def cancel_ai_job(
    company_id: str,
    job: Dict[str, Any],
    doc: Optional[Dict[str, Any]],
    membership: Optional[Dict[str, Any]],
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    """Hủy một tác vụ đang chờ (`pending`) hoặc đang chạy (`processing`)."""
    if not job or not membership:
        return False, "Thiếu thông tin tác vụ hoặc quyền doanh nghiệp."
    if doc:
        ok_perm, err_perm = _check_doc_action_allowed(company_id, doc, "process", membership, actor_id, access_token)
        if not ok_perm:
            return False, err_perm
    cur_status = str(job.get("status") or "")
    if cur_status not in ("pending", "processing"):
        return False, f"Chỉ có thể hủy tác vụ đang chờ hoặc đang xử lý (trạng thái hiện tại: {cur_status})."

    job_id = str(job.get("id") or "")
    now_iso = datetime.now(timezone.utc).isoformat()
    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{job_id}", "company_id": f"eq.{company_id}", "status": "in.(pending,processing)"},
            json={
                "status": "cancelled",
                "current_step": "Đã hủy theo yêu cầu",
                "cancelled_by": actor_id or None,
                "cancelled_at": now_iso,
                "completed_at": now_iso,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            doc_id = str(job.get("document_id") or "")
            if doc_id:
                requests.patch(
                    f"{cfg['url']}/rest/v1/company_documents",
                    headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                    params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}", "ai_processing_status": "in.(pending,processing)"},
                    json={"ai_processing_status": "cancelled"},
                    timeout=DEFAULT_TIMEOUT,
                )
            record_company_audit_log(
                company_id, actor_id, actor_email, "cancel_ai_job",
                "document_processing_job", job_id, {"job_type": job.get("job_type")}, access_token,
            )
            return True, "Đã hủy tác vụ xử lý AI."
        return False, f"Hủy tác vụ thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def fetch_company_ai_jobs(
    company_id: str,
    access_token: str,
    *,
    document_id: str = "",
    status: str = "",
    job_type: str = "",
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Lấy danh sách tác vụ AI trong phạm vi doanh nghiệp (RLS tự lọc theo quyền xem tài liệu)."""
    if not company_id or not access_token:
        return []
    cfg = get_supabase_config()
    params: Dict[str, Any] = {
        "company_id": f"eq.{company_id}",
        "select": "*,company_documents(id,title,file_name,visibility,department_id),user_profiles!document_processing_jobs_triggered_by_fkey(email,full_name)",
        "order": "created_at.desc",
        "limit": limit,
    }
    if document_id:
        params["document_id"] = f"eq.{document_id}"
    if status:
        params["status"] = f"eq.{status}"
    if job_type:
        params["job_type"] = f"eq.{job_type}"
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_processing_jobs",
            headers=_public_headers(access_token),
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json() or []
    except requests.RequestException:
        pass
    return []


def fetch_latest_ocr_text_for_document(
    company_id: str,
    document_id: str,
    access_token: str,
) -> str:
    if not company_id or not document_id or not access_token:
        return ""
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_ocr_results",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "document_id": f"eq.{document_id}",
                "select": "extracted_text",
                "order": "created_at.desc",
                "limit": 1,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200 and resp.json():
            return str(resp.json()[0].get("extracted_text") or "")
    except requests.RequestException:
        pass
    return ""


# =========================================================
# 2. THỰC THI PIPELINE AI THEO TỪNG BƯỚC HOẶC FULL PIPELINE
# =========================================================

def _extract_document_text_from_bytes(
    file_bytes: bytes,
    ext: str,
    tmp_in_path: str,
    poppler_path: str = "",
) -> Tuple[str, int, str, bool]:
    """
    Trích xuất văn bản từ PDF/Ảnh bằng PyMuPDF & Tesseract OCR hiện có.
    Return: (extracted_text, page_count, used_engine in ['pymupdf','tesseract','hybrid'], is_scanned)
    """
    if ext == ".pdf":
        from logic.common_processing import (
            convert_pdf_to_images,
            convert_pdf_to_txt,
            extract_text_from_list_of_images,
        )

        probe = inspect_pdf_text_layer(file_bytes)
        native_text = probe.get("native_text") or convert_pdf_to_txt(tmp_in_path) or ""
        page_count = int(probe.get("page_count") or 1)
        if not probe.get("needs_ocr") and len(native_text.strip()) >= 40:
            return native_text, page_count, "pymupdf", False

        imgs = convert_pdf_to_images(tmp_in_path, poppler_path=poppler_path or None)
        ocr_text = extract_text_from_list_of_images(imgs) or ""
        combined = f"{native_text}\n{ocr_text}".strip() if native_text.strip() else ocr_text.strip()
        engine = "hybrid" if native_text.strip() and ocr_text.strip() else "tesseract"
        return combined, page_count, engine, True

    if ext in (".txt", ".csv"):
        return file_bytes.decode("utf-8", errors="ignore"), 1, "pymupdf", False

    from PIL import Image
    from logic.common_processing import extract_text_from_list_of_images

    img = Image.open(tmp_in_path)
    ocr_text = extract_text_from_list_of_images([img]) or ""
    return ocr_text, 1, "tesseract", True


def _save_ocr_result_row(
    company_id: str,
    doc_id: str,
    version_id: Optional[str],
    job_id: Optional[str],
    ocr_engine: str,
    page_count: int,
    extracted_text: str,
    actor_id: str,
    access_token: str,
) -> None:
    cfg = get_supabase_config()
    safe_engine = ocr_engine if ocr_engine in ("pymupdf", "tesseract", "hybrid") else "tesseract"
    requests.post(
        f"{cfg['url']}/rest/v1/document_ocr_results",
        headers={**_public_headers(access_token), "Prefer": "return=minimal"},
        json={
            "company_id": company_id,
            "document_id": doc_id,
            "version_id": version_id,
            "job_id": job_id,
            "ocr_engine": safe_engine,
            "language": "vie+eng",
            "page_count": max(0, int(page_count)),
            "extracted_text": extracted_text,
            "created_by": actor_id or None,
        },
        timeout=DEFAULT_TIMEOUT,
    )


def _save_classification_row(
    company_id: str,
    doc_id: str,
    version_id: Optional[str],
    job_id: Optional[str],
    model_key: str,
    label: str,
    raw_confidence: Any,
    probabilities: Dict[str, Any],
    actor_id: str,
    access_token: str,
) -> None:
    cfg = get_supabase_config()
    safe_model = model_key if model_key in ("phobert", "efficientnetv2b0", "llm", "hybrid") else "phobert"
    conf_pct = _normalize_confidence_pct(raw_confidence)
    conf_unit = _normalize_confidence_unit(raw_confidence)
    requests.post(
        f"{cfg['url']}/rest/v1/document_classification_results",
        headers={**_public_headers(access_token), "Prefer": "return=minimal"},
        json={
            "company_id": company_id,
            "document_id": doc_id,
            "version_id": version_id,
            "job_id": job_id,
            "model_name": safe_model,
            "predicted_label": label,
            "confidence": conf_pct,
            "probabilities": probabilities or {},
            "created_by": actor_id or None,
        },
        timeout=DEFAULT_TIMEOUT,
    )
    requests.patch(
        f"{cfg['url']}/rest/v1/company_documents",
        headers={**_public_headers(access_token), "Prefer": "return=minimal"},
        params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
        json={
            "classification_label": label,
            "classification_confidence": conf_unit,
            "ai_processing_status": "completed",
        },
        timeout=DEFAULT_TIMEOUT,
    )


def _save_pii_rows(
    company_id: str,
    doc_id: str,
    version_id: Optional[str],
    job_id: Optional[str],
    report: Dict[str, Any],
    actor_id: str,
    access_token: str,
) -> None:
    from logic.redaction_logic import mask_value

    cfg = get_supabase_config()
    summary = report.get("summary") or {}
    findings = report.get("findings") or []
    headers = {**_public_headers(access_token), "Prefer": "return=minimal"}
    allowed_pii = ("email", "phone", "id_card", "tax_code", "bank_account", "date_of_birth", "full_name", "address", "other")
    for p_type, count in summary.items():
        if not count or int(count) <= 0:
            continue
        matched = [f for f in findings if f.get("type") == p_type]
        sample_vals = [mask_value(f.get("value", "")) for f in matched[:5]]
        requests.post(
            f"{cfg['url']}/rest/v1/document_pii_detections",
            headers=headers,
            json={
                "company_id": company_id,
                "document_id": doc_id,
                "version_id": version_id,
                "job_id": job_id,
                "detection_method": "regex",
                "pii_type": p_type if p_type in allowed_pii else "other",
                "match_count": int(count),
                "masked_preview": ", ".join(sample_vals),
                "findings": [
                    {
                        "id": f.get("id"),
                        "page": f.get("page"),
                        "bbox": f.get("bbox"),
                        "source": f.get("source"),
                        "masked": mask_value(f.get("value", "")),
                    }
                    for f in matched[:20]
                ],
                "severity": "high" if p_type in ("id_card", "bank_account", "tax_code") else "medium",
                "created_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )


def enqueue_ai_pipeline_job(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    job_type: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    engine_name: str = "SmartDoc AI Pipeline",
    retried_from_job_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Đưa tác vụ AI vào hàng đợi trạng thái `pending` sau khi kiểm tra quyền & chống trùng lặp."""
    req_perms = PIPELINE_ACTION_PERMISSIONS.get(job_type)
    if not req_perms:
        return False, f"Loại tác vụ AI không hợp lệ: {job_type}", None

    ok_perm, err_perm = _check_doc_action_allowed(
        company_id, doc, "process", membership, actor_id, access_token, required_any_ai_perms=req_perms
    )
    if not ok_perm:
        return False, err_perm, None

    doc_id = str(doc.get("id") or "")
    versions = fetch_document_versions(company_id, doc_id, access_token)
    latest_ver_id = str(versions[0]["id"]) if versions else None
    dedup_key = build_job_dedup_key(company_id, doc_id, latest_ver_id, job_type)
    return create_ai_job(
        company_id,
        doc_id,
        latest_ver_id,
        actor_id,
        job_type,
        engine_name,
        access_token,
        status="pending",
        dedup_key=dedup_key,
        retried_from_job_id=retried_from_job_id,
        current_step="Đang chờ xử lý trong hàng đợi",
        progress_percent=0,
    )


def execute_ai_pipeline(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    job_type: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    api_key: str = "",
    poppler_path: str = "",
    pii_types: Optional[List[str]] = None,
    question: str = "",
    classifier_engine: str = "phobert",
    target_language: str = "English",
    source_language: str = "auto",
    pipeline_steps: Optional[List[str]] = None,
    existing_job_id: Optional[str] = None,
    retried_from_job_id: Optional[str] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Thực thi pipeline AI đầy đủ hoặc từng bước theo quyền hạn của nhân viên.
    Hỗ trợ: ocr, classify, extract_form, pii_scan, redact, summary, translate,
    sentiment, knowledge_graph, qna, full_pipeline.
    """
    req_perms = PIPELINE_ACTION_PERMISSIONS.get(job_type)
    if not req_perms:
        return False, f"Loại tác vụ AI không hợp lệ: {job_type}", {}

    ok_perm, err_perm = _check_doc_action_allowed(
        company_id,
        doc,
        "process",
        membership,
        actor_id,
        access_token,
        required_any_ai_perms=req_perms,
    )
    if not ok_perm:
        return False, err_perm, {}

    doc_id = str(doc.get("id") or "")
    versions = fetch_document_versions(company_id, doc_id, access_token)
    latest_ver_id = str(versions[0]["id"]) if versions else None
    storage_path = str(doc.get("storage_path") or "")

    dedup_key = None if job_type == "qna" else build_job_dedup_key(company_id, doc_id, latest_ver_id, job_type)
    engine_label = {
        "ocr": "PyMuPDF / Tesseract OCR",
        "classify": "EfficientNetV2B0" if classifier_engine == "efficientnet" else "PhoBERT V3",
        "extract_form": "Groq / LLM Form Extractor",
        "pii_scan": "Redaction PII Scanner",
        "redact": "PyMuPDF True Redaction",
        "summary": "SmartDoc LLM Analyzer",
        "translate": f"LLM Translator ({target_language})",
        "sentiment": "LLM Sentiment Analyzer",
        "knowledge_graph": "Knowledge Graph Engine",
        "qna": "FAISS + LLM Q&A",
        "qna_index": "FAISS + Sentence Transformers",
        "full_pipeline": "Full IDP Pipeline (OCR + Classify + PII + Summary)",
    }.get(job_type, job_type)

    job_id = existing_job_id
    if not job_id:
        ok_create, err_create, created_row = create_ai_job(
            company_id,
            doc_id,
            latest_ver_id,
            actor_id,
            job_type,
            engine_label,
            access_token,
            status="processing",
            dedup_key=dedup_key,
            retried_from_job_id=retried_from_job_id,
            current_step="Đang tải tài liệu từ kho bảo mật",
            progress_percent=10,
            metadata={"selected_steps": pipeline_steps or [job_type]},
        )
        if not ok_create:
            return False, err_create, {"duplicate_job": created_row} if created_row else {}
        job_id = str((created_row or {}).get("id") or "")
    else:
        update_ai_job(
            company_id,
            job_id,
            access_token,
            status="processing",
            progress_percent=10,
            current_step="Đang bắt đầu thực thi tác vụ từ hàng đợi",
        )

    cfg = get_supabase_config()
    requests.patch(
        f"{cfg['url']}/rest/v1/company_documents",
        headers={**_public_headers(access_token), "Prefer": "return=minimal"},
        params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
        json={"ai_processing_status": "processing"},
        timeout=DEFAULT_TIMEOUT,
    )

    t0 = time.time()
    tmp_in_path = None
    tmp_out_path = None
    try:
        ok_dl, file_bytes, err_dl = download_company_document(storage_path, access_token, company_id=company_id)
        if not ok_dl or not file_bytes:
            raise RuntimeError(err_dl or "Không thể tải tệp tài liệu từ Supabase Storage.")

        file_name = str(doc.get("file_name") or "document.pdf")
        ext = os.path.splitext(file_name)[1].lower() or ".pdf"
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tf_in:
            tf_in.write(file_bytes)
            tmp_in_path = tf_in.name

        if is_ai_job_cancelled(company_id, job_id, access_token):
            return False, "Tác vụ đã bị hủy bởi người dùng.", {"cancelled": True}

        # Đảm bảo văn bản nguồn sẵn sàng khi cần cho bước phân loại/LLM
        def _resolve_text_or_ocr(persist_ocr: bool = True) -> Tuple[str, int, str, bool]:
            cached_txt = fetch_latest_ocr_text_for_document(company_id, doc_id, access_token)
            if cached_txt.strip() and not persist_ocr:
                return cached_txt, 1, "pymupdf", False
            txt, pages, eng, scanned = _extract_document_text_from_bytes(file_bytes, ext, tmp_in_path, poppler_path=poppler_path)
            if persist_ocr and txt.strip():
                _save_ocr_result_row(company_id, doc_id, latest_ver_id, job_id, eng, pages, txt, actor_id, access_token)
                requests.patch(
                    f"{cfg['url']}/rest/v1/company_documents",
                    headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                    params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                    json={"ocr_preview": mask_sensitive_text(txt[:800])},
                    timeout=DEFAULT_TIMEOUT,
                )
            return txt, pages, eng, scanned

        # --- CASE 1: OCR ---
        if job_type == "ocr":
            update_ai_job(company_id, job_id, access_token, progress_percent=40, current_step="Kiểm tra text-layer & chạy OCR")
            extracted_text, page_count, used_engine, is_scanned = _resolve_text_or_ocr(persist_ocr=True)
            if not extracted_text.strip():
                raise RuntimeError("Không trích xuất được văn bản từ tài liệu.")
            dur = int((time.time() - t0) * 1000)
            summary = {"engine": used_engine, "page_count": page_count, "chars": len(extracted_text), "is_scanned": is_scanned}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành OCR", duration_ms=dur, result_summary=summary)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_ocr_document", "company_document", doc_id, summary, access_token)
            return True, f"Đã trích xuất {len(extracted_text)} ký tự ({used_engine}).", {**summary, "extracted_text": extracted_text}

        # --- CASE 2: CLASSIFY ---
        if job_type == "classify":
            update_ai_job(company_id, job_id, access_token, progress_percent=45, current_step=f"Đang chạy mô hình {engine_label}")
            if classifier_engine == "efficientnet":
                from PIL import Image
                from logic.local_model_logic import predict_image_type

                if ext == ".pdf":
                    from logic.common_processing import convert_pdf_to_images

                    imgs = convert_pdf_to_images(tmp_in_path, poppler_path=poppler_path or None)
                    if not imgs:
                        raise RuntimeError("Không chuyển đổi được trang PDF thành ảnh cho EfficientNetV2B0.")
                    pil_img = imgs[0]
                else:
                    pil_img = Image.open(tmp_in_path)
                cls_res = predict_image_type(pil_img)
                model_key = "efficientnetv2b0"
            else:
                from logic.document_classifier_logic import classify_document_phobert

                text_for_cls, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
                if not text_for_cls.strip():
                    raise RuntimeError("Chưa có văn bản để phân loại bằng PhoBERT. Hãy chạy OCR trước.")
                cls_res = classify_document_phobert(text_for_cls)
                model_key = "phobert"

            if not isinstance(cls_res, dict) or cls_res.get("error"):
                raise RuntimeError((cls_res or {}).get("error") or "Mô hình phân loại chưa sẵn sàng.")

            label = str(cls_res.get("display_label") or cls_res.get("label") or "Khác")
            raw_conf = cls_res.get("confidence") or 0.0
            probs = cls_res.get("probabilities") or cls_res.get("details") or {}
            _save_classification_row(company_id, doc_id, latest_ver_id, job_id, model_key, label, raw_conf, probs, actor_id, access_token)

            dur = int((time.time() - t0) * 1000)
            conf_pct = _normalize_confidence_pct(raw_conf)
            summary = {"model": model_key, "label": label, "confidence_pct": conf_pct}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành phân loại", duration_ms=dur, result_summary=summary)
            record_company_audit_log(company_id, actor_id, actor_email, "ai_classify_document", "company_document", doc_id, summary, access_token)
            return True, f"Kết quả phân loại ({model_key}): {label} ({conf_pct:.1f}%).", cls_res

        # --- CASE 3: EXTRACT FORM ---
        if job_type == "extract_form":
            if not api_key:
                raise RuntimeError("Thiếu API Key LLM (GROQ/OpenRouter) để trích xuất biểu mẫu.")
            from logic.form_extractor_logic import parse_text_with_groq_form

            update_ai_job(company_id, job_id, access_token, progress_percent=45, current_step="Đang chuẩn bị văn bản trích xuất biểu mẫu")
            text_src, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
            if not text_src.strip():
                raise RuntimeError("Tài liệu chưa có văn bản để trích xuất biểu mẫu.")
            extracted = asyncio.run(parse_text_with_groq_form(api_key, text_src))
            if isinstance(extracted, dict) and extracted.get("error"):
                raise RuntimeError(extracted["error"])

            dur = int((time.time() - t0) * 1000)
            safe_keys = list(extracted.keys()) if isinstance(extracted, dict) else []
            summary = {"loai_giay_to": extracted.get("loai_giay_to") if isinstance(extracted, dict) else None, "field_count": len(safe_keys), "fields": safe_keys[:30]}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành trích xuất biểu mẫu", duration_ms=dur, result_summary=summary)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_form_extract_document", "company_document", doc_id, summary, access_token)
            return True, "Đã trích xuất dữ liệu biểu mẫu bằng LLM.", {"form_json": extracted}

        # --- CASE 4: PII SCAN ---
        if job_type == "pii_scan":
            if ext != ".pdf":
                raise RuntimeError("Quét PII hiện hỗ trợ tệp PDF.")
            from logic.redaction_logic import PII_PATTERNS, detect_pii_in_pdf

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step="Đang quét email, SĐT, CCCD, MST, STK")
            selected_pii = pii_types or list(PII_PATTERNS.keys())
            report = detect_pii_in_pdf(tmp_in_path, selected_pii)
            _save_pii_rows(company_id, doc_id, latest_ver_id, job_id, report, actor_id, access_token)

            dur = int((time.time() - t0) * 1000)
            summary = {"total": int(report.get("total") or 0), "summary": report.get("summary") or {}}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành quét PII", duration_ms=dur, result_summary=summary)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_pii_scan_document", "company_document", doc_id, summary, access_token)
            return True, f"Phát hiện {summary['total']} mục thông tin nhạy cảm.", summary

        # --- CASE 5: REDACT ---
        if job_type == "redact":
            if ext != ".pdf":
                raise RuntimeError("Redaction chỉ hỗ trợ tệp PDF.")
            from logic.redaction_logic import PII_PATTERNS, redact_pdf

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step="Đang xóa & che PII trên PDF")
            selected_pii = pii_types or list(PII_PATTERNS.keys())
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf_out:
                tmp_out_path = tf_out.name

            report = redact_pdf(tmp_in_path, tmp_out_path, selected_pii)
            total_redacted = int(report.get("total_redacted") or 0)
            new_ver_id = None
            redacted_storage_path = ""
            if total_redacted > 0 and os.path.exists(tmp_out_path):
                with open(tmp_out_path, "rb") as rf:
                    redacted_bytes = rf.read()
                base_name = os.path.splitext(file_name)[0]
                ok_v, msg_v, ver_row = upload_new_document_version(
                    company_id=company_id,
                    doc=doc,
                    membership=membership,
                    file_name=f"{base_name}_redacted.pdf",
                    file_bytes=redacted_bytes,
                    mime_type="application/pdf",
                    change_note=f"Redaction che {total_redacted} PII ({', '.join(selected_pii)})",
                    access_token=access_token,
                    actor_id=actor_id,
                    actor_email=actor_email,
                    is_redacted_version=True,
                    bypass_perm_check=True,
                )
                if not ok_v:
                    raise RuntimeError(f"Che PDF thành công nhưng lưu phiên bản mới thất bại: {msg_v}")
                if ver_row:
                    new_ver_id = str(ver_row.get("id") or "")
                    redacted_storage_path = str(ver_row.get("storage_path") or "")

            requests.post(
                f"{cfg['url']}/rest/v1/document_redaction_logs",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                json={
                    "company_id": company_id,
                    "document_id": doc_id,
                    "source_version_id": latest_ver_id,
                    "redacted_version_id": new_ver_id,
                    "job_id": job_id,
                    "redacted_storage_path": redacted_storage_path or storage_path,
                    "redacted_types": selected_pii,
                    "total_redacted_items": total_redacted,
                    "page_numbers": [int(p) for p, cnt in (report.get("pages") or {}).items() if cnt],
                    "status": "success",
                    "executed_by": actor_id or None,
                },
                timeout=DEFAULT_TIMEOUT,
            )
            dur = int((time.time() - t0) * 1000)
            summary = {"total_redacted": total_redacted, "new_version_id": new_ver_id}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành che PII", duration_ms=dur, result_summary=summary)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_redact_document", "company_document", doc_id, {"total_redacted": total_redacted}, access_token)
            return True, f"Đã che {total_redacted} vị trí nhạy cảm và lưu phiên bản mới.", report

        # --- CASE 6: SUMMARY (SmartDoc Deep Analysis) ---
        if job_type == "summary":
            if not api_key:
                raise RuntimeError("Thiếu API Key LLM (GROQ/OpenRouter) để phân tích & tóm tắt.")
            from logic.common_processing import generate_groq_response

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step="Đang tóm tắt & phân tích ngữ nghĩa bằng LLM")
            text_src, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
            if not text_src.strip():
                raise RuntimeError("Tài liệu chưa có nội dung văn bản. Hãy chạy OCR trước.")
            prompt = (
                "Hãy tóm tắt súc tích nội dung chính, các thực thể/mốc thời gian quan trọng và mục đích của tài liệu sau bằng tiếng Việt "
                "(tuyệt đối không liệt kê nguyên văn số CCCD, số tài khoản hoặc mật khẩu nếu có):\n\n"
                f"{text_src[:12000]}"
            )
            summary_txt = asyncio.run(generate_groq_response(api_key, prompt, max_tokens=900, temperature=0.2))
            safe_summary = mask_sensitive_text(summary_txt)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_summary": safe_summary[:2000], "ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            dur = int((time.time() - t0) * 1000)
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành tóm tắt AI", duration_ms=dur, result_summary={"ai_summary": safe_summary[:1000]})
            record_company_audit_log(company_id, actor_id, actor_email, "ai_summary_document", "company_document", doc_id, {}, access_token)
            return True, "Đã tạo bản tóm tắt AI cho tài liệu.", {"ai_summary": safe_summary}

        # --- CASE 7: TRANSLATE ---
        if job_type == "translate":
            if not api_key:
                raise RuntimeError("Thiếu API Key LLM (GROQ/OpenRouter) để dịch tài liệu.")
            from logic.translator_logic import translate_text_with_llm

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step=f"Đang dịch tài liệu sang {target_language}")
            text_src, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
            if not text_src.strip():
                raise RuntimeError("Tài liệu chưa có văn bản để dịch.")
            translated = asyncio.run(translate_text_with_llm(api_key, text_src[:8000], source_language, target_language))
            dur = int((time.time() - t0) * 1000)
            res_sum = {"target_language": target_language, "chars": len(translated), "preview": mask_sensitive_text(translated[:600])}
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành dịch thuật AI", duration_ms=dur, result_summary=res_sum)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_translate_document", "company_document", doc_id, {"target_language": target_language}, access_token)
            return True, f"Đã dịch tài liệu sang {target_language}.", {"translated_text": translated}

        # --- CASE 8: SENTIMENT ---
        if job_type == "sentiment":
            if not api_key:
                raise RuntimeError("Thiếu API Key LLM (GROQ/OpenRouter) để phân tích cảm xúc.")
            from logic.sentiment_analyzer_logic import analyze_sentiment_with_groq

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step="Đang phân tích sắc thái văn bản")
            text_src, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
            if not text_src.strip():
                raise RuntimeError("Tài liệu chưa có văn bản để phân tích cảm xúc.")
            sent_res = asyncio.run(analyze_sentiment_with_groq(api_key, text_src[:8000]))
            if isinstance(sent_res, dict) and sent_res.get("error"):
                raise RuntimeError(sent_res["error"])
            dur = int((time.time() - t0) * 1000)
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành phân tích cảm xúc", duration_ms=dur, result_summary=sent_res)
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(company_id, actor_id, actor_email, "ai_sentiment_document", "company_document", doc_id, {}, access_token)
            return True, "Đã phân tích cảm xúc/sắc thái tài liệu.", sent_res

        # --- CASE 9: Q&A ---
        if job_type == "qna":
            if not api_key:
                raise RuntimeError("Thiếu API Key LLM (GROQ/OpenRouter) để hỏi đáp tài liệu.")
            if not (question or "").strip():
                raise RuntimeError("Vui lòng nhập câu hỏi.")
            from logic.common_processing import generate_groq_response

            update_ai_job(company_id, job_id, access_token, progress_percent=50, current_step="Đang truy vấn LLM cho tài liệu")
            text_src, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)
            if not text_src.strip():
                raise RuntimeError("Tài liệu chưa có nội dung văn bản. Hãy chạy OCR trước.")
            prompt = (
                "Dựa trên nội dung tài liệu doanh nghiệp dưới đây, hãy trả lời chính xác câu hỏi bằng tiếng Việt.\n\n"
                f"=== NỘI DUNG TÀI LIỆU ({doc.get('title') or file_name}) ===\n{text_src[:12000]}\n\n"
                f"=== CÂU HỎI ===\n{question.strip()}"
            )
            answer = asyncio.run(generate_groq_response(api_key, prompt))
            dur = int((time.time() - t0) * 1000)
            update_ai_job(company_id, job_id, access_token, status="completed", progress_percent=100, current_step="Hoàn thành hỏi đáp", duration_ms=dur, result_summary={"question_preview": question[:120]})
            record_company_audit_log(company_id, actor_id, actor_email, "ai_qna_document", "company_document", doc_id, {}, access_token)
            return True, "Đã hoàn thành hỏi đáp tài liệu.", {"answer": answer, "source": doc.get("title") or file_name}

        # --- CASE 10: FULL PIPELINE (Tùy chọn theo quyền hạn) ---
        if job_type == "full_pipeline":
            eff = evaluate_effective_permissions(membership, member_overrides=fetch_company_member_permissions(company_id, str(membership.get("id") or ""), access_token))
            steps = pipeline_steps or ["ocr", "classify", "pii_scan", "summary"]
            outputs: Dict[str, Any] = {"steps_executed": [], "steps_skipped": []}
            doc_text = ""

            # Bước A: OCR / Kiểm tra text layer
            if "ocr" in steps:
                if is_ai_job_cancelled(company_id, job_id, access_token):
                    return False, "Pipeline đã bị hủy.", outputs
                update_ai_job(company_id, job_id, access_token, progress_percent=25, current_step="Bước 1/4: Kiểm tra PDF & OCR văn bản")
                try:
                    doc_text, pg_cnt, used_eng, is_scan = _resolve_text_or_ocr(persist_ocr=True)
                    outputs["ocr"] = {"engine": used_eng, "pages": pg_cnt, "chars": len(doc_text), "is_scanned": is_scan}
                    outputs["steps_executed"].append("ocr")
                except Exception as e_ocr:
                    outputs["ocr_warning"] = mask_sensitive_text(e_ocr)
                    outputs["steps_skipped"].append("ocr")
            else:
                doc_text, _, _, _ = _resolve_text_or_ocr(persist_ocr=False)

            # Bước B: Phân loại tài liệu (PhoBERT hoặc EfficientNetV2B0)
            if "classify" in steps:
                if is_ai_job_cancelled(company_id, job_id, access_token):
                    return False, "Pipeline đã bị hủy.", outputs
                can_cls = eff.get("manage_company") or eff.get("manage_documents") or eff.get("doc_classify") or eff.get("doc_image_classify")
                if can_cls:
                    update_ai_job(company_id, job_id, access_token, progress_percent=55, current_step="Bước 2/4: Phân loại tài liệu (PhoBERT / EfficientNet)")
                    try:
                        if classifier_engine == "efficientnet":
                            from PIL import Image
                            from logic.local_model_logic import predict_image_type

                            pil_img = Image.open(tmp_in_path) if ext != ".pdf" else None
                            if pil_img is None:
                                from logic.common_processing import convert_pdf_to_images

                                imgs = convert_pdf_to_images(tmp_in_path, poppler_path=poppler_path or None)
                                pil_img = imgs[0] if imgs else None
                            cls_res = predict_image_type(pil_img) if pil_img else {"error": "Không đọc được ảnh PDF."}
                            m_key = "efficientnetv2b0"
                        else:
                            from logic.document_classifier_logic import classify_document_phobert

                            cls_res = classify_document_phobert(doc_text) if doc_text.strip() else {"error": "Văn bản rỗng."}
                            m_key = "phobert"

                        if isinstance(cls_res, dict) and not cls_res.get("error"):
                            lbl = str(cls_res.get("display_label") or cls_res.get("label") or "Khác")
                            _save_classification_row(company_id, doc_id, latest_ver_id, job_id, m_key, lbl, cls_res.get("confidence"), cls_res.get("probabilities") or cls_res.get("details") or {}, actor_id, access_token)
                            outputs["classification"] = {"model": m_key, "label": lbl, "confidence_pct": _normalize_confidence_pct(cls_res.get("confidence"))}
                            outputs["steps_executed"].append("classify")
                        else:
                            outputs["classify_warning"] = (cls_res or {}).get("error") or "Model phân loại chưa sẵn sàng."
                            outputs["steps_skipped"].append("classify")
                    except Exception as e_cls:
                        outputs["classify_warning"] = mask_sensitive_text(e_cls)
                        outputs["steps_skipped"].append("classify")
                else:
                    outputs["steps_skipped"].append("classify(no_perm)")

            # Bước C: Phát hiện PII nhạy cảm
            if "pii_scan" in steps and ext == ".pdf":
                if is_ai_job_cancelled(company_id, job_id, access_token):
                    return False, "Pipeline đã bị hủy.", outputs
                can_pii = eff.get("manage_company") or eff.get("manage_documents") or eff.get("doc_pii_detect") or eff.get("doc_pii_redact")
                if can_pii:
                    update_ai_job(company_id, job_id, access_token, progress_percent=75, current_step="Bước 3/4: Phát hiện thông tin nhạy cảm (PII)")
                    from logic.redaction_logic import PII_PATTERNS, detect_pii_in_pdf

                    report = detect_pii_in_pdf(tmp_in_path, pii_types or list(PII_PATTERNS.keys()))
                    _save_pii_rows(company_id, doc_id, latest_ver_id, job_id, report, actor_id, access_token)
                    outputs["pii_scan"] = {"total": int(report.get("total") or 0), "summary": report.get("summary") or {}}
                    outputs["steps_executed"].append("pii_scan")
                else:
                    outputs["steps_skipped"].append("pii_scan(no_perm)")

            # Bước D: Tóm tắt AI bằng LLM (nếu có API Key)
            if "summary" in steps and api_key and doc_text.strip():
                if is_ai_job_cancelled(company_id, job_id, access_token):
                    return False, "Pipeline đã bị hủy.", outputs
                update_ai_job(company_id, job_id, access_token, progress_percent=90, current_step="Bước 4/4: Tóm tắt tài liệu bằng LLM")
                try:
                    from logic.common_processing import generate_groq_response

                    sum_txt = asyncio.run(
                        generate_groq_response(
                            api_key,
                            f"Tóm tắt ngắn gọn nội dung và mục đích tài liệu bằng tiếng Việt (không nêu số CCCD/STK):\n\n{doc_text[:10000]}",
                            max_tokens=700,
                            temperature=0.2,
                        )
                    )
                    safe_sum = mask_sensitive_text(sum_txt)
                    requests.patch(
                        f"{cfg['url']}/rest/v1/company_documents",
                        headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                        params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                        json={"ai_summary": safe_sum[:2000]},
                        timeout=DEFAULT_TIMEOUT,
                    )
                    outputs["summary"] = safe_sum[:1000]
                    outputs["steps_executed"].append("summary")
                except Exception as e_sum:
                    outputs["summary_warning"] = mask_sensitive_text(e_sum)
                    outputs["steps_skipped"].append("summary")

            dur = int((time.time() - t0) * 1000)
            update_ai_job(
                company_id,
                job_id,
                access_token,
                status="completed",
                progress_percent=100,
                current_step="Hoàn thành quy trình AI",
                duration_ms=dur,
                result_summary=outputs,
            )
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "completed"},
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(
                company_id, actor_id, actor_email, "ai_full_pipeline_document",
                "company_document", doc_id, {"executed": outputs["steps_executed"], "skipped": outputs["steps_skipped"]}, access_token,
            )
            return True, f"Đã chạy xong Pipeline AI ({', '.join(outputs['steps_executed']) or 'không có bước nào'}).", outputs

        raise RuntimeError(f"Chưa hỗ trợ loại tác vụ AI: {job_type}")
    except Exception as exc:
        dur = int((time.time() - t0) * 1000)
        err_clean = mask_sensitive_text(str(exc))
        if not is_ai_job_cancelled(company_id, job_id, access_token):
            update_ai_job(
                company_id,
                job_id,
                access_token,
                status="failed",
                current_step="Lỗi thực thi AI",
                duration_ms=dur,
                error_message=err_clean,
            )
            requests.patch(
                f"{cfg['url']}/rest/v1/company_documents",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
                json={"ai_processing_status": "failed"},
                timeout=DEFAULT_TIMEOUT,
            )
        record_company_audit_log(
            company_id, actor_id, actor_email, f"ai_{job_type}_document",
            "company_document", doc_id, {}, access_token, status="failed", error_message=err_clean,
        )
        return False, err_clean, {"job_id": job_id}
    finally:
        for p in (tmp_in_path, tmp_out_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def retry_failed_or_cancelled_job(
    company_id: str,
    old_job: Dict[str, Any],
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    api_key: str = "",
    poppler_path: str = "",
) -> Tuple[bool, str, Dict[str, Any]]:
    """Thử lại một job ở trạng thái `failed` hoặc `cancelled`, lưu vết `retried_from_job_id`."""
    if not old_job or old_job.get("status") not in ("failed", "cancelled"):
        return False, "Chỉ có thể thử lại tác vụ ở trạng thái Thất bại hoặc Đã hủy.", {}
    return execute_ai_pipeline(
        company_id=company_id,
        doc=doc,
        membership=membership,
        job_type=str(old_job.get("job_type") or "ocr"),
        access_token=access_token,
        actor_id=actor_id,
        actor_email=actor_email,
        api_key=api_key,
        poppler_path=poppler_path,
        retried_from_job_id=str(old_job.get("id") or ""),
    )


# =========================================================
# 3. HỎI ĐÁP ĐA TÀI LIỆU FAISS + SENTENCE TRANSFORMERS (CÔ LẬP TENANT)
# =========================================================

def filter_authorized_documents(
    docs: List[Dict[str, Any]],
    company_id: str,
    membership: Optional[Dict[str, Any]],
    user_id: str,
    access_token: str,
    required_action: str = "view",
    group_ids: Optional[Set[str]] = None,
    overrides: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Lọc danh sách tài liệu ở phía máy chủ theo doanh nghiệp và quyền truy cập từng tài liệu."""
    if not docs or not membership or not user_id or not company_id:
        return []
    eligible, _ = is_company_enterprise_eligible(membership)
    if not eligible:
        return []
    authorized: List[Dict[str, Any]] = []
    for d in docs:
        if str(d.get("company_id") or "") != str(company_id):
            continue
        doc_id = str(d.get("id") or "")
        doc_perms = fetch_document_permissions(doc_id, access_token) if access_token and doc_id else []
        if can_access_company_document(
            d,
            membership,
            user_id,
            action=required_action,
            doc_permissions=doc_perms,
            member_overrides=overrides,
            user_group_ids=group_ids,
        ):
            authorized.append(d)
    return authorized


def build_tenant_rag_index(
    company_id: str,
    docs: List[Dict[str, Any]],
    membership: Optional[Dict[str, Any]],
    user_id: str,
    user_email: str,
    access_token: str,
    *,
    poppler_path: str = "",
    embedding_model: Any = None,
    force_rebuild: bool = False,
    group_ids: Optional[Set[str]] = None,
    overrides: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, str, Any, Dict[str, Any]]:
    """
    Xây dựng chỉ mục FAISS dùng Sentence Transformers + LangChain từ các tài liệu
    đã được kiểm tra quyền ở phía máy chủ. Tách biệt cache theo doanh nghiệp & người dùng.
    """
    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        return False, elig_msg, None, {}
    authorized_docs = filter_authorized_documents(
        docs,
        company_id,
        membership,
        user_id,
        access_token,
        required_action="view",
        group_ids=group_ids,
        overrides=overrides,
    )
    if not authorized_docs:
        return False, "Không có tài liệu nào thuộc doanh nghiệp hoặc bạn chưa có quyền truy cập.", None, {}

    sig_src = "|".join(sorted(f"{d.get('id')}:{d.get('current_version_no', 1)}" for d in authorized_docs))
    sig_hash = hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:24]
    cache_key = f"{company_id}:{user_id}:{sig_hash}"

    doc_map = {str(d["id"]): d for d in authorized_docs}
    if not force_rebuild and cache_key in _TENANT_FAISS_CACHE:
        cached = _TENANT_FAISS_CACHE[cache_key]
        return True, f"Đã nạp chỉ mục FAISS từ cache cô lập ({len(authorized_docs)} tài liệu).", cached["vector_store"], {
            "cache_key": cache_key,
            "doc_map": doc_map,
            "chunk_count": cached["chunk_count"],
        }

    from logic.multi_doc_qna_logic import (
        create_vector_store_from_chunks,
        get_embedding_model,
        get_text_chunks,
    )

    docs_payload: List[Dict[str, Any]] = []
    for d in authorized_docs:
        doc_id = str(d.get("id") or "")
        doc_name = str(d.get("title") or d.get("file_name") or doc_id)
        txt = fetch_latest_ocr_text_for_document(company_id, doc_id, access_token)
        if not txt.strip():
            ok_dl, file_bytes, _ = download_company_document(str(d.get("storage_path") or ""), access_token, company_id=company_id)
            if ok_dl and file_bytes:
                ext = os.path.splitext(str(d.get("file_name") or "doc.pdf"))[1].lower() or ".pdf"
                with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tf:
                    tf.write(file_bytes)
                    tmp_p = tf.name
                try:
                    txt, _, _, _ = _extract_document_text_from_bytes(file_bytes, ext, tmp_p, poppler_path=poppler_path)
                except Exception:
                    txt = str(d.get("ocr_preview") or "")
                finally:
                    if os.path.exists(tmp_p):
                        os.remove(tmp_p)
        if not txt.strip():
            txt = str(d.get("ocr_preview") or "")
        if txt.strip():
            docs_payload.append({"doc": d, "name": doc_name, "text": txt})

    if not docs_payload:
        return False, "Các tài liệu được chọn chưa có văn bản. Vui lòng chạy OCR trước.", None, {}

    all_chunks: List[Dict[str, Any]] = []
    for item in docs_payload:
        d = item["doc"]
        doc_chunks = get_text_chunks([{"name": item["name"], "text": item["text"]}])
        for ch in doc_chunks:
            ch["metadata"].update(
                {
                    "company_id": company_id,
                    "document_id": str(d.get("id") or ""),
                    "version_no": int(d.get("current_version_no") or 1),
                    "department_id": str(d.get("department_id") or ""),
                    "visibility": str(d.get("visibility") or "company"),
                }
            )
            all_chunks.append(ch)

    if not all_chunks:
        return False, "Không tạo được chunk văn bản nào để đánh chỉ mục.", None, {}

    emb = embedding_model or get_embedding_model()
    vector_store = create_vector_store_from_chunks(all_chunks, emb)
    _TENANT_FAISS_CACHE[cache_key] = {"vector_store": vector_store, "chunk_count": len(all_chunks)}

    primary_doc_id = str(docs_payload[0]["doc"]["id"])
    ok_j, _, job_row = create_ai_job(
        company_id,
        primary_doc_id,
        None,
        user_id,
        "qna_index",
        "FAISS + SentenceTransformers",
        access_token,
        status="completed",
        progress_percent=100,
        current_step="Đã đánh chỉ mục FAISS cô lập theo quyền",
        metadata={"document_ids": [str(x["doc"]["id"]) for x in docs_payload]},
        result_summary={"indexed_docs": len(docs_payload), "chunks": len(all_chunks)},
    )
    if ok_j and job_row:
        update_ai_job(company_id, str(job_row.get("id")), access_token, status="completed", progress_percent=100, duration_ms=0)

    record_company_audit_log(
        company_id, user_id, user_email, "ai_qna_build_index",
        "company_document", primary_doc_id, {"docs": len(docs_payload), "chunks": len(all_chunks)}, access_token,
    )
    return True, f"Đã đánh chỉ mục {len(docs_payload)} tài liệu ({len(all_chunks)} đoạn văn bản) bằng FAISS.", vector_store, {
        "cache_key": cache_key,
        "doc_map": doc_map,
        "chunk_count": len(all_chunks),
    }


def query_tenant_rag(
    question: str,
    vector_store: Any,
    company_id: str,
    membership: Optional[Dict[str, Any]],
    user_id: str,
    user_email: str,
    access_token: str,
    api_key: str,
    doc_map: Dict[str, Dict[str, Any]],
    *,
    top_k: int = 5,
    lang: str = "Vietnamese",
    group_ids: Optional[Set[str]] = None,
    overrides: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Truy vấn FAISS và LỌC QUYỀN PHÍA MÁY CHỦ trên từng kết quả trước khi đưa vào LLM
    (ngăn rò rỉ dữ liệu nếu vector store dùng chung hoặc quyền bị thu hồi giữa chừng).
    """
    if not (question or "").strip():
        return False, "Vui lòng nhập câu hỏi.", {}
    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        return False, elig_msg, {}
    if vector_store is None:
        return False, "Chưa có chỉ mục FAISS cho doanh nghiệp này.", {}

    from logic.multi_doc_qna_logic import get_answer_from_llm_with_context, search_similar_chunks

    raw_chunks = search_similar_chunks(question.strip(), vector_store, top_k=max(top_k * 2, 6))
    authorized_chunks: List[Dict[str, Any]] = []
    citations: List[Dict[str, Any]] = []
    seen_doc_ids: Set[str] = set()

    for ch in raw_chunks:
        meta = ch.get("metadata") or {}
        if str(meta.get("company_id") or "") != str(company_id):
            continue
        doc_id = str(meta.get("document_id") or "")
        doc = doc_map.get(doc_id)
        if not doc:
            continue
        doc_perms = fetch_document_permissions(doc_id, access_token) if access_token else []
        if not can_access_company_document(
            doc,
            membership,
            user_id,
            action="view",
            doc_permissions=doc_perms,
            member_overrides=overrides,
            user_group_ids=group_ids,
        ):
            continue
        authorized_chunks.append(ch)
        if doc_id not in seen_doc_ids:
            seen_doc_ids.add(doc_id)
            citations.append(
                {
                    "document_id": doc_id,
                    "title": meta.get("source") or doc.get("title") or doc.get("file_name"),
                    "version_no": meta.get("version_no") or doc.get("current_version_no") or 1,
                    "score": float(ch.get("score") or 0.0),
                    "excerpt": mask_sensitive_text(str(ch.get("text") or "")[:240]),
                }
            )
        if len(authorized_chunks) >= top_k:
            break

    if not authorized_chunks:
        return False, "Không tìm thấy đoạn văn bản nào thuộc quyền truy cập của bạn khớp với câu hỏi.", {"citations": [], "chunks": []}

    answer = asyncio.run(get_answer_from_llm_with_context(api_key, question.strip(), authorized_chunks, lang=lang))
    primary_doc_id = citations[0]["document_id"]
    record_company_audit_log(
        company_id, user_id, user_email, "ai_qna_query",
        "company_document", primary_doc_id, {"cited_docs": [c["document_id"] for c in citations]}, access_token,
    )
    return True, "Đã trả lời dựa trên tài liệu được cấp quyền.", {
        "answer": answer,
        "citations": citations,
        "chunks": authorized_chunks,
    }


def build_company_knowledge_graph(
    company_id: str,
    docs: List[Dict[str, Any]],
    membership: Optional[Dict[str, Any]],
    user_id: str,
    user_email: str,
    access_token: str,
    *,
    api_key: str = "",
    poppler_path: str = "",
    use_llm: bool = True,
    group_ids: Optional[Set[str]] = None,
    overrides: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, str, Tuple[Any, Any, Dict[str, Any]]]:
    """Xây dựng Knowledge Graph chỉ từ các tài liệu doanh nghiệp mà người dùng có quyền xem."""
    eligible, elig_msg = is_company_enterprise_eligible(membership)
    if not eligible:
        return False, elig_msg, ([], [], {})
    authorized_docs = filter_authorized_documents(
        docs,
        company_id,
        membership,
        user_id,
        access_token,
        required_action="view",
        group_ids=group_ids,
        overrides=overrides,
    )
    if not authorized_docs:
        return False, "Không có tài liệu doanh nghiệp nào hợp lệ thuộc quyền của bạn.", ([], [], {})

    from logic.graph_logic import (
        build_edges_and_nodes,
        extract_entities_by_llm,
        extract_entities_by_regex,
        merge_entities,
    )

    docs_with_entities: List[Dict[str, Any]] = []
    for d in authorized_docs:
        doc_id = str(d.get("id") or "")
        doc_name = str(d.get("title") or d.get("file_name") or doc_id)
        text = fetch_latest_ocr_text_for_document(company_id, doc_id, access_token)
        method = "stored_ocr"
        if not text.strip():
            ok_dl, file_bytes, _ = download_company_document(str(d.get("storage_path") or ""), access_token, company_id=company_id)
            if ok_dl and file_bytes:
                ext = os.path.splitext(str(d.get("file_name") or "doc.pdf"))[1].lower() or ".pdf"
                with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tf:
                    tf.write(file_bytes)
                    tmp_p = tf.name
                try:
                    text, _, method, _ = _extract_document_text_from_bytes(file_bytes, ext, tmp_p, poppler_path=poppler_path)
                except Exception:
                    text = str(d.get("ocr_preview") or "")
                finally:
                    if os.path.exists(tmp_p):
                        os.remove(tmp_p)
        if not text.strip():
            continue
        regex_entities = extract_entities_by_regex(text)
        llm_entities: Dict[str, List[str]] = {}
        if use_llm and api_key:
            llm_entities = asyncio.run(extract_entities_by_llm(text=text, file_name=doc_name, api_key=api_key))
        entities = merge_entities(regex_entities, llm_entities)
        docs_with_entities.append(
            {
                "file_name": doc_name,
                "text": text,
                "text_length": len(text),
                "extraction_method": method,
                "entities": entities,
            }
        )

    if not docs_with_entities:
        return False, "Không có tài liệu nào có nội dung văn bản để trích xuất thực thể.", ([], [], {})

    nodes, edges, report = build_edges_and_nodes(docs_with_entities)
    primary_doc_id = str(authorized_docs[0]["id"])
    ok_j, _, job_row = create_ai_job(
        company_id,
        primary_doc_id,
        None,
        user_id,
        "knowledge_graph",
        "Knowledge Graph Engine",
        access_token,
        status="completed",
        progress_percent=100,
        current_step="Đã tạo đồ thị tri thức từ kho doanh nghiệp",
        metadata={"document_ids": [str(d["id"]) for d in authorized_docs]},
        result_summary={"node_count": report.get("node_count", 0), "edge_count": report.get("edge_count", 0)},
    )
    if ok_j and job_row:
        update_ai_job(company_id, str(job_row.get("id")), access_token, status="completed", progress_percent=100, duration_ms=0)
    record_company_audit_log(
        company_id, user_id, user_email, "ai_knowledge_graph",
        "company_document", primary_doc_id, {"nodes": report.get("node_count", 0), "edges": report.get("edge_count", 0)}, access_token,
    )
    return True, f"Đã tạo Đồ thị Tri thức từ {len(docs_with_entities)} tài liệu doanh nghiệp.", (nodes, edges, report)


# =========================================================
# 4. QUÉT & CHE PII CÓ LỰA CHỌN CHO TÀI LIỆU DOANH NGHIỆP (NHIỆM VỤ 8)
# =========================================================

def scan_enterprise_pdf_for_pii(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    selected_types: List[str],
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    enable_ocr_for_scanned: bool = True,
) -> Tuple[bool, str, Dict[str, Any], bytes]:
    """Quét PII (hỗ trợ cả OCR cho PDF scan) trên tài liệu doanh nghiệp sau khi kiểm tra quyền."""
    ok_perm, err_perm = _check_doc_action_allowed(
        company_id,
        doc,
        "process",
        membership,
        actor_id,
        access_token,
        required_any_ai_perms=("doc_pii_detect", "doc_pii_redact", "manage_documents"),
    )
    if not ok_perm:
        return False, err_perm, {}, b""

    doc_id = str(doc.get("id") or "")
    file_name = str(doc.get("file_name") or "")
    if not file_name.lower().endswith(".pdf"):
        return False, "Chức năng quét PII tọa độ chỉ hỗ trợ tệp PDF.", {}, b""

    storage_path = str(doc.get("storage_path") or "")
    ok_dl, file_bytes, err_dl = download_company_document(storage_path, access_token, company_id=company_id)
    if not ok_dl or not file_bytes:
        return False, err_dl or "Không thể tải tệp PDF từ Supabase Storage.", {}, b""

    versions = fetch_document_versions(company_id, doc_id, access_token)
    latest_ver_id = str(versions[0]["id"]) if versions else None
    t0 = time.time()
    ok_j, _, job_row = create_ai_job(
        company_id,
        doc_id,
        latest_ver_id,
        actor_id,
        "pii_scan",
        "Regex + Tesseract OCR PII Scanner",
        access_token,
        status="processing",
        progress_percent=30,
        current_step="Đang quét PII từng vị trí trên PDF",
    )
    job_id = str((job_row or {}).get("id") or "") if ok_j else None

    tmp_in = None
    try:
        from logic.redaction_logic import detect_pii_in_pdf

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf:
            tf.write(file_bytes)
            tmp_in = tf.name

        report = detect_pii_in_pdf(
            tmp_in,
            selected_types,
            enable_ocr_for_scanned=enable_ocr_for_scanned,
        )
        _save_pii_rows(company_id, doc_id, latest_ver_id, job_id, report, actor_id, access_token)
        dur = int((time.time() - t0) * 1000)
        summary = {"total": int(report.get("total") or 0), "summary": report.get("summary") or {}}
        if job_id:
            update_ai_job(
                company_id, job_id, access_token,
                status="completed", progress_percent=100, current_step="Hoàn thành quét PII", duration_ms=dur, result_summary=summary,
            )
        record_company_audit_log(
            company_id, actor_id, actor_email, "ai_pii_scan_selective",
            "company_document", doc_id, summary, access_token,
        )
        return True, f"Phát hiện {summary['total']} vị trí thông tin nhạy cảm.", report, file_bytes
    except Exception as exc:
        err_clean = mask_sensitive_text(str(exc))
        if job_id:
            update_ai_job(company_id, job_id, access_token, status="failed", error_message=err_clean)
        return False, err_clean, {}, file_bytes
    finally:
        if tmp_in and os.path.exists(tmp_in):
            try:
                os.remove(tmp_in)
            except OSError:
                pass


def apply_selective_redaction_for_enterprise_doc(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    selected_findings: List[Dict[str, Any]],
    fill_color: Tuple[float, float, float],
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    input_pdf_bytes: Optional[bytes] = None,
    scrub_metadata: bool = True,
) -> Tuple[bool, str, Dict[str, Any], bytes, Optional[Dict[str, Any]]]:
    """
    Áp dụng che thông tin nhạy cảm theo đúng các vị trí đã chọn, tạo PHIÊN BẢN MỚI
    trên Supabase Storage (không ghi đè bản gốc) và ghi đầy đủ log vị trí + phiên bản.
    """
    ok_perm, err_perm = _check_doc_action_allowed(
        company_id,
        doc,
        "process",
        membership,
        actor_id,
        access_token,
        required_any_ai_perms=("doc_pii_redact", "manage_documents"),
    )
    if not ok_perm:
        return False, err_perm, {}, b"", None

    active_items = [f for f in (selected_findings or []) if f.get("selected", True)]
    if not active_items:
        return False, "Vui lòng chọn ít nhất một vị trí thông tin nhạy cảm để che.", {}, b"", None

    doc_id = str(doc.get("id") or "")
    file_name = str(doc.get("file_name") or "document.pdf")
    storage_path = str(doc.get("storage_path") or "")

    file_bytes = input_pdf_bytes
    if not file_bytes:
        ok_dl, dl_bytes, err_dl = download_company_document(storage_path, access_token, company_id=company_id)
        if not ok_dl or not dl_bytes:
            return False, err_dl or "Không thể tải tài liệu nguồn để che.", {}, b"", None
        file_bytes = dl_bytes

    versions = fetch_document_versions(company_id, doc_id, access_token)
    source_ver_id = str(versions[0]["id"]) if versions else None
    t0 = time.time()
    ok_j, _, job_row = create_ai_job(
        company_id,
        doc_id,
        source_ver_id,
        actor_id,
        "redact",
        "PyMuPDF Selective Redaction",
        access_token,
        status="processing",
        progress_percent=40,
        current_step="Đang xóa vĩnh viễn các vị trí đã chọn trên PDF",
    )
    job_id = str((job_row or {}).get("id") or "") if ok_j else None

    tmp_in = None
    tmp_out = None
    cfg = get_supabase_config()
    try:
        from logic.redaction_logic import redact_pdf_by_findings

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf_in:
            tf_in.write(file_bytes)
            tmp_in = tf_in.name
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf_out:
            tmp_out = tf_out.name

        report = redact_pdf_by_findings(
            input_path=tmp_in,
            output_path=tmp_out,
            selected_findings=active_items,
            fill_color=fill_color,
            scrub_metadata=scrub_metadata,
        )
        total_redacted = int(report.get("total_redacted") or 0)
        if total_redacted <= 0 or not os.path.exists(tmp_out):
            raise RuntimeError("Không có vị trí nào được che trên PDF (kiểm tra lại tọa độ chọn).")

        with open(tmp_out, "rb") as rf:
            redacted_bytes = rf.read()

        selected_types = sorted({str(i.get("type") or "other") for i in active_items})
        base_name = os.path.splitext(file_name)[0]
        ok_v, msg_v, ver_row = upload_new_document_version(
            company_id=company_id,
            doc=doc,
            membership=membership,
            file_name=f"{base_name}_redacted.pdf",
            file_bytes=redacted_bytes,
            mime_type="application/pdf",
            change_note=f"Che có lựa chọn {total_redacted} vị trí PII ({', '.join(selected_types)})",
            access_token=access_token,
            actor_id=actor_id,
            actor_email=actor_email,
            is_redacted_version=True,
            bypass_perm_check=True,
        )
        if not ok_v:
            raise RuntimeError(f"Che PDF thành công nhưng lưu phiên bản mới thất bại: {msg_v}")

        new_ver_id = str((ver_row or {}).get("id") or "") or None
        new_storage_path = str((ver_row or {}).get("storage_path") or storage_path)
        positions_log = report.get("selected_positions") or []

        requests.post(
            f"{cfg['url']}/rest/v1/document_redaction_logs",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            json={
                "company_id": company_id,
                "document_id": doc_id,
                "source_version_id": source_ver_id,
                "redacted_version_id": new_ver_id,
                "job_id": job_id,
                "redacted_storage_path": new_storage_path,
                "redacted_types": selected_types,
                "total_redacted_items": total_redacted,
                "page_numbers": [int(p) for p, cnt in (report.get("pages") or {}).items() if cnt],
                "selected_positions": positions_log[:200],
                "verification_report": report.get("verification") or {},
                "status": "success",
                "executed_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )

        dur = int((time.time() - t0) * 1000)
        summary = {"total_redacted": total_redacted, "source_version_id": source_ver_id, "redacted_version_id": new_ver_id}
        if job_id:
            update_ai_job(
                company_id, job_id, access_token,
                status="completed", progress_percent=100, current_step="Hoàn thành che PDF & lưu phiên bản mới", duration_ms=dur, result_summary=summary,
            )
        record_company_audit_log(
            company_id, actor_id, actor_email, "ai_redact_selective_document",
            "company_document", doc_id, summary, access_token,
        )
        return True, f"Đã che vĩnh viễn {total_redacted} vị trí và lưu phiên bản mới.", report, redacted_bytes, ver_row
    except Exception as exc:
        err_clean = mask_sensitive_text(str(exc))
        if job_id:
            update_ai_job(company_id, job_id, access_token, status="failed", error_message=err_clean)
        return False, err_clean, {}, b"", None
    finally:
        for p in (tmp_in, tmp_out):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

