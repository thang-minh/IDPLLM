# logic/company_document_service.py
"""
Dịch vụ Quản lý Tài liệu Doanh nghiệp (Nhiệm vụ 6):
- Kho tài liệu & Tìm kiếm/Lọc đa tiêu chí theo doanh nghiệp
- Danh mục tài liệu (document_categories) & Loại tài liệu (document_types)
- Nhóm nhân viên (company_groups / company_group_members)
- Phân quyền tài liệu 7 quyền (view, download, edit, upload_version, delete, share, process)
- Quản lý phiên bản không ghi đè trên Storage + DB + tích hợp version_manager_logic
- Tích hợp xử lý AI & lưu vết kết quả (OCR, Phân loại, Form, PII, Redaction, Q&A)
"""

import asyncio
from datetime import datetime, timezone
import difflib
import os
import tempfile
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from logic.company_service import (
    _check_actor_any_perm,
    _storage_headers,
    download_company_document,
    fetch_company_member_permissions,
    fetch_document_permissions,
    grant_document_permission,
    record_company_audit_log,
)
from logic.security_service import (
    can_access_company_document,
    evaluate_effective_permissions,
    is_valid_company_storage_path,
    mask_sensitive_text,
    sanitize_storage_filename,
    validate_company_upload,
)
from logic.supabase_service import DEFAULT_TIMEOUT, _public_headers, get_supabase_config


DEFAULT_CATEGORY_PRESETS: List[Dict[str, str]] = [
    {"code": "ho_so_nhan_su", "name": "Hồ sơ nhân sự", "description": "Sơ yếu lý lịch, hồ sơ tuyển dụng, quyết định nhân sự."},
    {"code": "hop_dong_lao_dong", "name": "Hợp đồng lao động", "description": "Hợp đồng lao động, phụ lục hợp đồng, cam kết bảo mật."},
    {"code": "ho_so_khach_hang", "name": "Hồ sơ khách hàng", "description": "Hợp đồng dịch vụ, chứng từ định danh và hồ sơ khách hàng."},
    {"code": "tai_lieu_ke_toan", "name": "Tài liệu kế toán", "description": "Hóa đơn GTGT, phiếu thu chi, báo cáo tài chính và chứng từ thuế."},
    {"code": "ho_so_phap_ly", "name": "Hồ sơ pháp lý", "description": "Giấy phép kinh doanh, biên bản họp, công văn pháp lý."},
    {"code": "tai_lieu_noi_bo", "name": "Tài liệu nội bộ", "description": "Quy trình vận hành, quy chế, thông báo nội bộ."},
    {"code": "tai_lieu_khac", "name": "Tài liệu khác", "description": "Các loại tài liệu khác chưa phân nhóm."},
]


AI_ACTION_PERMISSION_MAP: Dict[str, Tuple[str, ...]] = {
    "ocr": ("doc_ocr_extract", "manage_documents"),
    "classify": ("doc_classify", "doc_image_classify", "manage_documents"),
    "form_extract": ("doc_form_extract", "manage_documents"),
    "pii_scan": ("doc_pii_detect", "doc_pii_redact", "manage_documents"),
    "redact": ("doc_pii_redact", "manage_documents"),
    "qna": ("doc_qna_graph", "manage_documents"),
}


# =========================================================
# 1. DANH MỤC & LOẠI TÀI LIỆU
# =========================================================

