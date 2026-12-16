# logic/security_service.py
"""
Trung tâm Bảo mật, Xác thực RBAC 3 cấp, Khử thông tin nhạy cảm khi ghi log
và Kiểm định Tệp tải lên cho hệ thống đa doanh nghiệp IDPLLM.
"""

from datetime import datetime, timezone
import base64
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

MAX_COMPANY_FILE_BYTES = 50 * 1024 * 1024  # 50 MB (khớp giới hạn bucket company-documents)

ALLOWED_COMPANY_EXTENSIONS: Set[str] = {
    "pdf",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "docx",
    "doc",
    "xlsx",
    "csv",
    "txt",
}

EXTENSION_MIME_MAP: Dict[str, str] = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "txt": "text/plain",
}

ALL_PERMISSION_KEYS: List[str] = [
    # Nhóm Quản lý doanh nghiệp
    "company_view",
    "company_edit",
    "manage_departments",
    "manage_members",
    "member_invite",
    "member_suspend",
    "manage_company",
    # Nhóm Quản lý quyền hạn
    "role_view",
    "role_create",
    "role_edit",
    "role_delete",
    "role_assign",
    "manage_roles",
    # Nhóm Quản lý tài liệu
    "doc_view",
    "doc_upload",
    "doc_edit",
    "doc_delete",
    "doc_download",
    "doc_share",
    "doc_version_manage",
    "manage_documents",
    # Nhóm Xử lý AI
    "doc_ocr_extract",
    "doc_classify",
    "doc_image_classify",
    "doc_pii_detect",
    "doc_pii_redact",
    "doc_qna_graph",
    "doc_form_extract",
    "doc_translate_sentiment",
    "doc_pdf_tools",
    # Nhóm Quản lý và giám sát
    "view_company_logs",
    "view_processing_history",
    "view_company_reports",
]

# Chỉ dùng để kế thừa tương thích ngược khi vai trò cũ chưa lưu khóa chi tiết trong JSONB.
# Nếu khóa chi tiết đã được gán giá trị False tường minh -> luôn từ chối.
PARENT_PERMISSION_FALLBACKS: Dict[str, str] = {
    "company_view": "manage_company",
    "company_edit": "manage_company",
    "member_invite": "manage_members",
    "member_suspend": "manage_members",
    "role_view": "manage_roles",
    "role_create": "manage_roles",
    "role_edit": "manage_roles",
    "role_delete": "manage_roles",
    "role_assign": "manage_members",
    "doc_edit": "manage_documents",
    "doc_share": "manage_documents",
    "doc_version_manage": "manage_documents",
    "doc_image_classify": "doc_classify",
    "doc_form_extract": "doc_ocr_extract",
    "view_processing_history": "view_company_logs",
    "view_company_reports": "view_company_logs",
}

_JWT_PATTERN = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_SECRET_KEY_PATTERN = re.compile(
    r"\b(?:sb_secret_[A-Za-z0-9_-]+|sb_publishable_[A-Za-z0-9_-]+|gsk_[A-Za-z0-9_-]+|sk-or-[A-Za-z0-9_-]+)\b"
)


# =========================================================
# 1. SECRET / JWT SANITIZATION & TOKEN CLAIM VALIDATION
# =========================================================

def mask_sensitive_text(text: Any) -> str:
    """Ẩn JWT, refresh token hoặc secret key khỏi chuỗi log/thông báo lỗi."""
    raw = str(text or "")
    raw = _JWT_PATTERN.sub("[REDACTED_JWT]", raw)
    raw = _SECRET_KEY_PATTERN.sub("[REDACTED_KEY]", raw)
    raw = re.sub(
        r'("(?:access_token|refresh_token|password|secret_key|apikey)"\s*:\s*")[^"]*(")',
        r"\1[REDACTED]\2",
        raw,
        flags=re.IGNORECASE,
    )
    return raw


