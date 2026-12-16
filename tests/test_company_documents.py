# tests/test_company_documents.py
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from logic import company_document_service as cds
from logic import version_manager_logic as vml
from logic.security_service import can_access_company_document


def _make_membership(
    company_id: str = "comp-1",
    role_id: str = "role-hr",
    dept_id: str = "dept-hr",
    perms: dict = None,
    is_admin: bool = False,
):
    return {
        "id": "mem-1",
        "company_id": company_id,
        "role_id": role_id,
        "department_id": dept_id,
        "status": "active",
        "companies": {"id": company_id, "name": "Comp One", "status": "active", "enterprise_enabled": True},
        "company_roles": {
            "id": role_id,
            "name": "Nhân viên",
            "is_company_admin": is_admin,
            "permissions": perms or {},
        },
    }


class TestCompanyDocumentACLAndGroups(unittest.TestCase):
    def test_group_acl_and_seven_flags(self):
        doc = {
            "id": "doc-1",
            "company_id": "comp-1",
            "department_id": "dept-legal",
            "uploaded_by": "owner-1",
            "visibility": "restricted",
            "status": "active",
        }
        mem = _make_membership(perms={"doc_edit": True})  # Có doc_edit chung nhưng doc đang restricted!
        doc_perms = [
            {
                "document_id": "doc-1",
                "target_type": "group",
                "target_id": "grp-hr",
                "can_view": True,
                "can_download": True,
                "can_edit": True,
                "can_upload_version": False,
                "can_process": True,
                "can_share": False,
                "can_delete": False,
            }
        ]
        # User thuộc grp-hr -> được view, download, edit, process; bị chặn upload_version, share, delete
        self.assertTrue(can_access_company_document(doc, mem, "user-2", "view", doc_perms, user_group_ids={"grp-hr"}))
        self.assertTrue(can_access_company_document(doc, mem, "user-2", "edit", doc_perms, user_group_ids={"grp-hr"}))
        self.assertTrue(can_access_company_document(doc, mem, "user-2", "process", doc_perms, user_group_ids={"grp-hr"}))
        self.assertFalse(can_access_company_document(doc, mem, "user-2", "upload_version", doc_perms, user_group_ids={"grp-hr"}))
        self.assertFalse(can_access_company_document(doc, mem, "user-2", "share", doc_perms, user_group_ids={"grp-hr"}))
        self.assertFalse(can_access_company_document(doc, mem, "user-2", "delete", doc_perms, user_group_ids={"grp-hr"}))

        # User KHÔNG thuộc grp-hr -> bị từ chối hoàn toàn trên tài liệu restricted dù có doc_edit
        self.assertFalse(can_access_company_document(doc, mem, "user-2", "view", doc_perms, user_group_ids={"grp-other"}))
        self.assertFalse(can_access_company_document(doc, mem, "user-2", "edit", doc_perms, user_group_ids={"grp-other"}))

    def test_cross_company_isolation_even_for_admin(self):
        doc_other = {
            "id": "doc-x",
            "company_id": "comp-2",
            "uploaded_by": "owner-2",
            "visibility": "company",
            "status": "active",
        }
        admin_comp1 = _make_membership(company_id="comp-1", is_admin=True, perms={"manage_company": True})
        for act in ("view", "download", "edit", "upload_version", "share", "process", "delete"):
            self.assertFalse(can_access_company_document(doc_other, admin_comp1, "admin-1", act))


class TestLocalVersionIsolation(unittest.TestCase):
    def test_tenant_isolation_and_pdf_bytes_compat(self):
        with tempfile.TemporaryDirectory() as tmp_root, tempfile.TemporaryDirectory() as tmp_restore:
            orig_root = vml.VERSIONS_ROOT_DIR
            try:
                vml.VERSIONS_ROOT_DIR = tmp_root
                v1 = vml.save_version(
                    doc_id="hop_dong_1",
                    file_data=b"%PDF-1.4 content-A",
                    metadata={"original_filename": "hd.pdf"},
                    tenant_scope="company_aaa",
                )
                v2 = vml.save_version(
                    doc_id="hop_dong_1",
                    pdf_bytes=b"%PDF-1.4 content-B",
                    metadata={"original_filename": "hd_b.pdf"},
                    tenant_scope="company_bbb",
                )
                vers_a = vml.list_versions("hop_dong_1", tenant_scope="company_aaa")
                vers_b = vml.list_versions("hop_dong_1", tenant_scope="company_bbb")
                self.assertEqual(vers_a, [v1])
                self.assertEqual(vers_b, [v2])
                self.assertNotEqual(v1, v2)

                loaded_a = vml.load_version("hop_dong_1", v1, tenant_scope="company_aaa")
                self.assertTrue(os.path.exists(loaded_a["pdf_path"]))
                with self.assertRaises(FileNotFoundError):
                    vml.load_version("hop_dong_1", v1, tenant_scope="company_bbb")

                restored = vml.restore_version(
                    "hop_dong_1",
                    v1,
                    restore_base_path=tmp_restore,
                    tenant_scope="company_aaa",
                )
                self.assertTrue(os.path.exists(restored))
                self.assertIn("company_aaa", restored)
            finally:
                vml.VERSIONS_ROOT_DIR = orig_root