def fetch_document_categories(
    company_id: str,
    access_token: str,
    active_only: bool = True,
) -> List[Dict[str, Any]]:
    if not company_id or not access_token:
        return []
    cfg = get_supabase_config()
    params: Dict[str, Any] = {
        "company_id": f"eq.{company_id}",
        "select": "*",
        "order": "name.asc",
    }
    if active_only:
        params["is_active"] = "eq.true"
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_categories",
            headers=_public_headers(access_token),
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_document_types(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    if not company_id or not access_token:
        return []
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_types",
            headers=_public_headers(access_token),
            params={
                "or": f"(company_id.is.null,company_id.eq.{company_id})",
                "is_active": "eq.true",
                "select": "*",
                "order": "is_system.desc,name.asc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def seed_default_categories(
    company_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str, int]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_category_manage", "manage_documents"), "Khởi tạo danh mục tài liệu"
    )
    if not ok_perm:
        return False, err_perm, 0

    existing = fetch_document_categories(company_id, access_token, active_only=False)
    existing_names = {str(c.get("name") or "").strip().lower() for c in existing}
    to_insert = [
        {
            "company_id": company_id,
            "name": item["name"],
            "code": item["code"],
            "description": item["description"],
            "is_active": True,
            "created_by": actor_id or None,
        }
        for item in DEFAULT_CATEGORY_PRESETS
        if item["name"].strip().lower() not in existing_names
    ]
    if not to_insert:
        return True, "Các danh mục mẫu đã tồn tại đầy đủ.", 0

    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/document_categories",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            json=to_insert,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "seed_document_categories",
                "document_category", company_id, {"inserted_count": len(to_insert)}, access_token,
            )
            return True, f"Đã khởi tạo {len(to_insert)} danh mục tài liệu mẫu.", len(to_insert)
        return False, f"Không thể khởi tạo danh mục (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}", 0
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}", 0


def create_document_category(
    company_id: str,
    name: str,
    code: str,
    description: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
    parent_id: Optional[str] = None,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_category_manage", "manage_documents"), "Tạo danh mục tài liệu"
    )
    if not ok_perm:
        return False, err_perm
    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return False, "Tên danh mục phải có ít nhất 2 ký tự."

    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/document_categories",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "parent_id": parent_id or None,
                "name": clean_name,
                "code": (code or "").strip() or None,
                "description": (description or "").strip() or None,
                "is_active": True,
                "created_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            row = (resp.json() or [{}])[0]
            record_company_audit_log(
                company_id, actor_id, actor_email, "create_document_category",
                "document_category", str(row.get("id") or ""), {"name": clean_name}, access_token,
            )
            return True, f"Đã tạo danh mục '{clean_name}'."
        return False, f"Tạo danh mục thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def update_document_category(
    company_id: str,
    category_id: str,
    name: str,
    description: str,
    is_active: bool,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_category_manage", "manage_documents"), "Cập nhật danh mục tài liệu"
    )
    if not ok_perm:
        return False, err_perm
    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return False, "Tên danh mục phải có ít nhất 2 ký tự."

    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/document_categories",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{category_id}", "company_id": f"eq.{company_id}"},
            json={
                "name": clean_name,
                "description": (description or "").strip() or None,
                "is_active": bool(is_active),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "update_document_category",
                "document_category", category_id, {"name": clean_name, "is_active": bool(is_active)}, access_token,
            )
            return True, f"Đã cập nhật danh mục '{clean_name}'."
        return False, f"Cập nhật danh mục thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def delete_document_category(
    company_id: str,
    category_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_category_manage", "manage_documents"), "Xóa danh mục tài liệu"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/document_categories",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{category_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "delete_document_category",
                "document_category", category_id, {}, access_token,
            )
            return True, "Đã xóa danh mục tài liệu."
        return False, f"Không thể xóa danh mục (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# 2. NHÓM NHÂN VIÊN (COMPANY GROUPS) CHO ACL TÀI LIỆU
# =========================================================

