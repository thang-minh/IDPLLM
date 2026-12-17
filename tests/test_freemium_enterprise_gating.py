# tests/test_freemium_enterprise_gating.py
"""
Kiểm thử phân tách Personal Free và Enterprise VIP (Mục 9):
- Personal Workspace & user mới sử dụng toàn bộ công cụ Free
- Enterprise Workspace yêu cầu đồng thời: status='active', enterprise_enabled=True, membership active, RBAC & ACL
- Doanh nghiệp pending hoặc active nhưng chưa bật VIP bị chặn ở UI/Route/Backend
- Hàm logic dùng chung (Personal Storage, Redaction, Graph, Q&A) không bị khóa nhầm
- Upgrade Modal & chặn đăng ký trùng pending
- Platform Admin kích hoạt / thu hồi Enterprise và bảo toàn chức năng cũ
"""

import asyncio
import inspect
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import fitz

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from logic import admin_service, ai_pipeline_service, company_service
from logic.graph_logic import extract_entities_by_regex
from logic.multi_doc_qna_logic import get_text_chunks
from logic.redaction_logic import detect_pii_in_pdf
from logic.role_permission_service import ALL_PERMISSION_KEYS, require_permission
from logic.security_service import (
    can_access_company_document,
    evaluate_effective_permissions,
    is_company_admin_membership,
    is_company_enterprise_eligible,
)
from logic.version_manager_logic import VERSIONS_ROOT_DIR, list_versions, save_version
from ui_modules import admin_dashboard_ui, version_manager_ui


def _make_membership(
    *,
    company_id: str = "co-1",
    user_id: str = "u-1",
    co_status: str = "active",
    enterprise_enabled: bool = True,
    mem_status: str = "active",
    is_admin: bool = True,
    perms: dict | None = None,
) -> dict:
    return {
        "id": "mem-1",
        "company_id": company_id,
        "user_id": user_id,
        "department_id": "dept-1",
        "role_id": "role-1",
        "status": mem_status,
        "companies": {
            "id": company_id,
            "name": "Acme Corp",
            "status": co_status,
            "enterprise_enabled": enterprise_enabled,
            "max_members": 50,
        },
        "company_roles": {
            "id": "role-1",
            "name": "Owner" if is_admin else "Member",
            "is_company_admin": is_admin,
            "permissions": perms if perms is not None else (
                {k: True for k in ALL_PERMISSION_KEYS} if is_admin else {"doc_view": True, "doc_download": True}
            ),
        },
    }


