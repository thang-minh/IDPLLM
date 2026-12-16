# logic/version_manager_logic.py
import os
import re
import json
from datetime import datetime
import shutil # For restoring
from typing import Optional

# Thư mục gốc để lưu các phiên bản, có thể cấu hình qua .env nếu muốn
VERSIONS_ROOT_DIR = "document_versions"
os.makedirs(VERSIONS_ROOT_DIR, exist_ok=True)


def _sanitize_segment(value: str, fallback: str = "doc") -> str:
    """Làm sạch tên thư mục/tên phiên bản để ngăn path traversal."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value or "").strip())
    cleaned = cleaned.strip("._")
    if not cleaned or cleaned in (".", ".."):
        return fallback
    return cleaned


def get_doc_versions_path(doc_id: str, tenant_scope: Optional[str] = None) -> str:
    """Trả về đường dẫn đến thư mục chứa các phiên bản của một doc_id (cô lập theo tenant nếu có)."""
    safe_doc = _sanitize_segment(doc_id, fallback="unknown_doc")
    if tenant_scope:
        safe_scope = _sanitize_segment(tenant_scope, fallback="default_tenant")
        return os.path.join(VERSIONS_ROOT_DIR, safe_scope, safe_doc)
    return os.path.join(VERSIONS_ROOT_DIR, doc_id)


def save_version(
    doc_id: str,
    file_data: Optional[bytes] = None,
    metadata: Optional[dict] = None,
    analysis_results: dict = None,
    *,
    pdf_bytes: Optional[bytes] = None,
    tenant_scope: Optional[str] = None,
) -> str:
    """
    Lưu một phiên bản mới của tài liệu.
    Tạo một thư mục con với timestamp là tên.
    Lưu file PDF, file metadata.json, và file analysis.json (nếu có).
    """
    payload = file_data if file_data is not None else pdf_bytes
    if not doc_id or not doc_id.strip():
        raise ValueError("Document ID không được để trống.")
    if not payload:
        raise ValueError("Dữ liệu file PDF không được rỗng.")

    doc_path = get_doc_versions_path(doc_id, tenant_scope=tenant_scope)
    os.makedirs(doc_path, exist_ok=True)

    version_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    version_dir = os.path.join(doc_path, version_timestamp)
    os.makedirs(version_dir, exist_ok=True)

    meta_copy = dict(metadata or {})
    # Lưu file PDF
    pdf_filename = meta_copy.get("original_filename", f"{doc_id}.pdf")
    # Đảm bảo tên file an toàn
    safe_pdf_filename = "".join(c if c.isalnum() or c in ['.', '_', '-'] else '_' for c in pdf_filename)
    if not safe_pdf_filename.lower().endswith(".pdf"):
        safe_pdf_filename += ".pdf"

    pdf_path = os.path.join(version_dir, safe_pdf_filename)
    with open(pdf_path, "wb") as f:
        f.write(payload)

    # Lưu metadata
    meta_copy["_version_id"] = version_timestamp
    meta_copy["_pdf_filename"] = safe_pdf_filename
    if tenant_scope:
        meta_copy["_tenant_scope"] = _sanitize_segment(tenant_scope, fallback="default_tenant")
    metadata_path = os.path.join(version_dir, "metadata.json")
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(meta_copy, f, ensure_ascii=False, indent=4)

    # Lưu kết quả phân tích (nếu có)
    if analysis_results:
        analysis_path = os.path.join(version_dir, "analysis.json")
        with open(analysis_path, "w", encoding="utf-8") as f:
            json.dump(analysis_results, f, ensure_ascii=False, indent=4)

    return version_timestamp


def list_versions(doc_id: str, tenant_scope: Optional[str] = None) -> list:
    """Liệt kê các ID phiên bản (timestamp) đã lưu cho một doc_id, sắp xếp mới nhất trước."""
    if not doc_id or not doc_id.strip():
        return []
    doc_path = get_doc_versions_path(doc_id, tenant_scope=tenant_scope)
    if not os.path.exists(doc_path):
        return []

    versions = [d for d in os.listdir(doc_path) if os.path.isdir(os.path.join(doc_path, d))]
    versions.sort(reverse=True)
    return versions


def load_version(doc_id: str, version_id: str, tenant_scope: Optional[str] = None) -> dict:
    """
    Tải thông tin của một phiên bản cụ thể.
    Trả về dict chứa "metadata", "analysis" (nếu có), và "pdf_path".
    """
    if not doc_id or not doc_id.strip() or not version_id or not version_id.strip():
        raise ValueError("Document ID và Version ID không được để trống.")

    safe_ver = _sanitize_segment(version_id, fallback="invalid")
    version_dir = os.path.join(
        get_doc_versions_path(doc_id, tenant_scope=tenant_scope),
        safe_ver if tenant_scope else version_id,
    )
    if not os.path.exists(version_dir) or not os.path.isdir(version_dir):
        raise FileNotFoundError(f"Không tìm thấy thư mục phiên bản: {version_dir}")

    data = {}
    metadata_path = os.path.join(version_dir, "metadata.json")
    if os.path.exists(metadata_path):
        with open(metadata_path, "r", encoding="utf-8") as f:
            data["metadata"] = json.load(f)
    else:
        data["metadata"] = {"error": "Không tìm thấy file metadata.json"}

    analysis_path = os.path.join(version_dir, "analysis.json")
    if os.path.exists(analysis_path):
        with open(analysis_path, "r", encoding="utf-8") as f:
            data["analysis"] = json.load(f)
    else:
        data["analysis"] = None

    pdf_filename_in_meta = data.get("metadata", {}).get("_pdf_filename")
    if pdf_filename_in_meta:
        data["pdf_path"] = os.path.join(version_dir, pdf_filename_in_meta)
    else:
        found_pdf = [f for f in os.listdir(version_dir) if f.lower().endswith(".pdf")]
        if found_pdf:
            data["pdf_path"] = os.path.join(version_dir, found_pdf[0])
        else:
            data["pdf_path"] = None
            data["metadata"]["error"] = data["metadata"].get("error", "") + " Không tìm thấy file PDF."

    if not data.get("pdf_path") or not os.path.exists(data["pdf_path"]):
        data["pdf_path"] = None

    return data


def restore_version(
    doc_id: str,
    version_id: str,
    restore_base_path: str = "./restored_documents",
    tenant_scope: Optional[str] = None,
) -> str:
    """
    Phục hồi một phiên bản PDF ra một đường dẫn cụ thể.
    Tạo thư mục restore_base_path (và scope nếu có) nếu chưa có.
    """
    if not doc_id or not doc_id.strip() or not version_id or not version_id.strip():
        raise ValueError("Document ID và Version ID không được để trống.")

    version_data = load_version(doc_id, version_id, tenant_scope=tenant_scope)
    pdf_path_to_restore = version_data.get("pdf_path")

    if not pdf_path_to_restore or not os.path.exists(pdf_path_to_restore):
        raise FileNotFoundError(f"Không tìm thấy file PDF của phiên bản {version_id} cho tài liệu {doc_id}.")

    target_dir = (
        os.path.join(restore_base_path, _sanitize_segment(tenant_scope, fallback="default_tenant"))
        if tenant_scope
        else restore_base_path
    )
    os.makedirs(target_dir, exist_ok=True)

    original_filename = version_data.get("metadata", {}).get("_pdf_filename", f"{doc_id}_{version_id}.pdf")
    restore_filename = f"RESTORED_{_sanitize_segment(version_id, 'v')}_{os.path.basename(original_filename)}"

    destination_path = os.path.join(target_dir, restore_filename)

    try:
        shutil.copy2(pdf_path_to_restore, destination_path)
        return destination_path
    except Exception as e:
        raise IOError(f"Lỗi khi sao chép file để phục hồi: {e}")