def fetch_company_groups(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    if not company_id or not access_token:
        return []
    cfg = get_supabase_config()
    try:
        grp_resp = requests.get(
            f"{cfg['url']}/rest/v1/company_groups",
            headers=_public_headers(access_token),
            params={"company_id": f"eq.{company_id}", "select": "*", "order": "name.asc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if grp_resp.status_code != 200:
            return []
        groups = grp_resp.json() or []
        mem_resp = requests.get(
            f"{cfg['url']}/rest/v1/company_group_members",
            headers=_public_headers(access_token),
            params={"company_id": f"eq.{company_id}", "select": "id,group_id,user_id,added_by,created_at"},
            timeout=DEFAULT_TIMEOUT,
        )
        members_by_group: Dict[str, List[Dict[str, Any]]] = {}
        if mem_resp.status_code == 200:
            for row in mem_resp.json() or []:
                members_by_group.setdefault(str(row.get("group_id")), []).append(row)
        for g in groups:
            g["members"] = members_by_group.get(str(g.get("id")), [])
        return groups
    except requests.RequestException:
        return []


def fetch_my_company_group_ids(company_id: str, user_id: str, access_token: str) -> Set[str]:
    if not company_id or not user_id or not access_token:
        return set()
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_group_members",
            headers=_public_headers(access_token),
            params={"company_id": f"eq.{company_id}", "user_id": f"eq.{user_id}", "select": "group_id"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return {str(r["group_id"]) for r in resp.json() if r.get("group_id")}
    except requests.RequestException:
        pass
    return set()


def create_company_group(
    company_id: str,
    name: str,
    description: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token,
        ("manage_employees", "manage_documents", "doc_share"),
        "Tạo nhóm nhân viên",
    )
    if not ok_perm:
        return False, err_perm
    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return False, "Tên nhóm phải có ít nhất 2 ký tự."
    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_groups",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "name": clean_name,
                "description": (description or "").strip() or None,
                "created_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            row = (resp.json() or [{}])[0]
            record_company_audit_log(
                company_id, actor_id, actor_email, "create_company_group",
                "company_group", str(row.get("id") or ""), {"name": clean_name}, access_token,
            )
            return True, f"Đã tạo nhóm nhân viên '{clean_name}'."
        return False, f"Tạo nhóm thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def delete_company_group(
    company_id: str,
    group_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token,
        ("manage_employees", "manage_documents", "doc_share"),
        "Xóa nhóm nhân viên",
    )
    if not ok_perm:
        return False, err_perm
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_groups",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{group_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "delete_company_group",
                "company_group", group_id, {}, access_token,
            )
            return True, "Đã xóa nhóm nhân viên."
        return False, f"Xóa nhóm thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def add_user_to_company_group(
    company_id: str,
    group_id: str,
    target_user_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token,
        ("manage_employees", "manage_documents", "doc_share"),
        "Thêm thành viên vào nhóm",
    )
    if not ok_perm:
        return False, err_perm
    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_group_members",
            headers={**_public_headers(access_token), "Prefer": "resolution=merge-duplicates,return=minimal"},
            params={"on_conflict": "group_id,user_id"},
            json={
                "company_id": company_id,
                "group_id": group_id,
                "user_id": target_user_id,
                "added_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "add_group_member",
                "company_group", group_id, {"target_user_id": target_user_id}, access_token,
            )
            return True, "Đã thêm nhân viên vào nhóm."
        return False, f"Không thể thêm thành viên (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def remove_user_from_company_group(
    company_id: str,
    group_id: str,
    target_user_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token,
        ("manage_employees", "manage_documents", "doc_share"),
        "Xóa thành viên khỏi nhóm",
    )
    if not ok_perm:
        return False, err_perm
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_group_members",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"company_id": f"eq.{company_id}", "group_id": f"eq.{group_id}", "user_id": f"eq.{target_user_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "remove_group_member",
                "company_group", group_id, {"target_user_id": target_user_id}, access_token,
            )
            return True, "Đã xóa nhân viên khỏi nhóm."
        return False, f"Không thể xóa thành viên khỏi nhóm (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# 3. KHO TÀI LIỆU & LỌC ĐA TIÊU CHÍ + KIỂM TRA QUYỀN TÀI LIỆU
# =========================================================

