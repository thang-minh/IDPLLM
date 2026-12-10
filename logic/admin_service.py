# logic/admin_service.py
"""
Dịch vụ quản trị tách biệt hoàn toàn dành riêng cho Admin Dashboard (admin_app.py).
Sử dụng SUPABASE_SECRET_KEY trên phía server (chỉ được gọi sau khi đã xác thực quyền admin).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from logic.supabase_service import DEFAULT_TIMEOUT, get_supabase_config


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


def update_user_role(user_id: str, new_role: str) -> Tuple[bool, str]:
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
            return True, f"Đã cập nhật vai trò thành {new_role.upper()}."
        return False, f"Cập nhật thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def update_user_active_status(user_id: str, is_active: bool) -> Tuple[bool, str]:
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
            return True, f"Đã {label} tài khoản thành công."
        return False, f"Cập nhật trạng thái thất bại (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


def delete_user_account(user_id: str) -> Tuple[bool, str]:
    """Xóa tài khoản khỏi Supabase Auth (cascade xóa user_profiles & usage logs)."""
    cfg = get_supabase_config()
    try:
        resp = requests.delete(
            f"{cfg['url']}/auth/v1/admin/users/{user_id}",
            headers=_admin_headers(),
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            return True, "Đã xóa tài khoản khỏi hệ thống."
        return False, f"Không thể xóa tài khoản (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {exc}"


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