class TestPersonalVsEnterpriseGating(unittest.TestCase):
    def test_personal_workspace_allows_all_free_features_and_locks_enterprise(self):
        free_features = [
            "System Status",
            "Feedback",
            "AI Document Processing",
            "Form Extraction",
            "Document Storage",
            "Document Q&A",
            "Knowledge Graph",
            "AI Redaction",
            "Table Extractor",
            "Document Comparison",
            "Document Converter",
            "Sentiment Analysis",
            "Document Translator",
            "PDF Editor",
            "PDF Signer",
            "PDF Merge",
            "PDF Split",
            "PDF Watermark",
            "PDF Protect",
            "PDF Unlock",
        ]
        for feat in free_features:
            with self.subTest(feat=feat):
                self.assertTrue(company_service.is_feature_allowed_in_workspace(feat, None))

        self.assertFalse(company_service.is_feature_allowed_in_workspace("Company Documents", None))
        self.assertFalse(company_service.is_feature_allowed_in_workspace("Company Admin", None))

    def test_pending_and_unactivated_active_companies_are_blocked_everywhere(self):
        for co_status, ent_flag in [("pending", False), ("pending", True), ("active", False), ("locked", True)]:
            with self.subTest(co_status=co_status, ent_flag=ent_flag):
                m = _make_membership(co_status=co_status, enterprise_enabled=ent_flag, is_admin=True)
                eligible, _ = is_company_enterprise_eligible(m)
                self.assertFalse(eligible)
                self.assertFalse(is_company_admin_membership(m))
                self.assertEqual(evaluate_effective_permissions(m), {k: False for k in ALL_PERMISSION_KEYS})
                self.assertFalse(company_service.is_feature_allowed_in_workspace("Company Documents", m))
                self.assertFalse(company_service.is_feature_allowed_in_workspace("Company Admin", m))

                doc = {"id": "doc-1", "company_id": "co-1", "visibility": "company", "status": "active"}
                self.assertFalse(can_access_company_document(doc, m, "u-1", action="view"))
                ok_perm, _ = require_permission(m, "doc_upload")
                self.assertFalse(ok_perm)

        # Missing enterprise_enabled key MUST fail-closed
        m_missing = _make_membership()
        del m_missing["companies"]["enterprise_enabled"]
        self.assertFalse(is_company_enterprise_eligible(m_missing)[0])
        self.assertEqual(evaluate_effective_permissions(m_missing), {k: False for k in ALL_PERMISSION_KEYS})

    def test_vip_company_enforces_rbac_between_admin_and_viewer(self):
        m_owner = _make_membership(co_status="active", enterprise_enabled=True, is_admin=True)
        m_viewer = _make_membership(
            co_status="active",
            enterprise_enabled=True,
            is_admin=False,
            perms={"company_view": True, "doc_view": True, "doc_download": True},
        )
        self.assertTrue(company_service.is_feature_allowed_in_workspace("Company Documents", m_owner))
        self.assertTrue(company_service.is_feature_allowed_in_workspace("Company Admin", m_owner))

        self.assertTrue(company_service.is_feature_allowed_in_workspace("Company Documents", m_viewer))
        self.assertFalse(company_service.is_feature_allowed_in_workspace("Company Admin", m_viewer))
        self.assertFalse(company_service.is_feature_allowed_in_workspace("AI Redaction", m_viewer))