class TestCloudVersioningAndAIIntegration(unittest.TestCase):
    @patch("logic.company_document_service.record_company_audit_log")
    @patch("logic.company_document_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_my_company_group_ids", return_value=set())
    @patch("logic.company_document_service.fetch_document_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_document_versions")
    @patch("logic.company_document_service.requests.patch")
    @patch("logic.company_document_service.requests.post")
    def test_upload_new_version_preserves_old_and_denies_unauthorized(
        self, mock_post, mock_patch, mock_fetch_vers, _mock_perms, _mock_grps, _mock_ov, _mock_audit
    ):
        comp_uuid = "11111111-1111-1111-1111-111111111111"
        doc_uuid = "22222222-2222-2222-2222-222222222222"
        doc = {
            "id": doc_uuid,
            "company_id": comp_uuid,
            "uploaded_by": "u1",
            "visibility": "company",
            "current_version_no": 1,
            "file_name": "hd.pdf",
            "status": "active",
        }
        mem_viewer = _make_membership(company_id=comp_uuid, perms={"doc_view": True})
        ok_denied, msg_denied, _ = cds.upload_new_document_version(
            comp_uuid, doc, mem_viewer, "hd_v2.pdf", b"%PDF-1.4\nv2", "application/pdf",
            "Cập nhật", "tok", "u2", "u2@example.com",
        )
        self.assertFalse(ok_denied)
        self.assertIn("không có quyền", msg_denied.lower())

        mock_fetch_vers.return_value = [{"id": "ver-1", "version_number": 1}]
        r_storage = MagicMock(status_code=200)
        r_ver_row = MagicMock(status_code=201)
        r_ver_row.json.return_value = [{"id": "ver-2", "version_number": 2, "storage_path": f"{comp_uuid}/{doc_uuid}/v2_hd_v2.pdf"}]
        mock_post.side_effect = [r_storage, r_ver_row]
        mock_patch.return_value = MagicMock(status_code=204)

        mem_ver = _make_membership(company_id=comp_uuid, perms={"doc_version_manage": True})
        with tempfile.TemporaryDirectory() as tmp_root:
            orig_root = vml.VERSIONS_ROOT_DIR
            try:
                vml.VERSIONS_ROOT_DIR = tmp_root
                ok_up, msg_up, row = cds.upload_new_document_version(
                    comp_uuid, doc, mem_ver, "hd_v2.pdf", b"%PDF-1.4\nv2", "application/pdf",
                    "Bổ sung điều khoản", "tok", "u2", "u2@example.com",
                )
            finally:
                vml.VERSIONS_ROOT_DIR = orig_root

        self.assertTrue(ok_up, msg_up)
        self.assertEqual(row["version_number"], 2)
        storage_url = mock_post.call_args_list[0].args[0]
        self.assertIn(f"{comp_uuid}/{doc_uuid}/v2_hd_v2.pdf", storage_url)

    @patch("logic.company_document_service._check_actor_any_perm", return_value=(False, "⛔ Thiếu quyền doc_category_manage.", None))
    def test_category_creation_permission_denied(self, _mock_perm):
        ok, msg = cds.create_document_category("comp-1", "Pháp lý", "phap_ly", "", "tok", "u1", "u1@example.com")
        self.assertFalse(ok)
        self.assertIn("Thiếu quyền", msg)

    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.company_document_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_my_company_group_ids", return_value=set())
    @patch("logic.company_document_service.fetch_document_permissions", return_value=[])
    @patch("logic.ai_pipeline_service.fetch_document_versions", return_value=[{"id": "v1"}])
    @patch("logic.ai_pipeline_service.download_company_document", return_value=(True, b"fake-img-bytes", ""))
    @patch("logic.ai_pipeline_service.requests.patch")
    @patch("logic.ai_pipeline_service.is_ai_job_cancelled", return_value=False)
    @patch("logic.ai_pipeline_service.update_ai_job")
    @patch("logic.ai_pipeline_service.create_ai_job", return_value=(True, "", {"id": "job-1"}))
    def test_ai_action_permission_and_missing_model_graceful_failure(
        self, _m_job, m_update, _m_cancel, _m_patch, _m_dl, _m_vers, _m_perms, _m_grps, _m_ov, _m_audit
    ):
        doc = {
            "id": "doc-img-1",
            "company_id": "comp-1",
            "uploaded_by": "u1",
            "visibility": "company",
            "file_name": "scan.png",
            "storage_path": "comp-1/scan.png",
            "status": "active",
        }
        mem_no_ai = _make_membership(perms={"doc_view": True})
        ok_denied, err_denied, _ = cds.run_company_document_ai_action(
            "comp-1", doc, mem_no_ai, "classify", "tok", "u2", "u2@example.com", classifier_engine="phobert"
        )
        self.assertFalse(ok_denied)
        self.assertIn("không có quyền", err_denied.lower())

        # Có quyền doc_classify nhưng chạy trên ảnh khi model local chưa có file -> fail có kiểm soát và cập nhật job=failed
        mem_ai = _make_membership(perms={"doc_classify": True})
        ok_run, err_run, _ = cds.run_company_document_ai_action(
            "comp-1", doc, mem_ai, "classify", "tok", "u2", "u2@example.com", classifier_engine="phobert"
        )
        self.assertFalse(ok_run)
        self.assertTrue(len(err_run) > 0)
        m_update.assert_called()
        self.assertEqual(m_update.call_args.kwargs.get("status"), "failed")


if __name__ == "__main__":
    unittest.main()
