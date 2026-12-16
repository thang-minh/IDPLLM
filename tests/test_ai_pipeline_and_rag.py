# tests/test_ai_pipeline_and_rag.py
import unittest
from unittest.mock import MagicMock, patch

import fitz  # PyMuPDF

from logic import ai_pipeline_service as aps


def _make_membership(
    company_id: str = "11111111-1111-1111-1111-111111111111",
    role_id: str = "role-staff",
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
        "companies": {"id": company_id, "name": "Comp A", "status": "active", "enterprise_enabled": True},
        "company_roles": {
            "id": role_id,
            "name": "Staff",
            "is_company_admin": is_admin,
            "permissions": perms or {},
        },
    }


def _build_pdf_bytes(text: str = "") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class TestPDFProbeAndConstraints(unittest.TestCase):
    def test_inspect_pdf_text_layer_vs_scanned(self):
        text_pdf = _build_pdf_bytes(
            "Cong hoa xa hoi chu nghia Viet Nam. Hop dong lao dong so 123/HDLD ky ngay 01/12/2026."
        )
        scanned_pdf = _build_pdf_bytes("")

        res_text = aps.inspect_pdf_text_layer(text_pdf)
        self.assertFalse(res_text["is_scanned"])
        self.assertFalse(res_text["needs_ocr"])
        self.assertEqual(res_text["page_count"], 1)

        res_scan = aps.inspect_pdf_text_layer(scanned_pdf)
        self.assertTrue(res_scan["is_scanned"])
        self.assertTrue(res_scan["needs_ocr"])

    def test_confidence_normalization_matches_db_check(self):
        self.assertEqual(aps._normalize_confidence_pct(0.9532), 95.32)
        self.assertEqual(aps._normalize_confidence_pct(87.4), 87.4)
        self.assertEqual(aps._normalize_confidence_pct(150.0), 100.0)
        self.assertEqual(aps._normalize_confidence_pct(-5.0), 0.0)
        self.assertEqual(aps._normalize_confidence_unit(95.32), 0.9532)


class TestJobLifecycleDedupCancelRetry(unittest.TestCase):
    @patch("logic.ai_pipeline_service.requests.post")
    @patch("logic.ai_pipeline_service.find_active_duplicate_job")
    def test_duplicate_job_prevention(self, mock_dup, mock_post):
        mock_dup.return_value = {"id": "job-existing", "status": "processing", "job_type": "ocr"}
        ok, msg, row = aps.create_ai_job(
            "11111111-1111-1111-1111-111111111111",
            "22222222-2222-2222-2222-222222222222",
            None,
            "user-1",
            "ocr",
            "PyMuPDF",
            "tok",
            dedup_key="abc-key",
        )
        self.assertFalse(ok)
        self.assertIn("trùng lặp", msg.lower())
        self.assertEqual(row["id"], "job-existing")
        mock_post.assert_not_called()

    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.ai_pipeline_service.requests.patch")
    @patch("logic.ai_pipeline_service._check_doc_action_allowed", return_value=(True, ""))
    def test_cancel_pending_or_processing_job(self, _m_perm, mock_patch, _m_audit):
        mock_patch.return_value = MagicMock(status_code=204)
        mem = _make_membership(perms={"doc_ocr_extract": True})
        doc = {"id": "22222222-2222-2222-2222-222222222222", "company_id": mem["company_id"], "visibility": "company"}
        job = {"id": "job-1", "job_type": "ocr", "status": "pending", "document_id": doc["id"]}

        ok, msg = aps.cancel_ai_job(mem["company_id"], job, doc, mem, "tok", "u1", "u1@example.com")
        self.assertTrue(ok, msg)
        self.assertEqual(mock_patch.call_args_list[0].kwargs["json"]["status"], "cancelled")

        # Job completed không thể hủy lại
        ok2, _ = aps.cancel_ai_job(mem["company_id"], {**job, "status": "completed"}, doc, mem, "tok", "u1", "u1@example.com")
        self.assertFalse(ok2)

    @patch("logic.ai_pipeline_service.execute_ai_pipeline", return_value=(True, "Retried", {"job_id": "job-new"}))
    def test_retry_only_failed_or_cancelled_jobs(self, mock_exec):
        mem = _make_membership(perms={"doc_ocr_extract": True})
        doc = {"id": "22222222-2222-2222-2222-222222222222", "company_id": mem["company_id"]}

        ok_skip, _msg, _ = aps.retry_failed_or_cancelled_job(
            mem["company_id"], {"id": "j1", "status": "completed", "job_type": "ocr"}, doc, mem, "tok", "u1", "u1@example.com"
        )
        self.assertFalse(ok_skip)
        mock_exec.assert_not_called()

        ok_retry, _msg2, _ = aps.retry_failed_or_cancelled_job(
            mem["company_id"], {"id": "j2", "status": "failed", "job_type": "ocr"}, doc, mem, "tok", "u1", "u1@example.com"
        )
        self.assertTrue(ok_retry)
        self.assertEqual(mock_exec.call_args.kwargs["retried_from_job_id"], "j2")


