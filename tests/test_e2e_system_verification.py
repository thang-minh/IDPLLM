# tests/test_e2e_system_verification.py
import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import fitz  # PyMuPDF
import requests

from logic import admin_service as adm
from logic import ai_pipeline_service as aps
from logic import company_document_service as cds
from logic import company_service as cs
from logic import redaction_logic as rl
from logic import role_permission_service as rps
from logic import security_service as sec
from logic import session_security as ssec
from logic import supabase_service as sup


def _role_payload(role_code: str) -> dict:
    tpl = next(r for r in rps.DEFAULT_ROLE_TEMPLATES if r.get("code") == role_code)
    return {
        "id": f"role-{role_code}",
        "name": tpl["name"],
        "is_company_admin": tpl["is_company_admin"],
        "permissions": dict(tpl["permissions"]),
    }


def _membership(company_id: str, role_key: str, dept_id: str = "dept-1", status: str = "active", comp_status: str = "active"):
    return {
        "id": f"mem-{company_id}-{role_key}",
        "company_id": company_id,
        "role_id": f"role-{role_key}",
        "department_id": dept_id,
        "status": status,
        "companies": {"id": company_id, "name": f"Company {company_id}", "status": comp_status, "enterprise_enabled": True},
        "company_roles": _role_payload(role_key),
    }


class TestE2EAuthAndPasswordRecovery(unittest.TestCase):
    @patch("logic.supabase_service.is_supabase_configured", return_value=True)
    @patch("logic.supabase_service.requests.post")
    def test_password_reset_and_update_validation(self, mock_post, _m_cfg):
        ok_bad, _ = sup.request_password_reset("invalid-email")
        self.assertFalse(ok_bad)
        mock_post.assert_not_called()

        mock_post.return_value = MagicMock(status_code=200)
        ok_good, msg_good = sup.request_password_reset("user@company.vn", redirect_to="http://localhost:8501")
        self.assertTrue(ok_good)
        self.assertIn("user@company.vn", msg_good)

        ok_short, _ = sup.update_user_password("tok", "123")
        self.assertFalse(ok_short)

    def test_encrypted_session_revocation_and_binding_tamper(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_dir = ssec._RUNTIME_DIR
            orig_enc = ssec._SESSION_ENC_PATH
            try:
                ssec._RUNTIME_DIR = Path(tmpdir)
                ssec._SESSION_ENC_PATH = Path(tmpdir) / "sessions.enc"
                sid = ssec.create_server_session(
                    access_token="jwt-token-secret",
                    refresh_token="refresh-secret",
                    require_admin=False,
                    client_hash="bind-abc",
                )
                loaded = ssec.get_server_session(sid, require_admin=False, client_hash="bind-abc")
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded["access_token"], "jwt-token-secret")

                # Giả mạo client binding -> từ chối
                self.assertIsNone(ssec.get_server_session(sid, require_admin=False, client_hash="bind-tampered"))

                # Đăng xuất -> thu hồi phiên
                ssec.revoke_server_session(sid)
                self.assertIsNone(ssec.get_server_session(sid, require_admin=False, client_hash="bind-abc"))
            finally:
                ssec._RUNTIME_DIR = orig_dir
                ssec._SESSION_ENC_PATH = orig_enc


class TestE2ELegacyPlatformAdminPreservation(unittest.TestCase):
    @patch("logic.admin_service.requests.get")
    def test_legacy_admin_queries_remain_intact(self, mock_get):
        r = MagicMock(status_code=200)
        r.json.return_value = [{"id": "row-1"}]
        mock_get.return_value = r

        with patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SECRET_KEY": "sb_secret_test"}):
            self.assertEqual(adm.fetch_all_user_profiles(), [{"id": "row-1"}])
            self.assertEqual(adm.fetch_all_user_feature_counts(), [{"id": "row-1"}])
            self.assertEqual(adm.fetch_recent_usage_logs(), [{"id": "row-1"}])
            self.assertEqual(adm.fetch_all_feedbacks(), [{"id": "row-1"}])
            self.assertEqual(adm.fetch_all_companies_platform(), [{"id": "row-1"}])

        called_urls = [c.args[0] for c in mock_get.call_args_list]
        self.assertTrue(any("/user_profiles" in u for u in called_urls))
        self.assertTrue(any("/v_user_feature_stats" in u for u in called_urls))
        self.assertTrue(any("/feature_usage_logs" in u for u in called_urls))
        self.assertTrue(any("/user_feedbacks" in u for u in called_urls))
        self.assertTrue(any("/companies" in u for u in called_urls))


