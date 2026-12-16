# tests/test_landing_and_routing.py
"""
Kiểm thử Landing Page, ưu tiên Google OAuth PKCE callback,
bảo toàn deep-link, chống Open Redirect và bảo toàn 22 route trong app.py.
"""

import ast
import inspect
from pathlib import Path
import sys
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from logic.security_service import resolve_unauth_routing, sanitize_internal_route_path
from ui_modules import auth_ui, landing_ui


EXPECTED_FEATURE_SLUGS = {
    "feedback",
    "company-documents",
    "company-admin",
    "pdf-analysis",
    "form-extraction",
    "document-storage",
    "document-qa",
    "knowledge-graph",
    "ai-redaction",
    "table-extractor",
    "document-comparison",
    "document-converter",
    "sentiment-analysis",
    "document-translator",
    "pdf-editor",
    "pdf-signer",
    "pdf-merge",
    "pdf-split",
    "pdf-watermark",
    "pdf-protect",
    "pdf-unlock",
}


class TestOpenRedirectDefense(unittest.TestCase):
    def test_accepts_known_internal_slugs(self):
        self.assertEqual(
            sanitize_internal_route_path("pdf-analysis", EXPECTED_FEATURE_SLUGS),
            "pdf-analysis",
        )
        self.assertEqual(
            sanitize_internal_route_path("/company-documents/", EXPECTED_FEATURE_SLUGS),
            "company-documents",
        )

    def test_rejects_external_urls_and_traversal(self):
        malicious_targets = [
            "https://evil.com/phish",
            "http://evil.com",
            "//evil.com/login",
            "/\\evil.com",
            "javascript:alert(1)",
            "data:text/html,hi",
            "../admin",
            "pdf-analysis?next=https://evil.com",
            "pdf-analysis#hash",
            "user@evil.com",
            "pdf-analysis\nSet-Cookie: a=b",
            "unknown-slug",
            "",
            None,
        ]
        for target in malicious_targets:
            with self.subTest(target=target):
                self.assertIsNone(
                    sanitize_internal_route_path(target, EXPECTED_FEATURE_SLUGS)
                )


class TestUnauthenticatedRoutingPriority(unittest.TestCase):
    def test_oauth_pkce_callback_overrides_landing_page_at_root(self):
        res = resolve_unauth_routing(
            active_url_path="",
            query_params={"code": "pkce-auth-code-123"},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res["view"], "auth")
        self.assertTrue(res["is_oauth_callback"])
        self.assertEqual(res["default_tab"], "login")

    def test_oauth_error_also_routes_to_auth(self):
        res = resolve_unauth_routing(
            active_url_path="",
            query_params={"error": "access_denied", "error_description": "User cancelled"},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res["view"], "auth")
        self.assertTrue(res["is_oauth_callback"])

    def test_root_without_oauth_shows_landing_page(self):
        res = resolve_unauth_routing(
            active_url_path="",
            query_params={},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res["view"], "landing")
        self.assertFalse(res["is_oauth_callback"])
        self.assertIsNone(res["next_path"])

    def test_auth_subroutes_select_matching_tabs(self):
        for slug, expected_tab in [
            ("login", "login"),
            ("register", "register"),
            ("forgot-password", "forgot"),
            ("app", "login"),
        ]:
            with self.subTest(slug=slug):
                res = resolve_unauth_routing(
                    active_url_path=slug,
                    query_params={},
                    allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
                )
                self.assertEqual(res["view"], "auth")
                self.assertEqual(res["default_tab"], expected_tab)
                self.assertTrue(res["show_back_to_landing"])

    def test_deep_link_destination_is_preserved_and_validated(self):
        res = resolve_unauth_routing(
            active_url_path="pdf-analysis",
            query_params={},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res["view"], "auth")
        self.assertEqual(res["next_path"], "pdf-analysis")
        self.assertTrue(res["show_back_to_landing"])

        res_next = resolve_unauth_routing(
            active_url_path="login",
            query_params={"next": "company-documents"},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res_next["view"], "auth")
        self.assertEqual(res_next["next_path"], "company-documents")

        res_evil = resolve_unauth_routing(
            active_url_path="login",
            query_params={"next": "https://evil.com"},
            allowed_feature_paths=EXPECTED_FEATURE_SLUGS,
        )
        self.assertEqual(res_evil["view"], "auth")
        self.assertIsNone(res_evil["next_path"])


class TestAppRoutingAndAuthCompatibility(unittest.TestCase):
    def test_render_auth_page_signature_backwards_compatible(self):
        sig = inspect.signature(auth_ui.render_auth_page)
        self.assertIn("require_admin", sig.parameters)
        self.assertIn("redirect_to", sig.parameters)
        self.assertIn("default_tab", sig.parameters)
        self.assertIn("show_back_to_landing", sig.parameters)
        self.assertEqual(sig.parameters["default_tab"].default, "login")
        self.assertEqual(sig.parameters["show_back_to_landing"].default, False)

    def test_app_py_preserves_all_22_routes_and_gate_order(self):
        app_src = (ROOT_DIR / "app.py").read_text(encoding="utf-8")
        tree = ast.parse(app_src)

        nav_groups_node = None
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "NAVIGATION_GROUPS":
                        nav_groups_node = node.value
                        break

        self.assertIsNotNone(nav_groups_node, "NAVIGATION_GROUPS must exist in app.py")
        route_count = 0
        found_slugs = set()
        for grp_val in nav_groups_node.values:
            route_count += len(grp_val.keys)
            for feat_dict in grp_val.values:
                for k_node, v_node in zip(feat_dict.keys, feat_dict.values):
                    if isinstance(k_node, ast.Constant) and k_node.value == "url_path":
                        found_slugs.add(v_node.value)

        self.assertEqual(route_count, 22, "Phải giữ nguyên toàn bộ 22 route (18 tool + 4 hệ thống/doanh nghiệp)")
        self.assertIn("home", found_slugs)
        for slug in EXPECTED_FEATURE_SLUGS:
            self.assertIn(slug, found_slugs)

        # Kiểm tra thứ tự ưu tiên: restore_session_from_cookie -> resolve_unauth_routing -> render_landing_page
        pos_restore = app_src.index("restore_session_from_cookie(require_admin=False)")
        pos_resolve = app_src.index("resolve_unauth_routing(")
        pos_landing = app_src.index("render_landing_page()")
        self.assertLess(pos_restore, pos_resolve)
        self.assertLess(pos_resolve, pos_landing)

    def test_landing_module_contains_required_sections_and_honest_badges(self):
        src = inspect.getsource(landing_ui)
        self.assertIn("Intelligent Document Management Powered by AI", src)
        self.assertIn('href="/login"', src)
        self.assertIn('href="/register"', src)
        self.assertIn('href="/forgot-password"', src)
        self.assertIn("Cần nạp model", src)
        self.assertIn("Cần API Key LLM", src)
        self.assertIn("Đã triển khai", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
