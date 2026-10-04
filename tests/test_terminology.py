import csv
import tempfile
import unittest
from pathlib import Path

from src.terminology import TermStore, term_draft


class TermTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.store = TermStore(self.path/'terms.sqlite3')

    def test_persist_edit_search_and_domain_separation(self):
        i = self.store.save(dict(term='Artifact', meaning='伪迹', domain='信号处理', context='Motion artifact', notes='运动干扰'))
        self.assertEqual(TermStore(self.path/'terms.sqlite3').get(i)['meaning'], '伪迹')
        self.assertEqual(len(self.store.search('ARTIFACT 信号')), 1)
        self.store.save(dict(term='Artifact', meaning='人工产物', domain='其他'))
        self.store.save(dict(term='Artifact', meaning='运动伪迹', domain='信号处理'), i)
        self.assertEqual(len(self.store.search()), 2)
        self.assertEqual(self.store.get(i)['meaning'], '运动伪迹')

    def test_duplicate_does_not_overwrite(self):
        i = self.store.save(dict(term='Confidence interval', meaning='置信区间', domain='统计'))
        with self.assertRaises(ValueError):
            self.store.save(dict(term=' confidence  INTERVAL ', meaning='错误释义', domain='统计'))
        self.assertEqual(self.store.get(i)['meaning'], '置信区间')

    def test_required_fields_and_long_term(self):
        for data in [dict(term='x'), dict(meaning='x'), dict(term='x'*201, meaning='y')]:
            with self.assertRaises(ValueError):
                self.store.save(data)

    def test_export_filtered_utf8_and_formula_safe(self):
        self.store.save(dict(term='=1+1', meaning='测试', domain='统计', notes='一行\n二行'))
        self.store.save(dict(term='else', meaning='其他'))
        out = self.path/'terms.csv'
        self.assertEqual(self.store.export(out, '统计'), 1)
        self.assertTrue(out.read_bytes().startswith(b'\xef\xbb\xbf'))
        with out.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[1][0], "'=1+1")
        self.assertEqual(rows[1][4], '一行\n二行')

    def test_draft_does_not_treat_long_sentence_as_term(self):
        draft = term_draft('word '*30, '译文：示例\n结构提示：提示')
        self.assertEqual(draft['term'], '')
        self.assertEqual(draft['meaning'], '示例')
        self.assertIn('结构提示', draft['notes'])


if __name__ == '__main__':
    unittest.main()
