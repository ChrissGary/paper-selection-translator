import unittest
from unittest.mock import patch, Mock
import requests
from src.term_extraction import validate_candidates, extract_terms


class ExtractionTests(unittest.TestCase):
    def test_grounded_terms_only_and_no_partial_word_or_duplicates(self):
        rows=validate_candidates('A confidence interval describes uncertainty, not biasing.', [
            {'term':'confidence interval','meaning':'置信区间'},
            {'term':'Confidence Interval','meaning':'重复'},
            {'term':'bias','meaning':'偏倚'},
            {'term':'ECG','meaning':'心电图'}, None])
        self.assertEqual([r['term'] for r in rows], ['confidence interval'])

    @patch('src.term_extraction.requests.post', side_effect=requests.ConnectionError())
    def test_offline_glossary_fallback(self, post):
        rows,status=extract_terms('The confidence interval is wide.', 'test')
        self.assertTrue(any(r['term']=='confidence interval' for r in rows))
        self.assertIn('术语表',status)

    @patch('src.term_extraction.requests.post')
    def test_model_candidates_and_context(self, post):
        post.return_value=Mock()
        post.return_value.json.return_value={'message':{'content':'{"terms":[{"term":"ECG","meaning":"心电图","domain":"生物医学"}]}'}}
        rows,_=extract_terms('ECG was recorded.', 'test')
        self.assertEqual(rows[0]['context'],'ECG was recorded.')
        self.assertEqual(rows[0]['meaning'],'心电图')

    def test_bad_shape_is_not_accepted(self):
        self.assertEqual(validate_candidates('Hello', {'term':'Hello'}), [])


if __name__ == '__main__': unittest.main()
