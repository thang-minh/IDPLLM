# tests/test_enterprise_management.py
"""
Kiểm thử quy trình quản lý đa doanh nghiệp, đăng ký & phê duyệt doanh nghiệp,
chuyển đổi không gian làm việc nhiều doanh nghiệp và giới hạn nhân sự/phân quyền.
"""

import unittest
from unittest.mock import MagicMock, patch

from logic.admin_service import approve_or_reject_company_platform
from logic.company_service import (
    add_member_by_email,
    create_company_for_user,
    get_effective_permissions,
    has_permission,
    invite_member_to_company,
    is_feature_allowed_in_workspace,
)
from logic.security_service import is_platform_admin


class TestMultiCompanyWorkspaceSwitching(unittest.TestCase):
    def setUp(self):
        self.membership_co_a_admin = {
            "id": "mem-a",
            "company_id": "co-a",
            "user_id": "user-1",
            "department_id": "dept-1",
            "role_id": "role-admin-a",
            "status": "active",
            "companies": {"id": "co-a", "name": "Cong ty A", "status": "active", "max_members": 50, "enterprise_enabled": True},
            "company_roles": {
                "id": "role-admin-a",
                "name": "Quản trị viên doanh nghiệp",
                "is_company_admin": True,
                "permissions": {"manage_company": True},
            },
        }
        self.membership_co_b_viewer = {
            "id": "mem-b",
            "company_id": "co-b",
            "user_id": "user-1",
            "department_id": "dept-2",
            "role_id": "role-view-b",
            "status": "active",
            "companies": {"id": "co-b", "name": "Cong ty B", "status": "active", "max_members": 50, "enterprise_enabled": True},
            "company_roles": {
                "id": "role-view-b",
                "name": "Người xem",
                "is_company_admin": False,
                "permissions": {"doc_download": True, "manage_company": False, "doc_pii_redact": False},
            },
        }

    def test_switching_companies_does_not_carry_previous_permissions(self):
        """Khi chuyển từ Công ty A (Admin) sang Công ty B (Viewer), không giữ lại quyền của Công ty A."""
        # Ở Công ty A: có quyền Company Admin, AI Redaction, upload...
        self.assertTrue(is_feature_allowed_in_workspace("Company Admin", self.membership_co_a_admin))
        self.assertTrue(is_feature_allowed_in_workspace("AI Redaction", self.membership_co_a_admin))
        self.assertTrue(has_permission(self.membership_co_a_admin, "manage_departments"))

        # Chuyển sang Công ty B: chỉ có quyền tải xuống, mất toàn bộ quyền quản trị & AI Redaction
        self.assertFalse(is_feature_allowed_in_workspace("Company Admin", self.membership_co_b_viewer))
        self.assertFalse(is_feature_allowed_in_workspace("AI Redaction", self.membership_co_b_viewer))
        self.assertFalse(has_permission(self.membership_co_b_viewer, "manage_departments"))
        self.assertFalse(has_permission(self.membership_co_b_viewer, "manage_company"))
        self.assertTrue(has_permission(self.membership_co_b_viewer, "doc_download"))

    def test_pending_company_has_zero_active_permissions(self):
        """Doanh nghiệp ở trạng thái pending (chờ Admin hệ thống duyệt) chưa được kích hoạt quyền."""
        pending_m = {
            **self.membership_co_a_admin,
            "companies": {"id": "co-pending", "name": "Cho duyet", "status": "pending"},
        }
        eff = get_effective_permissions(pending_m)
        self.assertTrue(all(not v for v in eff.values()))
        self.assertFalse(is_feature_allowed_in_workspace("AI Document Processing", pending_m))

    def test_personal_workspace_keeps_legacy_features_only(self):
        """Không gian cá nhân (None) giữ đầy đủ AI/PDF cũ và ẩn trang doanh nghiệp."""
        self.assertTrue(is_feature_allowed_in_workspace("AI Document Processing", None))
        self.assertTrue(is_feature_allowed_in_workspace("AI Redaction", None))
        self.assertFalse(is_feature_allowed_in_workspace("Company Admin", None))
        self.assertFalse(is_feature_allowed_in_workspace("Company Documents", None))


