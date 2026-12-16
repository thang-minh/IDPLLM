# logic/company_service.py
"""
Dịch vụ Đa Doanh nghiệp (Multi-Tenant), Phân quyền Tùy chỉnh (RBAC)
và Kho Tài liệu Doanh nghiệp (Supabase Storage + PostgreSQL RLS).
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

import requests

from logic.role_permission_service import (
    CUSTOM_ROLE_PRESETS,
    DEFAULT_ROLE_TEMPLATES,
    FEATURE_REQUIRED_PERMISSIONS,
    PERMISSION_CATALOG,
    PERMISSION_GROUPS,
    check_member_effective_permission,
    clone_company_role,
    delete_company_role_checked,
    delete_member_permission_override,
    fetch_company_member_permissions,
    fetch_company_roles_with_perms,
    fetch_permissions_catalog,
    require_permission,
    transfer_company_admin_role,
    upsert_company_role_checked,
    upsert_member_permission_override,
)
from logic.security_service import (
    ALL_PERMISSION_KEYS,
    can_access_company_document,
    evaluate_effective_permissions,
    is_company_enterprise_eligible,
    is_valid_company_storage_path,
    mask_sensitive_text,
    sanitize_storage_filename,
    validate_company_upload,
)
from logic.supabase_service import (
    DEFAULT_TIMEOUT,
    _public_headers,
    _secret_headers,
    get_supabase_config,
)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower().strip()).strip("-")
    return (s[:48] or "company") + "-" + uuid.uuid4().hex[:6]


def _verify_user_from_token(access_token: str) -> Optional[Dict[str, Any]]:
    cfg = get_supabase_config()
    if not cfg["url"] or not access_token:
        return None
    try:
        resp = requests.get(
            f"{cfg['url']}/auth/v1/user",
            headers=_public_headers(access_token),
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return None


def _storage_headers(access_token: Optional[str] = None, content_type: Optional[str] = None) -> Dict[str, str]:
    cfg = get_supabase_config()
    headers = {
        "apikey": cfg["publishable_key"] if access_token else cfg["secret_key"],
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    if content_type:
        headers["Content-Type"] = content_type
    return headers


# =========================================================
# 2. RBAC PERMISSION EVALUATION
# =========================================================

def get_effective_permissions(
    membership: Optional[Dict[str, Any]],
    member_overrides: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, bool]:
    """Tính tập quyền thực tế của một thành viên trong doanh nghiệp (kèm ghi đè quyền riêng nếu có)."""
    overrides = member_overrides
    if overrides is None and isinstance(membership, dict):
        overrides = membership.get("_member_overrides")
    return evaluate_effective_permissions(membership, member_overrides=overrides)


def fetch_my_member_permission_overrides(
    company_id: str,
    member_id: str,
    access_token: str,
) -> List[Dict[str, Any]]:
    """Lấy danh sách quyền cấp/từ chối riêng (company_member_permissions) của thành viên."""
    cfg = get_supabase_config()
    if not cfg["url"] or not company_id or not member_id or not access_token:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_member_permissions",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "member_id": f"eq.{member_id}",
                "select": "id,permission_code,effect,expires_at",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def has_permission(membership: Optional[Dict[str, Any]], perm_key: str) -> bool:
    """Kiểm tra thành viên có quyền `perm_key` trong doanh nghiệp hay không."""
    if not membership:
        # Chế độ cá nhân (ngoài doanh nghiệp) giữ nguyên toàn bộ chức năng cá nhân
        return True
    eff = get_effective_permissions(membership)
    return bool(eff.get(perm_key, False))


def is_company_admin_member(membership: Optional[Dict[str, Any]]) -> bool:
    if not membership:
        return False
    eff = get_effective_permissions(membership)
    return any(
        eff.get(k, False)
        for k in (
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
            "manage_documents",
            "view_company_logs",
            "view_processing_history",
            "view_company_reports",
        )
    )


def _check_actor_any_perm(
    actor_id: str,
    company_id: str,
    access_token: str,
    perm_keys: Tuple[str, ...],
    action_label: str,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Kiểm tra quyền tại tầng nghiệp vụ trước khi thực hiện thao tác Supabase."""
    if not actor_id or not access_token:
        return False, "Phiên đăng nhập không hợp lệ.", None
    memberships = fetch_my_company_memberships(actor_id, access_token)
    active_m = next((m for m in memberships if m.get("company_id") == company_id), None)
    if not active_m:
        return False, "Bạn không phải thành viên của doanh nghiệp này.", None

    active_m = dict(active_m)
    if active_m.get("id") and "_member_overrides" not in active_m:
        active_m["_member_overrides"] = fetch_my_member_permission_overrides(company_id, active_m["id"], access_token)

    last_err = f"Bạn không có quyền '{action_label}' trong doanh nghiệp này."
    for pk in perm_keys:
        ok, err = require_permission(active_m, pk, action_label=action_label)
        if ok:
            return True, "", active_m
        last_err = err
    return False, last_err, active_m