class TestE2ESevenRolesAndCrossCompanyMatrix(unittest.TestCase):
    def test_seven_roles_permission_matrix(self):
        comp_a = "11111111-1111-1111-1111-111111111111"
        comp_b = "99999999-9999-9999-9999-999999999999"
        doc_a = {
            "id": "doc-a-1",
            "company_id": comp_a,
            "department_id": "dept-1",
            "uploaded_by": "owner-a",
            "visibility": "company",
            "status": "active",
        }
        doc_b = {
            "id": "doc-b-1",
            "company_id": comp_b,
            "department_id": "dept-b",
            "uploaded_by": "owner-b",
            "visibility": "company",
            "status": "active",
        }

        # 1. Quản trị viên hệ thống (platform admin) phải active
        self.assertTrue(sec.is_platform_admin({"id": "sys-1", "role": "admin", "is_active": True}))
        self.assertFalse(sec.is_platform_admin({"id": "sys-1", "role": "admin", "is_active": False}))
        self.assertFalse(sec.is_platform_admin({"id": "ca-1", "role": "user", "is_active": True}))

        # 2. Ma trận quyền doanh nghiệp trên Comp A & cô lập Comp B
        m_admin_a = _membership(comp_a, "company_admin")
        m_admin_b = _membership(comp_b, "company_admin")
        m_mgr = _membership(comp_a, "dept_manager")
        m_proc = _membership(comp_a, "doc_processor")
        m_staff = _membership(comp_a, "regular_employee")
        m_viewer = _membership(comp_a, "viewer")

        # Admin A quản trị được Comp A, nhưng bị chặn 100% ở Comp B
        self.assertTrue(cs.has_permission(m_admin_a, "manage_members"))
        self.assertTrue(cs.has_permission(m_admin_a, "manage_roles"))
        self.assertTrue(sec.can_access_company_document(doc_a, m_admin_a, "u-a", "delete"))
        self.assertFalse(sec.can_access_company_document(doc_b, m_admin_a, "u-a", "view"))
        self.assertFalse(sec.can_access_company_document(doc_a, m_admin_b, "u-b", "view"))

        # Quản lý phòng ban: quản lý nhân sự/tài liệu nhưng KHÔNG quản lý doanh nghiệp hay xóa role
        self.assertTrue(cs.has_permission(m_mgr, "manage_members"))
        self.assertFalse(cs.has_permission(m_mgr, "manage_company"))
        self.assertFalse(cs.has_permission(m_mgr, "role_delete"))

        # Nhân viên xử lý tài liệu: OCR/Classify/PII/Redact được, nhưng KHÔNG quản lý nhân viên, vai trò hay xóa tài liệu
        self.assertTrue(cs.has_permission(m_proc, "doc_ocr_extract"))
        self.assertTrue(cs.has_permission(m_proc, "doc_pii_redact"))
        self.assertFalse(cs.has_permission(m_proc, "manage_members"))
        self.assertFalse(cs.has_permission(m_proc, "manage_roles"))
        self.assertFalse(sec.can_access_company_document(doc_a, m_proc, "u-proc", "delete"))

        # Nhân viên thông thường: upload/view/download/Q&A, KHÔNG redact/delete/manage
        self.assertTrue(cs.has_permission(m_staff, "doc_upload"))
        self.assertTrue(sec.can_access_company_document(doc_a, m_staff, "u-emp", "view"))
        self.assertFalse(cs.has_permission(m_staff, "doc_pii_redact"))
        self.assertFalse(sec.can_access_company_document(doc_a, m_staff, "u-emp", "delete"))

        # Người chỉ xem: chỉ xem & tải xuống, mọi thao tác sửa/upload/xóa/AI/chia sẻ bị từ chối
        self.assertTrue(sec.can_access_company_document(doc_a, m_viewer, "u-view", "view"))
        self.assertTrue(sec.can_access_company_document(doc_a, m_viewer, "u-view", "download"))
        for denied_act in ("edit", "upload_version", "share", "process", "delete"):
            self.assertFalse(sec.can_access_company_document(doc_a, m_viewer, "u-view", denied_act))

    @patch("logic.company_service.fetch_my_company_memberships", return_value=[])
    @patch("logic.company_service._check_actor_any_perm", return_value=(False, "⛔ Không có quyền thực hiện.", None))
    def test_direct_business_calls_blocked_when_unauthorized(self, _m_chk, _m_mem):
        comp_b = "99999999-9999-9999-9999-999999999999"
        self.assertFalse(cs.create_department(comp_b, "tok", "Phòng X", "", "u-a", "a@a.vn")[0])
        self.assertFalse(cs.invite_member_to_company(comp_b, "tok", "x@b.vn", "role-1", None, "u-a", "a@a.vn")[0])
        self.assertFalse(cs.delete_company_document(comp_b, "doc-b", f"{comp_b}/f.pdf", "tok", "u-a", "a@a.vn")[0])
        self.assertFalse(cds.create_document_category(comp_b, "Cat", "cat", "", "tok", "u-a", "a@a.vn")[0])


