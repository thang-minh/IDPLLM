# tests/test_security_rbac.py
"""
Bộ kiểm thử bảo mật, chống truy cập trái phép, chống leo thang quyền,
cách ly đa doanh nghiệp, bảo vệ Storage và bảo vệ phiên đăng nhập cho IDPLLM.
"""

import base64
from datetime import datetime, timedelta, timezone
import json
import os
import tempfile
import time
import unittest
import uuid

from logic.company_service import is_feature_allowed_in_workspace
from logic.security_service import (
    MAX_COMPANY_FILE_BYTES,
    can_access_company_document,
    evaluate_effective_permissions,
    is_company_admin_membership,
    is_platform_admin,
    is_valid_company_storage_path,
    mask_sensitive_text,
    sanitize_storage_filename,
    validate_company_upload,
    validate_jwt_claims,
)
from logic.session_security import (
    SESSION_IDLE_SECONDS,
    compute_client_binding_hash,
    create_server_session,
    get_existing_pkce_challenge,
    get_server_session,
    pop_pkce_verifier,
    revoke_server_session,
    store_pkce_verifier,
    _SESSION_ENC_PATH,
)


def _make_fake_jwt(sub: str, exp_offset_sec: int = 3600) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode("ascii").rstrip("=")
    payload_obj = {"sub": sub, "exp": int(time.time()) + exp_offset_sec}
    payload = base64.urlsafe_b64encode(json.dumps(payload_obj).encode("utf-8")).decode("ascii").rstrip("=")
    return f"{header}.{payload}.sigplaceholder"


class TestThreeTierPrivilegeSeparation(unittest.TestCase):
    def test_company_admin_is_not_platform_admin(self):
        """Quản trị viên doanh nghiệp KHÔNG thể tự trở thành Quản trị viên toàn hệ thống."""
        user_profile = {"id": "u-1", "role": "user", "is_active": True}
        membership = {
            "company_id": "c-1",
            "status": "active",
            "companies": {"id": "c-1", "status": "active", "enterprise_enabled": True},
            "company_roles": {"id": "r-admin", "is_company_admin": True, "permissions": {"manage_company": True}},
        }
        self.assertFalse(is_platform_admin(user_profile))
        self.assertTrue(is_company_admin_membership(membership))

    def test_inactive_platform_admin_rejected(self):
        """Admin hệ thống nếu bị khóa (is_active=False) phải bị từ chối quyền."""
        locked_admin = {"id": "a-1", "role": "admin", "is_active": False}
        self.assertFalse(is_platform_admin(locked_admin))
        active_admin = {"id": "a-1", "role": "admin", "is_active": True}
        self.assertTrue(is_platform_admin(active_admin))

    def test_suspended_member_or_locked_company_blocks_all_permissions(self):
        suspended_m = {
            "company_id": "c-1",
            "status": "suspended",
            "companies": {"id": "c-1", "status": "active", "enterprise_enabled": True},
            "company_roles": {"is_company_admin": True, "permissions": {"manage_company": True}},
        }
        locked_co_m = {
            "company_id": "c-1",
            "status": "active",
            "companies": {"id": "c-1", "status": "locked"},
            "company_roles": {"is_company_admin": True, "permissions": {"manage_company": True}},
        }
        self.assertTrue(all(not v for v in evaluate_effective_permissions(suspended_m).values()))
        self.assertTrue(all(not v for v in evaluate_effective_permissions(locked_co_m).values()))
        self.assertFalse(is_feature_allowed_in_workspace("AI Document Processing", suspended_m))

    def test_member_permission_overrides_deny_and_expiry(self):
        """Quyền deny riêng của thành viên ghi đè role; quyền quá hạn không còn hiệu lực."""
        membership = {
            "company_id": "c-1",
            "status": "active",
            "companies": {"id": "c-1", "status": "active", "enterprise_enabled": True},
            "company_roles": {
                "is_company_admin": False,
                "permissions": {"doc_upload": True, "doc_ocr_extract": True, "doc_delete": False},
            },
        }
        future_iso = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        past_iso = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        overrides = [
            {"permission_code": "doc_upload", "effect": "deny", "expires_at": None},
            {"permission_code": "doc_pii_detect", "effect": "allow", "expires_at": future_iso},
            {"permission_code": "doc_delete", "effect": "allow", "expires_at": past_iso},
        ]
        eff = evaluate_effective_permissions(membership, member_overrides=overrides)
        self.assertFalse(eff["doc_upload"])       # Bị thu hồi riêng
        self.assertTrue(eff["doc_ocr_extract"])   # Giữ nguyên từ vai trò
        self.assertTrue(eff["doc_pii_detect"])    # Cấp riêng còn hạn
        self.assertFalse(eff["doc_delete"])       # Đã hết hạn -> từ chối