def is_feature_allowed_in_workspace(feature_key: str, membership: Optional[Dict[str, Any]]) -> bool:
    """
    Kiểm tra một chức năng trong app.py có được phép truy cập hay không:
    - Personal Workspace (`membership is None`): mở toàn bộ chức năng Free, ẩn 'Company Documents' & 'Company Admin'.
    - Enterprise Workspace chưa đủ điều kiện (`status != 'active'` hoặc `enterprise_enabled != True` hoặc member bị khóa):
      chỉ cho phép 'System Status' & 'Feedback', khóa toàn bộ tính năng workspace cho đến khi đủ điều kiện hoặc chuyển về Cá nhân.
    - Enterprise Workspace đủ điều kiện (`status == 'active'`, `enterprise_enabled == True`, `membership.status == 'active'`):
      kiểm tra đúng quyền RBAC của vai trò.
    """
    if membership is None:
        return feature_key not in ("Company Documents", "Company Admin")

    if feature_key in ("System Status", "Feedback"):
        return True

    eligible, _ = is_company_enterprise_eligible(membership)
    if not eligible:
        return False

    req = FEATURE_REQUIRED_PERMISSIONS.get(feature_key)
    if req is None:
        return True
    eff = get_effective_permissions(membership)
    return any(eff.get(k, False) for k in req)


# =========================================================
# 3. AUDIT LOGGING (SCOPED TO COMPANY)
# =========================================================

def record_company_audit_log(
    company_id: Optional[str],
    actor_user_id: Optional[str],
    actor_email: str,
    action: str,
    target_type: str = "",
    target_id: str = "",
    details: Optional[Dict[str, Any]] = None,
    access_token: str = "",
    status: str = "success",
    error_message: Optional[str] = None,
) -> bool:
    cfg = get_supabase_config()
    if not cfg["url"] or not action:
        return False
    headers = _public_headers(access_token) if (access_token and company_id) else _secret_headers()
    headers["Prefer"] = "return=minimal"
    clean_status = "failed" if status == "failed" else "success"
    payload: Dict[str, Any] = {
        "company_id": company_id,
        "actor_user_id": actor_user_id,
        "actor_email": actor_email,
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id) if target_id else "",
        "details": details or {},
        "status": clean_status,
    }
    if error_message:
        payload["error_message"] = mask_sensitive_text(error_message)[:500]
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_audit_logs",
            headers=headers,
            json=payload,
            timeout=8,
        )
        return resp.status_code in (200, 201, 204)
    except requests.RequestException:
        return False


# =========================================================
# 4. USER MEMBERSHIPS, INVITATIONS & COMPANY CREATION
# =========================================================

