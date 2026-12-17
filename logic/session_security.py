# logic/session_security.py
"""
Quản lý lưu trữ phiên đăng nhập & PKCE được mã hóa (Fernet AES-128-CBC + HMAC-SHA256)
thay thế hoàn toàn việc lưu JWT/refresh_token văn bản thuần trong thư mục %TEMP%.
"""

import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
from typing import Any, Dict, Optional, Set

from cryptography.fernet import Fernet, InvalidToken

SESSION_TTL_SECONDS = 7 * 24 * 3600       # Tối đa 7 ngày
SESSION_IDLE_SECONDS = 24 * 3600          # Hết hạn nếu không hoạt động > 24 giờ
PKCE_TTL_SECONDS = 600                    # 10 phút cho mỗi lượt OAuth

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_RUNTIME_DIR = _PROJECT_ROOT / ".smartdoc_sessions"
_SESSION_ENC_PATH = _RUNTIME_DIR / "sessions.enc"
_PKCE_ENC_PATH = _RUNTIME_DIR / "pkce.enc"

_LOCK = threading.RLock()
_EPHEMERAL_SECRET = secrets.token_bytes(32)
_MEM_SESSIONS: Dict[str, Dict[str, Any]] = {}
_MEM_PKCE: Dict[str, Dict[str, Any]] = {}
_REVOKED_SID_HASHES: Set[str] = set()


def _cleanup_legacy_plaintext_temp_files() -> None:
    """Xóa các tệp phiên văn bản thuần cũ trong %TEMP% nếu từng tồn tại."""
    tmp_dir = tempfile.gettempdir()
    for fname in ("smartdoc_auth_sessions.json", "smartdoc_pkce_store.json"):
        legacy_path = os.path.join(tmp_dir, fname)
        if os.path.exists(legacy_path):
            try:
                os.remove(legacy_path)
            except OSError:
                pass


def _derive_fernet() -> Fernet:
    """
    Suy xuất khóa Fernet từ SMARTDOC_SESSION_SECRET / SUPABASE_SECRET_KEY (trong .env).
    Không ghi cứng khóa tĩnh trong mã nguồn.
    """
    secret_src = (
        os.getenv("SMARTDOC_SESSION_SECRET")
        or os.getenv("SUPABASE_SECRET_KEY")
        or ""
    ).strip()
    if secret_src:
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            secret_src.encode("utf-8"),
            b"smartdoc-idpllm-session-v2",
            120_000,
            dklen=32,
        )
    else:
        digest = hashlib.sha256(_EPHEMERAL_SECRET).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _ensure_runtime_dir() -> None:
    _RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(_RUNTIME_DIR, 0o700)
    except OSError:
        pass


def _read_encrypted_map(path: Path, max_age_field: str = "expires_at") -> Dict[str, Dict[str, Any]]:
    _cleanup_legacy_plaintext_temp_files()
    if not path.exists():
        return {}
    try:
        encrypted = path.read_bytes()
        if not encrypted:
            return {}
        plaintext = _derive_fernet().decrypt(encrypted)
        raw = json.loads(plaintext.decode("utf-8"))
        if not isinstance(raw, dict):
            return {}
        now = time.time()
        return {
            k: v
            for k, v in raw.items()
            if isinstance(v, dict) and float(v.get(max_age_field, 0)) > now
        }
    except (InvalidToken, ValueError, OSError, json.JSONDecodeError):
        return {}


def _write_encrypted_map(path: Path, data: Dict[str, Dict[str, Any]]) -> None:
    try:
        _ensure_runtime_dir()
        payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        token = _derive_fernet().encrypt(payload)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_bytes(token)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, path)
    except OSError:
        pass


def hash_sid(sid: str) -> str:
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()


def compute_client_binding_hash(user_agent: str, scope: str) -> str:
    """Ràng buộc session với User-Agent + scope (user/admin) để chống đánh cắp cookie đơn giản."""
    raw = f"{scope}|{(user_agent or '').strip()[:256]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def create_server_session(
    access_token: str,
    refresh_token: Optional[str],
    require_admin: bool = False,
    client_hash: str = "",
) -> str:
    """Tạo và lưu phiên đã mã hóa trên máy chủ; không bao giờ lưu plaintext ra đĩa."""
    sid = secrets.token_urlsafe(32)
    now = time.time()
    entry: Dict[str, Any] = {
        "scope": "admin" if require_admin else "user",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "client_hash": client_hash,
        "created_at": now,
        "last_seen_at": now,
        "expires_at": now + SESSION_TTL_SECONDS,
    }
    with _LOCK:
        store = _read_encrypted_map(_SESSION_ENC_PATH)
        store.update({k: v for k, v in _MEM_SESSIONS.items() if float(v.get("expires_at", 0)) > now})
        store[sid] = entry
        _MEM_SESSIONS[sid] = entry
        _write_encrypted_map(_SESSION_ENC_PATH, store)
    return sid


