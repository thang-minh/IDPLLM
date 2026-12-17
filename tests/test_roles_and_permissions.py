# tests/test_roles_and_permissions.py
"""
Bộ kiểm thử hệ thống Quản lý Vai trò (7 vai trò mặc định & tùy chỉnh),
33 quyền chi tiết 5 nhóm, quy tắc ưu tiên/từ chối tường minh, sao chép vai trò,
kiểm tra quyền đa tầng và chuyển giao quản trị viên doanh nghiệp.
"""

import unittest
from unittest.mock import MagicMock, patch

from logic.company_service import (
    ALL_PERMISSION_KEYS,
    CUSTOM_ROLE_PRESETS,
    DEFAULT_ROLE_TEMPLATES,
    PERMISSION_CATALOG,
    PERMISSION_GROUPS,
    check_member_effective_permission,
    create_department,
    delete_company_document,
    require_permission,
)
from logic.role_permission_service import (
    clone_company_role,
    transfer_company_admin_role,
    upsert_company_role_checked,
    upsert_member_permission_override,
)
from logic.security_service import is_platform_admin


def _build_membership(role_tmpl: dict, company_status: str = "active", member_status: str = "active", overrides=None):
    return {
        "id": "mem-test-1",
        "company_id": "co-test-1",
        "user_id": "user-test-1",
        "status": member_status,
        "companies": {"id": "co-test-1", "name": "Test Co", "status": company_status, "enterprise_enabled": True},
        "company_roles": {
            "id": f"role-{role_tmpl.get('code', 'custom')}",
            "name": role_tmpl["name"],
            "code": role_tmpl.get("code", "custom"),
            "is_system": role_tmpl.get("is_system", True),
            "is_company_admin": role_tmpl.get("is_company_admin", False),
            "permissions": dict(role_tmpl["permissions"]),
        },
        "_member_overrides": overrides or [],
    }


class TestGranularPermissionCatalogAndTemplates(unittest.TestCase):
    def test_five_groups_and_all_default_roles_exist(self):
        self.assertEqual(len(PERMISSION_GROUPS), 5)
        self.assertGreaterEqual(len(PERMISSION_CATALOG), 33)
        codes = {r["code"] for r in DEFAULT_ROLE_TEMPLATES}
        self.assertEqual(
            codes,
            {
                "company_owner",
                "company_admin",
                "dept_manager",
                "doc_processor",
                "regular_employee",
                "viewer",
                "auditor",
            },
        )
        # Mọi vai trò mặc định phải khai báo tường minh đầy đủ ALL_PERMISSION_KEYS
        for tmpl in DEFAULT_ROLE_TEMPLATES:
            self.assertEqual(set(tmpl["permissions"].keys()), set(ALL_PERMISSION_KEYS))

    def test_hr_processor_preset_matches_policy(self):
        """Vai trò 'Nhân viên xử lý hồ sơ nhân sự' được xử lý/OCR/PII nhưng KHÔNG quản lý nhân sự/phòng ban/xóa."""
        hr = CUSTOM_ROLE_PRESETS[0]
        m = _build_membership(hr)
        for allowed_k in ("doc_view", "doc_upload", "doc_ocr_extract", "doc_classify", "doc_pii_detect", "doc_pii_redact"):
            ok, _ = require_permission(m, allowed_k)
            self.assertTrue(ok, f"Expected {allowed_k} allowed")
        for denied_k in ("manage_members", "manage_departments", "doc_delete", "role_create", "manage_roles", "manage_company"):
            ok, reason = require_permission(m, denied_k)
            self.assertFalse(ok, f"Expected {denied_k} denied")
            self.assertIn("Từ chối", reason)
        self.assertFalse(is_platform_admin({"id": "user-test-1", "role": "user", "is_active": True}))

    def test_viewer_and_auditor_read_only_boundaries(self):
        viewer_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "viewer")
        auditor_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "auditor")

        m_view = _build_membership(viewer_tmpl)
        self.assertTrue(require_permission(m_view, "doc_view")[0])
        self.assertTrue(require_permission(m_view, "doc_download")[0])
        self.assertFalse(require_permission(m_view, "doc_upload")[0])
        self.assertFalse(require_permission(m_view, "doc_ocr_extract")[0])
        self.assertFalse(require_permission(m_view, "view_company_logs")[0])

        m_audit = _build_membership(auditor_tmpl)
        self.assertTrue(require_permission(m_audit, "view_company_logs")[0])
        self.assertTrue(require_permission(m_audit, "view_processing_history")[0])
        self.assertTrue(require_permission(m_audit, "view_company_reports")[0])
        self.assertTrue(require_permission(m_audit, "role_view")[0])
        self.assertFalse(require_permission(m_audit, "doc_upload")[0])
        self.assertFalse(require_permission(m_audit, "doc_delete")[0])
        self.assertFalse(require_permission(m_audit, "role_edit")[0])


