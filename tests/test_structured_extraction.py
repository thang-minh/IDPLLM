import unittest
import json
from io import BytesIO
from logic.structured_extraction_logic import (
    SCHEMAS, extract_record, effective_label, normalize, save_review, sync_records,
    export_json, export_structured_excel,
)


def row(label, text, **kw):
    r = dict(id='doc1', filename='sample.pdf', status='classified', predicted_label=label,
             confirmed_label=None, text=text, empty_pages=[])
    r.update(kw)
    return r


INVOICE = '''HÓA ĐƠN GTGT
Số hóa đơn: 000123
Ngày lập: 12/12/2026
Đơn vị bán: Công ty ABC
MST bên bán: 0123456789
Người mua: Công ty XYZ
MST bên mua: 0987654321
Cộng tiền hàng: 1.000.000
Tiền thuế GTGT: 100.000
Tổng thanh toán: 1.100.000 VND'''


class StructuredTest(unittest.TestCase):
    def test_invoice(self):
        r = extract_record(row('Hoa_don_GTGT', INVOICE))
        self.assertEqual(r['original']['so_hoa_don'], '000123')
        self.assertEqual(r['original']['ngay_lap'], '2026-12-12')
        self.assertEqual(r['original']['tong_thanh_toan'], '1100000')
        self.assertEqual(r['original']['mst_ben_ban'], '0123456789')
        self.assertTrue(r['fields']['tong_thanh_toan']['evidence'])

    def test_contract(self):
        r = extract_record(row('Hop_dong_lao_dong', 'Bên sử dụng lao động: Công ty A\nNgười lao động: Nguyễn Văn A\nThời hạn: 12 tháng\nMức lương: 12 triệu đồng/tháng'))
        self.assertEqual(r['original']['nguoi_lao_dong'], 'Nguyễn Văn A')
        self.assertEqual(r['original']['muc_luong'], '12 triệu đồng/tháng')

    def test_meeting_section(self):
        r = extract_record(row('Bien_ban_hop', 'Ngày họp: 12/12/2026\nThành phần:\n- An\n- Bình\nNội dung: Tiến độ dự án\nKết luận: Hoàn thành báo cáo'))
        self.assertEqual(r['original']['thanh_vien'], '- An\n- Bình')
        self.assertEqual(r['original']['ket_luan'], 'Hoàn thành báo cáo')

    def test_cv(self):
        r = extract_record(row('cv', 'Họ tên: Nguyễn Văn A\nEmail: a@example.com\nSĐT: 090 123 4567\nKỹ năng: Python, SQL'))
        self.assertEqual(r['original']['email'], 'a@example.com')
        self.assertEqual(r['original']['so_dien_thoai'], '0901234567')

    def test_other(self):
        r = extract_record(row('khac', 'Tiêu đề: Thông báo nội bộ\nNgày ban hành: ngày 1 tháng 12 năm 2026\nNội dung: Họp toàn công ty'))
        self.assertEqual(r['original']['ngay_ban_hanh'], '2026-12-01')
        self.assertEqual(r['original']['tieu_de'], 'Thông báo nội bộ')

    def test_pending_and_confirmed_label(self):
        r = row('Bien_ban_hop', INVOICE, status='pending_review')
        self.assertIsNone(effective_label(r))
        with self.assertRaises(ValueError): extract_record(r)
        r.update(status='reviewed', confirmed_label='Hoa_don_GTGT')
        self.assertEqual(extract_record(r)['document_type'], 'Hoa_don_GTGT')

    def test_missing_conflicting_invalid(self):
        r = extract_record(row('Hoa_don_GTGT','Số hóa đơn: 0001\nSố hóa đơn: 0002\nNgày lập: 31/02/2026\nMST: 0123456789\nTiền thuế GTGT: 10%'))
        self.assertEqual(r['fields']['so_hoa_don']['status'], 'ambiguous')
        self.assertEqual(r['fields']['ngay_lap']['status'], 'invalid')
        self.assertIsNone(r['original']['mst_ben_ban'])
        self.assertIsNone(r['original']['tien_thue_gtgt'])

    def test_amount_and_formats(self):
        self.assertEqual(normalize('0', 'amount'), '0')
        self.assertEqual(normalize('1,234,567', 'amount'), '1234567')
        for v in ['10%', '12.50', '1.000,50', '100 USD']:
            with self.assertRaises(ValueError): normalize(v,'amount')

    def test_validation_preserves_original(self):
        r = extract_record(row('Hoa_don_GTGT', INVOICE))
        values = dict(r['original'])
        values['ten_ben_ban'] = 'Công ty ABC mới'
        self.assertFalse(save_review(r, values, 'user1', approve=True))
        self.assertEqual(r['validation_status'], 'validated')
        self.assertEqual(r['original']['ten_ben_ban'], 'Công ty ABC')
        self.assertEqual(r['validated_data']['ten_ben_ban'], 'Công ty ABC mới')

    def test_invalid_approval_and_draft(self):
        r = extract_record(row('Hoa_don_GTGT', INVOICE))
        vals = dict(r['original'], tong_thanh_toan='999', so_hoa_don='')
        errors = save_review(r, vals, 'u1', approve=True)
        self.assertIn('tong_thanh_toan', errors)
        self.assertIn('so_hoa_don', errors)
        self.assertIsNone(r['validated_data'])
        save_review(r, vals, 'u1', approve=False)
        self.assertEqual(r['validation_status'], 'draft')
        self.assertEqual(r['draft_data']['tong_thanh_toan'], '999')

    def test_sync_invalidates_changed_label_and_ocr(self):
        r = row('Hoa_don_GTGT', INVOICE)
        records = {'doc1': extract_record(r)}
        r.update(status='reviewed', confirmed_label='Hoa_don_GTGT')
        sync_records(records,[r])
        self.assertTrue(records['doc1']['label_verified'])
        r.update(confirmed_label='cv')
        self.assertEqual(sync_records(records,[r]), {})
        records = {'doc1':extract_record(r)}
        r['text'] += '\nExtra'
        self.assertEqual(sync_records(records,[r]), {})

    def test_export_safe_and_grouped(self):
        from openpyxl import load_workbook
        a = extract_record(row('Hoa_don_GTGT', INVOICE, filename='=1+1.pdf'))
        b = extract_record(row('cv', 'Họ tên: =2+2',id='doc2'))
        self.assertEqual(len(json.loads(export_json([a,b]))), 2)
        wb = load_workbook(BytesIO(export_structured_excel([a,b])))
        self.assertEqual(wb.sheetnames, ['Hoa don','CV'])
        self.assertEqual(wb['Hoa don']['A2'].data_type, 's')
        self.assertEqual(wb['Hoa don']['E2'].value, '000123')
        self.assertEqual(wb['CV']['E2'].data_type, 's')
        self.assertEqual(wb['CV']['E2'].value, '=2+2')

if __name__ == '__main__': unittest.main()
