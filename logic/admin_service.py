# logic/admin_service.py
"""
Dịch vụ quản trị tách biệt hoàn toàn dành riêng cho Admin Dashboard (admin_app.py).
Sử dụng SUPABASE_SECRET_KEY trên phía server (chỉ được gọi sau khi đã xác thực quyền admin).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from logic.security_service import mask_sensitive_text
from logic.supabase_service import DEFAULT_TIMEOUT, get_supabase_config


def _record_platform_audit(
    action: str,
    target_type: str,
    target_id: str = "",
    actor_id: Optional[str] = None,
    actor_email: str = "",
    company_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    status: str = "success",
    error_message: Optional[str] = None,
) -> None:
    """Ghi nhật ký thao tác quản trị toàn nền tảng (không ghi JWT/mật khẩu)."""
    from logic.company_service import record_company_audit_log

    record_company_audit_log(
        company_id=company_id,
        actor_user_id=actor_id,
        actor_email=actor_email or "platform_admin",
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        status=status,
        error_message=error_message,
    )


def _admin_headers(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    cfg = get_supabase_config()
    # Supabase sb_secret_* keys are opaque (non-JWT) keys: send via `apikey` header only
    headers = {
        "apikey": cfg["secret_key"],
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers


def is_admin_service_ready() -> bool:
    cfg = get_supabase_config()
    return bool(cfg["url"] and cfg["secret_key"])


def has_any_admin() -> bool:
    """Kiểm tra xem hệ thống đã có ít nhất 1 tài khoản admin hay chưa."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return False
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_admin_headers(),
            params={"role": "eq.admin", "select": "id", "limit": 1},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return len(resp.json()) > 0
    except requests.RequestException:
        pass
    return False