def get_server_session(
    sid: Optional[str],
    require_admin: bool = False,
    client_hash: str = "",
) -> Optional[Dict[str, Any]]:
    """Đọc và xác thực hạn TTL, idle timeout, scope và danh sách thu hồi của phiên."""
    if not sid:
        return None
    sid_digest = hash_sid(sid)
    expected_scope = "admin" if require_admin else "user"
    now = time.time()

    with _LOCK:
        if sid_digest in _REVOKED_SID_HASHES:
            return None

        entry = _MEM_SESSIONS.get(sid)
        if entry is None:
            disk_store = _read_encrypted_map(_SESSION_ENC_PATH)
            _MEM_SESSIONS.update(disk_store)
            entry = disk_store.get(sid)

        if not entry:
            return None
        if entry.get("scope") != expected_scope:
            return None
        if float(entry.get("expires_at", 0)) <= now:
            revoke_server_session(sid)
            return None
        if (now - float(entry.get("last_seen_at", now))) > SESSION_IDLE_SECONDS:
            revoke_server_session(sid)
            return None
        stored_client = entry.get("client_hash") or ""
        if stored_client and client_hash and stored_client != client_hash:
            return None

        return dict(entry)


def touch_server_session(
    sid: str,
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
) -> None:
    """Cập nhật last_seen_at và token mới sau khi refresh."""
    if not sid:
        return
    now = time.time()
    with _LOCK:
        store = _read_encrypted_map(_SESSION_ENC_PATH)
        entry = _MEM_SESSIONS.get(sid) or store.get(sid)
        if not entry:
            return
        if access_token:
            entry["access_token"] = access_token
        if refresh_token is not None:
            entry["refresh_token"] = refresh_token
        entry["last_seen_at"] = now
        entry["expires_at"] = now + SESSION_TTL_SECONDS
        _MEM_SESSIONS[sid] = entry
        store[sid] = entry
        _write_encrypted_map(_SESSION_ENC_PATH, store)


def revoke_server_session(sid: Optional[str]) -> None:
    """Thu hồi vĩnh viễn một phiên đăng nhập trên bộ nhớ và tệp mã hóa."""
    if not sid:
        return
    with _LOCK:
        _REVOKED_SID_HASHES.add(hash_sid(sid))
        _MEM_SESSIONS.pop(sid, None)
        store = _read_encrypted_map(_SESSION_ENC_PATH)
        if sid in store:
            store.pop(sid, None)
            _write_encrypted_map(_SESSION_ENC_PATH, store)


def store_pkce_verifier(client_key: str, verifier: str, challenge: str) -> None:
    """Lưu cặp PKCE đã mã hóa theo đúng khóa định danh trình duyệt (không dùng fallback chung)."""
    now = time.time()
    entry = {
        "verifier": verifier,
        "challenge": challenge,
        "expires_at": now + PKCE_TTL_SECONDS,
    }
    with _LOCK:
        store = _read_encrypted_map(_PKCE_ENC_PATH)
        store.update({k: v for k, v in _MEM_PKCE.items() if float(v.get("expires_at", 0)) > now})
        store[client_key] = entry
        _MEM_PKCE[client_key] = entry
        _write_encrypted_map(_PKCE_ENC_PATH, store)


def get_existing_pkce_challenge(client_key: str) -> Optional[Dict[str, str]]:
    now = time.time()
    with _LOCK:
        entry = _MEM_PKCE.get(client_key)
        if entry is None:
            disk = _read_encrypted_map(_PKCE_ENC_PATH)
            _MEM_PKCE.update(disk)
            entry = disk.get(client_key)
        if entry and float(entry.get("expires_at", 0)) > now and entry.get("verifier") and entry.get("challenge"):
            return {"verifier": str(entry["verifier"]), "challenge": str(entry["challenge"])}
    return None


def pop_pkce_verifier(client_key: str) -> Optional[str]:
    """Lấy và xóa một lần code_verifier theo khóa trình duyệt cụ thể."""
    now = time.time()
    with _LOCK:
        store = _read_encrypted_map(_PKCE_ENC_PATH)
        entry = _MEM_PKCE.pop(client_key, None) or store.pop(client_key, None)
        if client_key in store:
            store.pop(client_key, None)
        _write_encrypted_map(_PKCE_ENC_PATH, store)
        if isinstance(entry, dict) and float(entry.get("expires_at", 0)) > now:
            return entry.get("verifier")
    return None
