import unittest
from io import BytesIO
from unittest.mock import patch
from logic.document_extraction_logic import read_document, extract_documents, preview_document
from logic.batch_processing_logic import run_batch, LABELS
from logic.multi_doc_qna_logic import get_text_chunks
from types import SimpleNamespace
import re

class WordTokenizer:
    def __call__(self,text,**kwargs):
        return {'offset_mapping':[(m.start(),m.end()) for m in re.finditer(r'\S+',text)]}
    def encode(self,text,**kwargs):
        return text.split()


def make_docx(image=False):
    from docx import Document
    from PIL import Image
    doc=Document(); doc.add_paragraph('Hợp đồng lao động')
    table=doc.add_table(rows=1,cols=2); table.cell(0,0).text='Mức lương'; table.cell(0,1).text='15000000'
    doc.add_paragraph('Kết thúc hợp đồng')
    if image:
        b=BytesIO(); Image.new('RGB',(100,100),'white').save(b,format='PNG'); b.seek(0); doc.add_picture(b)
    b=BytesIO(); doc.save(b); return b.getvalue()


def image_bytes(fmt='PNG',frames=1):
    from PIL import Image
    b=BytesIO(); images=[Image.new('RGB',(200,100),'white') for _ in range(frames)]
    images[0].save(b,format=fmt,save_all=frames>1,append_images=images[1:]); return b.getvalue()


def prediction(text):
    return {'label':'cv','confidence':.96,'probabilities':{k:.96 if k=='cv' else .01 for k in LABELS}}


class UnifiedTest(unittest.TestCase):
    def test_utf8_vietnamese(self):
        r=read_document('a.TXT','Họ tên Nguyễn Văn A'.encode()); self.assertIn('Nguyễn',r['text']); self.assertIsNone(r['pages'][0]['page']); self.assertEqual(r['count_kind'],'logical')
    def test_utf16_bom(self):
        self.assertEqual(read_document('a.txt','Hóa đơn'.encode('utf-16'))['text'],'Hóa đơn')
    def test_binary_txt(self):
        with self.assertRaises(ValueError): read_document('a.txt',b'abc\x00def')
    def test_word_paragraph_table_order(self):
        r=read_document('a.docx',make_docx()); self.assertEqual(r['text'],'Hợp đồng lao động\nMức lương | 15000000\nKết thúc hợp đồng'); self.assertFalse(r['warnings'])
    def test_word_embedded_image_warning(self):
        r=read_document('a.docx',make_docx(True)); self.assertTrue(r['warnings']); self.assertEqual(run_batch([('a.docx',make_docx(True))],classifier=prediction)[0]['status'],'pending_review')
    def test_invalid_word(self):
        with self.assertRaises(ValueError): read_document('a.docx',b'not a zip')
    def test_images(self):
        for ext,fmt in [('png','PNG'),('jpg','JPEG'),('jpeg','JPEG'),('webp','WEBP')]:
            with self.subTest(ext=ext):
                r=read_document('a.'+ext,image_bytes(fmt),image_ocr=lambda im:'Nội dung ảnh'); self.assertEqual(r['text'],'Nội dung ảnh'); self.assertEqual(r['page_count'],1)
    def test_wrong_image_extension(self):
        with self.assertRaises(ValueError): read_document('a.jpg',image_bytes())
    def test_tiff_all_frames(self):
        r=read_document('a.tiff',image_bytes('TIFF',4),image_ocr=lambda im:'scan text'); self.assertEqual(r['page_count'],4); self.assertEqual(len(r['pages']),4)
    def test_preview_does_not_ocr(self):
        data=image_bytes('TIFF',4)
        with patch('pytesseract.image_to_string',side_effect=AssertionError('no OCR')):
            self.assertEqual(len(preview_document('a.tif',data)),3)
    def test_mixed_rag(self):
        docs,reports=extract_documents([('a.docx',make_docx()),('b.txt',b'Employee CV')]); self.assertEqual(len(docs),2); self.assertTrue(all(r['status']=='indexed' for r in reports)); model=SimpleNamespace(tokenizer=WordTokenizer(),max_seq_length=512); chunks=get_text_chunks(docs,model); self.assertEqual({c['metadata']['location'] for c in chunks},{'Thân DOCX','Văn bản TXT'})
    def test_batch_and_extraction_contract(self):
        rows=run_batch([('a.txt',b'Employee CV'),('b.docx',make_docx())],classifier=prediction); self.assertTrue(all(r['status']=='classified' for r in rows)); self.assertTrue(all(r['text'] for r in rows)); self.assertTrue(all(r['count_kind']=='logical' for r in rows))
    def test_image_partial(self):
        with patch('pytesseract.image_to_string',side_effect=['text',RuntimeError('ocr failed')]):
            row=run_batch([('a.tiff',image_bytes('TIFF',2))],classifier=prediction)[0]
        self.assertEqual(row['status'],'pending_review'); self.assertEqual(row['empty_pages'],[2]); self.assertTrue(row['extraction_warnings'])
    def test_pdf_preview_and_read_all(self):
        import fitz
        with fitz.open() as doc:
            for i in range(5): doc.new_page().insert_text((50,70),f'Page {i+1}: This is a long native text with enough characters for extraction.')
            data=doc.tobytes()
        self.assertEqual(len(preview_document('a.pdf',data)),3); r=read_document('a.pdf',data); self.assertEqual(r['page_count'],5); self.assertIn('Page 5',r['text'])
    def test_remaining_limit(self):
        with self.assertRaises(ValueError): read_document('a.tiff',image_bytes('TIFF',2),max_pages=1)
    def test_unsupported(self):
        with self.assertRaises(ValueError): read_document('a.doc',b'abc')

if __name__=='__main__': unittest.main()