def create_user_account_as_admin(
    email: str,
    password: str,
    full_name: str,
    role: str = "user",
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    """
    Tạo tài khoản mới trực tiếp qua Supabase Auth Admin API (đã xác nhận email sẵn)
    và cập nhật vai trò (user/admin) trong public.user_profiles.
    """
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return False, "Thiếu cấu hình SUPABASE_SECRET_KEY."

    email_clean = email.strip().lower()
    role_clean = "admin" if role == "admin" else "user"
    name_clean = full_name.strip() or email_clean.split("@")[0]

    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/admin/users",
            headers=_admin_headers(),
            json={
                "email": email_clean,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"full_name": name_clean},
                "app_metadata": {"provider": "email", "role": role_clean},
            },
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"

    if resp.status_code not in (200, 201):
        try:
            err = resp.json().get("msg") or resp.json().get("message") or resp.text
        except Exception:
            err = f"HTTP {resp.status_code}"
        return False, f"Không thể tạo tài khoản: {err}"

    user_data = resp.json()
    user_id = user_data.get("id")
    if user_id:
        # Đảm bảo role và full_name được đồng bộ chắc chắn trong user_profiles
        try:
            requests.patch(
                f"{cfg['url']}/rest/v1/user_profiles",
                headers=_admin_headers({"Prefer": "return=minimal"}),
                params={"id": f"eq.{user_id}"},
                json={
                    "full_name": name_clean,
                    "role": role_clean,
                    "is_active": True,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException:
            pass

    _record_platform_audit(
        "platform_create_user",
        "user_profile",
        str(user_id or ""),
        actor_id=actor_id,
        actor_email=actor_email,
        details={"email": email_clean, "role": role_clean},
    )
    return True, f"Đã tạo tài khoản {email_clean} với vai trò {role_clean.upper()} thành công!"


def fetch_all_user_profiles() -> List[Dict[str, Any]]:
    """Lấy danh sách toàn bộ tài khoản người dùng từ public.user_profiles."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_admin_headers(),
            params={"select": "*", "order": "created_at.desc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_all_user_feature_counts() -> List[Dict[str, Any]]:
    """Lấy bảng tổng hợp số lần dùng theo từng (user_id, feature_name)."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/v_user_feature_stats",
            headers=_admin_headers(),
            params={"select": "*", "order": "total_feature_uses.desc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_recent_usage_logs(limit: int = 500) -> List[Dict[str, Any]]:
    """Lấy nhật ký sử dụng chức năng gần đây nhất kèm thông tin email tài khoản."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/feature_usage_logs",
            headers=_admin_headers(),
            params={
                "select": "id,user_id,feature_name,feature_group,action_type,status,metadata,created_at,user_profiles(email,full_name,auth_provider,role)",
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


def update_user_role(
    user_id: str,
    new_role: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    """Cập nhật vai trò (user / admin) cho một tài khoản."""
    if new_role not in ("user", "admin"):
        return False, "Vai trò không hợp lệ."
    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{user_id}"},
            json={"role": new_role, "updated_at": datetime.now(timezone.utc).isoformat()},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            # Đồng bộ thêm vào app_metadata trên auth.users
            requests.put(
                f"{cfg['url']}/auth/v1/admin/users/{user_id}",
                headers=_admin_headers(),
                json={"app_metadata": {"role": new_role}},
                timeout=DEFAULT_TIMEOUT,
            )
            _record_platform_audit(
                "platform_update_user_role",
                "user_profile",
                user_id,
                actor_id=actor_id,
                actor_email=actor_email,
                details={"new_role": new_role},
            )
            return True, f"Đã cập nhật vai trò thành {new_role.upper()}."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def update_user_active_status(
    user_id: str,
    is_active: bool,
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    """Khóa hoặc mở khóa tài khoản người dùng."""
    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{user_id}"},
            json={"is_active": bool(is_active), "updated_at": datetime.now(timezone.utc).isoformat()},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            label = "mở khóa" if is_active else "tạm khóa"
            _record_platform_audit(
                "platform_update_user_status",
                "user_profile",
                user_id,
                actor_id=actor_id,
                actor_email=actor_email,
                details={"is_active": bool(is_active)},
            )
            return True, f"Đã {label} tài khoản thành công."
        return False, f"Cập nhật trạng thái thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def delete_user_account(
    user_id: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    """Xóa tài khoản khỏi Supabase Auth (cascade xóa user_profiles & usage logs)."""
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/auth/v1/admin/users/{user_id}",
            headers=_admin_headers(),
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            _record_platform_audit(
                "platform_delete_user",
                "user_profile",
                user_id,
                actor_id=actor_id,
                actor_email=actor_email,
            )
            return True, "Đã xóa tài khoản khỏi hệ thống."
        return False, f"Không thể xóa tài khoản (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# FEEDBACK MANAGEMENT (SUPABASE user_feedbacks)
# =========================================================

def fetch_all_feedbacks(limit: int = 300) -> List[Dict[str, Any]]:
    """Lấy toàn bộ danh sách feedback của người dùng từ public.user_feedbacks."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_feedbacks",
            headers=_admin_headers(),
            params={"select": "*", "order": "created_at.desc", "limit": limit},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_feedback_attachments(feedback_id: str) -> List[Dict[str, Any]]:
    """Lấy danh sách ảnh đính kèm (nếu có) của một feedback."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"] or not feedback_id:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_feedback_attachments",
            headers=_admin_headers(),
            params={
                "feedback_id": f"eq.{feedback_id}",
                "select": "id,filename,mime_type,size_bytes,image_base64,created_at",
                "order": "id.asc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def update_feedback_status_and_reply(
    feedback_id: str,
    status: str,
    admin_reply: Optional[str] = None,
    replied_by: Optional[str] = None,
    replied_by_email: Optional[str] = None,
    email_sent: Optional[bool] = None,
    email_error: Optional[str] = None,
) -> Tuple[bool, str]:
    """Cập nhật trạng thái, nội dung phản hồi của Admin và kết quả gửi email trên Supabase."""
    if status not in ("new", "in_progress", "replied", "resolved"):
        return False, "Trạng thái feedback không hợp lệ."

    cfg = get_supabase_config()
    now_iso = datetime.now(timezone.utc).isoformat()
    payload: Dict[str, Any] = {
        "status": status,
        "updated_at": now_iso,
    }
    if admin_reply is not None:
        payload["admin_reply"] = admin_reply.strip()
        payload["replied_at"] = now_iso
    if replied_by:
        payload["replied_by"] = replied_by
    if replied_by_email:
        payload["replied_by_email"] = replied_by_email
    if email_sent is not None:
        payload["email_sent"] = bool(email_sent)
    if email_error is not None:
        payload["email_error"] = email_error

    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/user_feedbacks",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{feedback_id}"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            return True, "Đã cập nhật phản hồi trên Supabase."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code}): {resp.text[:200]}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def delete_feedback_record(feedback_id: str) -> Tuple[bool, str]:
    """Xóa một bản ghi feedback (cascade xóa ảnh đính kèm)."""
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/user_feedbacks",
            headers=_admin_headers(),
            params={"id": f"eq.{feedback_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            return True, "Đã xóa feedback khỏi Supabase."
        return False, f"Không thể xóa feedback (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


# =========================================================
# PLATFORM ENTERPRISE MANAGEMENT (Cấp Quản trị Hệ thống)
# =========================================================

def fetch_all_companies_platform() -> List[Dict[str, Any]]:
    """Lấy toàn bộ danh sách doanh nghiệp trên nền tảng kèm số lượng nhân viên & tài liệu."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers(),
            params={
                "select": "*,company_members(count),company_documents(count)",
                "order": "created_at.desc",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def create_company_platform(
    name: str,
    tax_code: str = "",
    industry: str = "",
    contact_email: str = "",
    contact_phone: str = "",
    max_members: int = 50,
    owner_user_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_email: str = "",
    company_code: str = "",
    address: str = "",
    representative_name: str = "",
    logo_url: str = "",
    initial_status: str = "active",
    enterprise_enabled: bool = False,
) -> Tuple[bool, str]:
    """Quản trị viên nền tảng tạo doanh nghiệp mới và gán quản trị viên doanh nghiệp (nếu chọn)."""
    from logic.company_service import _slugify, record_company_audit_log, seed_default_roles_and_department

    clean_name = (name or "").strip()
    if len(clean_name) < 2:
        return False, "Tên doanh nghiệp cần ít nhất 2 ký tự."
    clean_status = initial_status if initial_status in ("pending", "active", "locked", "inactive") else "active"

    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=representation"}),
            json={
                "name": clean_name,
                "slug": _slugify(clean_name),
                "company_code": company_code.strip().upper() or None,
                "tax_code": tax_code.strip() or None,
                "industry": industry.strip() or None,
                "address": address.strip() or None,
                "representative_name": representative_name.strip() or None,
                "logo_url": logo_url.strip() or None,
                "contact_email": contact_email.strip() or None,
                "contact_phone": contact_phone.strip() or None,
                "max_members": max(1, int(max_members)),
                "status": clean_status,
                "enterprise_enabled": bool(enterprise_enabled and clean_status == "active"),
                "enterprise_enabled_at": datetime.now(timezone.utc).isoformat() if (enterprise_enabled and clean_status == "active") else None,
                "enterprise_enabled_by": actor_id if (enterprise_enabled and clean_status == "active") else None,
                "created_by": owner_user_id or actor_id,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code not in (200, 201) or not resp.json():
            return False, f"Tạo doanh nghiệp thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"

        company = resp.json()[0]
        seed_default_roles_and_department(company["id"], admin_user_id=owner_user_id)
        record_company_audit_log(
            company_id=company["id"],
            actor_user_id=actor_id,
            actor_email=actor_email,
            action="platform_create_company",
            target_type="company",
            target_id=company["id"],
            details={"name": clean_name, "owner_user_id": owner_user_id, "status": clean_status},
        )
        return True, f"Đã tạo doanh nghiệp '{clean_name}' thành công!"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def update_company_platform(
    company_id: str,
    updates: Dict[str, Any],
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    from logic.company_service import record_company_audit_log

    cfg = get_supabase_config()
    allowed_fields = (
        "name", "company_code", "tax_code", "industry", "address",
        "representative_name", "logo_url", "contact_email", "contact_phone", "max_members",
    )
    allowed = {k: updates[k] for k in allowed_fields if k in updates}
    if "company_code" in allowed and isinstance(allowed["company_code"], str):
        allowed["company_code"] = allowed["company_code"].strip().upper() or None
    allowed["updated_at"] = datetime.now(timezone.utc).isoformat()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{company_id}"},
            json=allowed,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "platform_update_company", "company", company_id, allowed)
            return True, "Đã cập nhật thông tin doanh nghiệp."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code}): {mask_sensitive_text(resp.text[:180])}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def approve_or_reject_company_platform(
    company_id: str,
    decision: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
    note: str = "",
) -> Tuple[bool, str]:
    """Phê duyệt (pending -> active) hoặc từ chối (pending -> inactive) đăng ký doanh nghiệp."""
    from logic.company_service import record_company_audit_log, seed_default_roles_and_department

    if decision not in ("approve", "reject"):
        return False, "Quyết định phê duyệt không hợp lệ."

    cfg = get_supabase_config()
    try:
        r_co = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers(),
            params={"id": f"eq.{company_id}", "select": "id,name,status,created_by"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_co.status_code != 200 or not r_co.json():
            return False, "Không tìm thấy doanh nghiệp."
        co = r_co.json()[0]
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"

    target_status = "active" if decision == "approve" else "inactive"
    patch_body: Dict[str, Any] = {
        "status": target_status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    # Nguyên tắc bắt buộc: Phê duyệt doanh nghiệp KHÔNG tự động bật Enterprise VIP; từ chối thì thu hồi nếu có
    if decision == "reject":
        patch_body["enterprise_enabled"] = False
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{company_id}"},
            json=patch_body,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code not in (200, 204):
            return False, f"Không thể cập nhật trạng thái (HTTP {resp.status_code})."

        if decision == "approve":
            # Đảm bảo doanh nghiệp có bộ vai trò + phòng ban mặc định và người tạo nắm vai trò Quản trị DN
            existing_roles = fetch_company_roles_platform(company_id)
            owner_id = co.get("created_by")
            if not existing_roles:
                seed_default_roles_and_department(company_id, admin_user_id=owner_id)
            elif owner_id:
                admin_role = next((r for r in existing_roles if r.get("is_company_admin") or r.get("code") == "company_admin"), None)
                if admin_role:
                    assign_or_update_member_platform(
                        company_id=company_id,
                        user_id=owner_id,
                        role_id=admin_role["id"],
                        department_id=None,
                        status="active",
                        actor_id=actor_id,
                        actor_email=actor_email,
                    )

        record_company_audit_log(
            company_id,
            actor_id,
            actor_email,
            f"platform_{decision}_company",
            "company",
            company_id,
            {"note": note.strip(), "previous_status": co.get("status"), "new_status": target_status},
        )
        msg = (
            f"Đã phê duyệt và kích hoạt doanh nghiệp '{co.get('name', '')}'!"
            if decision == "approve"
            else f"Đã từ chối / ngừng kích hoạt doanh nghiệp '{co.get('name', '')}'."
        )
        return True, msg
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def toggle_company_status_platform(
    company_id: str,
    new_status: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    from logic.company_service import record_company_audit_log

    if new_status not in ("pending", "active", "locked", "inactive"):
        return False, "Trạng thái không hợp lệ."
    cfg = get_supabase_config()
    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{company_id}"},
            json={"status": new_status, "updated_at": datetime.now(timezone.utc).isoformat()},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            label_map = {
                "active": "kích hoạt / mở khóa",
                "locked": "tạm khóa",
                "inactive": "ngừng hoạt động",
                "pending": "chuyển về chờ xác nhận",
            }
            record_company_audit_log(company_id, actor_id, actor_email, f"platform_{new_status}_company", "company", company_id, {})
            return True, f"Đã {label_map.get(new_status, new_status)} doanh nghiệp thành công."
        return False, f"Thao tác thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def set_company_enterprise_access_platform(
    company_id: str,
    enabled: bool,
    actor_id: Optional[str] = None,
    actor_email: str = "",
    note: str = "",
) -> Tuple[bool, str]:
    """
    Chỉ Platform Admin (service_role) được phép bật hoặc thu hồi quyền Enterprise (VIP)
    cho doanh nghiệp. Trạng thái duyệt (`active`) và quyền Enterprise là 2 điều kiện độc lập.
    """
    from logic.company_service import record_company_audit_log

    if not company_id:
        return False, "Thiếu mã doanh nghiệp."
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return False, "Thiếu cấu hình Supabase Admin."

    try:
        r_co = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers(),
            params={"id": f"eq.{company_id}", "select": "id,name,status,enterprise_enabled"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_co.status_code != 200 or not r_co.json():
            return False, "Không tìm thấy doanh nghiệp."
        co = r_co.json()[0]
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"

    if enabled and co.get("status") != "active":
        return False, "Chỉ có thể kích hoạt quyền Enterprise (VIP) cho doanh nghiệp đang ở trạng thái 'active'."

    now_iso = datetime.now(timezone.utc).isoformat()
    payload: Dict[str, Any] = {
        "enterprise_enabled": bool(enabled),
        "updated_at": now_iso,
    }
    if enabled:
        payload["enterprise_enabled_at"] = now_iso
        payload["enterprise_enabled_by"] = actor_id
    else:
        payload["enterprise_enabled_at"] = None
        payload["enterprise_enabled_by"] = None

    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{company_id}"},
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code not in (200, 204):
            return False, f"Cập nhật quyền Enterprise thất bại (HTTP {resp.status_code})."

        action_name = "platform_enable_enterprise" if enabled else "platform_revoke_enterprise"
        record_company_audit_log(
            company_id=company_id,
            actor_user_id=actor_id,
            actor_email=actor_email,
            action=action_name,
            target_type="company",
            target_id=company_id,
            details={
                "note": (note or "").strip(),
                "previous_enterprise_enabled": bool(co.get("enterprise_enabled", False)),
                "new_enterprise_enabled": bool(enabled),
            },
        )
        msg = (
            f"Đã kích hoạt quyền Enterprise (VIP) cho '{co.get('name', '')}'."
            if enabled
            else f"Đã thu hồi quyền Enterprise (VIP) của '{co.get('name', '')}'."
        )
        return True, msg
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def review_company_cancellation_platform(
    company_id: str,
    decision: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
    note: str = "",
) -> Tuple[bool, str]:
    """
    Platform Admin duyệt hoặc từ chối yêu cầu hủy đăng ký doanh nghiệp:
    - approve: hủy quyền Enterprise VIP, chuyển doanh nghiệp sang 'inactive', khóa thành viên active và đánh dấu approved.
    - reject: giữ nguyên trạng thái doanh nghiệp & quyền hiện tại, đánh dấu cancel_request_status='rejected'.
    """
    from logic.company_service import record_company_audit_log

    if not company_id or decision not in ("approve", "reject"):
        return False, "Yêu cầu hoặc quyết định duyệt hủy không hợp lệ."

    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return False, "Thiếu cấu hình Supabase Admin."

    try:
        r_co = requests.get(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers(),
            params={"id": f"eq.{company_id}", "select": "id,name,status,enterprise_enabled,cancel_request_status"},
            timeout=DEFAULT_TIMEOUT,
        )
        if r_co.status_code != 200 or not r_co.json():
            return False, "Không tìm thấy doanh nghiệp."
        co = r_co.json()[0]
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"

    if co.get("cancel_request_status") != "pending":
        return False, "Doanh nghiệp này hiện không có yêu cầu hủy nào đang chờ duyệt."

    now_iso = datetime.now(timezone.utc).isoformat()
    clean_note = (note or "").strip()
    if decision == "approve":
        patch_body: Dict[str, Any] = {
            "status": "inactive",
            "enterprise_enabled": False,
            "enterprise_enabled_at": None,
            "enterprise_enabled_by": None,
            "cancel_request_status": "approved",
            "cancel_reviewed_at": now_iso,
            "cancel_reviewed_by": actor_id,
            "cancel_review_note": clean_note or None,
            "updated_at": now_iso,
        }
    else:
        patch_body = {
            "cancel_request_status": "rejected",
            "cancel_reviewed_at": now_iso,
            "cancel_reviewed_by": actor_id,
            "cancel_review_note": clean_note or None,
            "updated_at": now_iso,
        }

    try:
        resp = requests.patch(
            f"{cfg['url']}/rest/v1/companies",
            headers=_admin_headers({"Prefer": "return=minimal"}),
            params={"id": f"eq.{company_id}"},
            json=patch_body,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code not in (200, 204):
            return False, f"Cập nhật duyệt hủy thất bại (HTTP {resp.status_code})."

        if decision == "approve":
            # Vô hiệu hóa toàn bộ thành viên doanh nghiệp khi đã duyệt hủy & thu hồi quyền
            try:
                requests.patch(
                    f"{cfg['url']}/rest/v1/company_members",
                    headers=_admin_headers({"Prefer": "return=minimal"}),
                    params={"company_id": f"eq.{company_id}", "status": "eq.active"},
                    json={"status": "inactive", "updated_at": now_iso},
                    timeout=DEFAULT_TIMEOUT,
                )
            except requests.RequestException:
                pass

        action_name = "platform_approve_cancel_company" if decision == "approve" else "platform_reject_cancel_company"
        record_company_audit_log(
            company_id=company_id,
            actor_user_id=actor_id,
            actor_email=actor_email,
            action=action_name,
            target_type="company",
            target_id=company_id,
            details={
                "note": clean_note,
                "previous_status": co.get("status"),
                "previous_enterprise_enabled": bool(co.get("enterprise_enabled", False)),
            },
        )
        if decision == "approve":
            return True, f"Đã duyệt hủy doanh nghiệp '{co.get('name', '')}' và thu hồi toàn bộ quyền Enterprise."
        return True, f"Đã từ chối yêu cầu hủy của doanh nghiệp '{co.get('name', '')}'."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def fetch_all_company_members_platform(company_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lấy nhân viên thuộc tất cả doanh nghiệp (hoặc lọc theo 1 doanh nghiệp)."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    params: Dict[str, Any] = {
        "select": "id,company_id,user_id,department_id,role_id,status,joined_at,"
                  "companies(id,name,status),"
                  "user_profiles!company_members_user_id_fkey(id,email,full_name,role,is_active),"
                  "company_roles(id,name,code,is_company_admin),"
                  "departments(id,name)",
        "order": "joined_at.desc",
    }
    if company_id:
        params["company_id"] = f"eq.{company_id}"
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_admin_headers(),
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_company_roles_platform(company_id: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_roles",
            headers=_admin_headers(),
            params={"company_id": f"eq.{company_id}", "select": "*", "order": "is_company_admin.desc,name.asc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_company_departments_platform(company_id: str) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/departments",
            headers=_admin_headers(),
            params={"company_id": f"eq.{company_id}", "select": "*", "order": "name.asc"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def assign_or_update_member_platform(
    company_id: str,
    user_id: str,
    role_id: str,
    department_id: Optional[str],
    status: str = "active",
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    from logic.company_service import record_company_audit_log

    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_admin_headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
            params={"on_conflict": "company_id,user_id"},
            json={
                "company_id": company_id,
                "user_id": user_id,
                "role_id": role_id,
                "department_id": department_id or None,
                "status": status if status in ("active", "suspended", "inactive") else "active",
                "invited_by": actor_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 201, 204):
            record_company_audit_log(
                company_id, actor_id, actor_email, "platform_assign_member", "company_member", user_id,
                {"role_id": role_id, "department_id": department_id, "status": status},
            )
            return True, "Đã gán / cập nhật nhân viên trong doanh nghiệp."
        return False, f"Thao tác thất bại (HTTP {resp.status_code}): {resp.text[:180]}"
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def remove_member_platform(
    company_id: str,
    member_id: str,
    actor_id: Optional[str] = None,
    actor_email: str = "",
) -> Tuple[bool, str]:
    from logic.company_service import record_company_audit_log

    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/rest/v1/company_members",
            headers=_admin_headers(),
            params={"id": f"eq.{member_id}", "company_id": f"eq.{company_id}"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            record_company_audit_log(company_id, actor_id, actor_email, "platform_remove_member", "company_member", member_id, {})
            return True, "Đã gỡ nhân viên khỏi doanh nghiệp."
        return False, f"Gỡ nhân viên thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def fetch_platform_audit_logs(company_id: Optional[str] = None, limit: int = 300) -> List[Dict[str, Any]]:
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["secret_key"]:
        return []
    params: Dict[str, Any] = {
        "select": "*,companies(name)",
        "order": "created_at.desc",
        "limit": limit,
    }
    if company_id:
        params["company_id"] = f"eq.{company_id}"
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/company_audit_logs",
            headers=_admin_headers(),
            params=params,
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return []


def fetch_user_activity_history_platform(user_id: str, limit: int = 100) -> Dict[str, List[Dict[str, Any]]]:
    """Lấy cả lịch sử sử dụng chức năng AI và nhật ký thao tác doanh nghiệp của 1 tài khoản."""
    cfg = get_supabase_config()
    result: Dict[str, List[Dict[str, Any]]] = {"feature_logs": [], "audit_logs": []}
    if not cfg["url"] or not cfg["secret_key"] or not user_id:
        return result
    try:
        r_feat = requests.get(
            f"{cfg['url']}/rest/v1/feature_usage_logs",
            headers=_admin_headers(),
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,feature_name,feature_group,action_type,status,company_id,created_at,companies(name)",
                "order": "created_at.desc",
                "limit": limit,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_feat.status_code == 200:
            result["feature_logs"] = r_feat.json()
    except requests.RequestException:
        pass
    try:
        r_aud = requests.get(
            f"{cfg['url']}/rest/v1/company_audit_logs",
            headers=_admin_headers(),
            params={
                "actor_user_id": f"eq.{user_id}",
                "select": "id,company_id,action,target_type,target_id,status,details,created_at,companies(name)",
                "order": "created_at.desc",
                "limit": limit,
            },
            timeout=DEFAULT_TIMEOUT,
        )
        if r_aud.status_code == 200:
            result["audit_logs"] = r_aud.json()
    except requests.RequestException:
        pass
    return result