def _check_doc_action_allowed(
    company_id: str,
    doc: Dict[str, Any],
    action: str,
    membership: Optional[Dict[str, Any]],
    actor_id: str,
    access_token: str,
    required_any_ai_perms: Optional[Tuple[str, ...]] = None,
) -> Tuple[bool, str]:
    """
    Kiểm tra đồng thời:
    1) Membership đang hoạt động + đúng doanh nghiệp
    2) Quyền ở cấp vai trò / ghi đè thành viên
    3) Quyền ACL ở cấp tài liệu (user / role / department / group)
    """
    if not doc or not membership or not actor_id:
        return False, "Thiếu thông tin phiên làm việc hoặc tài liệu."

    doc_id = str(doc.get("id") or "")
    doc_perms = fetch_document_permissions(doc_id, access_token) if doc_id else []
    group_ids = fetch_my_company_group_ids(company_id, actor_id, access_token)

    member_id = str(membership.get("id") or "")
    overrides = fetch_company_member_permissions(company_id, member_id, access_token) if member_id else []

    if not can_access_company_document(
        doc,
        membership,
        actor_id,
        action=action,
        doc_permissions=doc_perms,
        member_overrides=overrides,
        user_group_ids=group_ids,
    ):
        return False, f"⛔ Bạn không có quyền '{action}' trên tài liệu này."

    if required_any_ai_perms:
        eff = evaluate_effective_permissions(membership, member_overrides=overrides)
        if not (eff.get("manage_company") or eff.get("manage_documents")):
            role_id = membership.get("role_id") or (membership.get("company_roles") or {}).get("id")
            dept_id = membership.get("department_id")
            explicit_process = any(
                bool(dp.get("can_process"))
                and (
                    (dp.get("target_type") == "user" and dp.get("target_id") == actor_id)
                    or (dp.get("target_type") == "role" and role_id and dp.get("target_id") == role_id)
                    or (dp.get("target_type") == "department" and dept_id and dp.get("target_id") == dept_id)
                    or (dp.get("target_type") == "group" and str(dp.get("target_id")) in group_ids)
                )
                for dp in doc_perms
            )
            has_specific_role_perm = any(eff.get(k, False) for k in required_any_ai_perms)
            if not has_specific_role_perm and not explicit_process:
                return False, f"⛔ Vai trò của bạn chưa được cấp quyền AI ({', '.join(required_any_ai_perms)})."

    return True, ""


def fetch_company_documents_filtered(
    company_id: str,
    access_token: str,
    search_query: str = "",
    category_id: str = "",
    document_type_id: str = "",
    department_id: str = "",
    uploaded_by: str = "",
    visibility: str = "",
) -> List[Dict[str, Any]]:
    if not company_id or not access_token:
        return []
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_documents",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "status": "neq.deleted",
                "select": "id,company_id,department_id,uploaded_by,title,file_name,mime_type,file_size,storage_path,"
                          "doc_category,category_id,document_type_id,current_version_no,status,ai_processing_status,"
                          "classification_label,classification_confidence,ai_summary,ocr_preview,visibility,created_at,updated_at,"
                          "departments(name),user_profiles!company_documents_uploaded_by_fkey(email,full_name),document_categories(name),document_types(name,code)",
                "order": "created_at.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        rows = resp.json() if resp.status_code == 200 else []
    except requests.RequestException:
        rows = []

    q = (search_query or "").strip().lower()
    filtered: List[Dict[str, Any]] = []
    for r in rows or []:
        if category_id and str(r.get("category_id") or "") != category_id:
            continue
        if document_type_id and str(r.get("document_type_id") or "") != document_type_id:
            continue
        if department_id and str(r.get("department_id") or "") != department_id:
            continue
        if uploaded_by and str(r.get("uploaded_by") or "") != uploaded_by:
            continue
        if visibility and str(r.get("visibility") or "") != visibility:
            continue
        if q:
            haystack = " ".join(
                [
                    str(r.get("title") or ""),
                    str(r.get("file_name") or ""),
                    str(r.get("classification_label") or ""),
                    str(r.get("doc_category") or ""),
                    str((r.get("document_categories") or {}).get("name") or ""),
                    str((r.get("document_types") or {}).get("name") or ""),
                    str(r.get("ocr_preview") or ""),
                ]
            ).lower()
            if q not in haystack:
                continue
        filtered.append(r)
    return filtered


