import unittest
from logic.assistant_navigation import available_faqs, FAQ_ENTRIES, navigation_reply, MAIN_FEATURE
from test_navigation import app_registry
from logic.assistant_navigation import build_catalog


class TestFAQ(unittest.TestCase):
    def setUp(self):
        self.catalog = build_catalog(app_registry())

    def test_all_questions_return_guidance_only(self):
        for question, name, _ in FAQ_ENTRIES:
            for page in self.catalog:
                with self.subTest(question=question, page=page):
                    reply, target = navigation_reply(question, self.catalog, page)
                    self.assertIsNone(target)
                    self.assertTrue(reply.startswith(f'**{name}**\n'))
                    self.assertIn('/open ', reply)

    def test_only_registered_routes(self):
        subset = {'PDF Merge': self.catalog['PDF Merge']}
        self.assertEqual([q for q, _, _ in available_faqs(subset)], ['Ghép PDF ở đâu?'])

    def test_unaccented_typed_question(self):
        reply, target = navigation_reply('Sua nhan phan loai nhu the nao?', self.catalog, 'System Status')
        self.assertIsNone(target)
        self.assertTrue(reply.startswith(f'**{MAIN_FEATURE}**'))
        self.assertIn('/confirm', reply)

    def test_all_routes_represented(self):
        self.assertEqual({name for _, name, _ in available_faqs(self.catalog)}, set(self.catalog))