class TestPlatformAdminEnterpriseControls(unittest.TestCase):
    def test_approve_company_does_not_auto_enable_enterprise(self):
        patched_payloads = []

        class _Resp:
            def __init__(self, code, data=None):
                self.status_code = code
                self._data = data or []
                self.text = ""

            def json(self):
                return self._data

        def _fake_get(url, **kwargs):
            return _Resp(200, [{"id": "co-1", "name": "Test Co", "status": "pending", "created_by": "u-1"}])

        def _fake_patch(url, **kwargs):
            patched_payloads.append(kwargs.get("json") or {})
            return _Resp(204)

        with patch.object(admin_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "secret_key": "sec", "publishable_key": "pub"}), \
             patch.object(admin_service.requests, "get", side_effect=_fake_get), \
             patch.object(admin_service.requests, "patch", side_effect=_fake_patch), \
             patch.object(admin_service, "fetch_company_roles_platform", return_value=[{"id": "r1", "is_company_admin": True}]), \
             patch.object(admin_service, "assign_or_update_member_platform", return_value=(True, "ok")), \
             patch("logic.company_service.record_company_audit_log", return_value=True):
            ok, _ = admin_service.approve_or_reject_company_platform("co-1", "approve", "adm-1", "admin@test.com")

        self.assertTrue(ok)
        self.assertEqual(len(patched_payloads), 1)
        self.assertEqual(patched_payloads[0]["status"], "active")
        self.assertNotIn("enterprise_enabled", patched_payloads[0])

    def test_platform_admin_enable_requires_active_and_revoke_blocks(self):
        class _Resp:
            def __init__(self, code, data=None):
                self.status_code = code
                self._data = data or []
                self.text = ""

            def json(self):
                return self._data

        patches = []
        audits = []

        def _fake_patch(url, **kwargs):
            patches.append(kwargs.get("json") or {})
            return _Resp(204)

        with patch.object(admin_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "secret_key": "sec", "publishable_key": "pub"}), \
             patch.object(admin_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Pending Co", "status": "pending", "enterprise_enabled": False}])):
            ok_pend, msg_pend = admin_service.set_company_enterprise_access_platform("co-1", True, "adm-1", "adm@x.com")
        self.assertFalse(ok_pend)
        self.assertIn("active", msg_pend)

        with patch.object(admin_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "secret_key": "sec", "publishable_key": "pub"}), \
             patch.object(admin_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Active Co", "status": "active", "enterprise_enabled": False}])), \
             patch.object(admin_service.requests, "patch", side_effect=_fake_patch), \
             patch("logic.company_service.record_company_audit_log", side_effect=lambda *a, **kw: audits.append(kw.get("action") or (a[3] if len(a) > 3 else "")) or True):
            ok_en, _ = admin_service.set_company_enterprise_access_platform("co-1", True, "adm-1", "adm@x.com")
            ok_rev, _ = admin_service.set_company_enterprise_access_platform("co-1", False, "adm-1", "adm@x.com")

        self.assertTrue(ok_en)
        self.assertTrue(ok_rev)
        self.assertTrue(patches[0]["enterprise_enabled"])
        self.assertFalse(patches[1]["enterprise_enabled"])
        self.assertEqual(audits, ["platform_enable_enterprise", "platform_revoke_enterprise"])

    def test_duplicate_pending_registration_blocked_at_service(self):
        class _Resp:
            def __init__(self, code, data=None):
                self.status_code = code
                self._data = data or []
                self.text = ""

            def json(self):
                return self._data

        with patch.object(company_service, "_verify_user_from_token", return_value={"id": "u-1", "email": "u1@test.com"}), \
             patch.object(company_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(company_service.requests, "get", return_value=_Resp(200, [{"id": "co-p", "name": "Pending Co", "status": "pending"}])):
            ok, msg, co = company_service.create_company_for_user("tok", "Second Co")

        self.assertFalse(ok)
        self.assertIsNone(co)
        self.assertIn("chờ Platform Admin phê duyệt", msg)


class TestBackendAndSharedModuleSafety(unittest.TestCase):
    def test_backend_ai_pipeline_blocks_non_vip_enterprise_calls(self):
        m_no_vip = _make_membership(co_status="active", enterprise_enabled=False, is_admin=True)
        doc = {"id": "doc-1", "company_id": "co-1", "visibility": "company", "status": "active"}

        self.assertEqual(
            ai_pipeline_service.filter_authorized_documents([doc], "co-1", m_no_vip, "u-1", "tok"),
            [],
        )
        ok_rag, _, _, _ = ai_pipeline_service.build_tenant_rag_index(
            "co-1", [doc], m_no_vip, "u-1", "u1@x.com", "tok"
        )
        self.assertFalse(ok_rag)
        ok_q, _, _ = ai_pipeline_service.query_tenant_rag(
            "Question?", object(), "co-1", m_no_vip, "u-1", "u1@x.com", "tok", "key", {"doc-1": doc}
        )
        self.assertFalse(ok_q)
        ok_kg, _, _ = ai_pipeline_service.build_company_knowledge_graph(
            "co-1", [doc], m_no_vip, "u-1", "u1@x.com", "tok"
        )
        self.assertFalse(ok_kg)

    def test_personal_dual_mode_logic_never_locked(self):
        # 1. Personal Document Storage (version_manager_logic + UI scope resolver)
        m_no_vip = _make_membership(co_status="active", enterprise_enabled=False, is_admin=True)
        with patch.object(version_manager_ui.st, "session_state", {"active_company_membership": m_no_vip, "auth_user": {"id": "u-personal-1"}}):
            scope, label, is_co, can_v, can_m, can_d = version_manager_ui._resolve_vm_tenant_context()
        self.assertEqual(scope, "personal_u-personal-1")
        self.assertFalse(is_co)
        self.assertTrue(can_v and can_m and can_d)

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("logic.version_manager_logic.VERSIONS_ROOT_DIR", tmp_dir):
                ver_id = save_version("p_doc", b"%PDF-1.4 sample", {"original_filename": "p_doc.pdf"}, tenant_scope="personal_u-personal-1")
                self.assertIn(ver_id, list_versions("p_doc", tenant_scope="personal_u-personal-1"))

        # 2. Personal Redaction on real text PDF
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            pdf_path = tf.name
        try:
            pdf_doc = fitz.open()
            pg = pdf_doc.new_page()
            pg.insert_text((72, 72), "Lien he: personal.user@example.com - SDT: 0912345678")
            pdf_doc.save(pdf_path)
            pdf_doc.close()

            rep = detect_pii_in_pdf(pdf_path, items_to_redact=["email", "phone"], enable_ocr_for_scanned=False)
            self.assertGreaterEqual(len(rep.get("findings") or []), 2)
        finally:
            Path(pdf_path).unlink(missing_ok=True)

        # 3. Personal Knowledge Graph (Regex) & Q&A chunking
        ents = extract_entities_by_regex("Cong ty ABC - MST: 0312345678 - So hop dong: HD-2026-01")
        self.assertIn("0312345678", ents.get("tax_code", []))
        self.assertIn("HD-2026-01", ents.get("contract", []))
        chunks = get_text_chunks([{"name": "personal.pdf", "text": "Noi dung tai lieu ca nhan " * 10}])
        self.assertGreaterEqual(len(chunks), 1)

    def test_app_py_upgrade_modal_copy_and_admin_intact(self):
        app_src = (ROOT_DIR / "app.py").read_text(encoding="utf-8")
        self.assertIn("Mở khóa SmartDoc Enterprise", app_src)
        self.assertIn("Bạn đang sử dụng SmartDoc AI Personal. Tính năng này chỉ khả dụng trong môi trường doanh nghiệp.", app_src)
        self.assertIn("Hãy đăng ký doanh nghiệp để mở khóa hệ thống quản lý tài liệu, cộng tác nhóm và các công cụ AI nâng cao.", app_src)
        self.assertIn("Đăng ký doanh nghiệp", app_src)
        self.assertIn("Để sau", app_src)
        self.assertIn("home_open_company_reg_btn", app_src)
        self.assertIn("home_open_company_cancel_btn", app_src)
        self.assertIn("def _show_company_registration_dialog", app_src)
        self.assertIn("def _show_company_cancellation_dialog", app_src)
        self.assertIn("set_company_enterprise_access_platform", inspect.getsource(admin_dashboard_ui))
        self.assertIn("review_company_cancellation_platform", inspect.getsource(admin_dashboard_ui))


class TestCompanyCancellationWorkflow(unittest.TestCase):
    def test_only_creator_or_admin_can_request_cancellation_and_no_duplicates(self):
        class _Resp:
            def __init__(self, code, data=None):
                self.status_code = code
                self._data = data or []
                self.text = ""

            def json(self):
                return self._data

        patches = []
        audits = []

        # Non-creator, non-admin member is denied
        def _get_non_admin(url, **kwargs):
            if "/rest/v1/companies" in url:
                return _Resp(200, [{"id": "co-1", "name": "Acme", "status": "active", "enterprise_enabled": True, "created_by": "owner-1", "cancel_request_status": "none"}])
            return _Resp(200, [{"id": "mem-2", "company_roles": {"is_company_admin": False}}])

        with patch.object(company_service, "_verify_user_from_token", return_value={"id": "staff-2", "email": "s@x.com"}), \
             patch.object(company_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(company_service.requests, "get", side_effect=_get_non_admin):
            ok_staff, msg_staff = company_service.request_company_cancellation("tok", "co-1", "test")
        self.assertFalse(ok_staff)
        self.assertIn("Quản trị viên doanh nghiệp", msg_staff)

        # Creator/admin succeeds, sets pending without flipping enterprise_enabled or status
        with patch.object(company_service, "_verify_user_from_token", return_value={"id": "owner-1", "email": "o@x.com"}), \
             patch.object(company_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(company_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Acme", "status": "active", "enterprise_enabled": True, "created_by": "owner-1", "cancel_request_status": "none"}])), \
             patch.object(company_service.requests, "patch", side_effect=lambda *a, **kw: patches.append(kw.get("json") or {}) or _Resp(204)), \
             patch.object(company_service, "record_company_audit_log", side_effect=lambda *a, **kw: audits.append(kw.get("action")) or True):
            ok_owner, _ = company_service.request_company_cancellation("tok", "co-1", "Chuyển về cá nhân")
        self.assertTrue(ok_owner)
        self.assertEqual(patches[0]["cancel_request_status"], "pending")
        self.assertNotIn("status", patches[0])
        self.assertNotIn("enterprise_enabled", patches[0])
        self.assertEqual(audits, ["request_cancel_company"])

        # Duplicate pending request is blocked
        with patch.object(company_service, "_verify_user_from_token", return_value={"id": "owner-1", "email": "o@x.com"}), \
             patch.object(company_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(company_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Acme", "status": "active", "enterprise_enabled": True, "created_by": "owner-1", "cancel_request_status": "pending"}])):
            ok_dup, _ = company_service.request_company_cancellation("tok", "co-1", "Again")
        self.assertFalse(ok_dup)

    def test_platform_admin_review_cancellation_approve_and_reject(self):
        class _Resp:
            def __init__(self, code, data=None):
                self.status_code = code
                self._data = data or []
                self.text = ""

            def json(self):
                return self._data

        patches = []
        audits = []

        def _fake_patch(url, **kwargs):
            patches.append((url, kwargs.get("json") or {}))
            return _Resp(204)

        with patch.object(admin_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(admin_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Acme", "status": "active", "enterprise_enabled": True, "cancel_request_status": "pending"}])), \
             patch.object(admin_service.requests, "patch", side_effect=_fake_patch), \
             patch("logic.company_service.record_company_audit_log", side_effect=lambda *a, **kw: audits.append(kw.get("action") or a[3]) or True):
            ok_app, _ = admin_service.review_company_cancellation_platform("co-1", "approve", "adm-1", "adm@x.com", "OK")

        self.assertTrue(ok_app)
        co_patch = patches[0][1]
        mem_patch = patches[1][1]
        self.assertEqual(co_patch["status"], "inactive")
        self.assertFalse(co_patch["enterprise_enabled"])
        self.assertEqual(co_patch["cancel_request_status"], "approved")
        self.assertEqual(mem_patch["status"], "inactive")
        self.assertEqual(audits[-1], "platform_approve_cancel_company")

        patches.clear()
        with patch.object(admin_service, "get_supabase_config", return_value={"url": "https://x.supabase.co", "publishable_key": "pub", "secret_key": "sec"}), \
             patch.object(admin_service.requests, "get", return_value=_Resp(200, [{"id": "co-1", "name": "Acme", "status": "active", "enterprise_enabled": True, "cancel_request_status": "pending"}])), \
             patch.object(admin_service.requests, "patch", side_effect=_fake_patch), \
             patch("logic.company_service.record_company_audit_log", side_effect=lambda *a, **kw: audits.append(kw.get("action") or a[3]) or True):
            ok_rej, _ = admin_service.review_company_cancellation_platform("co-1", "reject", "adm-1", "adm@x.com", "Giữ lại")

        self.assertTrue(ok_rej)
        rej_patch = patches[0][1]
        self.assertEqual(rej_patch["cancel_request_status"], "rejected")
        self.assertNotIn("enterprise_enabled", rej_patch)
        self.assertNotIn("status", rej_patch)
        self.assertEqual(audits[-1], "platform_reject_cancel_company")


if __name__ == "__main__":
    unittest.main(verbosity=2)