class TestCompanyRegistrationAndApprovalFlow(unittest.TestCase):
    @patch("logic.company_service.record_company_audit_log")
    @patch("logic.company_service.seed_default_roles_and_department")
    @patch("logic.company_service.requests.post")
    @patch("logic.company_service._verify_user_from_token")
    def test_user_registration_creates_pending_company_without_platform_admin(
        self, mock_verify, mock_post, mock_seed, mock_audit
    ):
        """Người dùng gửi đăng ký DN tạo trạng thái pending và KHÔNG được nâng user_profiles.role."""
        mock_verify.return_value = {"id": "user-100", "email": "founder@abc.vn"}
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = [{"id": "co-new", "name": "ABC Tech", "status": "pending"}]
        mock_post.return_value = mock_resp

        ok, msg, co = create_company_for_user(
            access_token="tok-1",
            name="ABC Tech",
            company_code="ABC01",
            tax_code="0109998887",
            representative_name="Nguyen Van A",
        )
        self.assertTrue(ok)
        self.assertIn("chờ Quản trị viên hệ thống", msg)
        self.assertEqual(co["status"], "pending")

        sent_json = mock_post.call_args.kwargs["json"]
        self.assertEqual(sent_json["status"], "pending")
        self.assertEqual(sent_json["company_code"], "ABC01")
        # Quyền người đăng ký ở user_profiles vẫn là 'user'
        self.assertFalse(is_platform_admin({"id": "user-100", "role": "user", "is_active": True}))

    @patch("logic.company_service.record_company_audit_log")
    @patch("logic.admin_service.assign_or_update_member_platform")
    @patch("logic.admin_service.fetch_company_roles_platform")
    @patch("logic.admin_service.requests.patch")
    @patch("logic.admin_service.requests.get")
    def test_platform_admin_approve_activates_company(
        self, mock_get, mock_patch, mock_roles, mock_assign, mock_audit
    ):
        mock_get.return_value = MagicMock(
            status_code=200,
            json=lambda: [{"id": "co-new", "name": "ABC Tech", "status": "pending", "created_by": "user-100"}],
        )
        mock_patch.return_value = MagicMock(status_code=204)
        mock_roles.return_value = [{"id": "role-ca", "code": "company_admin", "is_company_admin": True}]

        ok, msg = approve_or_reject_company_platform("co-new", "approve", actor_id="admin-1", actor_email="admin@sys.vn")
        self.assertTrue(ok)
        self.assertIn("phê duyệt", msg)
        self.assertEqual(mock_patch.call_args.kwargs["json"]["status"], "active")
        mock_assign.assert_called_once()


class TestMemberQuotaAndRoleGuard(unittest.TestCase):
    @patch("logic.company_service.fetch_company_members")
    @patch("logic.company_service.fetch_my_company_memberships")
    def test_invite_blocked_when_max_members_reached(self, mock_mems, mock_cur_members):
        mock_mems.return_value = [
            {
                "company_id": "co-1",
                "status": "active",
                "companies": {"id": "co-1", "status": "active", "max_members": 2, "enterprise_enabled": True},
                "company_roles": {"is_company_admin": True, "permissions": {"manage_company": True}},
            }
        ]
        mock_cur_members.return_value = [{"id": "m1"}, {"id": "m2"}]

        ok, msg = invite_member_to_company(
            "co-1", "tok", "new@abc.vn", "role-1", None, "u1", "admin@abc.vn"
        )
        self.assertFalse(ok)
        self.assertIn("giới hạn tối đa", msg)

    @patch("logic.company_service.fetch_company_roles")
    @patch("logic.company_service.fetch_company_members")
    @patch("logic.company_service.fetch_my_company_memberships")
    def test_hr_manager_without_manage_company_cannot_assign_company_admin_role(
        self, mock_mems, mock_cur_members, mock_roles
    ):
        mock_mems.return_value = [
            {
                "company_id": "co-1",
                "status": "active",
                "companies": {"id": "co-1", "status": "active", "max_members": 10, "enterprise_enabled": True},
                "company_roles": {"is_company_admin": False, "permissions": {"manage_members": True}},
            }
        ]
        mock_cur_members.return_value = [{"id": "m1", "user_id": "u1"}]
        mock_roles.return_value = [
            {"id": "role-ca", "is_company_admin": True, "permissions": {"manage_company": True}}
        ]

        ok, msg = add_member_by_email(
            "co-1", "tok", "friend@abc.vn", "role-ca", None, "u1", "hr@abc.vn"
        )
        self.assertFalse(ok)
        self.assertIn("Quản trị viên doanh nghiệp", msg)


if __name__ == "__main__":
    unittest.main()
