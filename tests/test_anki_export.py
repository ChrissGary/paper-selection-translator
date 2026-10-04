import csv
from pathlib import Path
import tempfile
import unittest

from src.terminology import TermStore


class AnkiExportTests(unittest.TestCase):
    def test_export_is_filtered_escaped_and_two_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TermStore(Path(directory) / "terms.sqlite3")
            store.save(dict(term="bias", meaning="偏倚\n第二行", domain="统计",
                            context='<script>alert("x")</script>\tvalue', notes=""))
            store.save(dict(term="other", meaning="其他", domain="", context="", notes=""))
            path = Path(directory) / "cards.txt"
            self.assertEqual(store.export_anki(path, "bias"), 1)
            raw = path.read_text(encoding="utf-8")
            self.assertIn("#separator:Tab", raw)
            self.assertNotIn("<script>", raw)
            self.assertIn("&lt;script&gt;", raw)
            rows = list(csv.reader(raw.splitlines()[4:], delimiter="\t"))
            self.assertEqual(len(rows), 1)
            self.assertEqual(len(rows[0]), 2)
            self.assertIn("第二行", rows[0][1])

    def test_different_domains_have_distinct_fronts(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TermStore(Path(directory) / "terms.sqlite3")
            for domain in ("临床", "算法"):
                store.save(dict(term="baseline", meaning="基线", domain=domain))
            path = Path(directory) / "cards.txt"
            store.export_anki(path)
            rows = list(csv.reader(path.read_text(encoding="utf-8").splitlines()[4:], delimiter="\t"))
            self.assertNotEqual(rows[0][0], rows[1][0])


if __name__ == "__main__":
    unittest.main()