class TestSelectiveFullPipelineAndIsolation(unittest.TestCase):
    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.ai_pipeline_service._save_pii_rows")
    @patch("logic.ai_pipeline_service._save_ocr_result_row")
    @patch("logic.ai_pipeline_service.is_ai_job_cancelled", return_value=False)
    @patch("logic.ai_pipeline_service.update_ai_job")
    @patch("logic.ai_pipeline_service.requests.patch")
    @patch("logic.ai_pipeline_service.download_company_document")
    @patch("logic.ai_pipeline_service.create_ai_job")
    @patch("logic.ai_pipeline_service.fetch_document_versions", return_value=[{"id": "ver-1"}])
    @patch("logic.ai_pipeline_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_my_company_group_ids", return_value=set())
    @patch("logic.company_document_service.fetch_document_permissions", return_value=[])
    def test_full_pipeline_executes_only_permitted_steps(
        self,
        _m_dp, _m_grp, _m_cd_ov, _m_ov, _m_vers, m_create, m_dl, _m_patch, _m_upd, _m_cancel,
        _m_save_ocr, _m_save_pii, _m_audit,
    ):
        comp_id = "11111111-1111-1111-1111-111111111111"
        pdf_bytes = _build_pdf_bytes("Hop dong dich vu - Lien he: nhanvien@congty.vn - 0912345678")
        m_dl.return_value = (True, pdf_bytes, "")
        m_create.return_value = (True, "", {"id": "job-pipe-1"})

        # Chỉ cấp doc_ocr_extract + doc_pii_detect, KHÔNG cấp doc_classify
        mem = _make_membership(company_id=comp_id, perms={"doc_ocr_extract": True, "doc_pii_detect": True})
        doc = {
            "id": "22222222-2222-2222-2222-222222222222",
            "company_id": comp_id,
            "uploaded_by": "u1",
            "visibility": "company",
            "file_name": "contract.pdf",
            "storage_path": f"{comp_id}/contract.pdf",
            "status": "active",
        }
        ok, msg, out = aps.execute_ai_pipeline(
            comp_id, doc, mem, "full_pipeline", "tok", "u1", "u1@example.com",
            pipeline_steps=["ocr", "classify", "pii_scan"],
        )
        self.assertTrue(ok, msg)
        self.assertIn("ocr", out["steps_executed"])
        self.assertIn("pii_scan", out["steps_executed"])
        self.assertIn("classify(no_perm)", out["steps_skipped"])
        self.assertGreaterEqual(out["pii_scan"]["total"], 1)


