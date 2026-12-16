# logic/supabase_service.py
"""
Dịch vụ xác thực và kết nối Supabase cho SmartDoc AI.
Hỗ trợ:
- Đăng ký / Đăng nhập bằng Email & Mật khẩu
- Đăng nhập bằng Google OAuth 2.0 (qua Supabase Auth)
- Xác thực phiên làm việc, làm mới token, lấy hồ sơ user_profiles
- Đồng bộ quyền Admin tự động theo cấu hình ADMIN_EMAILS trong .env
"""

import base64
import hashlib
import os
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv

from logic.security_service import mask_sensitive_text

load_dotenv()

DEFAULT_TIMEOUT = 15


def get_supabase_config() -> Dict[str, str]:
    """Đọc cấu hình Supabase từ biến môi trường."""
    load_dotenv(override=False)
    return {
        "url": os.getenv("SUPABASE_URL", "").rstrip("/"),
        "publishable_key": os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip(),
        "secret_key": os.getenv("SUPABASE_SECRET_KEY", "").strip(),
        "jwks_url": os.getenv("SUPABASE_JWKS_URL", "").strip(),
        "app_base_url": os.getenv("APP_BASE_URL", "http://localhost:8501").rstrip("/"),
        "admin_app_base_url": os.getenv("ADMIN_APP_BASE_URL", "http://localhost:8502").rstrip("/"),
    }


def is_supabase_configured() -> bool:
    cfg = get_supabase_config()
    return bool(cfg["url"] and cfg["publishable_key"])