class TestCrossCompanyAndDocumentIsolation(unittest.TestCase):
    def setUp(self):
        self.membership_co_a = {
            "company_id": "comp-a",
            "department_id": "dept-hr",
            "role_id": "role-hr",
            "status": "active",
            "companies": {"id": "comp-a", "status": "active", "enterprise_enabled": True},
            "company_roles": {
                "id": "role-hr",
                "is_company_admin": False,
                "permissions": {
                    "doc_upload": True,
                    "doc_ocr_extract": True,
                    "doc_download": True,
                    "doc_delete": False,
                    "manage_documents": False,
                },
            },
        }

    def test_cross_company_document_access_denied(self):
        """Thành viên công ty A không thể xem/xử lý/tải tài liệu của công ty B."""
        doc_co_b = {
            "id": "doc-b1",
            "company_id": "comp-b",
            "department_id": "dept-hr",
            "uploaded_by": "user-a",
            "visibility": "company",
            "status": "active",
        }
        for act in ("view", "process", "download", "delete"):
            self.assertFalse(can_access_company_document(doc_co_b, self.membership_co_a, "user-a", action=act))

    def test_department_and_restricted_visibility_enforced(self):
        """Nhân viên phòng HR không được xem tài liệu nội bộ phòng Tài chính hoặc tài liệu restricted chưa cấp ACL."""
        doc_finance = {
            "id": "doc-fin",
            "company_id": "comp-a",
            "department_id": "dept-finance",
            "uploaded_by": "other-user",
            "visibility": "department",
            "status": "active",
        }
        doc_restricted = {
            "id": "doc-sec",
            "company_id": "comp-a",
            "department_id": "dept-hr",
            "uploaded_by": "other-user",
            "visibility": "restricted",
            "status": "active",
        }
        self.assertFalse(can_access_company_document(doc_finance, self.membership_co_a, "user-hr", action="view"))
        self.assertFalse(can_access_company_document(doc_restricted, self.membership_co_a, "user-hr", action="view"))

        # Khi được cấp ACL trực tiếp cho phép view + process nhưng không delete
        acl = [
            {
                "document_id": "doc-sec",
                "target_type": "user",
                "target_id": "user-hr",
                "can_view": True,
                "can_process": True,
                "can_download": False,
                "can_delete": False,
            }
        ]
        self.assertTrue(can_access_company_document(doc_restricted, self.membership_co_a, "user-hr", action="view", doc_permissions=acl))
        self.assertTrue(can_access_company_document(doc_restricted, self.membership_co_a, "user-hr", action="process", doc_permissions=acl))
        self.assertFalse(can_access_company_document(doc_restricted, self.membership_co_a, "user-hr", action="delete", doc_permissions=acl))

    def test_soft_deleted_document_is_inaccessible(self):
        doc_deleted = {
            "id": "doc-del",
            "company_id": "comp-a",
            "uploaded_by": "user-hr",
            "visibility": "company",
            "status": "deleted",
        }
        self.assertFalse(can_access_company_document(doc_deleted, self.membership_co_a, "user-hr", action="view"))


class TestStorageAndUploadSecurity(unittest.TestCase):
    def test_reject_disguised_executable_as_pdf(self):
        """Chặn tệp thực thi giả dạng đuôi .pdf bằng kiểm tra magic bytes."""
        ok, msg, _, _ = validate_company_upload("malware.pdf", b"MZ\x90\x00fake_pe_binary", "application/pdf")
        self.assertFalse(ok)
        self.assertIn("PDF", msg)

    def test_reject_unsupported_extension_and_oversize(self):
        ok_ext, _, _, _ = validate_company_upload("script.exe", b"MZ...", "application/octet-stream")
        self.assertFalse(ok_ext)
        ok_size, _, _, _ = validate_company_upload("big.pdf", b"%PDF-" + b"0" * (MAX_COMPANY_FILE_BYTES + 1), "application/pdf")
        self.assertFalse(ok_size)

    def test_accept_valid_pdf_and_png(self):
        ok_pdf, _, mime_pdf, sha_pdf = validate_company_upload("hop_dong.pdf", b"%PDF-1.7\nhello", "application/pdf")
        self.assertTrue(ok_pdf)
        self.assertEqual(mime_pdf, "application/pdf")
        self.assertEqual(len(sha_pdf), 64)

        ok_png, _, mime_png, _ = validate_company_upload("scan.png", b"\x89PNG\r\n\x1a\nxxxx", "image/png")
        self.assertTrue(ok_png)
        self.assertEqual(mime_png, "image/png")

    def test_path_traversal_blocked(self):
        cid = str(uuid.uuid4())
        other_cid = str(uuid.uuid4())
        self.assertEqual(sanitize_storage_filename("../../secret/test.pdf"), "test.pdf")
        self.assertFalse(is_valid_company_storage_path(cid, f"{cid}/../{other_cid}/a.pdf"))
        self.assertFalse(is_valid_company_storage_path(cid, f"{other_cid}/file.pdf"))
        self.assertTrue(is_valid_company_storage_path(cid, f"{cid}/abc_hopdong.pdf"))


