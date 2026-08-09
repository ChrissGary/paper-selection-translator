import unittest
from unittest.mock import Mock, patch

from src.translator import AcademicTranslator, GoogleTranslator, TranslationError


class GoogleTranslatorTests(unittest.TestCase):
    @patch("src.translator.requests.get")
    def test_combines_all_translation_segments(self, request_get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = [
            [["你好", "Hello", None, None], ["，世界", ", world", None, None]],
            None,
            "en",
        ]
        request_get.return_value = response

        result = GoogleTranslator().translate("Hello, world", "zh-CN")

        self.assertEqual(result.text, "你好，世界")
        self.assertEqual(result.detected_language, "en")

    @patch("src.translator.requests.get")
    def test_rejects_empty_response(self, request_get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = [[], None, "en"]
        request_get.return_value = response

        with self.assertRaises(TranslationError):
            GoogleTranslator().translate("Hello", "zh-CN")


class AcademicTranslatorTests(unittest.TestCase):
    def test_distinguishes_terms_from_sentences(self):
        self.assertTrue(AcademicTranslator._is_term("robust"))
        self.assertTrue(AcademicTranslator._is_term("residual confounding"))
        self.assertFalse(AcademicTranslator._is_term("The mechanism remains unclear."))

    def test_sentence_structure_identifies_qualification(self):
        source = "Although performance improved, whether the mechanism is causal remains unclear."
        hint = AcademicTranslator._structure_hint(source)
        self.assertIn("让步", hint)
        self.assertIn("whether", hint)

    def test_expression_hint_does_not_overstate_causality(self):
        hint = AcademicTranslator()._expression_hint("The outcome was associated with treatment.")
        self.assertIn("不自动等同于因果关系", hint)

    def test_scientific_glossary_overrides_everyday_definition(self):
        result = AcademicTranslator()._translate_term("confounding", "zh-CN")
        self.assertTrue(result.text.startswith("核心义：混杂"))
        self.assertEqual(result.detected_language, "论文术语库")

    def test_repairs_residual_confounding_term(self):
        result = AcademicTranslator()._repair_translation(
            "Residual confounding cannot be excluded.",
            "不能排除残留的混杂因素。",
            "zh-CN",
        )
        self.assertEqual(result, "不能排除残余混杂。")

    def test_only_complete_sentences_use_deep_analysis(self):
        self.assertFalse(AcademicTranslator._needs_deep_analysis("The method is robust."))
        self.assertTrue(
            AcademicTranslator._needs_deep_analysis(
                "Although the method improved accuracy, its performance under severe noise remains uncertain."
            )
        )

    @patch("src.translator.requests.post")
    def test_formats_local_model_analysis(self, request_post):
        response = Mock()
        response.status_code = 200
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "message": {
                "content": '{"translation":"尽管有所改善，机制仍不明确。",'
                '"main_clause":"主语是 mechanism，谓语是 remains。",'
                '"clause_layers":["Although 引导让步状语从句"],'
                '"logic":"让步关系，重点在主句。",'
                '"reading_order":"先读 mechanism remains unclear，再读 Although 从句。",'
                '"key_terms":["remain unclear：仍不明确"]}'
            }
        }
        request_post.return_value = response

        result = AcademicTranslator("qwen3:14b")._deep_analyze(
            "Although performance improved, the mechanism remains unclear.",
            "zh-CN",
        )

        self.assertIn("主干：主语是 mechanism", result.text)
        self.assertIn("从句层级：1.", result.text)
        self.assertEqual(result.detected_language, "本地深度分析 · qwen3:14b")


if __name__ == "__main__":
    unittest.main()
