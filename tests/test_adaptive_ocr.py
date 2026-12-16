import unittest
from unittest.mock import patch
from PIL import Image
from logic.ocr_engine_logic import layout_text, recognize_image, preprocess, text_quality

class OCRTests(unittest.TestCase):
    def setUp(self): self.image=Image.new('RGB',(400,600),'white')
    def test_layout(self):
        regions=[{'text':'123','score':.95,'box':[100,10,150,30]}, {'text':'Số:','score':.98,'box':[10,11,50,31]}, {'text':'Ngày: 12/12','score':.9,'box':[10,45,100,65]}]
        text,conf=layout_text(regions)
        self.assertEqual(text,'Số:  123\nNgày: 12/12'); self.assertGreater(conf,.9)
    def test_empty(self): self.assertEqual(layout_text([]),('',None))
    def test_preprocess(self): self.assertGreater(preprocess(self.image).width,400)
    def test_noise(self): self.assertGreater(text_quality('Hóa đơn GTGT'),text_quality('�!|�'))
    @patch('logic.ocr_engine_logic._tesseract')
    @patch('logic.ocr_engine_logic._paddle',return_value=('Hóa đơn giá trị gia tăng số 0001',.95))
    def test_smart(self,p,t):
        self.assertEqual(recognize_image(self.image,mode='smart')['engine'],'paddleocr'); t.assert_not_called()
    @patch('logic.ocr_engine_logic._tesseract',return_value='Hóa đơn giá trị gia tăng số 0001')
    @patch('logic.ocr_engine_logic._paddle',side_effect=RuntimeError)
    def test_fallback(self,p,t):
        r=recognize_image(self.image,mode='smart'); self.assertEqual(r['engine'],'tesseract'); self.assertTrue(r['warnings'])
    @patch('logic.ocr_engine_logic._tesseract',return_value='Hóa đơn số 123')
    @patch('logic.ocr_engine_logic._paddle')
    def test_fast(self,p,t):
        self.assertEqual(recognize_image(self.image,mode='fast')['engine'],'tesseract'); p.assert_not_called()
    @patch('logic.ocr_engine_logic._tesseract',return_value='Hóa đơn giá trị gia tăng số 0001. Tổng tiền: 100000 đồng')
    @patch('logic.ocr_engine_logic._paddle',return_value=('Hóa',.55))
    def test_deep(self,p,t): self.assertEqual(recognize_image(self.image,mode='deep')['engine'],'tesseract')
    @patch('logic.ocr_engine_logic.recognize_image',return_value={'text':'Hóa đơn số 01'})
    def test_unified(self,r):
        from logic.document_extraction_logic import read_document
        from io import BytesIO
        b=BytesIO(); self.image.save(b,format='PNG')
        self.assertEqual(read_document('invoice.png',b.getvalue())['text'],'Hóa đơn số 01'); r.assert_called_once()
    @patch('logic.ocr_engine_logic.recognize_image')
    def test_native(self,r):
        from logic.document_extraction_logic import read_document
        self.assertEqual(read_document('note.txt',b'hello')['text'],'hello'); r.assert_not_called()

if __name__=='__main__': unittest.main()