def update_company_document_metadata(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    updates: Dict[str, Any],
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm = _check_doc_action_allowed(
        company_id, doc, "edit", membership, actor_id, access_token
    )
    if not ok_perm:
        return False, err_perm

    allowed_fields = {"title", "category_id", "document_type_id", "department_id", "doc_category", "ai_summary"}
    payload = {k: v for k, v in (updates or {}).items() if k in allowed_fields}
    if "title" in payload and not str(payload["title"] or "").strip():
        return False, "Tiêu đề tài liệu không được để trống."
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()

    doc_id = str(doc.get("id") or "")
    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/company_documents",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "edit_document_metadata",
                "company_document", doc_id, {"fields": sorted(payload.keys())}, access_token,
            )
            return True, "Đã cập nhật thông tin tài liệu."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:160])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def revoke_document_permission(
    company_id: str,
    document_id: str,
    permission_row_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_share", "manage_documents"), "Thu hồi quyền tài liệu"
    )
    if not ok_perm:
        return False, err_perm
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_document_permissions",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{permission_row_id}", "company_id": f"eq.{company_id}", "document_id": f"eq.{document_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "revoke_document_permission",
                "company_document", document_id, {"permission_row_id": permission_row_id}, access_token,
            )
            return True, "Đã thu hồi quyền truy cập."
        return False, f"Thu hồi quyền thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# 4. QUẢN LÝ PHIÊN BẢN TÀI LIỆU (KHÔNG GHI ĐÈ PHIÊN BẢN CŨ)
# =========================================================

