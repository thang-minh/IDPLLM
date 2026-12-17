# logic/role_permission_service.py
"""
Mô-đun Quản lý Vai trò (Mặc định & Tùy chỉnh), Danh mục Quyền chi tiết 5 nhóm,
Hàm kiểm tra quyền dùng chung đa tầng và Quy trình chuyển giao Quản trị viên doanh nghiệp.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

import requests

from logic.security_service import (
    ALL_PERMISSION_KEYS,
    PARENT_PERMISSION_FALLBACKS,
    _is_override_active,
    evaluate_effective_permissions,
    is_company_enterprise_eligible,
    mask_sensitive_text,
)
from logic.supabase_service import DEFAULT_TIMEOUT, _public_headers, get_supabase_config

# =========================================================
# 1. DANH MỤC QUYỀN CHI TIẾT 5 NHÓM CHỨC NĂNG
# =========================================================

PERMISSION_GROUPS: List[str] = [
    "Quản lý doanh nghiệp",
    "Quản lý quyền hạn",
    "Quản lý tài liệu",
    "Xử lý AI",
    "Quản lý và giám sát",
]

PERMISSION_CATALOG: List[Dict[str, str]] = [
    # Nhóm 1: Quản lý doanh nghiệp
    {"key": "company_view", "group": "Quản lý doanh nghiệp", "label": "Xem thông tin doanh nghiệp", "desc": "Xem hồ sơ, trạng thái và cơ cấu chung của doanh nghiệp"},
    {"key": "company_edit", "group": "Quản lý doanh nghiệp", "label": "Chỉnh sửa thông tin doanh nghiệp", "desc": "Cập nhật tên, mã số thuế, địa chỉ và thông tin liên hệ"},
    {"key": "manage_departments", "group": "Quản lý doanh nghiệp", "label": "Quản lý phòng ban", "desc": "Tạo, chỉnh sửa, đổi trạng thái và xóa phòng ban"},
    {"key": "manage_members", "group": "Quản lý doanh nghiệp", "label": "Quản lý nhân viên", "desc": "Xem danh sách, điều chỉnh phòng ban và thông tin nhân viên"},
    {"key": "member_invite", "group": "Quản lý doanh nghiệp", "label": "Mời nhân viên", "desc": "Gửi, theo dõi và thu hồi lời mời tham gia doanh nghiệp"},
    {"key": "member_suspend", "group": "Quản lý doanh nghiệp", "label": "Khóa hoặc vô hiệu hóa thành viên", "desc": "Tạm khóa, kích hoạt lại hoặc gỡ thành viên khỏi doanh nghiệp"},
    {"key": "manage_company", "group": "Quản lý doanh nghiệp", "label": "Quản trị toàn bộ doanh nghiệp", "desc": "Toàn quyền cấu hình và điều hành trong phạm vi doanh nghiệp"},
    # Nhóm 2: Quản lý quyền hạn
    {"key": "role_view", "group": "Quản lý quyền hạn", "label": "Xem vai trò", "desc": "Xem danh sách vai trò và chi tiết ma trận quyền"},
    {"key": "role_create", "group": "Quản lý quyền hạn", "label": "Tạo vai trò", "desc": "Tạo mới hoặc sao chép vai trò tùy chỉnh"},
    {"key": "role_edit", "group": "Quản lý quyền hạn", "label": "Chỉnh sửa vai trò", "desc": "Cập nhật tên, mô tả và quyền của vai trò"},
    {"key": "role_delete", "group": "Quản lý quyền hạn", "label": "Xóa vai trò", "desc": "Xóa vai trò tùy chỉnh không còn thành viên sử dụng"},
    {"key": "role_assign", "group": "Quản lý quyền hạn", "label": "Gán vai trò cho thành viên", "desc": "Thay đổi và phân công vai trò cho nhân viên"},
    {"key": "manage_roles", "group": "Quản lý quyền hạn", "label": "Quản lý quyền tùy chỉnh", "desc": "Cấp hoặc từ chối quyền ghi đè riêng cho từng thành viên"},
    # Nhóm 3: Quản lý tài liệu
    {"key": "doc_view", "group": "Quản lý tài liệu", "label": "Xem tài liệu", "desc": "Xem danh sách và nội dung tài liệu được phân quyền"},
    {"key": "doc_upload", "group": "Quản lý tài liệu", "label": "Tải tài liệu lên", "desc": "Tải lên tài liệu mới vào kho doanh nghiệp"},
    {"key": "doc_edit", "group": "Quản lý tài liệu", "label": "Chỉnh sửa thông tin tài liệu", "desc": "Cập nhật tiêu đề, danh mục và loại tài liệu"},
    {"key": "doc_delete", "group": "Quản lý tài liệu", "label": "Xóa tài liệu", "desc": "Xóa mềm hoặc gỡ tài liệu thuộc phạm vi cho phép"},
    {"key": "doc_download", "group": "Quản lý tài liệu", "label": "Tải tài liệu xuống", "desc": "Tải tệp tài liệu về máy cá nhân"},
    {"key": "doc_share", "group": "Quản lý tài liệu", "label": "Chia sẻ tài liệu", "desc": "Thay đổi phạm vi hiển thị và cấp ACL cho phòng ban/nhân viên"},
    {"key": "doc_version_manage", "group": "Quản lý tài liệu", "label": "Quản lý phiên bản", "desc": "Lưu trữ, so sánh và khôi phục phiên bản tài liệu"},
    {"key": "manage_documents", "group": "Quản lý tài liệu", "label": "Quản lý toàn bộ kho tài liệu", "desc": "Toàn quyền quản lý tài liệu và ACL trong doanh nghiệp"},
    # Nhóm 4: Xử lý AI
    {"key": "doc_ocr_extract", "group": "Xử lý AI", "label": "Nhận dạng ký tự (OCR)", "desc": "Trích xuất văn bản PDF/ảnh qua Tesseract và PyMuPDF"},
    {"key": "doc_classify", "group": "Xử lý AI", "label": "Phân loại tài liệu", "desc": "Phân loại tài liệu tiếng Việt bằng PhoBERT"},
    {"key": "doc_image_classify", "group": "Xử lý AI", "label": "Phân loại hình ảnh", "desc": "Nhận diện ảnh giấy tờ bằng EfficientNetV2B0"},
    {"key": "doc_pii_detect", "group": "Xử lý AI", "label": "Phát hiện thông tin cá nhân", "desc": "Quét CCCD, SĐT, Email, MST, STK trong tài liệu"},
    {"key": "doc_pii_redact", "group": "Xử lý AI", "label": "Che thông tin nhạy cảm", "desc": "Xóa vĩnh viễn vùng thông tin nhạy cảm trên PDF"},
    {"key": "doc_qna_graph", "group": "Xử lý AI", "label": "Hỏi đáp tài liệu", "desc": "Truy vấn FAISS RAG đa tài liệu và Đồ thị tri thức"},
    {"key": "doc_form_extract", "group": "Xử lý AI", "label": "Trích xuất biểu mẫu", "desc": "Trích xuất JSON có cấu trúc từ hóa đơn, CCCD, CV"},
    {"key": "doc_translate_sentiment", "group": "Xử lý AI", "label": "Dịch văn bản & Phân tích cảm xúc", "desc": "Dịch tài liệu đa ngôn ngữ và đánh giá sắc thái"},
    {"key": "doc_pdf_tools", "group": "Xử lý AI", "label": "Công cụ PDF & chức năng AI khác", "desc": "Ghép, tách, ký, đóng dấu, bảo vệ, chuyển đổi và trích bảng"},
    # Nhóm 5: Quản lý và giám sát
    {"key": "view_company_logs", "group": "Quản lý và giám sát", "label": "Xem nhật ký hoạt động", "desc": "Tra cứu nhật ký thao tác quản trị và tài liệu"},
    {"key": "view_processing_history", "group": "Quản lý và giám sát", "label": "Xem lịch sử xử lý", "desc": "Theo dõi tiến trình và kết quả xử lý AI của tài liệu"},
    {"key": "view_company_reports", "group": "Quản lý và giám sát", "label": "Xem báo cáo doanh nghiệp", "desc": "Xem báo cáo thống kê sử dụng tài liệu và AI trong doanh nghiệp"},
]

PERMISSION_META: Dict[str, Dict[str, str]] = {p["key"]: p for p in PERMISSION_CATALOG}


def _perms_dict(*enabled_keys: str) -> Dict[str, bool]:
    enabled = set(enabled_keys)
    return {k: (k in enabled) for k in ALL_PERMISSION_KEYS}


# =========================================================
# 2. 7 VAI TRÒ MẶC ĐỊNH THEO PHẠM VI DOANH NGHIỆP
# =========================================================

DEFAULT_ROLE_TEMPLATES: List[Dict[str, Any]] = [
    {
        "name": "Chủ doanh nghiệp",
        "code": "company_owner",
        "description": "Toàn quyền sở hữu, điều hành và chuyển giao quyền quản trị trong phạm vi doanh nghiệp (không ghi đè admin toàn hệ thống).",
        "is_system": True,
        "is_company_admin": True,
        "permissions": {k: True for k in ALL_PERMISSION_KEYS},
    },
    {
        "name": "Quản trị viên doanh nghiệp",
        "code": "company_admin",
        "description": "Quản lý phòng ban, nhân viên, vai trò tùy chỉnh, tài liệu và cấu hình trong doanh nghiệp.",
        "is_system": True,
        "is_company_admin": True,
        "permissions": {k: True for k in ALL_PERMISSION_KEYS},
    },
    {
        "name": "Quản lý phòng ban",
        "code": "dept_manager",
        "description": "Mời nhân viên, quản lý tài liệu/chia sẻ, sử dụng đầy đủ AI và theo dõi lịch sử xử lý; không quản trị vai trò hay cấu hình doanh nghiệp.",
        "is_system": True,
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "manage_members",
            "member_invite",
            "role_view",
            "doc_view",
            "doc_upload",
            "doc_edit",
            "doc_delete",
            "doc_download",
            "doc_share",
            "doc_version_manage",
            "manage_documents",
            "doc_ocr_extract",
            "doc_classify",
            "doc_image_classify",
            "doc_pii_detect",
            "doc_pii_redact",
            "doc_qna_graph",
            "doc_form_extract",
            "doc_translate_sentiment",
            "doc_pdf_tools",
            "view_processing_history",
            "view_company_reports",
        ),
    },
    {
        "name": "Nhân viên xử lý tài liệu",
        "code": "doc_processor",
        "description": "Tải lên, OCR, phân loại tài liệu/ảnh, phát hiện & che PII, trích xuất biểu mẫu, hỏi đáp RAG và quản lý phiên bản; không xóa tài liệu hay quản lý nhân sự.",
        "is_system": True,
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "doc_view",
            "doc_upload",
            "doc_edit",
            "doc_download",
            "doc_version_manage",
            "doc_ocr_extract",
            "doc_classify",
            "doc_image_classify",
            "doc_pii_detect",
            "doc_pii_redact",
            "doc_qna_graph",
            "doc_form_extract",
            "doc_translate_sentiment",
            "doc_pdf_tools",
            "view_processing_history",
        ),
    },
    {
        "name": "Nhân viên thông thường",
        "code": "regular_employee",
        "description": "Xem thông tin doanh nghiệp, xem/tải lên/tải xuống tài liệu được cấp quyền, hỏi đáp tài liệu và công cụ PDF/văn bản cơ bản.",
        "is_system": True,
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "doc_view",
            "doc_upload",
            "doc_download",
            "doc_qna_graph",
            "doc_translate_sentiment",
            "doc_pdf_tools",
        ),
    },
    {
        "name": "Người chỉ được xem",
        "code": "viewer",
        "description": "Chỉ được xem thông tin doanh nghiệp, xem tài liệu và tải xuống tài liệu được chia sẻ.",
        "is_system": True,
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "doc_view",
            "doc_download",
        ),
    },
    {
        "name": "Người kiểm tra và giám sát",
        "code": "auditor",
        "description": "Giám sát chỉ đọc: xem thông tin doanh nghiệp, vai trò, tài liệu, nhật ký hoạt động, lịch sử xử lý và báo cáo doanh nghiệp.",
        "is_system": True,
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "role_view",
            "doc_view",
            "view_company_logs",
            "view_processing_history",
            "view_company_reports",
        ),
    },
]

# Mẫu gợi ý tạo nhanh vai trò tùy chỉnh (Mục 3)
CUSTOM_ROLE_PRESETS: List[Dict[str, Any]] = [
    {
        "name": "Nhân viên xử lý hồ sơ nhân sự",
        "description": "Xem tài liệu nhân sự được cấp quyền, tải lên, OCR, phân loại, phát hiện PII (CCCD, SĐT) và che thông tin nhạy cảm; không quản lý nhân viên, phòng ban, vai trò hay xóa tài liệu.",
        "is_company_admin": False,
        "permissions": _perms_dict(
            "company_view",
            "doc_view",
            "doc_upload",
            "doc_download",
            "doc_ocr_extract",
            "doc_classify",
            "doc_image_classify",
            "doc_pii_detect",
            "doc_pii_redact",
            "doc_form_extract",
        ),
    },
]

# Ánh xạ từ feature key trong app.py sang tập quyền hợp lệ
FEATURE_REQUIRED_PERMISSIONS: Dict[str, Optional[Tuple[str, ...]]] = {
    "System Status": None,
    "Feedback": None,
    "Company Documents": ("doc_view", "doc_upload", "doc_download", "doc_share", "manage_documents"),
    "Company Admin": (
        "manage_company",
        "company_edit",
        "manage_departments",
        "manage_members",
        "member_invite",
        "member_suspend",
        "role_view",
        "role_create",
        "role_edit",
        "role_delete",
        "role_assign",
        "manage_roles",
        "view_company_logs",
        "view_processing_history",
        "view_company_reports",
    ),
    "AI Document Processing": ("doc_ocr_extract", "doc_classify"),
    "Form Extraction": ("doc_form_extract", "doc_image_classify", "doc_ocr_extract", "doc_classify"),
    "Document Storage": ("doc_version_manage", "doc_upload", "doc_download", "manage_documents"),
    "Document Q&A": ("doc_qna_graph",),
    "Knowledge Graph": ("doc_qna_graph",),
    "AI Redaction": ("doc_pii_detect", "doc_pii_redact"),
    "Table Extractor": ("doc_ocr_extract", "doc_pdf_tools"),
    "Document Comparison": ("doc_ocr_extract", "doc_pdf_tools"),
    "Document Converter": ("doc_pdf_tools",),
    "Sentiment Analysis": ("doc_translate_sentiment",),
    "Document Translator": ("doc_translate_sentiment",),
    "PDF Editor": ("doc_pdf_tools",),
    "PDF Signer": ("doc_pdf_tools",),
    "PDF Merge": ("doc_pdf_tools",),
    "PDF Split": ("doc_pdf_tools",),
    "PDF Watermark": ("doc_pdf_tools",),
    "PDF Protect": ("doc_pdf_tools",),
    "PDF Unlock": ("doc_pdf_tools",),
}


# =========================================================
# 3. HÀM KIỂM TRA QUYỀN DÙNG CHUNG & GIẢI THÍCH CHI TIẾT
# =========================================================

def check_member_effective_permission(
    membership: Optional[Dict[str, Any]],
    perm_key: str,
    member_overrides: Optional[List[Dict[str, Any]]] = None,
    user_profile: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """
    Kiểm tra quyền thực tế của một thành viên đối với `perm_key` và trả về `(allowed, reason)`.
    Tuân thủ nghiêm ngặt quy tắc ưu tiên:
      1. Trạng thái tài khoản, doanh nghiệp, thành viên phải active.
      2. Deny tường minh trong `company_member_permissions` luôn từ chối.
      3. Allow tường minh trong `company_member_permissions` cấp quyền trong phạm vi DN.
      4. `is_company_admin` / `manage_company` cấp toàn quyền trong phạm vi DN.
      5. Giá trị tường minh (`True`/`False`) trong `company_roles.permissions`; chỉ kế thừa khóa cha khi khóa con chưa có.
    """
    eligible, elig_reason = is_company_enterprise_eligible(membership, user_profile=user_profile)
    if not eligible:
        return False, elig_reason
    if perm_key not in PERMISSION_META:
        return False, f"Mã quyền '{perm_key}' không tồn tại trong danh mục hệ thống."

    role = membership.get("company_roles") or {}
    role_perms = role.get("permissions") if isinstance(role.get("permissions"), dict) else {}
    overrides = member_overrides if member_overrides is not None else (membership.get("_member_overrides") or [])

    active_override = None
    for ov in overrides:
        if ov.get("permission_code") == perm_key and _is_override_active(ov):
            active_override = ov
            break

    if bool(role.get("is_company_admin")) or bool(role_perms.get("manage_company")):
        return True, f"Được cấp toàn quyền doanh nghiệp qua vai trò '{role.get('name', 'Quản trị DN')}'."

    if active_override:
        if active_override.get("effect") == "deny":
            return False, "Bị từ chối tường minh bởi quyền riêng của thành viên (deny override)."
        if active_override.get("effect") == "allow":
            return True, "Được cấp riêng cho thành viên (allow override)."

    if perm_key in role_perms:
        if bool(role_perms.get(perm_key)):
            return True, f"Được cấp trong vai trò '{role.get('name', '')}'."
        return False, f"Bị từ chối (False) trong cấu hình vai trò '{role.get('name', '')}'."

    parent_k = PARENT_PERMISSION_FALLBACKS.get(perm_key)
    if parent_k and bool(role_perms.get(parent_k)):
        return True, f"Kế thừa từ quyền nhóm '{parent_k}' của vai trò cũ."

    return False, f"Vai trò '{role.get('name', '')}' chưa được cấp quyền '{PERMISSION_META[perm_key]['label']}'."


def require_permission(
    membership: Optional[Dict[str, Any]],
    perm_key: str,
    action_label: str = "",
    member_overrides: Optional[List[Dict[str, Any]]] = None,
    user_profile: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """
    Hàm chặn dùng chung tại UI và tầng nghiệp vụ:
    Trả về `(True, '')` nếu hợp lệ, hoặc `(False, thông báo từ chối rõ ràng)`.
    """
    if membership is None:
        return True, ""
    allowed, reason = check_member_effective_permission(
        membership=membership,
        perm_key=perm_key,
        member_overrides=member_overrides,
        user_profile=user_profile,
    )
    if allowed:
        return True, ""
    label = action_label or PERMISSION_META.get(perm_key, {}).get("label", perm_key)
    return False, f"Từ chối thao tác '{label}': {reason}"


def _audit(
    company_id: str,
    actor_id: str,
    actor_email: str,
    action: str,
    target_type: str,
    target_id: str,
    details: Dict[str, Any],
    access_token: str,
    status: str = "success",
    error_message: Optional[str] = None,
) -> None:
    from logic.company_service import record_company_audit_log

    record_company_audit_log(
        company_id=company_id,
        actor_user_id=actor_id,
        actor_email=actor_email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        access_token=access_token,
        status=status,
        error_message=error_message,
    )


def _get_actor_membership_in_company(actor_id: str, company_id: str, access_token: str) -> Optional[Dict[str, Any]]:
    from logic.company_service import fetch_my_company_memberships, fetch_my_member_permission_overrides

    memberships = fetch_my_company_memberships(actor_id, access_token)
    active_m = next((m for m in memberships if m.get("company_id") == company_id), None)
    if active_m:
        active_m = dict(active_m)
        active_m["_member_overrides"] = fetch_my_member_permission_overrides(company_id, active_m["id"], access_token)
    return active_m


# =========================================================
# 4. QUẢN LÝ VAI TRÒ & SAO CHÉP VAI TRÒ (CLONE ROLE)
# =========================================================

def fetch_permissions_catalog(access_token: str) -> List[Dict[str, Any]]:
    """Đọc danh mục quyền chuẩn từ bảng public.permissions (fallback về hằng số cục bộ nếu offline)."""
    cfg = get_supabase_config()
    if cfg["url"] and access_token:
        try:
            resp = requests.get(
                f"{cfg['url']}/rest/v1/permissions",
                headers=_public_headers(access_token),
                params={"is_active": "eq.true", "select": "code,module_group,name,description", "order": "module_group.asc,code.asc"},
                timeout=DEFAULT_TIMEOUT,
            )
            if resp.status_code == 200 and resp.json():
                return resp.json()
        except requests.RequestException:
            pass
    return [
        {"code": p["key"], "module_group": p["group"], "name": p["label"], "description": p["desc"]}
        for p in PERMISSION_CATALOG
    ]


def fetch_company_roles_with_perms(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_roles",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "select": "*,company_role_permissions(permission_code,is_allowed)",
                "order": "is_company_admin.desc,is_system.desc,name.asc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def upsert_company_role_checked(
    company_id: str,
    access_token: str,
    name: str,
    description: str,
    permissions: Dict[str, bool],
    is_company_admin: bool,
    actor_id: str,
    actor_email: str,
    role_id: Optional[str] = None,
) -> Tuple[bool, str]:
    """Tạo hoặc cập nhật vai trò (kiểm tra quyền tại tầng nghiệp vụ + chống hạ quyền admin cuối cùng)."""
    clean_name = (name or "").strip()
    if not clean_name:
        return False, "Tên vai trò không được để trống."

    actor_m = _get_actor_membership_in_company(actor_id, company_id, access_token)
    req_perm = "role_edit" if role_id else "role_create"
    ok_perm, err_perm = require_permission(actor_m, req_perm, "Chỉnh sửa vai trò" if role_id else "Tạo vai trò")
    if not ok_perm:
        _audit(company_id, actor_id, actor_email, "upsert_role_denied", "company_role", role_id or "", {"name": clean_name}, access_token, status="failed", error_message=err_perm)
        return False, err_perm

    if is_company_admin or bool(permissions.get("manage_company")):
        ok_adm, _ = require_permission(actor_m, "manage_company", "Cấp quyền Quản trị viên DN")
        if not ok_adm:
            return False, "Chỉ Chủ doanh nghiệp hoặc Quản trị viên doanh nghiệp mới được tạo/sửa vai trò có toàn quyền Quản trị DN."

    clean_perms = {k: bool(permissions.get(k, False)) for k in ALL_PERMISSION_KEYS}
    if is_company_admin:
        clean_perms = {k: True for k in ALL_PERMISSION_KEYS}

    cfg = get_supabase_config()
    try:
        if role_id:
            resp = requests.patch(
                f"{cfg['url']}/rest/v1/company_roles",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{role_id}", "company_id": f"eq.{company_id}"},
                json={
                    "name": clean_name,
                    "description": (description or "").strip(),
                    "is_company_admin": bool(is_company_admin),
                    "permissions": clean_perms,
                },
                timeout=DEFAULT_TIMEOUT,
            )
            if resp.status_code in (200, 204):
                _audit(company_id, actor_id, actor_email, "update_role", "company_role", role_id, {"name": clean_name}, access_token)
                return True, f"Đã cập nhật vai trò '{clean_name}'."
            err_msg = mask_sensitive_text(resp.text[:180])
            return False, f"Cập nhật vai trò thất bại (HTTP {resp.status_code}): {err_msg}"

        code_base = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_")[:32] or "role"
        code = f"{code_base}_{uuid.uuid4().hex[:4]}"
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_roles",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "name": clean_name,
                "code": code,
                "description": (description or "").strip(),
                "is_system": False,
                "is_company_admin": bool(is_company_admin),
                "permissions": clean_perms,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            new_id = resp.json()[0]["id"] if resp.json() else ""
            _audit(company_id, actor_id, actor_email, "create_role", "company_role", new_id, {"name": clean_name}, access_token)
            return True, f"Đã tạo vai trò tùy chỉnh '{clean_name}'."
        return False, f"Không thể tạo vai trò (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def clone_company_role(
    company_id: str,
    source_role_id: str,
    new_name: str,
    new_description: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    """Sao chép vai trò hiện có thành vai trò tùy chỉnh mới."""
    roles = fetch_company_roles_with_perms(company_id, access_token)
    src = next((r for r in roles if r.get("id") == source_role_id), None)
    if not src:
        return False, "Không tìm thấy vai trò nguồn để sao chép."

    src_perms = src.get("permissions") if isinstance(src.get("permissions"), dict) else {}
    cloned_perms = {k: bool(src_perms.get(k, False)) for k in ALL_PERMISSION_KEYS}
    return upsert_company_role_checked(
        company_id=company_id,
        access_token=access_token,
        name=new_name or f"{src['name']} (Bản sao)",
        description=new_description or (src.get("description") or ""),
        permissions=cloned_perms,
        is_company_admin=bool(src.get("is_company_admin")),
        actor_id=actor_id,
        actor_email=actor_email,
        role_id=None,
    )


def delete_company_role_checked(
    company_id: str,
    role_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    actor_m = _get_actor_membership_in_company(actor_id, company_id, access_token)
    ok_perm, err_perm = require_permission(actor_m, "role_delete", "Xóa vai trò")
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_roles",
            headers=_public_headers(access_token),
            params={"id": f"eq.{role_id}", "company_id": f"eq.{company_id}", "is_system": "eq.false"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            _audit(company_id, actor_id, actor_email, "delete_role", "company_role", role_id, {}, access_token)
            return True, "Đã xóa vai trò tùy chỉnh."
        return False, "Không thể xóa vai trò mặc định hoặc vai trò đang có nhân viên sử dụng."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# 5. QUYỀN TÙY CHỈNH CHO THÀNH VIÊN & CHUYỂN GIAO QUẢN TRỊ
# =========================================================

def fetch_company_member_permissions(
    company_id: str,
    access_token: str,
    member_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    params: Dict[str, Any] = {
        "company_id": f"eq.{company_id}",
        "select": "id,company_id,member_id,permission_code,effect,granted_by,reason,expires_at,created_at,updated_at",
        "order": "updated_at.desc",
    }
    if member_id:
        params["member_id"] = f"eq.{member_id}"
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_member_permissions",
            headers=_public_headers(access_token),
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def upsert_member_permission_override(
    company_id: str,
    member_id: str,
    permission_code: str,
    effect: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
    reason: str = "",
    expires_at: Optional[str] = None,
) -> Tuple[bool, str]:
    """Cấp thêm (`allow`) hoặc từ chối (`deny`) một quyền cụ thể cho thành viên (chống tự cấp cho chính mình)."""
    if permission_code not in PERMISSION_META:
        return False, "Mã quyền không hợp lệ."
    if effect not in ("allow", "deny"):
        return False, "Loại ghi đè chỉ hỗ trợ 'allow' hoặc 'deny'."

    actor_m = _get_actor_membership_in_company(actor_id, company_id, access_token)
    ok_perm, err_perm = require_permission(actor_m, "manage_roles", "Quản lý quyền tùy chỉnh thành viên")
    if not ok_perm:
        return False, err_perm

    if actor_m and actor_m.get("id") == member_id and effect == "allow":
        ok_adm, _ = require_permission(actor_m, "manage_company")
        if not ok_adm:
            return False, "Không được phép tự cấp thêm quyền cho chính mình."

    if permission_code == "manage_company" and effect == "allow":
        ok_adm, _ = require_permission(actor_m, "manage_company")
        if not ok_adm:
            return False, "Chỉ Chủ doanh nghiệp hoặc Quản trị viên DN mới được cấp quyền manage_company."

    cfg = get_supabase_config()
    payload: Dict[str, Any] = {
        "company_id": company_id,
        "member_id": member_id,
        "permission_code": permission_code,
        "effect": effect,
        "granted_by": actor_id or None,
        "reason": reason.strip() or None,
        "expires_at": expires_at or None,
    }
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_member_permissions",
            headers={**_public_headers(access_token), "Prefer": "resolution=merge-duplicates,return=minimal"},
            params={"on_conflict": "member_id,permission_code"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            _audit(
                company_id, actor_id, actor_email,
                f"member_permission_{effect}", "company_member", member_id,
                {"permission_code": permission_code, "effect": effect, "reason": reason.strip()},
                access_token,
            )
            return True, f"Đã thiết lập '{effect.upper()}' cho quyền '{PERMISSION_META[permission_code]['label']}'."
        return False, f"Không thể cập nhật quyền riêng (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def delete_member_permission_override(
    company_id: str,
    override_id: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    actor_m = _get_actor_membership_in_company(actor_id, company_id, access_token)
    ok_perm, err_perm = require_permission(actor_m, "manage_roles", "Gỡ quyền tùy chỉnh thành viên")
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_member_permissions",
            headers=_public_headers(access_token),
            params={"id": f"eq.{override_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            _audit(company_id, actor_id, actor_email, "delete_member_permission_override", "company_member_permission", override_id, {}, access_token)
            return True, "Đã gỡ bỏ ghi đè quyền riêng của thành viên."
        return False, f"Gỡ quyền thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def transfer_company_admin_role(
    company_id: str,
    target_member_id: str,
    outgoing_member_id: Optional[str],
    outgoing_new_role_id: Optional[str],
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    """
    Quy trình chuyển giao quyền Quản trị viên / Chủ doanh nghiệp an toàn:
      1. Cấp vai trò Quản trị viên doanh nghiệp cho thành viên đích đang active TRƯỚC.
      2. Sau đó (nếu yêu cầu) mới hạ quyền quản trị viên cũ sang vai trò mới, đảm bảo không bao giờ mất admin cuối cùng.
    """
    from logic.company_service import fetch_company_members

    actor_m = _get_actor_membership_in_company(actor_id, company_id, access_token)
    ok_adm, err_adm = require_permission(actor_m, "manage_company", "Chuyển giao quyền Quản trị DN")
    if not ok_adm:
        return False, err_adm

    members = fetch_company_members(company_id, access_token)
    target_m = next((m for m in members if m.get("id") == target_member_id), None)
    if not target_m or target_m.get("status") != "active":
        return False, "Thành viên nhận bàn giao phải tồn tại và đang ở trạng thái active."

    roles = fetch_company_roles_with_perms(company_id, access_token)
    admin_role = next(
        (r for r in roles if r.get("code") == "company_owner"),
        next((r for r in roles if r.get("is_company_admin")), None),
    )
    if not admin_role:
        return False, "Không tìm thấy vai trò Quản trị viên / Chủ doanh nghiệp để chuyển giao."

    cfg = get_supabase_config()
    try:
        # Bước 1: Gán quyền Quản trị DN cho người kế nhiệm trước
        r_up = requests.patch(
            f"{cfg['url']}/rest/v1/company_members",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{target_member_id}", "company_id": f"eq.{company_id}"},
            json={"role_id": admin_role["id"], "updated_at": datetime.now(timezone.utc).isoformat()},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_up.status_code not in (200, 204):
            return False, f"Không thể nâng quyền cho thành viên nhận bàn giao (HTTP {r_up.status_code})."

        # Bước 2: Hạ vai trò của quản trị viên hiện tại (nếu có chọn)
        if outgoing_member_id and outgoing_new_role_id and outgoing_member_id != target_member_id:
            r_down = requests.patch(
                f"{cfg['url']}/rest/v1/company_members",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                params={"id": f"eq.{outgoing_member_id}", "company_id": f"eq.{company_id}"},
                json={"role_id": outgoing_new_role_id, "updated_at": datetime.now(timezone.utc).isoformat()},
                timeout=DEFAULT_TIMEOUT,
            )
            if r_down.status_code not in (200, 204):
                return False, f"Đã trao quyền cho người mới nhưng không thể hạ vai trò cũ (HTTP {r_down.status_code})."

        _audit(
            company_id,
            actor_id,
            actor_email,
            "transfer_company_admin",
            "company_member",
            target_member_id,
            {"admin_role_id": admin_role["id"], "outgoing_member_id": outgoing_member_id, "outgoing_new_role_id": outgoing_new_role_id},
            access_token,
        )
        return True, "Đã chuyển giao quyền Quản trị doanh nghiệp thành công!"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"