class TestSessionAndSecretSecurity(unittest.TestCase):
    def test_session_stored_encrypted_not_plaintext_in_temp(self):
        """Đảm bảo JWT và refresh_token được mã hóa trên máy chủ, không ghi plaintext ở %TEMP%."""
        legacy_temp = os.path.join(tempfile.gettempdir(), "smartdoc_auth_sessions.json")
        with open(legacy_temp, "w", encoding="utf-8") as f:
            json.dump({"legacy": "should_be_removed"}, f)

        secret_jwt = _make_fake_jwt("user-sec-1", exp_offset_sec=3600)
        secret_refresh = "refresh_secret_tok_" + uuid.uuid4().hex
        binding = compute_client_binding_hash("Mozilla/5.0 Test", "user")

        sid = create_server_session(secret_jwt, secret_refresh, require_admin=False, client_hash=binding)
        try:
            # 1. File temp cũ phải bị dọn sạch
            self.assertFalse(os.path.exists(legacy_temp))
            # 2. File mã hóa không chứa chuỗi token plaintext
            if _SESSION_ENC_PATH.exists():
                raw_disk = _SESSION_ENC_PATH.read_bytes()
                self.assertNotIn(secret_jwt.encode("utf-8"), raw_disk)
                self.assertNotIn(secret_refresh.encode("utf-8"), raw_disk)
            # 3. Cookie scope hoặc User-Agent sai bị từ chối
            self.assertIsNone(get_server_session(sid, require_admin=True, client_hash=binding))
            self.assertIsNone(get_server_session(sid, require_admin=False, client_hash=compute_client_binding_hash("EvilCurl/1.0", "user")))
            # 4. Đúng binding khôi phục được, sau khi thu hồi thì bị chặn vĩnh viễn
            restored = get_server_session(sid, require_admin=False, client_hash=binding)
            self.assertIsNotNone(restored)
            self.assertEqual(restored["access_token"], secret_jwt)
        finally:
            revoke_server_session(sid)

        self.assertIsNone(get_server_session(sid, require_admin=False, client_hash=binding))

    def test_jwt_expiration_check(self):
        valid, needs_refresh, _ = validate_jwt_claims(_make_fake_jwt("u1", exp_offset_sec=3600))
        self.assertTrue(valid)
        self.assertFalse(needs_refresh)

        valid_exp, needs_refresh_exp, _ = validate_jwt_claims(_make_fake_jwt("u1", exp_offset_sec=-10))
        self.assertTrue(valid_exp)
        self.assertTrue(needs_refresh_exp)

    def test_pkce_single_use_and_isolated(self):
        store_pkce_verifier("client-a", "verifier-secret-a", "challenge-a")
        self.assertIsNotNone(get_existing_pkce_challenge("client-a"))
        self.assertIsNone(get_existing_pkce_challenge("client-b"))
        self.assertIsNone(pop_pkce_verifier("client-b"))
        self.assertEqual(pop_pkce_verifier("client-a"), "verifier-secret-a")
        self.assertIsNone(pop_pkce_verifier("client-a"))

    def test_mask_sensitive_text(self):
        jwt_sample = _make_fake_jwt("u1")
        masked = mask_sensitive_text(f"Bearer {jwt_sample} sb_secret_abc123XYZ")
        self.assertNotIn(jwt_sample, masked)
        self.assertNotIn("sb_secret_abc123XYZ", masked)
        self.assertIn("[REDACTED_JWT]", masked)
        self.assertIn("[REDACTED_KEY]", masked)


if __name__ == "__main__":
    unittest.main()