def fetch_my_company_memberships(user_id: str, access_token: str) -> List[Dict[str, Any]]:
    """Lấy danh sách các doanh nghiệp mà user đang là thành viên (kèm vai trò & phòng ban)."""
    cfg = get_supabase_config()
    if not cfg["url"] or not user_id or not access_token:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_public_headers(access_token),
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,company_id,user_id,department_id,role_id,status,joined_at,"
                          "companies(id,name,slug,company_code,tax_code,industry,address,representative_name,logo_url,contact_email,contact_phone,status,max_members,created_by,enterprise_enabled,enterprise_enabled_at,cancel_request_status,cancel_request_reason,cancel_requested_at,cancel_review_note),"
                          "company_roles(id,name,code,description,is_system,is_company_admin,permissions),"
                          "departments(id,name,code,status)",
                "order": "joined_at.asc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_my_pending_invitations(access_token: str) -> List[Dict[str, Any]]:
    """Lấy các lời mời tham gia doanh nghiệp đang chờ dành cho email của người dùng."""
    cfg = get_supabase_config()
    if not cfg["url"] or not access_token:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers=_public_headers(access_token),
            params={
                "status": "eq.pending",
                "select": "id,company_id,email,department_id,role_id,status,expires_at,created_at,"
                          "companies(id,name,status),"
                          "company_roles(id,name),"
                          "departments(id,name)",
                "order": "created_at.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            now_iso = datetime.now(timezone.utc).isoformat()
            return [r for r in resp.json() if str(r.get("expires_at") or "") > now_iso]
    except requests.RequestException:
        pass
    return []


def seed_default_roles_and_department(company_id: str, admin_user_id: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Tạo bộ vai trò mẫu + phòng ban mặc định cho một doanh nghiệp mới. Trả về (admin_role_id, default_dept_id)."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return None, None

    admin_role_id = None
    dept_id = None

    # 1. Tạo phòng ban mặc định
    try:
        r_dept = requests.post(
            f"{cfg['url']}/rest/v1/departments",
            headers={**_secret_headers(), "Prefer": "return=representation"},
            json={"company_id": company_id, "name": "Phòng Hành chính - Tổng hợp", "description": "Phòng ban mặc định của doanh nghiệp"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_dept.status_code in (200, 201) and r_dept.json():
            dept_id = r_dept.json()[0]["id"]
    except requests.RequestException:
        pass

    # 2. Tạo bộ 7 vai trò mặc định
    owner_role_id = None
    for tmpl in DEFAULT_ROLE_TEMPLATES:
        try:
            r_role = requests.post(
                f"{cfg['url']}/rest/v1/company_roles",
                headers={**_secret_headers(), "Prefer": "return=representation"},
                json={"company_id": company_id, **tmpl},
                timeout=DEFAULT_TIMEOUT,
            )
            if r_role.status_code in (200, 201) and r_role.json():
                created = r_role.json()[0]
                if tmpl["code"] == "company_owner":
                    owner_role_id = created["id"]
                elif tmpl["code"] == "company_admin":
                    admin_role_id = created["id"]
        except requests.RequestException:
            pass

    initial_role_id = owner_role_id or admin_role_id

    # 3. Nếu có chỉ định quản trị viên doanh nghiệp đầu tiên -> gắn vào company_members
    if admin_user_id and initial_role_id:
        try:
            requests.post(
                f"{cfg['url']}/rest/v1/company_members",
                headers={**_secret_headers(), "Prefer": "return=minimal"},
                json={
                    "company_id": company_id,
                    "user_id": admin_user_id,
                    "department_id": dept_id,
                    "role_id": initial_role_id,
                    "status": "active",
                    "invited_by": admin_user_id,
                },
                timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException:
            pass

    return initial_role_id, dept_id


def create_company_for_user(
    access_token: str,
    name: str,
    tax_code: str = "",
    industry: str = "",
    contact_email: str = "",
    contact_phone: str = "",
    company_code: str = "",
    address: str = "",
    representative_name: str = "",
    logo_url: str = "",
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Người dùng gửi yêu cầu đăng ký doanh nghiệp mới (trạng thái `pending` - chờ Quản trị viên hệ thống phê duyệt).
    Không tự cấp quyền admin toàn hệ thống (`user_profiles.role` giữ nguyên).
    """
    user = _verify_user_from_token(access_token)
    if not user or not user.get("id"):
        return False, "Phiên đăng nhập không hợp lệ.", None

    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return False, "Tên doanh nghiệp cần ít nhất 2 ký tự.", None

    cfg = get_supabase_config()
    user_id = user["id"]
    user_email = user.get("email") or ""

    # Ngăn tạo trùng doanh nghiệp đang chờ phê duyệt (pending)
    try:
        r_pend = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_public_headers(access_token),
            params={
                "created_by": f"eq.{user_id}",
                "status": "eq.pending",
                "select": "id,name,status",
                "limit": "1",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_pend.status_code == 200 and r_pend.json():
            pend_name = r_pend.json()[0].get("name", "Doanh nghiệp")
            return False, f"Bạn đã có yêu cầu đăng ký doanh nghiệp '{pend_name}' đang chờ Platform Admin phê duyệt.", None
    except requests.RequestException:
        pass

    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/companies",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "name": clean_name,
                "slug": _slugify(clean_name),
                "company_code": company_code.strip().upper() or None,
                "tax_code": tax_code.strip() or None,
                "industry": industry.strip() or None,
                "address": address.strip() or None,
                "representative_name": representative_name.strip() or None,
                "logo_url": logo_url.strip() or None,
                "contact_email": (contact_email or user_email).strip() or None,
                "contact_phone": contact_phone.strip() or None,
                "status": "pending",
                "created_by": user_id,
            },
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}", None

    if resp.status_code not in (200, 201) or not resp.json():
        return False, f"Không thể gửi yêu cầu đăng ký doanh nghiệp (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:200])}", None

    company = resp.json()[0]
    seed_default_roles_and_department(company["id"], admin_user_id=user_id)
    record_company_audit_log(
        company_id=company["id"],
        actor_user_id=user_id,
        actor_email=user_email,
        action="request_register_company",
        target_type="company",
        target_id=company["id"],
        details={"name": clean_name, "status": "pending"},
    )
    return (
        True,
        f"Đã gửi yêu cầu đăng ký doanh nghiệp '{clean_name}'! Doanh nghiệp đang chờ Quản trị viên hệ thống kiểm tra và phê duyệt kích hoạt.",
        company,
    )


def request_company_cancellation(
    access_token: str,
    company_id: str,
    reason: str = "",
) -> Tuple[bool, str]:
    """
    Người tạo hoặc Quản trị viên doanh nghiệp gửi yêu cầu hủy đăng ký doanh nghiệp.
    Yêu cầu sẽ chuyển về Platform Admin để duyệt và thu hồi quyền Enterprise / ngừng hoạt động doanh nghiệp.
    """
    user = _verify_user_from_token(access_token)
    if not user or not user.get("id"):
        return False, "Phiên đăng nhập không hợp lệ."

    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return False, "Thiếu cấu hình server Supabase."
    if not company_id:
        return False, "Thiếu mã doanh nghiệp cần hủy."

    user_id = user["id"]
    user_email = user.get("email") or ""
    clean_reason = (reason or "").strip()

    try:
        r_co = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_secret_headers(),
            params={
                "id": f"eq.{company_id}",
                "select": "id,name,status,enterprise_enabled,created_by,cancel_request_status",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_co.status_code != 200 or not r_co.json():
            return False, "Không tìm thấy doanh nghiệp."
        co = r_co.json()[0]
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"

    co_name = co.get("name", "Doanh nghiệp")
    if co.get("status") not in ("pending", "active"):
        return False, f"Doanh nghiệp '{co_name}' đang ở trạng thái '{co.get('status')}', không thể gửi yêu cầu hủy."

    if co.get("cancel_request_status") == "pending":
        return False, f"Doanh nghiệp '{co_name}' đã có yêu cầu hủy đang chờ Platform Admin phê duyệt."

    # Kiểm tra quyền: phải là người tạo doanh nghiệp HOẶC quản trị viên active của doanh nghiệp đó
    is_authorized = co.get("created_by") == user_id
    if not is_authorized:
        try:
            r_mem = requests.get(
                f"{cfg['url']}/rest/v1/company_members",
                headers=_secret_headers(),
                params={
                    "company_id": f"eq.{company_id}",
                    "user_id": f"eq.{user_id}",
                    "status": "eq.active",
                    "select": "id,company_roles(is_company_admin)",
                    "limit": "1",
                },
                timeout=DEFAULT_TIMEOUT,
            )
            if r_mem.status_code == 200 and r_mem.json():
                is_authorized = bool((r_mem.json()[0].get("company_roles") or {}).get("is_company_admin", False))
        except requests.RequestException:
            is_authorized = False

    if not is_authorized:
        return False, "Chỉ người tạo hoặc Quản trị viên doanh nghiệp mới có quyền gửi yêu cầu hủy đăng ký."

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers={**_secret_headers(), "Prefer": "return=minimal"},
            params={"id": f"eq.{company_id}"},
            json={
                "cancel_request_status": "pending",
                "cancel_request_reason": clean_reason or None,
                "cancel_requested_at": now_iso,
                "cancel_requested_by": user_id,
                "cancel_reviewed_at": None,
                "cancel_reviewed_by": None,
                "cancel_review_note": None,
                "updated_at": now_iso,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code not in (200, 204):
            return False, f"Không thể gửi yêu cầu hủy (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"

    record_company_audit_log(
        company_id=company_id,
        actor_user_id=user_id,
        actor_email=user_email,
        action="request_cancel_company",
        target_type="company",
        target_id=company_id,
        details={"company_name": co_name, "reason": clean_reason},
    )
    return True, f"Đã gửi yêu cầu hủy đăng ký doanh nghiệp '{co_name}' về Platform Admin để duyệt và hủy quyền."


def decline_company_invitation(access_token: str, invitation_id: str) -> Tuple[bool, str]:
    """Người dùng từ chối lời mời tham gia doanh nghiệp dành cho email của mình."""
    user = _verify_user_from_token(access_token)
    if not user or not user.get("id"):
        return False, "Phiên đăng nhập không hợp lệ."

    cfg = get_supabase_config()
    if not cfg["secret_key"]:
        return False, "Thiếu cấu hình server Supabase."

    user_id = user["id"]
    user_email = (user.get("email") or "").strip().lower()
    try:
        r_inv = requests.get(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers=_secret_headers(),
            params={"id": f"eq.{invitation_id}", "select": "id,company_id,email,status"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_inv.status_code != 200 or not r_inv.json():
            return False, "Không tìm thấy lời mời."
        inv = r_inv.json()[0]
        if inv.get("status") != "pending":
            return False, "Lời mời không còn ở trạng thái chờ."
        if (inv.get("email") or "").strip().lower() != user_email:
            return False, "Bạn không có quyền từ chối lời mời này."

        requests.patch(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers={**_secret_headers(), "Prefer": "return=minimal"},
            params={"id": f"eq.{invitation_id}"},
            json={"status": "revoked"},
            timeout=DEFAULT_TIMEOUT,
        )
        record_company_audit_log(
            company_id=inv["company_id"],
            actor_user_id=user_id,
            actor_email=user_email,
            action="decline_invitation",
            target_type="company_invitation",
            target_id=invitation_id,
        )
        return True, "Đã từ chối lời mời tham gia doanh nghiệp."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def accept_company_invitation(access_token: str, invitation_id: str) -> Tuple[bool, str, Optional[str]]:
    """Nhân viên chấp nhận lời mời tham gia doanh nghiệp (xác thực chặt chẽ email qua token)."""
    user = _verify_user_from_token(access_token)
    if not user or not user.get("id"):
        return False, "Phiên đăng nhập không hợp lệ.", None

    cfg = get_supabase_config()
    if not cfg["secret_key"]:
        return False, "Thiếu cấu hình server Supabase.", None

    user_id = user["id"]
    user_email = (user.get("email") or "").strip().lower()

    try:
        r_inv = requests.get(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers=_secret_headers(),
            params={"id": f"eq.{invitation_id}", "select": "*,companies(status,name)"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_inv.status_code != 200 or not r_inv.json():
            return False, "Không tìm thấy lời mời.", None
        inv = r_inv.json()[0]
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}", None

    if inv.get("status") != "pending":
        return False, "Lời mời này không còn ở trạng thái chờ.", None
    if (inv.get("email") or "").strip().lower() != user_email:
        return False, "Email tài khoản hiện tại không khớp với email được mời.", None
    comp = inv.get("companies") or {}
    if comp.get("status") != "active":
        return False, "Doanh nghiệp này hiện đang bị khóa.", None

    # Kiểm tra trùng thành viên
    try:
        r_mem = requests.post(
            f"{cfg['url']}/rest/v1/company_members",
            headers={**_secret_headers(), "Prefer": "resolution=merge-duplicates,return=minimal"},
            params={"on_conflict": "company_id,user_id"},
            json={
                "company_id": inv["company_id"],
                "user_id": user_id,
                "department_id": inv.get("department_id"),
                "role_id": inv["role_id"],
                "status": "active",
                "invited_by": inv.get("invited_by"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_mem.status_code not in (200, 201, 204):
            return False, f"Không thể thêm thành viên (HTTP {r_mem.status_code}).", None

        requests.patch(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers={**_secret_headers(), "Prefer": "return=minimal"},
            params={"id": f"eq.{invitation_id}"},
            json={"status": "accepted"},
            timeout=DEFAULT_TIMEOUT,
        )
        record_company_audit_log(
            company_id=inv["company_id"],
            actor_user_id=user_id,
            actor_email=user_email,
            action="accept_invitation",
            target_type="company_member",
            target_id=user_id,
            details={"invitation_id": invitation_id, "role_id": inv["role_id"]},
        )
        return True, f"Bạn đã tham gia doanh nghiệp '{comp.get('name', '')}'!", inv["company_id"]
    except requests.RequestException as exc:
        return False, f"Lỗi khi xác nhận lời mời: {exc}", None


# =========================================================
# 5. COMPANY ADMIN CRUD (SCOPED BY COMPANY + SUPABASE RLS)
# =========================================================

def update_company_info(
    company_id: str,
    access_token: str,
    updates: Dict[str, Any],
    actor_user_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_user_id, company_id, access_token, ("company_edit", "manage_company"), "Chỉnh sửa thông tin doanh nghiệp"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    allowed_keys = (
        "name", "company_code", "tax_code", "industry",
        "representative_name", "address", "logo_url", "contact_email", "contact_phone",
    )
    allowed = {k: updates[k] for k in allowed_keys if k in updates}
    if "company_code" in allowed and isinstance(allowed["company_code"], str):
        allowed["company_code"] = allowed["company_code"].strip().upper() or None
    if not allowed:
        return False, "Không có thông tin cần cập nhật."
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{company_id}"},
            json=allowed,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_user_id, actor_email, "update_company_info", "company", company_id, allowed, access_token)
            return True, "Đã cập nhật thông tin doanh nghiệp."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def fetch_company_departments(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/departments",
            headers=_public_headers(access_token),
            params={"company_id": f"eq.{company_id}", "select": "*", "order": "name.asc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def create_department(
    company_id: str,
    access_token: str,
    name: str,
    description: str,
    actor_id: str,
    actor_email: str,
    code: str = "",
    manager_user_id: Optional[str] = None,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("manage_departments",), "Tạo phòng ban"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    clean_name = (name or "").strip()
    if not clean_name:
        return False, "Tên phòng ban không được để trống."
    payload: Dict[str, Any] = {
        "company_id": company_id,
        "name": clean_name,
        "description": (description or "").strip(),
        "status": "active",
    }
    if code and code.strip():
        payload["code"] = code.strip().upper()
    if manager_user_id:
        payload["manager_user_id"] = manager_user_id
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/departments",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            dept_id = resp.json()[0]["id"] if resp.json() else ""
            record_company_audit_log(company_id, actor_id, actor_email, "create_department", "department", dept_id, {"name": clean_name}, access_token)
            return True, f"Đã tạo phòng ban '{clean_name}'."
        return False, f"Không thể tạo phòng ban (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def update_department(
    company_id: str,
    dept_id: str,
    access_token: str,
    name: str,
    description: str,
    code: str,
    manager_user_id: Optional[str],
    status: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("manage_departments",), "Chỉnh sửa phòng ban"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    clean_name = (name or "").strip()
    if not clean_name:
        return False, "Tên phòng ban không được để trống."
    payload: Dict[str, Any] = {
        "name": clean_name,
        "description": (description or "").strip(),
        "code": code.strip().upper() or None,
        "manager_user_id": manager_user_id or None,
        "status": status if status in ("active", "inactive") else "active",
    }
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/departments",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{dept_id}", "company_id": f"eq.{company_id}"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "update_department", "department", dept_id, {"name": clean_name, "status": payload["status"]}, access_token)
            return True, f"Đã cập nhật phòng ban '{clean_name}'."
        return False, f"Cập nhật phòng ban thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def delete_department(company_id: str, dept_id: str, access_token: str, actor_id: str, actor_email: str) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("manage_departments",), "Xóa phòng ban"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/departments",
            headers=_public_headers(access_token),
            params={"id": f"eq.{dept_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "delete_department", "department", dept_id, {}, access_token)
            return True, "Đã xóa phòng ban."
        return False, f"Không thể xóa phòng ban (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def fetch_company_roles(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    return fetch_company_roles_with_perms(company_id, access_token)


def upsert_company_role(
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
    return upsert_company_role_checked(
        company_id=company_id,
        access_token=access_token,
        name=name,
        description=description,
        permissions=permissions,
        is_company_admin=is_company_admin,
        actor_id=actor_id,
        actor_email=actor_email,
        role_id=role_id,
    )


def delete_company_role(company_id: str, role_id: str, access_token: str, actor_id: str, actor_email: str) -> Tuple[bool, str]:
    return delete_company_role_checked(company_id, role_id, access_token, actor_id, actor_email)


def fetch_company_members(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "select": "id,company_id,user_id,department_id,role_id,status,joined_at,"
                          "user_profiles!company_members_user_id_fkey(id,email,full_name,is_active),"
                          "company_roles(id,name,code,is_company_admin),"
                          "departments(id,name)",
                "order": "joined_at.asc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_company_invitations(company_id: str, access_token: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "select": "id,email,department_id,role_id,status,expires_at,created_at,company_roles(name),departments(name)",
                "order": "created_at.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def add_member_by_email(
    company_id: str,
    access_token: str,
    email: str,
    role_id: str,
    department_id: Optional[str],
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    """Thêm trực tiếp tài khoản đã đăng ký trên SmartDoc AI vào doanh nghiệp (chỉ dành cho người có quyền manage_members)."""
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return False, "Địa chỉ email không hợp lệ."

    cfg = get_supabase_config()
    if not cfg["secret_key"]:
        return False, "Thiếu cấu hình server Supabase."

    memberships = fetch_my_company_memberships(actor_id, access_token)
    active_m = next((m for m in memberships if m.get("company_id") == company_id), None)
    if not has_permission(active_m, "manage_members"):
        return False, "Bạn không có quyền thêm nhân viên trong doanh nghiệp này."

    co_info = (active_m or {}).get("companies") or {}
    max_members = int(co_info.get("max_members") or 50)
    cur_members = fetch_company_members(company_id, access_token)
    if len(cur_members) >= max_members:
        return False, f"Doanh nghiệp đã đạt giới hạn tối đa {max_members} nhân viên."

    # Kiểm tra nếu người thêm không phải Company Admin thì không được gán vai trò Company Admin
    roles = fetch_company_roles(company_id, access_token)
    target_role = next((r for r in roles if r.get("id") == role_id), None)
    if not target_role:
        return False, "Vai trò được chọn không thuộc doanh nghiệp này."
    if (target_role.get("is_company_admin") or (target_role.get("permissions") or {}).get("manage_company")) and not has_permission(active_m, "manage_company"):
        return False, "Chỉ Quản trị viên doanh nghiệp mới được phép gán vai trò Quản trị DN."

    try:
        r_user = requests.get(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_secret_headers(),
            params={"email": f"eq.{clean_email}", "select": "id,email,is_active"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_user.status_code != 200 or not r_user.json():
            return False, f"Chưa có tài khoản '{clean_email}' trên hệ thống. Vui lòng dùng tính năng 'Gửi lời mời qua email'."
        target_u = r_user.json()[0]
        if not target_u.get("is_active", True):
            return False, "Tài khoản này đang bị khóa trên hệ thống."
        if any(m.get("user_id") == target_u["id"] for m in cur_members):
            return False, f"Tài khoản '{clean_email}' đã là thành viên của doanh nghiệp."

        r_ins = requests.post(
            f"{cfg['url']}/rest/v1/company_members",
            headers={**_secret_headers(), "Prefer": "return=minimal"},
            json={
                "company_id": company_id,
                "user_id": target_u["id"],
                "role_id": role_id,
                "department_id": department_id or None,
                "status": "active",
                "invited_by": actor_id,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_ins.status_code in (200, 201, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "add_member_direct", "company_member", target_u["id"],
                {"email": clean_email, "role_id": role_id, "department_id": department_id}, access_token,
            )
            return True, f"Đã thêm nhân viên '{clean_email}' vào doanh nghiệp!"
        return False, f"Không thể thêm nhân viên (HTTP {r_ins.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def invite_member_to_company(
    company_id: str,
    access_token: str,
    email: str,
    role_id: str,
    department_id: Optional[str],
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    """Mời nhân viên qua email và kiểm tra giới hạn nhân sự của doanh nghiệp."""
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return False, "Địa chỉ email không hợp lệ."

    cfg = get_supabase_config()
    memberships = fetch_my_company_memberships(actor_id, access_token)
    active_m = next((m for m in memberships if m.get("company_id") == company_id), None)
    if not (has_permission(active_m, "member_invite") or has_permission(active_m, "manage_members")):
        return False, "Bạn không có quyền mời nhân viên trong doanh nghiệp này."

    co_info = (active_m or {}).get("companies") or {}
    max_members = int(co_info.get("max_members") or 50)
    cur_members = fetch_company_members(company_id, access_token)
    if len(cur_members) >= max_members:
        return False, f"Doanh nghiệp đã đạt giới hạn tối đa {max_members} nhân viên."

    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "email": clean_email,
                "role_id": role_id,
                "department_id": department_id or None,
                "status": "pending",
                "invited_by": actor_id,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            inv_id = resp.json()[0]["id"] if resp.json() else ""
            record_company_audit_log(
                company_id, actor_id, actor_email, "invite_member", "company_invitation", inv_id,
                {"email": clean_email, "role_id": role_id}, access_token,
            )
            return True, f"Đã tạo lời mời tới {clean_email}! Khi người dùng đăng nhập SmartDoc AI bằng email này, lời mời sẽ hiện ngay để xác nhận tham gia."
        if resp.status_code == 409:
            return False, f"Email '{clean_email}' đã có lời mời đang chờ xác nhận trong doanh nghiệp."
        return False, f"Không thể tạo lời mời (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def revoke_company_invitation(company_id: str, invitation_id: str, access_token: str, actor_id: str, actor_email: str) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("member_invite", "manage_members"), "Thu hồi lời mời"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/company_invitations",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{invitation_id}", "company_id": f"eq.{company_id}"},
            json={"status": "revoked"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "revoke_invitation", "company_invitation", invitation_id, {}, access_token)
            return True, "Đã thu hồi lời mời."
        return False, f"Thu hồi thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def update_company_member(
    company_id: str,
    member_id: str,
    access_token: str,
    role_id: str,
    department_id: Optional[str],
    status: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, actor_m = _check_actor_any_perm(
        actor_id, company_id, access_token, ("manage_members", "role_assign", "member_suspend"), "Cập nhật thành viên"
    )
    if not ok_perm:
        return False, err_perm

    if actor_m and actor_m.get("id") == member_id and (role_id != actor_m.get("role_id") or status != actor_m.get("status")):
        if not has_permission(actor_m, "manage_company"):
            return False, "Bạn không thể tự thay đổi vai trò hoặc trạng thái của chính mình."

    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/company_members",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{member_id}", "company_id": f"eq.{company_id}"},
            json={
                "role_id": role_id,
                "department_id": department_id or None,
                "status": status if status in ("active", "suspended", "inactive") else "active",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "update_member", "company_member", member_id,
                {"role_id": role_id, "department_id": department_id, "status": status}, access_token,
            )
            return True, "Đã cập nhật nhân viên."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code}): {resp.text[:180]}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def remove_company_member(company_id: str, member_id: str, access_token: str, actor_id: str, actor_email: str) -> Tuple[bool, str]:
    ok_perm, err_perm, actor_m = _check_actor_any_perm(
        actor_id, company_id, access_token, ("member_suspend", "manage_members"), "Gỡ nhân viên"
    )
    if not ok_perm:
        return False, err_perm
    if actor_m and actor_m.get("id") == member_id:
        return False, "Bạn không thể tự gỡ chính mình khỏi doanh nghiệp."

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_public_headers(access_token),
            params={"id": f"eq.{member_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "remove_member", "company_member", member_id, {}, access_token)
            return True, "Đã gỡ nhân viên khỏi doanh nghiệp."
        return False, f"Không thể gỡ nhân viên (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


# =========================================================
# 6. COMPANY DOCUMENTS & SUPABASE STORAGE
# =========================================================

def fetch_company_documents(company_id: str, access_token: str) -> List[Dict[str, Any]]:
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
                          "classification_label,classification_confidence,ai_summary,visibility,created_at,"
                          "departments(name),user_profiles!company_documents_uploaded_by_fkey(email,full_name)",
                "order": "created_at.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def upload_company_document(
    company_id: str,
    access_token: str,
    user_id: str,
    user_email: str,
    title: str,
    file_name: str,
    file_bytes: bytes,
    mime_type: str,
    department_id: Optional[str] = None,
    visibility: str = "company",
    doc_category: str = "",
    category_id: Optional[str] = None,
    document_type_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[str]]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        user_id, company_id, access_token, ("doc_upload", "manage_documents"), "Tải tài liệu lên"
    )
    if not ok_perm:
        return False, err_perm, None

    cfg = get_supabase_config()
    ok_val, err_val, clean_mime, sha256_hex = validate_company_upload(file_name, file_bytes, mime_type)
    if not ok_val:
        record_company_audit_log(
            company_id, user_id, user_email, "upload_document", "company_document", "",
            {"file_name": sanitize_storage_filename(file_name)}, access_token,
            status="failed", error_message=err_val,
        )
        return False, err_val, None

    safe_name = sanitize_storage_filename(file_name)
    storage_path = f"{company_id}/{uuid.uuid4().hex}_{safe_name}"
    if not is_valid_company_storage_path(company_id, storage_path):
        return False, "Đường dẫn lưu trữ không hợp lệ.", None

    try:
        up_resp = requests.post(
            f"{cfg['url']}/storage/v1/object/company-documents/{storage_path}",
            headers=_storage_headers(access_token, content_type=clean_mime or "application/octet-stream"),
            data=file_bytes,
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, f"Lỗi upload Supabase Storage: {mask_sensitive_text(exc)}", None

    if up_resp.status_code not in (200, 201):
        err_msg = mask_sensitive_text(up_resp.text[:200])
        return False, f"Không có quyền hoặc upload thất bại (HTTP {up_resp.status_code}): {err_msg}", None

    try:
        meta_resp = requests.post(
            f"{cfg['url']}/rest/v1/company_documents",
            headers={**_public_headers(access_token), "Prefer": "return=representation"},
            json={
                "company_id": company_id,
                "department_id": department_id or None,
                "uploaded_by": user_id,
                "title": (title or safe_name).strip(),
                "file_name": safe_name,
                "mime_type": clean_mime,
                "file_size": len(file_bytes),
                "storage_path": storage_path,
                "doc_category": doc_category or None,
                "category_id": category_id or None,
                "document_type_id": document_type_id or None,
                "current_version_no": 1,
                "visibility": visibility if visibility in ("company", "department", "group", "restricted") else "company",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if meta_resp.status_code in (200, 201) and meta_resp.json():
            doc_id = meta_resp.json()[0]["id"]
            # Ghi nhận phiên bản đầu tiên (v1) vào document_versions
            requests.post(
                f"{cfg['url']}/rest/v1/document_versions",
                headers={**_public_headers(access_token), "Prefer": "return=minimal"},
                json={
                    "company_id": company_id,
                    "document_id": doc_id,
                    "version_number": 1,
                    "storage_bucket": "company-documents",
                    "storage_path": storage_path,
                    "file_name": safe_name,
                    "mime_type": clean_mime,
                    "file_size": len(file_bytes),
                    "checksum_sha256": sha256_hex,
                    "change_note": "Phiên bản tải lên ban đầu",
                    "created_by": user_id,
                },
                timeout=DEFAULT_TIMEOUT,
            )
            record_company_audit_log(
                company_id, user_id, user_email, "upload_document", "company_document", doc_id,
                {"file_name": safe_name, "visibility": visibility, "sha256": sha256_hex[:16]}, access_token,
            )
            return True, f"Đã tải tài liệu '{title or safe_name}' lên kho doanh nghiệp!", doc_id
        # Rollback storage object nếu ghi metadata thất bại
        requests.delete(
            f"{cfg['url']}/storage/v1/object/company-documents/{storage_path}",
            headers=_storage_headers(access_token),
            timeout=10,
        )
        return False, f"Lưu metadata tài liệu thất bại (HTTP {meta_resp.status_code}): {mask_sensitive_text(meta_resp.text[:180])}", None
    except requests.RequestException as exc:
        return False, f"Lỗi lưu metadata tài liệu: {mask_sensitive_text(exc)}", None


def create_private_document_signed_url(
    storage_path: str,
    access_token: str,
    company_id: Optional[str] = None,
    expires_in: int = 120,
) -> Tuple[bool, str, str]:
    """Tạo Signed URL riêng tư ngắn hạn (không dùng URL công khai) sau khi đã kiểm tra RLS."""
    if not storage_path or ".." in storage_path:
        return False, "", "Đường dẫn tài liệu không hợp lệ."
    if company_id and not is_valid_company_storage_path(company_id, storage_path):
        return False, "", "Đường dẫn tài liệu không thuộc phạm vi doanh nghiệp hợp lệ."
    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/storage/v1/object/sign/company-documents/{storage_path}",
            headers=_public_headers(access_token),
            json={"expiresIn": max(30, min(int(expires_in), 600))},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            signed_rel = resp.json().get("signedURL") or ""
            if signed_rel:
                return True, f"{cfg['url']}/storage/v1{signed_rel}", ""
        return False, "", f"Không có quyền tạo liên kết tải (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, "", f"Lỗi kết nối Storage: {mask_sensitive_text(exc)}"


def download_company_document(
    storage_path: str,
    access_token: str,
    company_id: Optional[str] = None,
) -> Tuple[bool, bytes, str]:
    if not storage_path or ".." in storage_path or storage_path.startswith("/"):
        return False, b"", "Đường dẫn tài liệu không hợp lệ."
    if company_id and not is_valid_company_storage_path(company_id, storage_path):
        return False, b"", "Đường dẫn tài liệu không thuộc phạm vi doanh nghiệp hợp lệ."
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/storage/v1/object/company-documents/{storage_path}",
            headers=_storage_headers(access_token),
            timeout=30,
        )
        if resp.status_code == 200:
            return True, resp.content, ""
        return False, b"", f"Không thể tải tài liệu hoặc thiếu quyền (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, b"", f"Lỗi tải từ Storage: {mask_sensitive_text(exc)}"


def update_document_visibility(
    company_id: str,
    document_id: str,
    visibility: str,
    department_id: Optional[str],
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_share", "manage_documents"), "Chia sẻ tài liệu"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/company_documents",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{document_id}", "company_id": f"eq.{company_id}"},
            json={"visibility": visibility, "department_id": department_id or None},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "update_document_visibility", "company_document", document_id,
                {"visibility": visibility, "department_id": department_id}, access_token,
            )
            return True, "Đã cập nhật phạm vi truy cập tài liệu."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def fetch_document_permissions(document_id: str, access_token: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_document_permissions",
            headers=_public_headers(access_token),
            params={"document_id": f"eq.{document_id}", "select": "*"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def grant_document_permission(
    company_id: str,
    document_id: str,
    target_type: str,
    target_id: str,
    can_view: bool,
    can_process: bool,
    can_download: bool,
    can_delete: bool,
    access_token: str,
    actor_id: str,
    actor_email: str,
    can_edit: bool = False,
    can_upload_version: bool = False,
    can_share: bool = False,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_share", "manage_documents"), "Phân quyền tài liệu"
    )
    if not ok_perm:
        return False, err_perm

    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_document_permissions",
            headers={**_public_headers(access_token), "Prefer": "resolution=merge-duplicates,return=minimal"},
            params={"on_conflict": "document_id,target_type,target_id"},
            json={
                "document_id": document_id,
                "company_id": company_id,
                "target_type": target_type,
                "target_id": target_id,
                "can_view": bool(can_view),
                "can_process": bool(can_process),
                "can_download": bool(can_download),
                "can_delete": bool(can_delete),
                "can_edit": bool(can_edit),
                "can_upload_version": bool(can_upload_version),
                "can_share": bool(can_share),
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "grant_document_permission", "company_document", document_id,
                {"target_type": target_type, "target_id": target_id}, access_token,
            )
            return True, "Đã lưu phân quyền tài liệu."
        return False, f"Lưu phân quyền thất bại (HTTP {resp.status_code}): {resp.text[:180]}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def delete_company_document(
    company_id: str,
    document_id: str,
    storage_path: str,
    access_token: str,
    actor_id: str,
    actor_email: str,
) -> Tuple[bool, str]:
    ok_perm, err_perm, _ = _check_actor_any_perm(
        actor_id, company_id, access_token, ("doc_delete", "manage_documents"), "Xóa tài liệu"
    )
    if not ok_perm:
        return False, err_perm
    if storage_path and not is_valid_company_storage_path(company_id, storage_path):
        return False, "Đường dẫn tài liệu không hợp lệ."
    cfg = get_supabase_config()
    try:
        # Ưu tiên xóa mềm (soft delete) để bảo toàn nhật ký AI/Redaction và cho phép khôi phục
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/company_documents",
            headers={**_public_headers(access_token), "Prefer": "return=minimal"},
            params={"id": f"eq.{document_id}", "company_id": f"eq.{company_id}"},
            json={
                "status": "deleted",
                "deleted_at": datetime.now(timezone.utc).isoformat(),
                "deleted_by": actor_id or None,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "delete_document", "company_document", document_id,
                {"soft_deleted": True}, access_token,
            )
            return True, "Đã xóa tài liệu khỏi kho doanh nghiệp."
        record_company_audit_log(
            company_id, actor_id, actor_email, "delete_document", "company_document", document_id,
            {}, access_token, status="failed", error_message=f"HTTP {resp.status_code}",
        )
        return False, "Bạn không có quyền xóa tài liệu này."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def fetch_company_audit_logs(company_id: str, access_token: str, limit: int = 200) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_audit_logs",
            headers=_public_headers(access_token),
            params={
                "company_id": f"eq.{company_id}",
                "select": "*",
                "order": "created_at.desc",
                "limit": limit,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []
