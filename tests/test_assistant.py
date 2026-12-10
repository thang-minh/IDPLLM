import unittest
from logic.assistant_logic import route, can_analyze, parse_command, valid_result


class TestAssistant(unittest.TestCase):
    def setUp(self):
        self.result = {"label": "Bien_ban_hop", "confidence": .6013, "probabilities": {
            "Bien_ban_hop": .6013, "Hoa_don_GTGT": .1156, "Hop_dong_lao_dong": .0729, "cv": .0882, "khac": .122}}
        self.state = {"msd_local_done": True, "msd_full_text": "Nội dung", "msd_phobert_result": self.result,
                      "msd_prediction_id": "p1", "msd_llm_done": False}

    def test_vietnamese(self):
        self.assertEqual(parse_command("Phân loại tài liệu này").name, "classify")
        self.assertEqual(parse_command("Sửa nhãn thành Khác").name, "relabel")

    def test_classification_requires_source(self):
        self.assertIsNone(route("/classify", {}, False)[1])
        self.assertEqual(route("/classify", {}, True)[1], {"name": "classify"})
        self.assertIsNone(route("/classify", self.state, True)[1])

    def test_no_unknown_execution(self):
        self.assertIsNone(route("/delete", self.state, True)[1])
        self.assertIsNone(route("đừng phân loại", {}, True)[1])

    def test_stage_only(self):
        self.assertIsNone(route("/relabel Khác", self.state, True)[1])
        self.assertEqual(self.state["msd_assistant_pending"]["label"], "khac")
        self.assertIsNone(self.state.get("msd_classification_review"))
        self.assertEqual(self.result["label"], "Bien_ban_hop")
        self.assertFalse(can_analyze(self.state))

    def test_confirm(self):
        route("/relabel Khác", self.state, True)
        self.assertEqual(route("/confirm", self.state, True)[1], {"name": "confirm", "label": "khac", "prediction_id": "p1"})
        self.assertEqual(route("/confirm Hóa đơn GTGT", self.state, True)[1]["label"], "Hoa_don_GTGT")

    def test_invalid_label(self):
        self.assertIsNone(route("/confirm đề thi", self.state, True)[1])

    def test_stale_staged_label(self):
        route("/relabel Khác", self.state, True)
        self.state["msd_prediction_id"] = "p2"
        self.assertEqual(route("/confirm", self.state, True)[1]["label"], "Bien_ban_hop")

    def test_gate(self):
        self.assertIsNone(route("/analyze yes", self.state, True)[1])
        self.state["msd_classification_review"] = {"prediction_id": "p1", "confirmed_label": "khac"}
        self.assertTrue(can_analyze(self.state))
        self.assertIsNone(route("/analyze", self.state, True)[1])
        self.assertEqual(route("/analyze yes", self.state, True)[1], {"name": "analyze"})
        self.state["msd_prediction_id"] = "p2"
        self.assertFalse(can_analyze(self.state))

    def test_bad_result(self):
        self.assertTrue(valid_result(self.result))
        self.result["confidence"] = float("nan")
        self.assertFalse(valid_result(self.result))
        self.assertIsNone(route("/confirm", self.state, True)[1])

    def test_uppercase_unicode_label(self):
        self.result["probabilities"]["Khác"] = self.result["probabilities"].pop("khac")
        self.assertEqual(route("/confirm khac", self.state, True)[1]["label"], "Khác")

    def test_missing_source(self):
        for command in ("/confirm", "/relabel CV", "/analyze yes"):
            self.assertIsNone(route(command, self.state, False)[1])

    def test_guidance_only(self):
        for command in ("/ocr", "/upload", "/qa", "/translate", "/help"):
            self.assertIsNone(route(command, self.state, True)[1])


if __name__ == "__main__":
    unittest.main()