def _get_admin_emails() -> set:
    raw = os.getenv("ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def _public_headers(access_token: Optional[str] = None) -> Dict[str, str]:
    cfg = get_supabase_config()
    headers = {
        "apikey": cfg["publishable_key"],
        "Content-Type": "application/json",
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def _secret_headers() -> Dict[str, str]:
    cfg = get_supabase_config()
    # Supabase sb_secret_* keys are opaque (non-JWT) keys: send via `apikey` header only
    return {
        "apikey": cfg["secret_key"],
        "Content-Type": "application/json",
    }


def _extract_error_message(resp: requests.Response, default_msg: str) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            msg = (
                data.get("msg")
                or data.get("error_description")
                or data.get("message")
                or data.get("error")
            )
            if msg:
                return _translate_auth_error(mask_sensitive_text(str(msg)))
    except Exception:
        pass
    return f"{default_msg} (HTTP {resp.status_code})"


def _translate_auth_error(msg: str) -> str:
    lower = msg.lower()
    if "invalid login credentials" in lower:
        return "Email hoặc mật khẩu không chính xác."
    if "email not confirmed" in lower:
        return "Email chưa được xác nhận. Vui lòng kiểm tra hộp thư đến để xác nhận tài khoản."
    if "user already registered" in lower or "already been registered" in lower:
        return "Email này đã được đăng ký. Vui lòng chuyển sang tab Đăng nhập."
    if "password should be at least" in lower:
        return "Mật khẩu phải có ít nhất 6 ký tự."
    if "unable to validate email address" in lower or "invalid email" in lower:
        return "Địa chỉ email không hợp lệ."
    if "rate limit" in lower or "too many requests" in lower:
        return "Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút."
    if "provider is not enabled" in lower or "unsupported provider" in lower:
        return "Đăng nhập Google chưa được bật trên Supabase. Vui lòng bật Google Provider trong Supabase Dashboard."
    return msg


# =========================================================
# 1. AUTHENTICATION (EMAIL & GOOGLE OAUTH)
# =========================================================

def sign_up_with_email(
    email: str,
    password: str,
    full_name: str = "",
    redirect_to: Optional[str] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Đăng ký tài khoản mới bằng Email & Mật khẩu.
    Trả về (success, message, session_data | None).
    """
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["publishable_key"]:
        return False, "Chưa cấu hình SUPABASE_URL hoặc SUPABASE_PUBLISHABLE_KEY.", None

    email_clean = email.strip().lower()
    name_clean = full_name.strip() or email_clean.split("@")[0]

    payload: Dict[str, Any] = {
        "email": email_clean,
        "password": password,
        "data": {
            "full_name": name_clean,
        },
    }
    params = {}
    if redirect_to or cfg["app_base_url"]:
        params["redirect_to"] = redirect_to or cfg["app_base_url"]

    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/signup",
            headers=_public_headers(),
            params=params,
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Không thể kết nối đến máy chủ Supabase: {exc}", None

    if resp.status_code not in (200, 201):
        return False, _extract_error_message(resp, "Đăng ký thất bại"), None

    data = resp.json()
    user = data.get("user") or (data if data.get("id") else None)
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")

    # Kiểm tra trường hợp Supabase trả về user rỗng identities (email đã tồn tại khi bật email confirm)
    if user and isinstance(user.get("identities"), list) and len(user["identities"]) == 0:
        return False, "Email này đã được đăng ký trước đó. Vui lòng đăng nhập.", None

    if user and user.get("id"):
        _maybe_promote_configured_admin(user["id"], email_clean)

    if access_token and user:
        profile = fetch_user_profile(user["id"], access_token)
        session = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user": user,
            "profile": profile,
        }
        return True, "Đăng ký thành công! Đang đăng nhập vào hệ thống...", session

    return (
        True,
        "Đăng ký thành công! Vui lòng kiểm tra hộp thư email để xác nhận tài khoản trước khi đăng nhập.",
        None,
    )


def sign_in_with_email(email: str, password: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Đăng nhập bằng Email & Mật khẩu."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["publishable_key"]:
        return False, "Chưa cấu hình SUPABASE_URL hoặc SUPABASE_PUBLISHABLE_KEY.", None

    email_clean = email.strip().lower()
    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/token",
            params={"grant_type": "password"},
            headers=_public_headers(),
            json={"email": email_clean, "password": password},
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Không thể kết nối đến máy chủ Supabase: {exc}", None

    if resp.status_code != 200:
        return False, _extract_error_message(resp, "Đăng nhập thất bại"), None

    data = resp.json()
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    user = data.get("user")

    if not access_token or not user:
        return False, "Phản hồi xác thực không hợp lệ từ Supabase.", None

    _maybe_promote_configured_admin(user["id"], user.get("email", email_clean))
    profile = fetch_user_profile(user["id"], access_token)
    if profile and not profile.get("is_active", True):
        return False, "Tài khoản của bạn đã bị quản trị viên tạm khóa. Vui lòng liên hệ Admin.", None

    session = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user,
        "profile": profile,
    }
    return True, "Đăng nhập thành công!", session


def generate_pkce_pair() -> Tuple[str, str]:
    """Tạo cặp (code_verifier, code_challenge) chuẩn OAuth 2.0 PKCE S256."""
    code_verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return code_verifier, code_challenge


def build_google_oauth_url(
    redirect_to: Optional[str] = None,
    code_challenge: Optional[str] = None,
) -> str:
    """
    Tạo URL đăng nhập Google OAuth qua Supabase Auth.
    Sử dụng OAuth 2.0 PKCE (trả về ?code=... trực tiếp cho Streamlit, không phụ thuộc JS/iframe).
    """
    cfg = get_supabase_config()
    target_redirect = (redirect_to or cfg["app_base_url"]).rstrip("/")
    params: Dict[str, str] = {
        "provider": "google",
        "redirect_to": target_redirect,
        "prompt": "select_account",
    }
    if code_challenge:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "s256"
    query = urlencode(params)
    return f"{cfg['url']}/auth/v1/authorize?{query}"


def exchange_pkce_code(
    auth_code: str,
    code_verifier: str,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Đổi mã ?code=... từ Google OAuth PKCE callback lấy access_token, refresh_token và hồ sơ user.
    """
    cfg = get_supabase_config()
    if not auth_code or not code_verifier:
        return False, "Thiếu mã xác thực PKCE. Vui lòng nhấn Đăng nhập Google lại.", None

    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/token",
            params={"grant_type": "pkce"},
            headers=_public_headers(),
            json={"auth_code": auth_code, "code_verifier": code_verifier},
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Không thể kết nối Supabase để đổi mã OAuth: {exc}", None

    if resp.status_code != 200:
        return False, _extract_error_message(resp, "Xác thực Google OAuth thất bại"), None

    data = resp.json()
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    user = data.get("user")

    if not access_token or not user:
        return False, "Phản hồi xác thực Google từ Supabase không hợp lệ.", None

    _maybe_promote_configured_admin(user["id"], user.get("email", ""))
    profile = fetch_user_profile(user["id"], access_token)
    if profile and not profile.get("is_active", True):
        return False, "Tài khoản của bạn đã bị quản trị viên tạm khóa. Vui lòng liên hệ Admin.", None

    session = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user,
        "profile": profile,
    }
    return True, "Đăng nhập Google thành công!", session


def get_auth_provider_settings() -> Dict[str, Any]:
    """Kiểm tra các phương thức đăng nhập đang bật trên Supabase Auth."""
    cfg = get_supabase_config()
    if not cfg["url"] or not cfg["publishable_key"]:
        return {}
    try:
        resp = requests.get(
            f"{cfg['url']}/auth/v1/settings",
            headers=_public_headers(),
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()
    except requests.RequestException:
        pass
    return {}


def verify_access_token(
    access_token: str,
    refresh_token: Optional[str] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Xác thực access_token (từ Google OAuth callback hoặc phiên hiện tại)
    với endpoint /auth/v1/user của Supabase.
    """
    cfg = get_supabase_config()
    if not access_token:
        return False, "Thiếu token xác thực.", None

    try:
        resp = requests.get(
            f"{cfg['url']}/auth/v1/user",
            headers=_public_headers(access_token),
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Lỗi xác thực phiên đăng nhập: {exc}", None

    if resp.status_code != 200:
        # Thử refresh nếu có refresh_token
        if refresh_token:
            return refresh_auth_session(refresh_token)
        return False, _extract_error_message(resp, "Phiên đăng nhập đã hết hạn"), None

    user = resp.json()
    if not user or not user.get("id"):
        return False, "Không lấy được thông tin người dùng từ Supabase.", None

    _maybe_promote_configured_admin(user["id"], user.get("email", ""))
    profile = fetch_user_profile(user["id"], access_token)
    if profile and not profile.get("is_active", True):
        return False, "Tài khoản của bạn đã bị quản trị viên tạm khóa. Vui lòng liên hệ Admin.", None

    session = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user,
        "profile": profile,
    }
    return True, "Xác thực thành công!", session


def refresh_auth_session(refresh_token: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Làm mới phiên làm việc bằng refresh_token."""
    cfg = get_supabase_config()
    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/token",
            params={"grant_type": "refresh_token"},
            headers=_public_headers(),
            json={"refresh_token": refresh_token},
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Không thể làm mới phiên đăng nhập: {exc}", None

    if resp.status_code != 200:
        return False, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", None

    data = resp.json()
    access_token = data.get("access_token")
    new_refresh = data.get("refresh_token", refresh_token)
    user = data.get("user")
    if not access_token or not user:
        return False, "Phiên làm mới không hợp lệ.", None

    profile = fetch_user_profile(user["id"], access_token)
    return True, "Đã làm mới phiên.", {
        "access_token": access_token,
        "refresh_token": new_refresh,
        "user": user,
        "profile": profile,
    }


def sign_out(access_token: Optional[str]) -> None:
    """Đăng xuất phiên hiện tại trên Supabase Auth."""
    if not access_token:
        return
    cfg = get_supabase_config()
    try:
        requests.post(
            f"{cfg['url']}/auth/v1/logout",
            headers=_public_headers(access_token),
            timeout=8,
        )
    except requests.RequestException:
        pass


def request_password_reset(email: str, redirect_to: Optional[str] = None) -> Tuple[bool, str]:
    """Gửi email khôi phục mật khẩu qua Supabase Auth (`/auth/v1/recover`)."""
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return False, "Vui lòng nhập địa chỉ email hợp lệ."
    if not is_supabase_configured():
        return False, "Chưa cấu hình kết nối Supabase."
    cfg = get_supabase_config()
    params: Dict[str, str] = {}
    if redirect_to:
        params["redirect_to"] = redirect_to
    try:
        resp = requests.post(
            f"{cfg['url']}/auth/v1/recover",
            headers=_public_headers(),
            params=params or None,
            json={"email": clean_email},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code in (200, 204):
            return True, f"Nếu email `{clean_email}` tồn tại trong hệ thống, liên kết đặt lại mật khẩu đã được gửi."
        return False, _extract_error_message(resp, "Không thể gửi yêu cầu khôi phục mật khẩu.")
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


def update_user_password(access_token: str, new_password: str) -> Tuple[bool, str]:
    """Cập nhật mật khẩu mới cho phiên đã xác thực hoặc từ liên kết khôi phục."""
    if not access_token:
        return False, "Phiên xác thực không hợp lệ."
    if not new_password or len(new_password) < 6:
        return False, "Mật khẩu mới phải có ít nhất 6 ký tự."
    cfg = get_supabase_config()
    try:
        resp = requests.put(
            f"{cfg['url']}/auth/v1/user",
            headers=_public_headers(access_token),
            json={"password": new_password},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            return True, "Đã cập nhật mật khẩu thành công."
        return False, _extract_error_message(resp, "Cập nhật mật khẩu thất bại.")
    except requests.RequestException as exc:
        return False, f"Lỗi kết nối Supabase: {mask_sensitive_text(exc)}"


# =========================================================
# 2. USER PROFILE SYNC & FETCH
# =========================================================

def fetch_user_profile(user_id: str, access_token: str) -> Optional[Dict[str, Any]]:
    """Lấy thông tin hồ sơ từ public.user_profiles theo RLS của người dùng."""
    cfg = get_supabase_config()
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers=_public_headers(access_token),
            params={"id": f"eq.{user_id}", "select": "*"},
            timeout=DEFAULT_TIMEOUT,
        )
        if resp.status_code == 200:
            rows = resp.json()
            if rows:
                return rows[0]
    except requests.RequestException:
        pass

    # Fallback bằng secret key nếu profile vừa được trigger tạo
    if cfg["secret_key"]:
        try:
            resp = requests.get(
                f"{cfg['url']}/rest/v1/user_profiles",
                headers=_secret_headers(),
                params={"id": f"eq.{user_id}", "select": "*"},
                timeout=DEFAULT_TIMEOUT,
            )
            if resp.status_code == 200:
                rows = resp.json()
                if rows:
                    return rows[0]
        except requests.RequestException:
            pass
    return None


def _maybe_promote_configured_admin(user_id: str, email: str) -> None:
    """Nếu email nằm trong biến môi trường ADMIN_EMAILS, tự động nâng quyền lên admin."""
    admin_emails = _get_admin_emails()
    if not admin_emails or email.strip().lower() not in admin_emails:
        return
    cfg = get_supabase_config()
    if not cfg["secret_key"]:
        return
    try:
        requests.patch(
            f"{cfg['url']}/rest/v1/user_profiles",
            headers={**_secret_headers(), "Prefer": "return=minimal"},
            params={"id": f"eq.{user_id}"},
            json={"role": "admin", "updated_at": datetime.now(timezone.utc).isoformat()},
            timeout=10,
        )
    except requests.RequestException:
        pass


# =========================================================
# 3. FEATURE USAGE LOGGING (USER-SCOPED)
# =========================================================

def insert_feature_usage_log(
    user_id: str,
    access_token: str,
    feature_name: str,
    feature_group: str = "GENERAL",
    action_type: str = "use",
    status: str = "success",
    metadata: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Ghi 1 lượt sử dụng chức năng vào public.feature_usage_logs.
    Trigger DB tự động cộng dồn vào public.user_feature_counts và public.user_profiles.total_feature_uses.
    """
    cfg = get_supabase_config()
    if not cfg["url"] or not user_id or not feature_name:
        return False

    payload = {
        "user_id": user_id,
        "feature_name": feature_name,
        "feature_group": feature_group or "GENERAL",
        "action_type": action_type or "use",
        "status": status if status in ("success", "error") else "success",
        "metadata": metadata or {},
    }
    if metadata and metadata.get("company_id"):
        payload["company_id"] = metadata["company_id"]

    headers = _public_headers(access_token) if access_token else _secret_headers()
    headers["Prefer"] = "return=minimal"

    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/feature_usage_logs",
            headers=headers,
            json=payload,
            timeout=8,
        )
        return resp.status_code in (200, 201, 204)
    except requests.RequestException:
        return False


# =========================================================
# 4. USER FEEDBACK STORAGE (SUPABASE SYNC)
# =========================================================

def submit_user_feedback_to_supabase(
    user_id: str,
    access_token: str,
    user_name: str,
    user_email: str,
    feedback_type: str,
    content: str,
    attachments: Sequence[Tuple[str, str, bytes]] = (),
    local_feedback_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[str]]:
    """
    Lưu feedback của người dùng lên bảng public.user_feedbacks (và ảnh đính kèm nếu có).
    `attachments`: danh sách tuple (filename, mime_type, raw_bytes).
    Trả về (success, message, supabase_feedback_id | None).
    """
    cfg = get_supabase_config()
    if not cfg["url"] or not user_id:
        return False, "Chưa có thông tin phiên đăng nhập Supabase.", None

    clean_name = (user_name or "").strip() or (user_email.split("@")[0] if user_email else "User")
    clean_email = (user_email or "").strip().lower()
    att_list = list(attachments or [])

    headers = _public_headers(access_token) if access_token else _secret_headers()
    headers["Prefer"] = "return=representation"

    payload = {
        "local_feedback_id": local_feedback_id,
        "user_id": user_id,
        "user_name": clean_name,
        "user_email": clean_email,
        "feedback_type": feedback_type,
        "content": content.strip(),
        "attachments_count": len(att_list),
        "status": "new",
    }

    try:
        resp = requests.post(
            f"{cfg['url']}/rest/v1/user_feedbacks",
            headers=headers,
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        return False, f"Không thể kết nối Supabase để lưu feedback: {exc}", None

    if resp.status_code not in (200, 201):
        return False, _extract_error_message(resp, "Không thể lưu feedback lên Supabase"), None

    rows = resp.json()
    fb_id = rows[0]["id"] if isinstance(rows, list) and rows else None

    if fb_id and att_list:
        att_rows = [
            {
                "feedback_id": fb_id,
                "filename": name,
                "mime_type": mime,
                "size_bytes": len(raw_bytes),
                "image_base64": base64.b64encode(raw_bytes).decode("ascii"),
            }
            for name, mime, raw_bytes in att_list
        ]
        try:
            att_headers = _public_headers(access_token) if access_token else _secret_headers()
            att_headers["Prefer"] = "return=minimal"
            requests.post(
                f"{cfg['url']}/rest/v1/user_feedback_attachments",
                headers=att_headers,
                json=att_rows,
                timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException:
            pass

    return True, "Đã đồng bộ feedback lên Supabase.", fb_id


def fetch_my_feedbacks(user_id: str, access_token: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Lấy danh sách feedback đã gửi của chính người dùng đang đăng nhập."""
    cfg = get_supabase_config()
    if not cfg["url"] or not user_id or not access_token:
        return []
    try:
        resp = requests.get(
            f"{cfg['url']}/rest/v1/user_feedbacks",
            headers=_public_headers(access_token),
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,feedback_type,content,status,admin_reply,replied_at,email_sent,attachments_count,created_at",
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
