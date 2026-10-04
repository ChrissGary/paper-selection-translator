"""只用临时数据检查 Tk 布局，不注册全局监听器，不联网。"""
import argparse
import ctypes
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.app import SelectionTranslatorApp
from src.config import AppConfig


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def assert_visible_controls_fit(root):
    root.update()
    for widget in descendants(root):
        if not widget.winfo_ismapped() or widget.winfo_class() not in (
            "Button", "Checkbutton", "TButton", "TCombobox", "TEntry", "Menubutton", "TMenubutton"
        ):
            continue
        parent = widget.master
        x, y = widget.winfo_x(), widget.winfo_y()
        assert x >= 0 and y >= 0, (widget, x, y)
        assert x + widget.winfo_width() <= parent.winfo_width() + 2, str(widget)
        assert y + widget.winfo_height() <= parent.winfo_height() + 2, str(widget)
        if widget.winfo_class() in ("Button", "Checkbutton", "TButton", "Menubutton", "TMenubutton"):
            assert widget.winfo_width() >= widget.winfo_reqwidth(), str(widget)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        temp = Path(directory)
        stack.enter_context(patch("src.app.AppConfig.load", return_value=AppConfig(auto_translate=False)))
        stack.enter_context(patch("src.app.AppConfig.save"))
        stack.enter_context(patch("src.app.load_history", return_value=[]))
        stack.enter_context(patch("src.app.save_history"))
        stack.enter_context(patch("src.app.SelectionWatcher"))
        stack.enter_context(patch("src.app.SelectionTranslatorApp._start_tray"))
        stack.enter_context(patch("src.app.SelectionTranslatorApp._ensure_ollama_service"))
        stack.enter_context(patch("src.app.SelectionTranslatorApp._check_local_model_status"))
        stack.enter_context(patch("src.app.SelectionTranslatorApp._extract_current_terms"))
        stack.enter_context(patch("src.term_window.APP_DIR", temp))
        app = SelectionTranslatorApp()
        def capture(name, window):
            assert_visible_controls_fit(window)
            if args.screenshots:
                from PIL import ImageGrab
                args.screenshots.mkdir(parents=True, exist_ok=True)
                window.lift()
                window.update()
                window.after(300, window.quit)
                window.mainloop()
                hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
                ImageGrab.grab(window=hwnd).save(args.screenshots / f"{name}.png")
        try:
            app.show_settings()
            app.root.geometry("650x680+80+80")
            capture("settings-minimum", app.root)
            app.current_source = "Although the result is promising, further validation is required."
            app.current_translation = "译文：尽管结果令人期待，仍需要进一步验证。\n主干：further validation is required"
            app._set_text(app.source_text, app.current_source)
            app._set_text(app.result_text, app.current_translation)
            app.status_label.configure(text="本地深度分析 · qwen3.5:9b · 12.0 秒")
            app.term_button.configure(text="句中术语 (8)")
            app._place_popup((700, 200))
            capture("popup", app.popup)
            app.popup.withdraw()
            app.terms.show()
            app.terms.store.save(dict(term="validation", meaning="验证", domain="科研",
                                      context=app.current_source))
            app.terms.refresh()
            app.terms.window.geometry("700x480+80+80")
            capture("terms-minimum", app.terms.window)
            app.terms.window.destroy()
            app.history = [{"source": "one", "translation": "一", "target": "zh-CN"},
                           {"source": "two", "translation": "二", "target": "zh-CN"}]
            app.history_query.set("one")
            assert app.visible_history == [app.history[0]]
            app.history_list.selection_set(0)
            app._open_history_item(None)
            assert app.current_source == "one"
            print("UI smoke OK: settings, popup, terminology, filtered history")
        finally:
            app.shutdown()


if __name__ == "__main__":
    main()
