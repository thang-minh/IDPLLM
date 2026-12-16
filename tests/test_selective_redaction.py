# tests/test_selective_redaction.py
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import fitz  # PyMuPDF
from PIL import Image, ImageDraw

from logic import ai_pipeline_service as aps
from logic import redaction_logic as rl


def _make_membership(
    company_id: str = "11111111-1111-1111-1111-111111111111",
    role_id: str = "role-sec",
    perms: dict = None,
):
    return {
        "id": "mem-1",
        "company_id": company_id,
        "role_id": role_id,
        "department_id": "dept-hr",
        "status": "active",
        "companies": {"id": company_id, "name": "Comp One", "status": "active", "enterprise_enabled": True},
        "company_roles": {
            "id": role_id,
            "name": "Privacy Officer",
            "is_company_admin": False,
            "permissions": perms or {},
        },
    }


def _create_text_pdf(path: str, lines: list) -> None:
    doc = fitz.open()
    doc.set_metadata({"author": "Secret Author", "title": "Confidential Contract"})
    page = doc.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 22
    doc.save(path)
    doc.close()


class TestSelectiveRedactionCore(unittest.TestCase):
    def test_detect_eight_pii_types_and_avoid_false_positive_org_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = os.path.join(tmpdir, "sample_pii.pdf")
            _create_text_pdf(
                pdf_path,
                [
                    "CONG TY TNHH CONG NGHE ABC",
                    "Ho va ten: Nguyen Van Minh",
                    "Dia chi: 120 Nguyen Trai, Phuong 3, Quan 5, TP.HCM",
                    "CCCD: 079095001234",
                    "So dien thoai: 0912345678",
                    "Email: minh.nguyen@congty.vn",
                    "Ma so thue: 0312345678-001",
                    "Tai khoan ngan hang: 190020201234",
                    "Ngay sinh: 15/08/1995",
                    "Van ban thong thuong: Muc tieu du an nam 2026.",
                ],
            )
            report = rl.detect_pii_in_pdf(pdf_path, rl.DEFAULT_PII_ORDER, enable_ocr_for_scanned=False)
            found_types = {f["type"] for f in report["findings"]}
            for expected in ("id_card", "phone", "email", "address", "tax_code", "bank_account", "date_of_birth", "full_name"):
                self.assertIn(expected, found_types, f"Thiếu loại PII: {expected}")

            full_names = [f["value"] for f in report["findings"] if f["type"] == "full_name"]
            self.assertIn("Nguyen Van Minh", full_names)
            self.assertFalse(any("CONG TY" in n.upper() for n in full_names))

    def test_selective_two_of_five_phones_and_unrecoverable_streams(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            in_pdf = os.path.join(tmpdir, "five_phones.pdf")
            out_pdf = os.path.join(tmpdir, "five_phones_redacted.pdf")
            _create_text_pdf(
                in_pdf,
                [
                    "Lien he 1: 0911111111",
                    "Lien he 2: 0922222222",
                    "Lien he 3: 0933333333",
                    "Lien he 4: 0944444444",
                    "Lien he 5: 0955555555",
                ],
            )
            report = rl.detect_pii_in_pdf(in_pdf, ["phone"], enable_ocr_for_scanned=False)
            phones = [f for f in report["findings"] if f["type"] == "phone"]
            self.assertEqual(len(phones), 5)

            # Xem trước không làm thay đổi tệp gốc
            with open(in_pdf, "rb") as f_orig:
                orig_bytes_before = f_orig.read()
            # Chọn che đúng 2 trong 5 vị trí (#0: 0911111111 và #3: 0944444444)
            for idx, item in enumerate(phones):
                item["selected"] = idx in (0, 3)

            preview_png = rl.render_preview_with_redaction_boxes(in_pdf, page_number=1, findings=phones)
            self.assertTrue(preview_png.startswith(b"\x89PNG"))
            with open(in_pdf, "rb") as f_after_prev:
                self.assertEqual(orig_bytes_before, f_after_prev.read())

            res = rl.redact_pdf_by_findings(in_pdf, out_pdf, phones, scrub_metadata=True)
            self.assertEqual(res["total_redacted"], 2)
            self.assertTrue(res["verification"]["verified_text_layer_clean"])
            self.assertTrue(res["verification"]["metadata_cleared"])

            # Kiểm tra tệp xuất: 2 số đã chọn KHÔNG thể đọc/tìm kiếm hay khôi phục từ content stream;
            # 3 số không chọn vẫn còn nguyên
            doc_out = fitz.open(out_pdf)
            try:
                page = doc_out[0]
                text_out = page.get_text("text")
                self.assertNotIn("0911111111", text_out)
                self.assertNotIn("0944444444", text_out)
                self.assertEqual(page.search_for("0911111111"), [])
                self.assertEqual(page.search_for("0944444444"), [])

                # Kiểm tra raw PDF stream đã giải nén
                raw_streams = b"".join(doc_out.xref_stream(xref) or b"" for xref in range(1, doc_out.xref_length()) if doc_out.xref_is_stream(xref))
                self.assertNotIn(b"0911111111", raw_streams)
                self.assertNotIn(b"0944444444", raw_streams)

                self.assertIn("0922222222", text_out)
                self.assertIn("0933333333", text_out)
                self.assertIn("0955555555", text_out)
            finally:
                doc_out.close()

            # Tệp gốc giữ nguyên 5 số
            doc_in = fitz.open(in_pdf)
            try:
                self.assertIn("0911111111", doc_in[0].get_text("text"))
            finally:
                doc_in.close()

    def test_scanned_pdf_ocr_coordinate_mapping_and_pixel_redaction(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = os.path.join(tmpdir, "scan_page.png")
            in_pdf = os.path.join(tmpdir, "scanned.pdf")
            out_pdf = os.path.join(tmpdir, "scanned_redacted.pdf")

            # Tạo ảnh trắng có vùng xanh ở tọa độ (100, 100, 320, 140) đại diện cho text scan
            img = Image.new("RGB", (600, 800), (255, 255, 255))
            draw = ImageDraw.Draw(img)
            draw.rectangle([100, 100, 320, 140], fill=(30, 80, 200))
            img.save(img_path)

            # Chèn ảnh vào PDF (không có text layer)
            doc = fitz.open()
            page = doc.new_page(width=600, height=800)
            page.insert_image(fitz.Rect(0, 0, 600, 800), filename=img_path)
            doc.save(in_pdf)
            doc.close()

            # _run_ocr_word_boxes render ở 200 DPI (tỷ lệ ~200/72 so với PDF points 600x800)
            scale = 200.0 / 72.0
            fake_ocr_dict = {
                "text": ["Phone:", "0987654321", "OK"],
                "left": [int(40 * scale), int(110 * scale), int(400 * scale)],
                "top": [int(105 * scale), int(105 * scale), int(200 * scale)],
                "width": [int(50 * scale), int(200 * scale), int(40 * scale)],
                "height": [int(25 * scale), int(25 * scale), int(25 * scale)],
                "conf": ["95", "92", "90"],
                "block_num": [1, 1, 2],
                "par_num": [1, 1, 1],
                "line_num": [1, 1, 1],
            }
            fake_pytesseract = MagicMock()
            fake_pytesseract.Output.DICT = "dict"
            fake_pytesseract.image_to_data.return_value = fake_ocr_dict

            with patch.dict("sys.modules", {"pytesseract": fake_pytesseract}):
                report = rl.detect_pii_in_pdf(in_pdf, ["phone"], enable_ocr_for_scanned=True)

            self.assertEqual(report["page_sources"]["1"], "ocr")
            self.assertEqual(len(report["findings"]), 1)
            f0 = report["findings"][0]
            self.assertEqual(f0["value"], "0987654321")
            self.assertEqual(f0["source"], "ocr")
            self.assertIsNotNone(f0["bbox"])

            res = rl.redact_pdf_by_findings(in_pdf, out_pdf, report["findings"], fill_color=(0, 0, 0))
            self.assertEqual(res["total_redacted"], 1)

            # Kiểm tra pixel ảnh bên dưới vùng che trên PDF xuất đã thực sự bị tô đen
            rendered_after = rl.render_pdf_page_to_png_bytes(out_pdf, page_number=1, zoom=1.0)
            import io
            img_after = Image.open(io.BytesIO(rendered_after)).convert("RGB")
            px = img_after.getpixel((150, 120))
            self.assertEqual(px, (0, 0, 0))


class TestEnterpriseSelectiveRedactionRBAC(unittest.TestCase):
    @patch("logic.ai_pipeline_service.fetch_document_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_my_company_group_ids", return_value=set())
    @patch("logic.company_document_service.fetch_document_permissions", return_value=[])
    def test_scan_and_redact_require_strict_permissions(self, _m1, _m2, _m3, _m4):
        comp_id = "11111111-1111-1111-1111-111111111111"
        doc = {
            "id": "22222222-2222-2222-2222-222222222222",
            "company_id": comp_id,
            "uploaded_by": "u1",
            "visibility": "company",
            "file_name": "hr.pdf",
            "storage_path": f"{comp_id}/hr.pdf",
            "status": "active",
        }
        mem_view_only = _make_membership(company_id=comp_id, perms={"doc_view": True})
        ok_scan, msg_scan, _, _ = aps.scan_enterprise_pdf_for_pii(
            comp_id, doc, mem_view_only, ["phone"], "tok", "u2", "u2@example.com"
        )
        self.assertFalse(ok_scan)
        self.assertIn("không có quyền", msg_scan.lower())

        mem_detect_only = _make_membership(company_id=comp_id, perms={"doc_pii_detect": True})
        ok_red, msg_red, _, _, _ = aps.apply_selective_redaction_for_enterprise_doc(
            comp_id, doc, mem_detect_only, [{"page": 1, "type": "phone", "value": "0912345678", "selected": True}],
            (0, 0, 0), "tok", "u2", "u2@example.com",
        )
        self.assertFalse(ok_red)
        self.assertIn("quyền", msg_red.lower())

    @patch("logic.ai_pipeline_service.record_company_audit_log")
    @patch("logic.ai_pipeline_service.requests.post")
    @patch("logic.ai_pipeline_service.upload_new_document_version")
    @patch("logic.ai_pipeline_service.update_ai_job")
    @patch("logic.ai_pipeline_service.create_ai_job", return_value=(True, "", {"id": "job-r1"}))
    @patch("logic.ai_pipeline_service.fetch_document_versions", return_value=[{"id": "ver-1", "version_number": 1}])
    @patch("logic.company_document_service.fetch_company_member_permissions", return_value=[])
    @patch("logic.company_document_service.fetch_my_company_group_ids", return_value=set())
    @patch("logic.company_document_service.fetch_document_permissions", return_value=[])
    def test_enterprise_selective_redaction_creates_new_version_and_logs_positions(
        self, _m1, _m2, _m3, _m_vers, _m_cj, _m_uj, m_up_ver, m_post, _m_audit
    ):
        comp_id = "11111111-1111-1111-1111-111111111111"
        with tempfile.TemporaryDirectory() as tmpdir:
            src_pdf = os.path.join(tmpdir, "src.pdf")
            _create_text_pdf(src_pdf, ["Ho va ten: Le Thi Hoa", "SDT: 0911111111", "SDT: 0922222222"])
            with open(src_pdf, "rb") as f_src:
                src_bytes = f_src.read()
            scan = rl.detect_pii_in_pdf(src_pdf, ["phone", "full_name"], enable_ocr_for_scanned=False)
            findings = scan["findings"]
            # Chỉ che 0911111111
            for f in findings:
                f["selected"] = (f["value"] == "0911111111")

            m_up_ver.return_value = (True, "OK", {"id": "ver-2", "version_number": 2, "storage_path": f"{comp_id}/doc/v2_hr_redacted.pdf"})
            m_post.return_value = MagicMock(status_code=201)

            mem = _make_membership(company_id=comp_id, perms={"doc_pii_redact": True})
            doc = {
                "id": "22222222-2222-2222-2222-222222222222",
                "company_id": comp_id,
                "uploaded_by": "u1",
                "visibility": "company",
                "file_name": "hr.pdf",
                "storage_path": f"{comp_id}/hr.pdf",
                "status": "active",
            }
            ok, msg, rep, out_bytes, ver_row = aps.apply_selective_redaction_for_enterprise_doc(
                comp_id, doc, mem, findings, (0, 0, 0), "tok", "u2", "u2@example.com", input_pdf_bytes=src_bytes
            )
            self.assertTrue(ok, msg)
            self.assertEqual(ver_row["version_number"], 2)
            self.assertEqual(rep["total_redacted"], 1)
            self.assertTrue(m_up_ver.call_args.kwargs["is_redacted_version"])
            self.assertEqual(m_post.call_args.kwargs["json"]["total_redacted_items"], 1)
            self.assertEqual(len(m_post.call_args.kwargs["json"]["selected_positions"]), 1)
            self.assertTrue(out_bytes.startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
