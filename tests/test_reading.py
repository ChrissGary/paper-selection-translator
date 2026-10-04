"""保护论文中的段落、公式以及导出内容。"""
import unittest

from src.reading import bilingual_text, filter_history, normalize_pdf_text, prepare_source


class ReadingTests(unittest.TestCase):
    def test_merge_wraps_but_keep_paragraphs(self):
        source = "The method\nimproves quality.\n\nA second\nparagraph."
        self.assertEqual(normalize_pdf_text(source),
                         "The method improves quality.\n\nA second paragraph.")

    def test_only_soft_hyphens_are_removed(self):
        self.assertEqual(normalize_pdf_text("inter\u00ad\nvention"), "intervention")
        self.assertEqual(normalize_pdf_text("long-\nterm"), "long-term")
        self.assertEqual(normalize_pdf_text("state-of-the-art"), "state-of-the-art")

    def test_math_lists_tables_and_code_keep_lines(self):
        samples = ["x = a + b\ny = 3", "- First\n- Second", "1. First\n2. Second",
                   "a\tb\nc\td", "    first\n    second",
                   "```\nfirst\nsecond\n```"]
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(normalize_pdf_text(sample), sample.strip())

    def test_crlf_and_ligatures(self):
        self.assertEqual(normalize_pdf_text("ﬁrst\r\nﬂow"), "first flow")

    def test_disabled_cleanup_preserves_original(self):
        source = "line one\nline two"
        self.assertEqual(prepare_source(source, cleanup=False, max_chars=100), source)

    def test_over_limit_is_rejected_without_silent_truncation(self):
        with self.assertRaises(ValueError):
            prepare_source("123456", cleanup=False, max_chars=5)

    def test_search_matches_all_words_and_keeps_newest_first(self):
        rows = [{"source": "Clinical study", "translation": "研究", "model": "qwen3"},
                {"source": "Other", "translation": "研究", "model": "qwen3.5"}]
        self.assertEqual(filter_history(rows, "CLINICAL 研究"), [rows[0]])
        self.assertEqual(filter_history(rows), list(reversed(rows)))

    def test_bilingual_copy_keeps_full_analysis(self):
        output = bilingual_text("An observation.", "译文：观察。\n主干：...")
        self.assertIn("An observation.", output)
        self.assertIn("主干：...", output)


if __name__ == "__main__":
    unittest.main()