class TestTenantIsolatedRAGAndKnowledgeGraph(unittest.TestCase):
    def setUp(self):
        aps.clear_tenant_rag_cache()

    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.multi_doc_qna_logic.get_answer_from_llm_with_context", return_value="Theo Tài liệu A...")
    @patch("logic.multi_doc_qna_logic.search_similar_chunks")
    @patch("logic.ai_pipeline_service.fetch_document_permissions", return_value=[])
    def test_server_side_acl_drops_other_company_or_restricted_chunks(
        self, _m_dp, m_search, m_llm, _m_audit
    ):
        comp_a = "11111111-1111-1111-1111-111111111111"
        comp_b = "99999999-9999-9999-9999-999999999999"
        mem_a = _make_membership(company_id=comp_a, dept_id="dept-hr", perms={"doc_qna_graph": True})

        doc_allowed = {
            "id": "doc-a-ok",
            "company_id": comp_a,
            "department_id": "dept-hr",
            "uploaded_by": "other",
            "visibility": "department",
            "title": "Quy chế HR",
            "current_version_no": 1,
            "status": "active",
        }
        doc_restricted = {
            "id": "doc-a-secret",
            "company_id": comp_a,
            "department_id": "dept-fin",
            "uploaded_by": "cfo",
            "visibility": "restricted",
            "title": "Lương Ban Giám Đốc",
            "current_version_no": 1,
            "status": "active",
        }
        doc_other_tenant = {
            "id": "doc-b-1",
            "company_id": comp_b,
            "visibility": "company",
            "title": "Bí mật Công ty B",
            "current_version_no": 1,
            "status": "active",
        }

        # Lọc phía máy chủ trước khi index
        filtered = aps.filter_authorized_documents(
            [doc_allowed, doc_restricted, doc_other_tenant],
            comp_a, mem_a, "user-hr", "tok", required_action="view",
        )
        self.assertEqual([d["id"] for d in filtered], ["doc-a-ok"])

        # Giả lập vector store trả về lẫn chunk của comp_b và doc_a_secret + doc_allowed
        m_search.return_value = [
            {"text": "Bí mật công ty B", "metadata": {"company_id": comp_b, "document_id": "doc-b-1", "source": "B"}, "score": 0.1},
            {"text": "Bảng lương CEO", "metadata": {"company_id": comp_a, "document_id": "doc-a-secret", "source": "Secret"}, "score": 0.2},
            {"text": "Quy trình nghỉ phép HR", "metadata": {"company_id": comp_a, "document_id": "doc-a-ok", "source": "Quy chế HR", "version_no": 1}, "score": 0.3},
        ]
        ok, msg, res = aps.query_tenant_rag(
            question="Quy trình nghỉ phép?",
            vector_store=MagicMock(),
            company_id=comp_a,
            membership=mem_a,
            user_id="user-hr",
            user_email="hr@compa.vn",
            access_token="tok",
            api_key="fake-key",
            doc_map={doc_allowed["id"]: doc_allowed, doc_restricted["id"]: doc_restricted, doc_other_tenant["id"]: doc_other_tenant},
        )
        self.assertTrue(ok, msg)
        self.assertEqual(len(res["citations"]), 1)
        self.assertEqual(res["citations"][0]["document_id"], "doc-a-ok")
        # Chỉ chunk của doc-a-ok được đưa vào LLM!
        llm_passed_chunks = m_llm.call_args.args[2]
        self.assertEqual(len(llm_passed_chunks), 1)
        self.assertEqual(llm_passed_chunks[0]["metadata"]["document_id"], "doc-a-ok")

    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.ai_pipeline_service.update_ai_job")
    @patch("logic.ai_pipeline_service.create_ai_job", return_value=(True, "", {"id": "kg-job-1"}))
    @patch("logic.ai_pipeline_service.fetch_latest_ocr_text_for_document")
    @patch("logic.ai_pipeline_service.fetch_document_permissions", return_value=[])
    def test_knowledge_graph_tenant_isolation(
        self, _m_dp, m_ocr, _m_cj, _m_uj, _m_audit
    ):
        comp_a = "11111111-1111-1111-1111-111111111111"
        comp_b = "99999999-9999-9999-9999-999999999999"
        mem_a = _make_membership(company_id=comp_a, perms={"doc_qna_graph": True})
        doc_a1 = {"id": "d1", "company_id": comp_a, "visibility": "company", "title": "HD01", "file_name": "hd01.pdf", "status": "active"}
        doc_a2 = {"id": "d2", "company_id": comp_a, "visibility": "company", "title": "HD02", "file_name": "hd02.pdf", "status": "active"}
        doc_b = {"id": "db", "company_id": comp_b, "visibility": "company", "title": "SecretB", "file_name": "secret.pdf", "status": "active"}
        m_ocr.return_value = "Cong ty ABC co ma so thue 0101234567 va hop dong HD-2026"

        ok, msg, (nodes, edges, report) = aps.build_company_knowledge_graph(
            comp_a, [doc_a1, doc_a2, doc_b], mem_a, "u1", "u1@compa.vn", "tok", use_llm=False
        )
        self.assertTrue(ok, msg)
        doc_names_in_report = [d["file_name"] for d in report["documents"]]
        self.assertEqual(doc_names_in_report, ["HD01", "HD02"])
        self.assertNotIn("SecretB", doc_names_in_report)
        self.assertGreater(len(nodes), 0)
        self.assertGreater(len(edges), 0)


if __name__ == "__main__":
    unittest.main()
