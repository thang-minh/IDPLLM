import unittest
from io import BytesIO
from unittest.mock import patch
from logic.batch_processing_logic import *


def predict(c=.94):
    p = {k: (1-c)/4 for k in LABELS}
    p['Bien_ban_hop'] = c
    return dict(label='Bien_ban_hop', confidence=c, probabilities=p)


def extract(name, data, lang):
    if name == 'bad.pdf':
        raise RuntimeError('invalid file')
    return 'sample document', 'native_pdf', 1, []


class BatchTest(unittest.TestCase):
    def test_duplicate_failure_and_progress(self):
        progress = []
        rows = run_batch([('a.pdf', b'a'), ('copy.pdf', b'a'), ('bad.pdf', b'b'), ('c.pdf', b'c')],
                         lambda i, n, row: progress.append(i), lambda text: predict(), extract)
        self.assertEqual([r['status'] for r in rows], ['classified', 'duplicate', 'failed', 'classified'])
        self.assertEqual(progress, [1,2,3,4])
        self.assertEqual(rows[0]['file_hash'], rows[1]['file_hash'])

    def test_review_and_original(self):
        row, = run_batch([('a.pdf', b'a')], classifier=lambda t: predict(.62), extractor=extract)
        self.assertEqual(row['status'], 'pending_review')
        self.assertTrue(confirm_label(row, 'cv', 'u1'))
        self.assertFalse(confirm_label(row, 'cv', 'u1'))
        self.assertEqual(row['predicted_label'], 'Bien_ban_hop')
        self.assertEqual(row['confirmed_label'], 'cv')
        self.assertEqual(len(row['reviews']), 1)
        self.assertTrue(row['reviews'][0]['is_corrected'])

    def test_threshold(self):
        for c, expected in [(.69,'pending_review'),(.70,'classified'),(.90,'classified')]:
            row, = run_batch([('a.pdf',b'a')], classifier=lambda t: predict(c), extractor=extract)
            self.assertEqual(row['status'], expected)

    def test_empty_page_requires_review(self):
        row, = run_batch([('a.pdf',b'a')], classifier=lambda t: predict(), extractor=lambda *a: ('text','hybrid',2,[2]))
        self.assertEqual(row['status'], 'pending_review')

    def test_empty_text_and_invalid_model(self):
        row, = run_batch([('a.pdf',b'a')], classifier=lambda t: predict(), extractor=lambda *a: ('','ocr',1,[1]))
        self.assertEqual(row['status'], 'failed')
        row, = run_batch([('a.pdf',b'a')], classifier=lambda t: {'error':'missing model'}, extractor=extract)
        self.assertEqual(row['status'], 'failed')

    def test_input_limit(self):
        with self.assertRaises(ValueError): prepare_inputs([])
        with self.assertRaises(ValueError): prepare_inputs([('a.pdf',b'a')]*21)

    def test_excel(self):
        from openpyxl import load_workbook
        row, = run_batch([('=1+1.pdf', b'a')], classifier=lambda t: predict(), extractor=extract)
        wb = load_workbook(BytesIO(export_excel([row])))
        self.assertEqual(wb.active['A2'].data_type, 's')
        self.assertEqual(wb.active['A2'].value, '=1+1.pdf')
        self.assertEqual(wb.active['D2'].value, 94)

    def test_pdf_text_all_pages(self):
        import fitz
        with fitz.open() as doc:
            for i in range(3):
                page = doc.new_page()
                page.insert_text((40,70), f'Page {i+1}. This document contains a sufficiently long native text line for extraction.')
            data = doc.tobytes()
        text, method, count, empty = extract_document('a.pdf', data)
        self.assertEqual((method,count,empty),('native_pdf',3,[]))
        self.assertIn('Page 3.',text)

    def test_encrypted_pdf(self):
        import fitz
        with fitz.open() as doc:
            doc.new_page()
            data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw='owner',user_pw='user')
        with self.assertRaisesRegex(ValueError,'mật khẩu'):
            extract_document('encrypted.pdf',data)

    def test_hybrid_pdf_mock_ocr(self):
        import fitz
        with fitz.open() as doc:
            doc.new_page().insert_text((40,70),'This is a long native text page with more than fifty characters for the test.')
            doc.new_page()
            data = doc.tobytes()
        with patch('pytesseract.image_to_string',return_value='Recognized scanned text') as ocr:
            text, method, count, empty = extract_document('a.pdf',data)
        self.assertEqual((method,count,empty),('hybrid',2,[]))
        self.assertEqual(ocr.call_count,1)
        self.assertIn('Recognized scanned text',text)

if __name__ == '__main__': unittest.main()
