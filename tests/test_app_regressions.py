"""界面业务回归：不启动全局热键、不读取真实用户历史。"""
import unittest
import queue
from unittest.mock import Mock, patch

from src.app import SelectionTranslatorApp
from src.config import AppConfig
from src.translator import AcademicTranslator, TranslationError, TranslationResult


class CacheTests(unittest.TestCase):
    def make_app(self):
        app = SelectionTranslatorApp.__new__(SelectionTranslatorApp)
        app.config = AppConfig(target_language="ja")
        app.history = [{"source": "A sentence", "translation": "中文译文",
                        "model": "qwen3:14b", "target": "zh-CN",
                        "mode": "本地深度分析"}]
        return app

    def test_cache_never_reuses_another_target_language(self):
        self.assertIsNone(self.make_app()._cached_deep_analysis("A sentence"))

    def test_same_language_and_model_can_reuse_cache(self):
        app = self.make_app()
        app.config.target_language = "zh-CN"
        self.assertEqual(app._cached_deep_analysis("A sentence")["translation"], "中文译文")

    def test_cache_never_reuses_another_model(self):
        app = self.make_app()
        app.config.ollama_model = "qwen3.5:9b"
        self.assertIsNone(app._cached_deep_analysis("A sentence"))


class LocalAnalysisTests(unittest.TestCase):
    @patch("src.translator.requests.post")
    def test_non_object_json_is_a_recoverable_translation_error(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {"message": {"content": "[]"}}
        post.return_value = response
        with self.assertRaises(TranslationError):
            AcademicTranslator()._deep_analyze("A test sentence.", "zh-CN")

    @patch("src.translator.requests.post")
    def test_local_analysis_never_uses_system_proxy(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {"message": {"content": "{}"}}
        post.return_value = response
        with self.assertRaises(TranslationError):
            AcademicTranslator()._deep_analyze("A test sentence.", "zh-CN")
        self.assertEqual(post.call_args.kwargs.get("proxies"), {"http": "", "https": ""})

    @patch("src.translator.requests.post")
    def test_wrong_schema_fields_are_rejected(self, post):
        import json
        for field, value in (("translation", None), ("clause_layers", "not a list"),
                             ("key_terms", [123])):
            payload = {"translation": "译文", "main_clause": "主句"}
            payload[field] = value
            response = Mock(status_code=200)
            response.json.return_value = {"message": {"content": json.dumps(payload)}}
            post.return_value = response
            with self.subTest(field=field), self.assertRaises(TranslationError):
                AcademicTranslator()._deep_analyze("A sentence.", "zh-CN")


class RequestSnapshotTests(unittest.TestCase):
    @patch("src.app.save_history")
    @patch("src.app.build_translator")
    @patch("src.app.threading.Thread")
    def test_settings_changed_mid_request_do_not_relabel_result(self, thread, build, save):
        app = SelectionTranslatorApp.__new__(SelectionTranslatorApp)
        app.config = AppConfig()
        app.history = []
        app.request_id = 0
        app.events = queue.Queue()
        for name in ("root", "term_button", "source_text", "result_text", "popup_title",
                     "status_label", "_set_text", "_place_popup", "_refresh_history",
                     "_extract_current_terms"):
            setattr(app, name, Mock())
        thread.side_effect = lambda **kw: Mock(start=kw["target"])
        build.return_value.translate.return_value = TranslationResult("译文", "本地深度分析")
        app.translate_text("A scientific sentence.", (0, 0))
        # 模拟防抖计时器尚未启动线程时，用户切换模型和语言。
        app.config.target_language = "ja"
        app.config.ollama_model = "qwen3.5:9b"
        app.root.after.call_args.args[1]()
        build.assert_called_once_with("academic", "qwen3:14b", True)
        build.return_value.translate.assert_called_once_with("A scientific sentence.", "zh-CN")
        event = app.events.get_nowait()
        app._show_result(*event[2:])
        self.assertEqual(app.history[-1]["target"], "zh-CN")
        self.assertEqual(app.history[-1]["model"], "qwen3:14b")


if __name__ == "__main__":
    unittest.main()