def fetch_document_versions(
    company_id: str,
    document_id: str,
    access_token: str,
) -> List[Dict[str, Any]]:
    if not company_id or not document_id or not access_token:
        return []
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/document_versions",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "document_id": f"eq.{document_id}",
                "select": "*,user_profiles(email,full_name)",
                "order": "version_number.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def upload_new_document_version(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    file_name: str,
    file_bytes: bytes,
    mime_type: str,
    change_note: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
    *,
    is_redacted_version: bool = False,
    bypass_perm_check: bool = False,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    doc_id = str(doc.get("id") or "")
    if not bypass_perm_check:
        ok_perm, err_perm = _check_doc_action_allowed(
            company_id, doc, "upload_version", membership, actor_id, access_token
        )
        if not ok_perm:
            return False, err_perm, None

    ok_val, err_val, clean_mime, sha256_hex = validate_company_upload(file_name, file_bytes, mime_type)
    if not ok_val:
        return False, err_val, None

    existing_versions = fetch_document_versions(company_id, doc_id, access_token)
    max_ver = max([int(v.get("version_number") or 0) for v in existing_versions] or [int(doc.get("current_version_no") or 1)])
    next_ver = max_ver + 1

    safe_name = sanitize_storage_filename(file_name)
    storage_path = f"{company_id}/{doc_id}/v{next_ver}_{safe_name}"
    if not is_valid_company_storage_path(company_id, storage_path):
        return False, "Đường dẫn phiên bản không hợp lệ.", None

    cfg = get_supabase_config()
    try:
        up_resp = requests.post(
            f"{cfg['url']}/storage/v1/object/company-documents/{storage_path}",
            headers=_storage_headers(access_token, content_type=clean_mime or "application/octet-stream"),
            data=file_bytes,
            timeout=30,
        )
        if up_resp.status_code not in (200, 201):
            return False, f"Upload Storage thất bại (HTTP {up_resp.status_code}): {mask_sensitive_text(up_resp.text[:160])}", None

        ver_resp = requests.post(
            f"{cfg['url']}/rest/v1/document_versions",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "document_id": doc_id,
                "version_number": next_ver,
                "storage_bucket": "company-documents",
                "storage_path": storage_path,
                "file_name": safe_name,
                "mime_type": clean_mime,
                "file_size": len(file_bytes),
                "checksum_sha256": sha256_hex,
                "change_note": (change_note or "").strip() or f"Cập nhật phiên bản v{next_ver}",
                "is_redacted_version": bool(is_redacted_version),
                "created_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if ver_resp.status_code not in (200, 201) or not ver_resp.json():
            requests.delete(
                f"{cfg['url']}/storage/v1/object/company-documents/{storage_path}",
                headers=_storage_headers(access_token),
                timeout=10,
            )
            return False, f"Lưu bản ghi phiên bản thất bại (HTTP {ver_resp.status_code}).", None

        ver_row = ver_resp.json()[0]

        requests.patch(
            f"{cfg['url']}/rest/v1/company_documents",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{doc_id}", "company_id": f"eq.{company_id}"},
            json={
                "current_version_no": next_ver,
                "storage_path": storage_path,
                "file_name": safe_name,
                "mime_type": clean_mime,
                "file_size": len(file_bytes),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            timeout=DEFAULT_TIMEOUT,
        )

        # Tái sử dụng logic/version_manager_logic để ghi snapshot bản cục bộ theo tenant nếu là PDF
        if safe_name.lower().endswith(".pdf"):
            try:
                from logic.version_manager_logic import save_version as save_local_version

                save_local_version(
                    doc_id=doc_id,
                    file_data=file_bytes,
                    metadata={
                        "original_filename": safe_name,
                        "cloud_version": next_ver,
                        "change_note": change_note,
                        "updated_by": actor_email,
                        "sha256": sha256_hex,
                    },
                    tenant_scope=f"company_{company_id}",
                )
            except Exception:
                pass

        record_company_audit_log(
            company_id, actor_id, actor_email, "upload_document_version",
            "company_document", doc_id,
            {"version_number": next_ver, "file_name": safe_name, "sha256": sha256_hex[:16], "redacted": is_redacted_version},
            access_token,
        )
        return True, f"Đã tạo phiên bản mới v{next_ver} (phiên bản cũ vẫn được giữ nguyên).", ver_row
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}", None


def restore_company_document_version(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    source_version: Dict[str, Any],
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_dl_perm, err_dl_perm = _check_doc_action_allowed(
        company_id, doc, "download", membership, actor_id, access_token
    )
    if not ok_dl_perm:
        return False, err_dl_perm
    ok_up_perm, err_up_perm = _check_doc_action_allowed(
        company_id, doc, "upload_version", membership, actor_id, access_token
    )
    if not ok_up_perm:
        return False, err_up_perm

    src_path = str(source_version.get("storage_path") or "")
    ok_dl, content, err_dl = download_company_document(src_path, access_token, company_id=company_id)
    if not ok_dl:
        return False, err_dl

    src_no = source_version.get("version_number") or "?"
    src_name = source_version.get("file_name") or doc.get("file_name") or "restored.pdf"
    src_mime = source_version.get("mime_type") or doc.get("mime_type") or "application/pdf"
    ok_new, msg_new, _ = upload_new_document_version(
        company_id=company_id,
        doc=doc,
        membership=membership,
        file_name=src_name,
        file_bytes=content,
        mime_type=src_mime,
        change_note=f"Khôi phục từ phiên bản v{src_no}",
        access_token=access_token,
        actor_id=actor_id,
        actor_email=actor_email,
        is_redacted_version=bool(source_version.get("is_redacted_version")),
        bypass_perm_check=True,
    )
    return ok_new, msg_new


def _extract_pdf_text_bytes(file_bytes: bytes) -> str:
    try:
        import fitz

        pdf_doc = fitz.open(stream=file_bytes, filetype="pdf")
        try:
            return "\n".join(page.get_text("text") for page in pdf_doc)
        finally:
            pdf_doc.close()
    except Exception:
        return ""


def compare_document_versions(
    company_id: str,
    ver_a: Dict[str, Any],
    ver_b: Dict[str, Any],
    access_token: str,
) -> Dict[str, Any]:
    """So sánh metadata và nội dung văn bản (nếu là PDF) giữa 2 phiên bản."""
    comparison: Dict[str, Any] = {
        "version_a": ver_a.get("version_number"),
        "version_b": ver_b.get("version_number"),
        "same_checksum": (
            bool(ver_a.get("checksum_sha256"))
            and ver_a.get("checksum_sha256") == ver_b.get("checksum_sha256")
        ),
        "size_delta_bytes": int(ver_b.get("file_size") or 0) - int(ver_a.get("file_size") or 0),
        "text_diff": "",
    }
    name_a = str(ver_a.get("file_name") or "").lower()
    name_b = str(ver_b.get("file_name") or "").lower()
    if name_a.endswith(".pdf") and name_b.endswith(".pdf") and access_token:
        ok_a, bytes_a, _ = download_company_document(str(ver_a.get("storage_path") or ""), access_token, company_id)
        ok_b, bytes_b, _ = download_company_document(str(ver_b.get("storage_path") or ""), access_token, company_id)
        if ok_a and ok_b:
            txt_a = _extract_pdf_text_bytes(bytes_a).splitlines()
            txt_b = _extract_pdf_text_bytes(bytes_b).splitlines()
            diff_lines = list(
                difflib.unified_diff(
                    txt_a,
                    txt_b,
                    fromfile=f"v{ver_a.get('version_number')}",
                    tofile=f"v{ver_b.get('version_number')}",
                    lineterm="",
                )
            )
            comparison["text_diff"] = "\n".join(diff_lines[:150]) if diff_lines else "Không có khác biệt văn bản."
    return comparison


# =========================================================
# 5. TÍCH HỢP XỬ LÝ AI & LỊCH SỬ XỬ LÝ TÀI LIỆU
# =========================================================

def fetch_document_processing_history(
    company_id: str,
    document_id: str,
    access_token: str,
) -> Dict[str, List[Dict[str, Any]]]:
    result = {
        "jobs": [],
        "ocr_results": [],
        "classification_results": [],
        "pii_detections": [],
        "redaction_logs": [],
    }
    if not company_id or not document_id or not access_token:
        return result
    cfg = get_supabase_config()
    headers = _public_headers(access_token)
    params = {"company_id": f"eq.{company_id}", "document_id": f"eq.{document_id}", "select": "*", "order": "created_at.desc", "limit": 50}
    table_map = {
        "jobs": "document_processing_jobs",
        "ocr_results": "document_ocr_results",
        "classification_results": "document_classification_results",
        "pii_detections": "document_pii_detections",
        "redaction_logs": "document_redaction_logs",
    }
    for key, table in table_map.items():
        try:
            resp = requests.get(f"{cfg['url']}/rest/v1/{table}", headers=headers, params=params, timeout=DEFAULT_TIMEOUT)
            if resp.status_code == 200:
                result[key] = resp.json() or []
        except requests.RequestException:
            pass
    return result


def run_company_document_ai_action(
    company_id: str,
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    action_type: str,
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
    pipeline_steps: Optional[List[str]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Ủy quyền thực thi AI sang `logic.ai_pipeline_service.execute_ai_pipeline` để đảm bảo
    đồng bộ trạng thái job, chống trùng lặp và khớp ràng buộc CSDL.
    """
    from logic.ai_pipeline_service import execute_ai_pipeline

    normalized_type = "extract_form" if action_type == "form_extract" else action_type
    return execute_ai_pipeline(
        company_id=company_id,
        doc=doc,
        membership=membership,
        job_type=normalized_type,
        access_token=access_token,
        actor_id=actor_id,
        actor_email=actor_email,
        api_key=api_key,
        poppler_path=poppler_path,
        pii_types=pii_types,
        question=question,
        classifier_engine=classifier_engine,
        target_language=target_language,
        pipeline_steps=pipeline_steps,
    )