def decode_jwt_payload_unverified(token: str) -> Dict[str, Any]:
    """Giải mã phần payload JWT (chỉ để đọc claim exp/sub phục vụ kiểm tra hạn phiên cục bộ)."""
    if not token or token.count(".") != 2:
        return {}
    try:
        payload_b64 = token.split(".")[1]
        padding = "=" * (-len(payload_b64) % 4)
        decoded = base64.urlsafe_b64decode(payload_b64 + padding)
        data = json.loads(decoded.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def validate_jwt_claims(token: str, leeway_seconds: int = 60) -> Tuple[bool, bool, Dict[str, Any]]:
    """
    Kiểm tra cấu trúc JWT và hạn dùng `exp`.
    Trả về: (is_structurally_valid, needs_refresh, claims_dict)
    """
    claims = decode_jwt_payload_unverified(token)
    if not claims or not claims.get("sub"):
        return False, True, {}

    exp = claims.get("exp")
    if exp is None:
        return True, False, claims

    try:
        exp_ts = float(exp)
    except (TypeError, ValueError):
        return False, True, {}

    now_ts = datetime.now(timezone.utc).timestamp()
    needs_refresh = exp_ts <= (now_ts + max(0, int(leeway_seconds)))
    return True, needs_refresh, claims


# =========================================================
# 2. PHÂN QUYỀN 3 CẤP (PLATFORM ADMIN / COMPANY ADMIN / MEMBER)
# =========================================================

def is_platform_admin(profile: Optional[Dict[str, Any]]) -> bool:
    """Kiểm tra quyền Quản trị viên hệ thống từ public.user_profiles.role."""
    if not isinstance(profile, dict):
        return False
    return str(profile.get("role") or "").lower() == "admin" and bool(profile.get("is_active", True))


def is_company_enterprise_eligible(
    membership: Optional[Dict[str, Any]],
    user_profile: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """
    Kiểm tra đồng thời đủ điều kiện sử dụng Enterprise (VIP) theo ngữ cảnh:
      1. Tài khoản người dùng đang active (nếu truyền `user_profile`).
      2. Có tư cách thành viên trong doanh nghiệp và membership đang active.
      3. Công ty đã được Platform Admin phê duyệt & đang hoạt động (`status == 'active'`).
      4. Công ty đã được kích hoạt quyền Enterprise (`enterprise_enabled == True`).
    """
    if user_profile is not None and not bool(user_profile.get("is_active", True)):
        return False, "Tài khoản người dùng đang bị khóa."
    if not isinstance(membership, dict) or not membership.get("company_id"):
        return False, "Bạn đang ở Không gian cá nhân (chưa chọn doanh nghiệp hợp lệ)."

    company = membership.get("companies") or {}
    co_status = company.get("status")
    if co_status == "pending":
        return False, "Doanh nghiệp đang chờ Quản trị viên hệ thống phê duyệt kích hoạt."
    if co_status != "active":
        return False, f"Doanh nghiệp đang ở trạng thái '{co_status or 'locked'}', không thể sử dụng tính năng Enterprise."
    if not bool(company.get("enterprise_enabled", False)):
        return False, "Doanh nghiệp đã được duyệt hoạt động nhưng chưa được kích hoạt quyền Enterprise (VIP)."
    if membership.get("status") != "active":
        return False, f"Trạng thái thành viên hiện tại là '{membership.get('status')}', không hoạt động."
    return True, ""


def is_company_admin_membership(membership: Optional[Dict[str, Any]]) -> bool:
    """Kiểm tra quyền Quản trị viên trong phạm vi doanh nghiệp đang chọn (bắt buộc đủ điều kiện Enterprise)."""
    eligible, _ = is_company_enterprise_eligible(membership)
    if not eligible:
        return False
    role = (membership or {}).get("company_roles") or {}
    perms = role.get("permissions") if isinstance(role.get("permissions"), dict) else {}
    return bool(role.get("is_company_admin")) or bool(perms.get("manage_company"))


def _is_override_active(override: Dict[str, Any]) -> bool:
    exp = override.get("expires_at")
    if not exp:
        return True
    try:
        dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        return dt > datetime.now(timezone.utc)
    except Exception:
        return False


def evaluate_effective_permissions(
    membership: Optional[Dict[str, Any]],
    member_overrides: Optional[List[Dict[str, Any]]] = None,
    user_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, bool]:
    """
    Tính tập quyền thực tế của một thành viên trong doanh nghiệp:
    1. Kiểm tra user_profiles.is_active (nếu có), membership.status == 'active' và company.status == 'active'.
    2. Nếu là Quản trị viên doanh nghiệp -> toàn bộ quyền trong phạm vi DN đó (KHÔNG phải Platform Admin).
    3. Kết hợp quyền của vai trò (`company_roles.permissions`) với ghi đè riêng (`company_member_permissions`).
    """
    if user_profile is not None and not bool(user_profile.get("is_active", True)):
        return {k: False for k in ALL_PERMISSION_KEYS}

    if not isinstance(membership, dict):
        return {}

    company = membership.get("companies") or {}
    role = membership.get("company_roles") or {}
    if (
        membership.get("status") != "active"
        or company.get("status") != "active"
        or not bool(company.get("enterprise_enabled", False))
    ):
        return {k: False for k in ALL_PERMISSION_KEYS}

    perms = role.get("permissions") if isinstance(role.get("permissions"), dict) else {}
    if bool(role.get("is_company_admin")) or bool(perms.get("manage_company")):
        return {k: True for k in ALL_PERMISSION_KEYS}

    effective: Dict[str, bool] = {}
    for k in ALL_PERMISSION_KEYS:
        if k in perms:
            effective[k] = bool(perms.get(k))
        else:
            parent_k = PARENT_PERMISSION_FALLBACKS.get(k)
            effective[k] = bool(perms.get(parent_k, False)) if parent_k else False

    explicit_denies: Set[str] = set()
    for ov in member_overrides or []:
        code = ov.get("permission_code")
        effect = ov.get("effect")
        if code in effective and _is_override_active(ov):
            if effect == "deny":
                explicit_denies.add(code)
                effective[code] = False
            elif effect == "allow":
                effective[code] = True

    if effective.get("manage_company") and "manage_company" not in explicit_denies:
        effective = {k: (k not in explicit_denies) for k in ALL_PERMISSION_KEYS}
    return effective


def can_access_company_document(
    doc: Dict[str, Any],
    membership: Optional[Dict[str, Any]],
    user_id: str,
    action: str = "view",
    doc_permissions: Optional[List[Dict[str, Any]]] = None,
    member_overrides: Optional[List[Dict[str, Any]]] = None,
    user_group_ids: Optional[Set[str]] = None,
) -> bool:
    """
    Kiểm tra phía ứng dụng (khớp logic RLS trên DB) xem thành viên có quyền
    `view`/`process`/`download`/`edit`/`upload_version`/`share`/`delete`
    trên tài liệu `doc` thuộc doanh nghiệp hay không.
    """
    if not doc or not membership or not user_id:
        return False

    if str(doc.get("status") or "active") == "deleted":
        return False

    company = membership.get("companies") or {}
    company_id = membership.get("company_id") or company.get("id")
    if (
        not company_id
        or doc.get("company_id") != company_id
        or company.get("status") != "active"
        or not bool(company.get("enterprise_enabled", False))
        or membership.get("status") != "active"
    ):
        return False

    eff = evaluate_effective_permissions(membership, member_overrides=member_overrides)
    if not eff:
        return False

    if eff.get("manage_company") or eff.get("manage_documents"):
        return True

    role_id = membership.get("role_id") or (membership.get("company_roles") or {}).get("id")
    dept_id = membership.get("department_id")
    group_ids = set(str(g) for g in (user_group_ids or set()) if g)

    # Kiểm tra ACL tường minh gắn trên tài liệu (user / role / department / group)
    acl_granted = False
    acl_view_granted = False
    action_flag_map = {
        "view": "can_view",
        "process": "can_process",
        "download": "can_download",
        "edit": "can_edit",
        "upload_version": "can_upload_version",
        "share": "can_share",
        "delete": "can_delete",
    }
    target_flag = action_flag_map.get(action)

    for dp in doc_permissions or []:
        if dp.get("document_id") != doc.get("id"):
            continue
        t_type = dp.get("target_type")
        t_id = dp.get("target_id")
        target_match = (
            (t_type == "user" and t_id == user_id)
            or (t_type == "role" and role_id and t_id == role_id)
            or (t_type == "department" and dept_id and t_id == dept_id)
            or (t_type == "group" and t_id and str(t_id) in group_ids)
        )
        if not target_match:
            continue
        if bool(dp.get("can_view")):
            acl_view_granted = True
        if target_flag and bool(dp.get(target_flag)):
            acl_granted = True

    # Quyền xem cơ sở
    can_view_base = (
        doc.get("uploaded_by") == user_id
        or doc.get("visibility") == "company"
        or (doc.get("visibility") == "department" and bool(dept_id) and doc.get("department_id") == dept_id)
        or acl_view_granted
    )
    if not can_view_base and not acl_granted:
        return False

    if action == "view":
        return can_view_base or acl_granted
    if action == "download":
        return bool(eff.get("doc_download")) or acl_granted
    if action == "edit":
        return bool(eff.get("doc_edit")) or acl_granted
    if action == "upload_version":
        return bool(eff.get("doc_version_manage")) or acl_granted
    if action == "share":
        return bool(eff.get("doc_share")) or acl_granted
    if action == "delete":
        return bool(eff.get("doc_delete")) or acl_granted
    if action == "process":
        has_ai_perm = any(
            eff.get(k, False)
            for k in (
                "doc_ocr_extract",
                "doc_classify",
                "doc_image_classify",
                "doc_form_extract",
                "doc_pii_detect",
                "doc_pii_redact",
                "doc_qna_graph",
                "doc_translate_sentiment",
                "doc_pdf_tools",
            )
        )
        return has_ai_perm or acl_granted
    return False


# =========================================================
# 3. KIỂM ĐỊNH TỆP TẢI LÊN & ĐƯỜNG DẪN SUPABASE STORAGE
# =========================================================

def sanitize_storage_filename(file_name: str) -> str:
    """Làm sạch tên tệp, loại bỏ path traversal và ký tự điều khiển."""
    base = os.path.basename(str(file_name or "").replace("\\", "/")).strip()
    base = base.replace("\x00", "")
    if not base or base in (".", ".."):
        return "document"
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", base).lstrip(".")
    return (cleaned or "document")[:120]


def is_valid_company_storage_path(company_id: str, storage_path: str) -> bool:
    """Đảm bảo đường dẫn Storage luôn nằm đúng trong thư mục UUID của doanh nghiệp và không chứa `..`."""
    if not company_id or not storage_path:
        return False
    try:
        parsed = str(uuid.UUID(str(company_id)))
    except ValueError:
        return False

    normalized = str(storage_path).replace("\\", "/")
    if ".." in normalized or normalized.startswith("/") or "\x00" in normalized:
        return False
    prefix = f"{parsed}/"
    return normalized.startswith(prefix) and len(normalized) > len(prefix)


def _check_magic_bytes(ext: str, data: bytes) -> Tuple[bool, str]:
    """Kiểm tra chữ ký nhị phân (magic bytes) để chặn tệp giả mạo phần mở rộng."""
    if ext == "pdf":
        if b"%PDF-" not in data[:1024]:
            return False, "Nội dung tệp không đúng định dạng PDF hợp lệ (%PDF-)."
        return True, ""
    if ext == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            return False, "Nội dung tệp không đúng định dạng ảnh PNG hợp lệ."
        return True, ""
    if ext in ("jpg", "jpeg"):
        if not data.startswith(b"\xff\xd8\xff"):
            return False, "Nội dung tệp không đúng định dạng ảnh JPEG hợp lệ."
        return True, ""
    if ext == "webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            return False, "Nội dung tệp không đúng định dạng ảnh WEBP hợp lệ."
        return True, ""
    if ext in ("docx", "xlsx"):
        if not (data.startswith(b"PK\x03\x04") or data.startswith(b"PK\x05\x06") or data.startswith(b"PK\x07\x08")):
            return False, f"Nội dung tệp .{ext} không đúng cấu trúc tài liệu Office OpenXML."
        return True, ""
    if ext == "doc":
        if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            return False, "Nội dung tệp .doc không đúng chữ ký tài liệu Word."
        return True, ""
    if ext in ("txt", "csv"):
        sample = data[:8192]
        if b"\x00" in sample:
            return False, f"Tệp .{ext} chứa dữ liệu nhị phân không hợp lệ."
        return True, ""
    return False, f"Định dạng .{ext} không được hỗ trợ."


def validate_company_upload(
    file_name: str,
    file_bytes: bytes,
    declared_mime: Optional[str] = None,
) -> Tuple[bool, str, str, str]:
    """
    Kiểm tra an toàn tệp tải lên Kho Tài liệu Doanh nghiệp.
    Trả về: (ok, error_message, normalized_mime_type, sha256_hex)
    """
    if not file_name or "\x00" in file_name:
        return False, "Tên tệp không hợp lệ.", "", ""
    if not isinstance(file_bytes, (bytes, bytearray)) or len(file_bytes) == 0:
        return False, "Tệp rỗng hoặc không đọc được dữ liệu.", "", ""
    if len(file_bytes) > MAX_COMPANY_FILE_BYTES:
        return False, "Kích thước tệp vượt quá giới hạn tối đa 50 MB.", "", ""

    clean_name = os.path.basename(file_name.replace("\\", "/"))
    ext = clean_name.rsplit(".", 1)[-1].lower() if "." in clean_name else ""
    if ext not in ALLOWED_COMPANY_EXTENSIONS:
        allowed_txt = ", ".join(sorted(ALLOWED_COMPANY_EXTENSIONS))
        return False, f"Định dạng tệp '.{ext}' không được phép. Chỉ chấp nhận: {allowed_txt}.", "", ""

    ok_magic, err_magic = _check_magic_bytes(ext, bytes(file_bytes))
    if not ok_magic:
        return False, err_magic, "", ""

    canonical_mime = EXTENSION_MIME_MAP[ext]
    if declared_mime and declared_mime not in ("application/octet-stream", canonical_mime):
        # Cho phép biến thể mime chuẩn của jpg/csv nhưng chặn script/executable giả dạng
        allowed_aliases = {
            "jpg": {"image/jpeg", "image/jpg"},
            "jpeg": {"image/jpeg", "image/jpg"},
            "csv": {"text/csv", "application/vnd.ms-excel", "text/plain"},
            "txt": {"text/plain"},
        }.get(ext, {canonical_mime})
        if declared_mime.lower() not in allowed_aliases:
            return False, f"Kiểu MIME khai báo ({declared_mime}) không khớp với phần mở rộng .{ext}.", "", ""

    sha256_hex = hashlib.sha256(file_bytes).hexdigest()
    return True, "", canonical_mime, sha256_hex


_UNSAFE_REDIRECT_CHARS_RE = re.compile(r"[\x00-\x1f\x7f\s\\@?#&]")


def sanitize_internal_route_path(
    raw_target: Optional[str],
    allowed_paths: Set[str],
) -> Optional[str]:
    """
    Xác thực đường dẫn điều hướng nội bộ (chống Open Redirect).
    Chỉ chấp nhận đường dẫn nằm chính xác trong tập `allowed_paths`,
    loại bỏ hoàn toàn scheme URL (`http://`, `https://`, `javascript:`),
    protocol-relative (`//`), backslash (`\\`), path traversal (`..`),
    userinfo (`@`), query/fragment lồng nhau (`?`, `#`) và khoảng trắng/ký tự điều khiển.
    """
    if raw_target is None or not isinstance(raw_target, str):
        return None

    candidate = raw_target.strip()
    if not candidate:
        return None

    # Chặn scheme URL, protocol-relative, traversal hoặc ký tự điều khiển ngay từ đầu
    lowered = candidate.lower()
    if (
        "://" in candidate
        or ":" in candidate
        or candidate.startswith("//")
        or "//" in candidate
        or "\\" in candidate
        or ".." in candidate
        or _UNSAFE_REDIRECT_CHARS_RE.search(candidate)
        or lowered.startswith("javascript:")
        or lowered.startswith("data:")
    ):
        return None

    normalized = candidate.strip("/")
    if not normalized:
        return "" if "" in allowed_paths else None

    if "/" in normalized or normalized not in allowed_paths:
        return None

    return normalized


_PUBLIC_AUTH_TAB_PATHS: Dict[str, str] = {
    "login": "login",
    "register": "register",
    "forgot-password": "forgot",
}


def resolve_unauth_routing(
    active_url_path: str,
    query_params: Dict[str, Any],
    allowed_feature_paths: Set[str],
    current_pending_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Xác định màn hình cho người dùng chưa đăng nhập với thứ tự ưu tiên an toàn:
    1. Callback OAuth PKCE (?code=... hoặc ?error=...) -> luôn vào Auth để không mất code.
    2. Bảo toàn deep-link nội bộ hợp lệ (?next=... hoặc URL chức năng được bảo vệ).
    3. Đường dẫn xác thực tường minh (/login, /register, /forgot-password, /app) -> Auth với tab tương ứng.
    4. Trang chủ ("" hoặc "home") khi chưa đăng nhập -> Landing Page.
    """
    norm_url = (active_url_path or "").strip().lstrip("/")
    has_oauth_callback = bool(
        query_params.get("code")
        or query_params.get("oauth_error")
        or query_params.get("error")
        or query_params.get("error_description")
    )

    raw_next = query_params.get("next")
    safe_next = sanitize_internal_route_path(
        str(raw_next) if raw_next is not None else None,
        allowed_feature_paths,
    )

    safe_deep_link = None
    if norm_url and norm_url not in _PUBLIC_AUTH_TAB_PATHS and norm_url != "app":
        safe_deep_link = sanitize_internal_route_path(norm_url, allowed_feature_paths)

    safe_existing = sanitize_internal_route_path(current_pending_path, allowed_feature_paths)
    next_feature_path = safe_next or safe_deep_link or safe_existing

    if has_oauth_callback:
        return {
            "view": "auth",
            "default_tab": "login",
            "show_back_to_landing": False,
            "next_path": next_feature_path,
            "is_oauth_callback": True,
        }

    if norm_url in _PUBLIC_AUTH_TAB_PATHS:
        return {
            "view": "auth",
            "default_tab": _PUBLIC_AUTH_TAB_PATHS[norm_url],
            "show_back_to_landing": True,
            "next_path": next_feature_path,
            "is_oauth_callback": False,
        }

    if norm_url == "app" or safe_deep_link is not None:
        return {
            "view": "auth",
            "default_tab": "login",
            "show_back_to_landing": True,
            "next_path": next_feature_path,
            "is_oauth_callback": False,
        }

    return {
        "view": "landing",
        "default_tab": "login",
        "show_back_to_landing": False,
        "next_path": next_feature_path,
        "is_oauth_callback": False,
    }
