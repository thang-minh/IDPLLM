import unittest
from logic.assistant_navigation import *

class TestNavigation(unittest.TestCase):
    def setUp(self):
        self.catalog = build_catalog({"Home": {"Trang chủ": {}}, "AI": {MAIN_FEATURE: {}, "Trích xuất Bảng (PDF)": {}}, "PDF": {"Ghép PDF": {}, "Tách PDF": {}}, "Language": {"Dịch Văn bản": {}}})

    def test_all_registered(self):
        self.assertEqual(len(self.catalog), 6)
        self.assertEqual(self.catalog["Ghép PDF"]["group"], "PDF")

    def test_shortcut(self):
        self.assertEqual(navigation_reply('/open merge', self.catalog, 'Trang chủ')[1], 'Ghép PDF')
        self.assertEqual(navigation_reply('/open Ghép PDF', self.catalog, 'Trang chủ')[1], 'Ghép PDF')

    def test_vietnamese_navigation(self):
        self.assertEqual(navigation_reply('Mở trang ghép PDF', self.catalog, MAIN_FEATURE)[1], 'Ghép PDF')

    def test_faq_guidance_only(self):
        for question in ['Ghép PDF ở đâu?', 'Phân loại ở đâu?', 'Trích xuất bảng ở đâu?', 'Dịch văn bản ở đâu?']:
            reply, target = navigation_reply(question, self.catalog, 'Trang chủ')
            self.assertIsNone(target)
            self.assertIn('/open ', reply)

    def test_no_stale_document_actions_other_pages(self):
        for cmd in ['/classify', '/confirm', '/relabel Khác', '/analyze yes', '/review']:
            reply, target = navigation_reply(cmd, self.catalog, 'Ghép PDF')
            self.assertIsNone(target)
            self.assertIn('/open document', reply)
            self.assertIsNone(navigation_reply(cmd, self.catalog, MAIN_FEATURE))

    def test_invalid_route(self):
        self.assertIsNone(navigation_reply('/open absent', self.catalog, 'Trang chủ')[1])
        self.assertIsNone(navigation_reply('/open graph', self.catalog, 'Trang chủ')[1])
        self.assertIsNone(navigation_reply('đừng mở ghép pdf', self.catalog, 'Trang chủ'))

    def test_consume_once(self):
        s = {NAV_KEY: 'Ghép PDF'}
        self.assertEqual(consume_navigation(s, self.catalog), 'Ghép PDF')
        self.assertEqual(s['selected_feature_group'], 'PDF')
        self.assertEqual(s['selected_feature'], 'Ghép PDF')
        self.assertIsNone(consume_navigation(s, self.catalog))

    def test_ignore_unknown_target(self):
        s = {NAV_KEY: 'absent', 'selected_feature': 'Trang chủ'}
        self.assertIsNone(consume_navigation(s, self.catalog))
        self.assertEqual(s['selected_feature'], 'Trang chủ')

    def test_help_current_catalog_only(self):
        reply, target = navigation_reply('/tools', self.catalog, 'Trang chủ')
        self.assertIn('/open merge', reply)
        self.assertNotIn('/open graph', reply)
        self.assertIsNone(target)

if __name__ == '__main__': unittest.main()
