import unittest
from unittest.mock import Mock, patch

import requests
from src.translator import (
    AcademicTranslator, GoogleTranslator, OnlineTranslator,
    OllamaTranslator, TranslationError, TranslationResult,
)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        GoogleTranslator._retry_at = 0
        OnlineTranslator._cache.clear()

    def tearDown(self):
        GoogleTranslator._retry_at = 0
        OnlineTranslator._cache.clear()

    @patch('src.translator.requests.get')
    def test_429_has_actionable_message_and_prevents_repeat_requests(self, get):
        get.return_value = Mock(status_code=429, headers={'Retry-After': '180'})
        for _ in range(2):
            with self.assertRaises(TranslationError):
                GoogleTranslator().translate('hello', 'zh-CN')
        get.assert_called_once()

    @patch.object(OllamaTranslator, 'translate', return_value=TranslationResult('你好'))
    @patch.object(GoogleTranslator, 'translate', side_effect=TranslationError('HTTP 429'))
    def test_local_backup_and_cache_are_scoped_by_language_and_model(self, google, local):
        result = OnlineTranslator('a').translate('hello', 'zh-CN')
        self.assertEqual(result.detected_language, '本地备用翻译')
        self.assertEqual(OnlineTranslator('a').translate('hello', 'zh-CN'), result)
        self.assertEqual(local.call_count, 1)
        OnlineTranslator('a').translate('hello', 'ja')
        OnlineTranslator('b').translate('hello', 'zh-CN')
        self.assertEqual(local.call_count, 3)

    @patch.object(OllamaTranslator, 'translate', side_effect=TranslationError('Ollama 未运行'))
    @patch.object(GoogleTranslator, 'translate', side_effect=TranslationError('HTTP 429'))
    def test_failed_backup_preserves_both_errors_and_is_not_cached(self, google, local):
        for _ in range(2):
            with self.assertRaisesRegex(TranslationError, 'HTTP 429.*\n.*Ollama 未运行'):
                OnlineTranslator().translate('hello', 'zh-CN')
        self.assertEqual(local.call_count, 2)

    @patch('src.translator.requests.post', side_effect=requests.ConnectTimeout())
    def test_local_connection_timeout_is_reported_as_timeout(self, post):
        with self.assertRaisesRegex(TranslationError, '超时'):
            OllamaTranslator('test').translate('hello', 'zh-CN')

    @patch.object(AcademicTranslator, '_dictionary_entry')
    @patch.object(OnlineTranslator, 'translate', return_value=TranslationResult('你好', '本地备用翻译'))
    def test_term_fallback_skips_optional_network_and_labels_provider(self, translate, dictionary):
        result = AcademicTranslator().translate('hello', 'zh-CN')
        self.assertIn('本地备用', result.detected_language)
        dictionary.assert_not_called()

    @patch('src.translator.requests.get', side_effect=requests.exceptions.ProxyError())
    def test_proxy_error_does_not_expose_selected_text(self, get):
        with self.assertRaisesRegex(TranslationError, '系统代理'):
            GoogleTranslator().translate('private source', 'zh-CN')


if __name__ == '__main__':
    unittest.main()