class TestPermissionPriorityAndExplicitDenial(unittest.TestCase):
    def test_explicit_false_is_never_bypassed_by_parent_key(self):
        """Nếu vai trò đặt role_delete=False tường minh, vẫn bị từ chối dù có manage_roles=True."""
        custom_role = {
            "name": "Quản trị vai trò giới hạn",
            "code": "limited_role_mgr",
            "is_system": False,
            "is_company_admin": False,
            "permissions": {
                "role_view": True,
                "role_create": True,
                "role_edit": True,
                "role_delete": False,
                "manage_roles": True,
            },
        }
        m = _build_membership(custom_role)
        self.assertTrue(require_permission(m, "role_create")[0])
        ok_del, reason = require_permission(m, "role_delete")
        self.assertFalse(ok_del)
        self.assertIn("False", reason)

    def test_explicit_deny_override_blocks_role_permission(self):
        proc_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "doc_processor")
        m = _build_membership(
            proc_tmpl,
            overrides=[{"permission_code": "doc_pii_redact", "effect": "deny", "expires_at": None}],
        )
        ok, reason = check_member_effective_permission(m, "doc_pii_redact")
        self.assertFalse(ok)
        self.assertIn("deny", reason)


class TestBusinessLayerPermissionEnforcement(unittest.TestCase):
    @patch("logic.company_service.requests.post")
    @patch("logic.company_service.fetch_my_member_permission_overrides")
    @patch("logic.company_service.fetch_my_company_memberships")
    def test_create_department_blocked_without_permission(self, mock_mems, mock_ovs, mock_post):
        viewer_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "viewer")
        mock_mems.return_value = [_build_membership(viewer_tmpl)]
        mock_ovs.return_value = []

        ok, msg = create_department("co-test-1", "tok", "Phòng Mới", "Desc", "user-test-1", "v@co.vn")
        self.assertFalse(ok)
        self.assertIn("Từ chối", msg)
        mock_post.assert_not_called()

    @patch("logic.company_service.requests.patch")
    @patch("logic.company_service.fetch_my_member_permission_overrides")
    @patch("logic.company_service.fetch_my_company_memberships")
    def test_delete_document_blocked_for_doc_processor(self, mock_mems, mock_ovs, mock_patch):
        proc_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "doc_processor")
        mock_mems.return_value = [_build_membership(proc_tmpl)]
        mock_ovs.return_value = []

        ok, msg = delete_company_document(
            "co-test-1", "doc-1", "co-test-1/abc.pdf", "tok", "user-test-1", "p@co.vn"
        )
        self.assertFalse(ok)
        self.assertIn("Từ chối", msg)
        mock_patch.assert_not_called()

    @patch("logic.role_permission_service.requests.post")
    @patch("logic.role_permission_service._get_actor_membership_in_company")
    def test_member_cannot_self_grant_custom_permission(self, mock_actor_m, mock_post):
        """Thành viên có manage_roles nhưng không phải manage_company KHÔNG được tự cấp allow cho chính mình."""
        custom_mgr = {
            "id": "mem-self-1",
            "company_id": "co-test-1",
            "user_id": "user-test-1",
            "status": "active",
            "companies": {"id": "co-test-1", "status": "active", "enterprise_enabled": True},
            "company_roles": {
                "name": "Quản lý quyền",
                "is_company_admin": False,
                "permissions": {"manage_roles": True, "manage_company": False},
            },
        }
        mock_actor_m.return_value = custom_mgr

        ok, msg = upsert_member_permission_override(
            company_id="co-test-1",
            member_id="mem-self-1",
            permission_code="doc_delete",
            effect="allow",
            access_token="tok",
            actor_id="user-test-1",
            actor_email="mgr@co.vn",
        )
        self.assertFalse(ok)
        self.assertIn("chính mình", msg)
        mock_post.assert_not_called()

    @patch("logic.role_permission_service._audit")
    @patch("logic.role_permission_service.upsert_company_role_checked")
    @patch("logic.role_permission_service.fetch_company_roles_with_perms")
    def test_clone_company_role_copies_permissions(self, mock_roles, mock_upsert, mock_audit):
        mock_roles.return_value = [
            {
                "id": "role-src",
                "name": "Nhân viên xử lý tài liệu",
                "description": "Mô tả gốc",
                "is_company_admin": False,
                "permissions": {"doc_view": True, "doc_ocr_extract": True, "doc_delete": False},
            }
        ]
        mock_upsert.return_value = (True, "OK")
        ok, _ = clone_company_role(
            "co-test-1", "role-src", "Xử lý HĐ Nhân sự", "", "tok", "u-1", "a@co.vn"
        )
        self.assertTrue(ok)
        kwargs = mock_upsert.call_args.kwargs
        self.assertEqual(kwargs["name"], "Xử lý HĐ Nhân sự")
        self.assertTrue(kwargs["permissions"]["doc_ocr_extract"])
        self.assertFalse(kwargs["permissions"]["doc_delete"])

    @patch("logic.role_permission_service._audit")
    @patch("logic.role_permission_service.requests.patch")
    @patch("logic.role_permission_service.fetch_company_roles_with_perms")
    @patch("logic.company_service.fetch_company_members")
    @patch("logic.role_permission_service._get_actor_membership_in_company")
    def test_admin_transfer_upgrades_successor_before_demotion(
        self, mock_actor_m, mock_mems, mock_roles, mock_patch, mock_audit
    ):
        owner_tmpl = next(r for r in DEFAULT_ROLE_TEMPLATES if r["code"] == "company_owner")
        mock_actor_m.return_value = _build_membership(owner_tmpl)
        mock_mems.return_value = [
            {"id": "mem-old", "user_id": "u-old", "status": "active"},
            {"id": "mem-new", "user_id": "u-new", "status": "active"},
        ]
        mock_roles.return_value = [
            {"id": "r-owner", "code": "company_owner", "is_company_admin": True},
            {"id": "r-emp", "code": "regular_employee", "is_company_admin": False},
        ]
        mock_patch.return_value = MagicMock(status_code=204)

        ok, msg = transfer_company_admin_role(
            "co-test-1", "mem-new", "mem-old", "r-emp", "tok", "u-old", "owner@co.vn"
        )
        self.assertTrue(ok)
        self.assertEqual(mock_patch.call_count, 2)
        first_call = mock_patch.call_args_list[0]
        second_call = mock_patch.call_args_list[1]
        self.assertEqual(first_call.kwargs["params"]["id"], "eq.mem-new")
        self.assertEqual(first_call.kwargs["json"]["role_id"], "r-owner")
        self.assertEqual(second_call.kwargs["params"]["id"], "eq.mem-old")
        self.assertEqual(second_call.kwargs["json"]["role_id"], "r-emp")


if __name__ == "__main__":
    unittest.main()