class TestE2EMultiPageRedactionAndErrorResilience(unittest.TestCase):
    def test_five_page_selective_redaction_benchmark(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            in_pdf = os.path.join(tmpdir, "five_pages.pdf")
            out_pdf = os.path.join(tmpdir, "five_pages_redacted.pdf")
            doc = fitz.open()
            for page_no in range(1, 6):
                p = doc.new_page(width=595, height=842)
                p.insert_text((72, 80), f"Trang {page_no} - Ho va ten: Tran Van An", fontsize=11)
                p.insert_text((72, 110), f"So dien thoai: 091000000{page_no}", fontsize=11)
                p.insert_text((72, 140), f"Email: user{page_no}@enterprise.vn", fontsize=11)
                p.insert_text((72, 170), f"CCCD: 07909500001{page_no}", fontsize=11)
            doc.save(in_pdf)
            doc.close()

            t0 = time.time()
            scan = rl.detect_pii_in_pdf(in_pdf, ["phone", "email", "id_card", "full_name"], enable_ocr_for_scanned=False)
            self.assertEqual(scan["page_count"], 5)
            findings = scan["findings"]
            self.assertGreaterEqual(len(findings), 15)

            # Chỉ che các vị trí ở trang 1 và trang 4; giữ nguyên trang 2, 3, 5
            for item in findings:
                item["selected"] = item["page"] in (1, 4)

            res = rl.redact_pdf_by_findings(in_pdf, out_pdf, findings, scrub_metadata=True)
            elapsed = time.time() - t0
            self.assertLess(elapsed, 5.0)
            self.assertTrue(res["verification"]["verified_text_layer_clean"])

            doc_out = fitz.open(out_pdf)
            try:
                self.assertNotIn("0910000001", doc_out[0].get_text("text"))
                self.assertNotIn("0910000004", doc_out[3].get_text("text"))
                self.assertIn("0910000002", doc_out[1].get_text("text"))
                self.assertIn("0910000003", doc_out[2].get_text("text"))
                self.assertIn("0910000005", doc_out[4].get_text("text"))
            finally:
                doc_out.close()

    @patch("logic.company_document_service.requests.get", side_effect=requests.Timeout("Supabase timeout"))
    def test_graceful_handling_on_supabase_network_timeout(self, _m_get):
        with patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_PUBLISHABLE_KEY": "pk_test"}):
            self.assertEqual(cds.fetch_company_documents_filtered("comp-1", "tok"), [])
            self.assertEqual(cds.fetch_document_categories("comp-1", "tok"), [])
            self.assertEqual(aps.fetch_company_ai_jobs("comp-1", "tok"), [])


if __name__ == "__main__":
    unittest.main()
