from contextlib import closing
from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
import unittest
from PIL import Image
from logic.feedback_logic import save_feedback, validate_attachment, MAX_IMAGE_BYTES
from logic.assistant_navigation import build_catalog, navigation_reply, synchronize_navigation, NAV_KEY
from test_navigation import app_registry


def png():
    f = BytesIO()
    Image.new('RGB', (16, 16), 'white').save(f, format='PNG')
    return f.getvalue()


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'data' / 'user_feedback.db'

    def query(self, sql):
        with closing(sqlite3.connect(self.db)) as c:
            return c.execute(sql).fetchall()

    def test_store_without_images(self):
        ident = save_feedback('Góp ý', 'Nên bổ sung chức năng mới.', db_path=self.db)
        self.assertEqual(self.query('SELECT id,feedback_type,status FROM user_feedback'), [(ident, 'Góp ý', 'new')])
        self.assertEqual(self.query('SELECT count(*) FROM feedback_attachments'), [(0,)])

    def test_store_two_images(self):
        data = png()
        ident = save_feedback('Báo lỗi', 'Không thể mở trang tài liệu.', [('a.png', data), ('b.png', data)], db_path=self.db)
        self.assertEqual(self.query('SELECT feedback_id,filename,mime_type,size_bytes,image_data FROM feedback_attachments ORDER BY id'), [(ident, 'a.png','image/png',len(data),data),(ident,'b.png','image/png',len(data),data)])

    def test_reject_short_or_long(self):
        for text in ['    abc    ', 'x'*2001, ' '*30]:
            with self.assertRaises(ValueError): save_feedback('Khác', text, db_path=self.db)
        self.assertFalse(self.db.exists())

    def test_exact_limits(self):
        for text in ['a'*10, 'b'*2000]: save_feedback('Khác', text, db_path=self.db)
        self.assertEqual(self.query('SELECT length(content) FROM user_feedback ORDER BY length(content)'), [(10,), (2000,)])

    def test_reject_bad_type(self):
        with self.assertRaises(ValueError): save_feedback('invalid', 'Nội dung hợp lệ.', db_path=self.db)

    def test_reject_three_images(self):
        with self.assertRaises(ValueError): save_feedback('Báo lỗi', 'Nội dung hợp lệ.', [('a.png', png())]*3, db_path=self.db)
        self.assertFalse(self.db.exists())

    def test_reject_invalid_attachment_no_partial_record(self):
        save_feedback('Khác','Phản hồi đã được lưu.', db_path=self.db)
        with self.assertRaises(ValueError): save_feedback('Báo lỗi','Nội dung hợp lệ.', [('a.png', png()), ('fake.png', b'not an image')], db_path=self.db)
        self.assertEqual(self.query('SELECT count(*) FROM user_feedback'), [(1,)])
        self.assertEqual(self.query('SELECT count(*) FROM feedback_attachments'), [(0,)])

    def test_image_size(self):
        with self.assertRaises(ValueError): validate_attachment('x.png', b'a'*(MAX_IMAGE_BYTES+1))

    def test_filename_does_not_escape(self):
        self.assertEqual(validate_attachment('..\\..\\a.png', png())[0], 'a.png')

    def test_content_with_sql_syntax_stored_as_text(self):
        content = "'); DROP TABLE user_feedback; --"
        save_feedback('Khác', content, db_path=self.db)
        self.assertEqual(self.query('SELECT content FROM user_feedback'), [(content,)])

    def test_feedback_shortcut(self):
        catalog = build_catalog(app_registry())
        reply, target = navigation_reply('/open feedback', catalog, 'System Status')
        self.assertEqual(target, 'Feedback')
        state = {NAV_KEY:target}
        self.assertEqual(synchronize_navigation(state, catalog), 'Feedback')
        self.assertEqual(state['selected_nav_group'], 'SYSTEM')
        self.assertEqual(state['feature_nav_radio'], 'Feedback')

    def test_feedback_faq(self):
        catalog = build_catalog(app_registry())
        reply, target = navigation_reply('Gửi phản hồi hoặc báo lỗi ở đâu?', catalog, 'PDF Merge')
        self.assertIsNone(target)
        self.assertIn('/open feedback', reply)

if __name__ == '__main__': unittest.main()
