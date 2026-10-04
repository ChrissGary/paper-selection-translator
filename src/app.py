from __future__ import annotations

import os
import sys
import queue
import subprocess
import threading
import time
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

import pystray
import requests
from PIL import Image, ImageDraw, ImageTk

from .clipboard_win import set_text
from .config import CONFIG_PATH, AppConfig, LANGUAGES, load_history, save_history
from .ollama_runtime import find_ollama_executable, ollama_models_directory
from .selection import SelectionWatcher
from .translator import TranslationError, build_translator
from .term_window import TermWindow
from .term_extraction import extract_terms
from .reading import bilingual_text, filter_history, prepare_source
from .windowing import cursor_position, enable_per_monitor_dpi_awareness, monitor_work_area


BG = "#f2f5f3"
PANEL = "#ffffff"
FIELD = "#f7f9f8"
TEXT = "#18211f"
MUTED = "#687570"
ACCENT = "#0f6b57"
ACCENT_HOVER = "#0a5546"
ACCENT_SOFT = "#e7f1ed"
BORDER = "#d9e1dd"
INFO = "#38658f"
ERROR = "#b5473f"
OLLAMA_API = "http://127.0.0.1:11434/api/tags"
OLLAMA_MODELS_DIR = ollama_models_directory()


class SelectionTranslatorApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("划词翻译")
        self.root.geometry("700x700")
        self.root.minsize(650, 680)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_settings)

        self.first_run = not CONFIG_PATH.exists()
        self.config = AppConfig.load()
        if self.config.academic_mode_version < 1:
            self.config.engine = "academic"
            self.config.academic_mode_version = 1
            self.config.save()
        if self.config.popup_pinned:
            self.config.popup_pinned = False
            self.config.save()
        self.history = load_history()
        self.events: queue.Queue[tuple] = queue.Queue()
        self.request_id = 0
        self.current_source = ""
        self.current_translation = ""
        self.active_config = replace(self.config)
        self.term_candidates = []
        self.term_status = '划词翻译后自动识别句中术语'
        self._drag_origin: tuple[int, int] | None = None
        self._tray: pystray.Icon | None = None
        self._ollama_process: subprocess.Popen | None = None
        self.terms = TermWindow(self)

        self._configure_styles()
        self._build_popup()
        self._build_settings()
        self.watcher = SelectionWatcher(
            on_selection=lambda text, pos: self.events.put(("selection", text, pos)),
            should_auto_capture=lambda: self.config.auto_translate and not self.terms.busy(),
            preserve_clipboard=lambda: self.config.preserve_clipboard,
        )
        self.watcher.start()
        self._start_tray()
        self.root.after(40, self._process_events)
        self.root.after(180, self._ensure_ollama_service)
        if self.first_run:
            self.root.after(250, self.show_settings)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Microsoft YaHei UI", 10))
        style.configure("Page.TFrame", background=PANEL)
        style.configure("Page.TLabel", background=PANEL, foreground=TEXT)
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 20, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT, font=("Microsoft YaHei UI", 10))
        style.map("TCheckbutton", background=[("active", PANEL)])
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure(
            "TNotebook.Tab",
            background=BG,
            foreground=MUTED,
            borderwidth=0,
            font=("Microsoft YaHei UI", 10),
            padding=(20, 10),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", PANEL), ("active", ACCENT_SOFT)],
            foreground=[("selected", ACCENT), ("active", TEXT)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=FIELD,
            background=PANEL,
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=7,
            arrowsize=14,
        )
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)])
        style.configure(
            "TEntry",
            fieldbackground=FIELD,
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=8,
        )
        style.configure("Vertical.TScrollbar", background="#c8d1cd", troughcolor=PANEL, borderwidth=0)

    def _build_popup(self) -> None:
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=BORDER)
        popup.geometry("560x440")
        self.popup = popup

        shell = tk.Frame(popup, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        shell.pack(fill="both", expand=True)

        header = tk.Frame(shell, bg="#123f37", height=44)
        header.pack(fill="x")
        header.pack_propagate(False)
        header.bind("<ButtonPress-1>", self._begin_drag)
        header.bind("<B1-Motion>", self._drag_popup)

        self.popup_title = tk.Label(
            header,
            text="划词翻译",
            bg="#123f37",
            fg="#ffffff",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.popup_title.pack(side="left", padx=16)
        self.popup_title.bind("<ButtonPress-1>", self._begin_drag)
        self.popup_title.bind("<B1-Motion>", self._drag_popup)

        close_button = tk.Button(
            header,
            text="×",
            command=popup.withdraw,
            relief="flat",
            borderwidth=0,
            bg="#123f37",
            activebackground="#0d322c",
            fg="#dbe9e4",
            activeforeground="#ffffff",
            font=("Segoe UI", 15),
            width=3,
        )
        close_button.pack(side="right", fill="y")

        content = tk.Frame(shell, bg=PANEL)
        content.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        tk.Label(
            content,
            text="原文",
            bg=PANEL,
            fg=MUTED,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(anchor="w", pady=(0, 5))
        source_block = tk.Frame(content, bg=FIELD, highlightthickness=1, highlightbackground=BORDER)
        source_block.pack(fill="x")
        self.source_text = self._make_text(source_block, height=3, color=MUTED, background=FIELD)
        self.source_text.pack(fill="x", padx=9, pady=7)
        tk.Label(
            content,
            text="译文与解析",
            bg=PANEL,
            fg=ACCENT,
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(anchor="w", pady=(11, 4))
        result_frame = tk.Frame(content, bg=PANEL)
        result_frame.pack(fill="both", expand=True, pady=(0, 3))
        self.result_text = self._make_text(result_frame, height=11, color=TEXT)
        result_scroll = ttk.Scrollbar(result_frame, orient="vertical", command=self.result_text.yview)
        self.result_text.configure(yscrollcommand=result_scroll.set)
        self.result_text.pack(side="left", fill="both", expand=True)
        result_scroll.pack(side="right", fill="y")

        footer = tk.Frame(shell, bg=PANEL, height=39)
        footer.pack(side="bottom", fill="x", padx=13, pady=(2, 10), before=content)
        self.status_label = tk.Label(
            footer,
            text="",
            bg=PANEL,
            fg=MUTED,
            anchor="w",
            font=("Microsoft YaHei UI", 8),
        )
        self.status_label.pack(side="left", fill="x", expand=True, padx=3)
        self._popup_button(footer, "设置", self.show_settings).pack(side="right", padx=(6, 0))
        self._popup_button(footer, "收藏术语", self.terms.collect).pack(side="right", padx=6)
        self.term_button = self._popup_button(footer, "句中术语", self.terms.show_candidates)
        self.term_button.pack(side="right", padx=3)
        copy_button = tk.Menubutton(
            footer, text="复制", bg=ACCENT, fg="#ffffff",
            activebackground=ACCENT_HOVER, activeforeground="#ffffff",
            font=("Microsoft YaHei UI", 8), padx=13, pady=5, relief="flat",
        )
        copy_menu = tk.Menu(copy_button, tearoff=False)
        copy_menu.add_command(label="译文与解析", command=self.copy_translation)
        copy_menu.add_command(label="原文 + 译文与解析", command=self.copy_bilingual)
        copy_button.configure(menu=copy_menu)
        copy_button.pack(side="right")

    def _make_text(
        self,
        parent: tk.Widget,
        height: int,
        color: str,
        background: str = PANEL,
    ) -> tk.Text:
        widget = tk.Text(
            parent,
            height=height,
            wrap="word",
            relief="flat",
            borderwidth=0,
            bg=background,
            fg=color,
            selectbackground="#beded2",
            font=("Microsoft YaHei UI", 10),
            padx=2,
            pady=2,
            cursor="arrow",
            spacing1=2,
            spacing3=3,
        )
        widget.configure(state="disabled")
        return widget

    def _popup_button(self, parent: tk.Widget, text: str, command, primary: bool = False) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            relief="flat",
            borderwidth=0,
            bg=ACCENT if primary else FIELD,
            activebackground=ACCENT_HOVER if primary else ACCENT_SOFT,
            fg="#ffffff" if primary else TEXT,
            activeforeground="#ffffff" if primary else TEXT,
            font=("Microsoft YaHei UI", 8),
            padx=13,
            pady=5,
            cursor="hand2",
        )

    def _build_settings(self) -> None:
        container = ttk.Frame(self.root, padding=(28, 24, 28, 26))
        container.pack(fill="both", expand=True)
        title_row = tk.Frame(container, bg=BG)
        title_row.pack(fill="x", pady=(0, 20))
        tk.Frame(title_row, bg=ACCENT, width=4, height=36).pack(side="left", padx=(0, 12))
        ttk.Label(title_row, text="论文划词翻译", style="Title.TLabel").pack(side="left")
        self._settings_button(title_row, "专业术语库", self.terms.show).pack(side="right")

        notebook = ttk.Notebook(container)
        notebook.pack(fill="both", expand=True)
        settings_tab = tk.Frame(notebook, bg=PANEL, padx=24, pady=20)
        history_tab = tk.Frame(notebook, bg=PANEL, padx=18, pady=16)
        notebook.add(settings_tab, text="设置")
        notebook.add(history_tab, text="历史")

        self._section_label(settings_tab, "语言与引擎").pack(anchor="w", pady=(0, 10))
        target_row = tk.Frame(settings_tab, bg=PANEL)
        target_row.pack(fill="x", pady=5)
        tk.Label(
            target_row,
            text="翻译为",
            width=11,
            anchor="w",
            bg=PANEL,
            fg=TEXT,
            font=("Microsoft YaHei UI", 10),
        ).pack(side="left")
        self.target_var = tk.StringVar(value=self._language_name(self.config.target_language))
        target_box = ttk.Combobox(
            target_row,
            textvariable=self.target_var,
            values=list(LANGUAGES.keys()),
            state="readonly",
            width=24,
        )
        target_box.pack(side="left", fill="x", expand=True)

        engine_row = tk.Frame(settings_tab, bg=PANEL)
        engine_row.pack(fill="x", pady=5)
        tk.Label(
            engine_row,
            text="翻译引擎",
            width=11,
            anchor="w",
            bg=PANEL,
            fg=TEXT,
            font=("Microsoft YaHei UI", 10),
        ).pack(side="left")
        engine_names = {
            "academic": "论文精读（推荐）",
            "google": "快速翻译",
            "ollama": "Ollama 本地模型",
        }
        self.engine_var = tk.StringVar(
            value=engine_names.get(self.config.engine, "论文精读（推荐）")
        )
        engine_box = ttk.Combobox(
            engine_row,
            textvariable=self.engine_var,
            values=["论文精读（推荐）", "快速翻译", "Ollama 本地模型"],
            state="readonly",
            width=24,
        )
        engine_box.pack(side="left", fill="x", expand=True)
        engine_box.bind("<<ComboboxSelected>>", self._on_engine_changed)

        model_row = tk.Frame(settings_tab, bg=PANEL)
        model_row.pack(fill="x", pady=5)
        tk.Label(
            model_row,
            text="本地模型",
            width=11,
            anchor="w",
            bg=PANEL,
            fg=TEXT,
            font=("Microsoft YaHei UI", 10),
        ).pack(side="left")
        self.model_var = tk.StringVar(value=self.config.ollama_model)
        self.model_entry = ttk.Combobox(model_row, textvariable=self.model_var,
                                        values=[self.config.ollama_model])
        self.model_entry.pack(side="left", fill="x", expand=True)
        self.model_entry.bind("<FocusOut>", lambda _event: self._check_local_model_status())
        self.model_entry.bind("<<ComboboxSelected>>", lambda _event: self._check_local_model_status())

        model_status = tk.Frame(settings_tab, bg=FIELD, height=36, highlightthickness=1, highlightbackground=BORDER)
        model_status.pack(fill="x", pady=(9, 17))
        model_status.pack_propagate(False)
        self.model_status_bar = tk.Frame(model_status, bg=INFO, width=4)
        self.model_status_bar.pack(side="left", fill="y")
        self.model_status_label = tk.Label(
            model_status,
            text="正在检查本地模型...",
            bg=FIELD,
            fg=MUTED,
            anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.model_status_label.pack(side="left", fill="both", expand=True, padx=11)
        self._settings_button(model_status, "刷新", self._check_local_model_status, compact=True).pack(
            side="right", padx=6, pady=5
        )

        tk.Frame(settings_tab, bg=BORDER, height=1).pack(fill="x", pady=(0, 16))
        self._section_label(settings_tab, "阅读偏好").pack(anchor="w", pady=(0, 7))

        self.auto_var = tk.BooleanVar(value=self.config.auto_translate)
        self._checkbox(
            settings_tab,
            "鼠标划词后自动翻译",
            self.auto_var,
        ).pack(anchor="w", pady=6)
        self.clipboard_var = tk.BooleanVar(value=self.config.preserve_clipboard)
        self._checkbox(
            settings_tab,
            "翻译后恢复原来的文本剪贴板",
            self.clipboard_var,
        ).pack(anchor="w", pady=6)
        self.deep_analysis_var = tk.BooleanVar(value=self.config.deep_analysis)
        self._checkbox(
            settings_tab,
            "长难句启用本地深度分析（单词仍即时翻译）",
            self.deep_analysis_var,
        ).pack(anchor="w", pady=6)
        self.pdf_cleanup_var = tk.BooleanVar(value=self.config.pdf_cleanup)
        self._checkbox(settings_tab, "整理 PDF 段内断行", self.pdf_cleanup_var).pack(anchor="w", pady=6)

        action_row = tk.Frame(settings_tab, bg=PANEL)
        action_row.pack(fill="x", side="bottom", pady=(18, 0))
        self._settings_button(action_row, "测试翻译", self.test_translation).pack(side="left")
        self._settings_button(action_row, "保存设置", self.save_settings, primary=True).pack(side="right")

        history_toolbar = tk.Frame(history_tab, bg=PANEL)
        history_toolbar.pack(fill="x", pady=(0, 8))
        tk.Label(
            history_toolbar,
            text="最近 100 条",
            bg=PANEL,
            fg=MUTED,
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left")
        self._settings_button(history_toolbar, "清空", self.clear_history, compact=True).pack(side="right")
        history_search = tk.Frame(history_tab, bg=PANEL)
        history_search.pack(fill="x", pady=(0, 10))
        tk.Label(history_search, text="搜索", bg=PANEL, fg=MUTED).pack(side="left", padx=(0, 8))
        self.history_query = tk.StringVar()
        ttk.Entry(history_search, textvariable=self.history_query).pack(side="left", fill="x", expand=True)
        self.history_query.trace_add("write", lambda *_: self._refresh_history())
        history_body = tk.Frame(history_tab, bg=PANEL)
        history_body.pack(fill="both", expand=True)
        self.history_list = tk.Listbox(
            history_body,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            bg=PANEL,
            fg=TEXT,
            selectbackground="#beded2",
            selectforeground=TEXT,
            activestyle="none",
            font=("Microsoft YaHei UI", 9),
        )
        history_scroll = ttk.Scrollbar(history_body, orient="vertical", command=self.history_list.yview)
        self.history_list.configure(yscrollcommand=history_scroll.set)
        self.history_list.pack(side="left", fill="both", expand=True)
        history_scroll.pack(side="right", fill="y")
        self.history_list.bind("<Double-Button-1>", self._open_history_item)
        self._refresh_history()
        self._sync_model_state()
        self._check_local_model_status()

    def _section_label(self, parent: tk.Widget, text: str) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg=PANEL,
            fg=ACCENT,
            font=("Microsoft YaHei UI", 9, "bold"),
        )

    def _settings_button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        primary: bool = False,
        compact: bool = False,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            relief="flat",
            borderwidth=0,
            bg=ACCENT if primary else "#e9eeeb",
            activebackground=ACCENT_HOVER if primary else "#dce5e1",
            fg="#ffffff" if primary else TEXT,
            activeforeground="#ffffff" if primary else TEXT,
            font=("Microsoft YaHei UI", 8 if compact else 9, "bold" if primary else "normal"),
            padx=10 if compact else 18,
            pady=3 if compact else 8,
            cursor="hand2",
        )

    def _checkbox(self, parent: tk.Widget, text: str, variable: tk.BooleanVar) -> tk.Checkbutton:
        if not hasattr(self, "_checkbox_off"):
            size = 18
            off = Image.new("RGBA", (size, size), PANEL)
            off_draw = ImageDraw.Draw(off)
            off_draw.rounded_rectangle((1, 1, size - 2, size - 2), radius=3, fill=PANEL, outline=BORDER, width=2)
            on = Image.new("RGBA", (size, size), PANEL)
            on_draw = ImageDraw.Draw(on)
            on_draw.rounded_rectangle((1, 1, size - 2, size - 2), radius=3, fill=ACCENT, outline=ACCENT, width=2)
            on_draw.line((4, 9, 8, 13, 14, 5), fill="#ffffff", width=2, joint="curve")
            self._checkbox_off = ImageTk.PhotoImage(off)
            self._checkbox_on = ImageTk.PhotoImage(on)
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            image=self._checkbox_off,
            selectimage=self._checkbox_on,
            compound="left",
            indicatoron=False,
            relief="flat",
            offrelief="flat",
            overrelief="flat",
            borderwidth=0,
            highlightthickness=0,
            bg=PANEL,
            activebackground=PANEL,
            selectcolor=PANEL,
            fg=TEXT,
            activeforeground=TEXT,
            font=("Microsoft YaHei UI", 10),
            anchor="w",
            padx=0,
            cursor="hand2",
        )

    def _sync_model_state(self) -> None:
        # 快速翻译也用本地模型作故障备用，不能禁用它的配置。
        self.model_entry.configure(state="normal")

    def _on_engine_changed(self, _event=None) -> None:
        self._sync_model_state()
        self._check_local_model_status()

    def _check_local_model_status(self) -> None:
        if not hasattr(self, "model_status_label"):
            return
        model = self.model_var.get().strip() or "qwen3:14b"
        self.model_status_bar.configure(bg=INFO)
        self.model_status_label.configure(text="正在检查本地模型...", fg=MUTED)

        def run() -> None:
            try:
                response = requests.get(OLLAMA_API, timeout=(1.5, 2.5),
                                        proxies={"http": "", "https": ""})
                response.raise_for_status()
                names = {
                    str(value)
                    for item in response.json().get("models", [])
                    for value in (item.get("name", ""), item.get("model", ""))
                    if value
                }
                self.events.put(("model_names", sorted(names)))
                if model.lower() in {name.lower() for name in names}:
                    status = (f"本地模型已就绪 · {model}", ACCENT)
                else:
                    status = (f"Ollama 已运行 · {model} 尚未就绪", INFO)
            except (requests.RequestException, ValueError, TypeError, AttributeError):
                status = ("本地模型服务尚未就绪", MUTED)
            self.events.put(("model_status", model, *status))

        threading.Thread(target=run, daemon=True).start()

    def _ensure_ollama_service(self) -> None:
        def run() -> None:
            try:
                requests.get(OLLAMA_API, timeout=(0.8, 1.2), proxies={"http": "", "https": ""}).raise_for_status()
                self.events.put(("ollama_ready",))
                return
            except requests.RequestException:
                pass

            executable = find_ollama_executable()
            if not executable:
                self.events.put(("ollama_start_error", "未找到 Ollama，可继续使用基础翻译"))
                return

            environment = os.environ.copy()
            environment["OLLAMA_MODELS"] = str(OLLAMA_MODELS_DIR)
            OLLAMA_MODELS_DIR.mkdir(parents=True, exist_ok=True)
            try:
                self._ollama_process = subprocess.Popen(
                    [str(executable), "serve"],
                    cwd=str(executable.parent),
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                self.events.put(("ollama_start_error", "Ollama 启动失败，可继续使用基础翻译"))
                return

            for _attempt in range(24):
                time.sleep(0.5)
                try:
                    requests.get(OLLAMA_API, timeout=(0.8, 1.2), proxies={"http": "", "https": ""}).raise_for_status()
                    self.events.put(("ollama_ready",))
                    return
                except requests.RequestException:
                    continue
            self.events.put(("ollama_start_error", "Ollama 服务未能及时启动"))

        threading.Thread(target=run, daemon=True).start()

    def _selected_engine(self) -> str:
        return {
            "论文精读（推荐）": "academic",
            "快速翻译": "google",
            "Ollama 本地模型": "ollama",
        }.get(self.engine_var.get(), "academic")

    def _language_name(self, code: str) -> str:
        for name, value in LANGUAGES.items():
            if value == code:
                return name
        return "简体中文"

    def save_settings(self) -> None:
        self.save_settings_silently()
        self.status_label.configure(text="设置已保存", fg=MUTED)
        self._check_local_model_status()
        messagebox.showinfo("划词翻译", "设置已保存。", parent=self.root)

    def test_translation(self) -> None:
        self.save_settings_silently()
        position = (self.root.winfo_x() + 80, self.root.winfo_y() + 80)
        self.translate_text("Hello, welcome to Selection Translator.", position)

    def save_settings_silently(self) -> None:
        self.config.target_language = LANGUAGES.get(self.target_var.get(), "zh-CN")
        self.config.engine = self._selected_engine()
        self.config.ollama_model = self.model_var.get().strip() or "qwen3:14b"
        self.config.auto_translate = self.auto_var.get()
        self.config.preserve_clipboard = self.clipboard_var.get()
        self.config.deep_analysis = self.deep_analysis_var.get()
        self.config.pdf_cleanup = self.pdf_cleanup_var.get()
        self.config.save()

    def translate_text(self, text: str, position: tuple[int, int]) -> None:
        try:
            text = prepare_source(text, cleanup=self.config.pdf_cleanup,
                                  max_chars=self.config.max_chars)
        except ValueError as exc:
            messagebox.showwarning("原文过长", str(exc), parent=self.root)
            return
        if not text:
            return
        # 后台线程只读本次快照，防止用户改设置后结果与历史元数据错配。
        config = self.active_config = replace(self.config)
        self.term_candidates = []
        self.term_status = '正在本地识别术语…'
        self.term_button.configure(text='句中术语…')
        cached = self._cached_deep_analysis(text)
        if cached:
            self.current_source = text
            self.current_translation = cached["translation"]
            self.request_id += 1
            self._set_text(self.source_text, text)
            self._set_text(self.result_text, self.current_translation)
            self.popup_title.configure(text="论文精读")
            self.status_label.configure(text="本地分析缓存", fg=MUTED)
            self._place_popup(position)
            self._extract_current_terms()
            return
        self.current_source = text
        self.current_translation = ""
        self.request_id += 1
        request_id = self.request_id
        self._set_text(self.source_text, text)
        self._set_text(self.result_text, "正在翻译…")
        engine_name = {
            "academic": "论文精读 · 正在理解语境",
            "ollama": "本地模型",
            "google": "快速翻译",
        }.get(self.config.engine, "翻译")
        self.popup_title.configure(
            text="论文精读" if self.config.engine == "academic" else "划词翻译"
        )
        self.status_label.configure(text=engine_name, fg=MUTED)
        self._place_popup(position)

        def run() -> None:
            translator = build_translator(
                config.engine,
                config.ollama_model,
                config.deep_analysis,
            )
            started = time.monotonic()
            try:
                result = translator.translate(text, config.target_language)
                self.events.put(
                    (
                        "result",
                        request_id,
                        result.text,
                        result.detected_language,
                        time.monotonic() - started,
                    )
                )
            except TranslationError as exc:
                self.events.put(("error", request_id, str(exc)))
            except Exception as exc:
                self.events.put(("error", request_id, f"翻译失败：{exc}"))

        def start_translation() -> None:
            if request_id == self.request_id:
                threading.Thread(target=run, daemon=True).start()

        if self.config.engine == "academic":
            self.root.after(280, start_translation)
        else:
            start_translation()

    def _cached_deep_analysis(self, text: str) -> dict[str, str] | None:
        if self.config.engine != "academic" or not self.config.deep_analysis:
            return None
        for item in reversed(self.history[-100:]):
            if (
                item.get("source") == text
                and item.get("target") == self.config.target_language
                and item.get("model") == self.config.ollama_model
                and str(item.get("mode", "")).startswith("本地深度分析")
            ):
                return item
        return None

    def _process_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "selection":
                    _, text, position = event
                    self.translate_text(text, position)
                elif event[0] == "result":
                    _, request_id, translated, detected, elapsed = event
                    if request_id == self.request_id:
                        self._show_result(translated, detected, elapsed)
                elif event[0] == "error":
                    _, request_id, message = event
                    if request_id == self.request_id:
                        self._set_text(self.result_text, message)
                        self.status_label.configure(text="翻译未完成", fg=ERROR)
                        self._extract_current_terms()
                elif event[0] == 'terms':
                    _, request_id, rows, status = event
                    if request_id == self.request_id:
                        self.term_candidates = rows
                        self.term_status = status
                        self.term_button.configure(text=f'句中术语 ({len(rows)})')
                        self.terms.refresh_candidates()
                elif event[0] == "model_names":
                    self.model_entry.configure(values=event[1])
                elif event[0] == "model_status":
                    _, model, message, color = event
                    if model == (self.model_var.get().strip() or "qwen3:14b"):
                        self.model_status_bar.configure(bg=color)
                        self.model_status_label.configure(text=message, fg=color)
                elif event[0] == "ollama_ready":
                    self._check_local_model_status()
                elif event[0] == "ollama_start_error":
                    _, message = event
                    self.model_status_bar.configure(bg=ERROR)
                    self.model_status_label.configure(text=message, fg=ERROR)
        except queue.Empty:
            pass
        self.root.after(40, self._process_events)

    def _show_result(self, translated: str, detected: str, elapsed: float) -> None:
        self.current_translation = translated
        self._set_text(self.result_text, translated)
        detected_label = "自动识别" if detected == "auto" else detected
        self.status_label.configure(text=f"{detected_label} · {elapsed:.1f} 秒", fg=MUTED)
        self.history.append(
            {
                "source": self.current_source,
                "translation": translated,
                "target": self.active_config.target_language,
                "mode": detected,
                "model": self.active_config.ollama_model,
            }
        )
        self.history = self.history[-100:]
        save_history(self.history)
        self._refresh_history()
        self._extract_current_terms()

    def _extract_current_terms(self):
        request_id, source, model = self.request_id, self.current_source, self.active_config.ollama_model
        def run():
            rows, status = extract_terms(source, model)
            self.events.put(('terms', request_id, rows, status))
        threading.Thread(target=run, daemon=True).start()

    def _set_text(self, widget: tk.Text, value: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        if hasattr(self, "result_text") and widget is self.result_text:
            widget.tag_configure(
                "section_label",
                foreground=ACCENT,
                font=("Microsoft YaHei UI", 10, "bold"),
            )
            for prefix in ("译文：", "主干：", "从句层级：", "逻辑关系：", "阅读顺序：", "关键术语：", "结构提示：", "关键表达："):
                start = "1.0"
                while True:
                    found = widget.search(prefix, start, stopindex="end")
                    if not found:
                        break
                    end = f"{found}+{len(prefix)}c"
                    widget.tag_add("section_label", found, end)
                    start = end
        widget.configure(state="disabled")

    def _place_popup(self, position: tuple[int, int]) -> None:
        self.popup.update_idletasks()
        width, height = 560, 440
        position = cursor_position(position)
        x, y = position[0] + 16, position[1] + 20
        work_left, work_top, work_right, work_bottom = monitor_work_area(position)
        if x + width > work_right - 8:
            x = position[0] - width - 16
        if y + height > work_bottom - 8:
            y = position[1] - height - 16
        x = min(max(x, work_left + 8), work_right - width - 8)
        y = min(max(y, work_top + 8), work_bottom - height - 8)
        self.popup.geometry(f"{width}x{height}+{x}+{y}")
        self.popup.deiconify()
        self.popup.lift()

    def copy_translation(self) -> None:
        if self.current_translation:
            set_text(self.current_translation)
            self.status_label.configure(text="译文已复制", fg=ACCENT)

    def copy_bilingual(self) -> None:
        if self.current_source and self.current_translation:
            set_text(bilingual_text(self.current_source, self.current_translation))
            self.status_label.configure(text="双语内容已复制", fg=ACCENT)

    def _begin_drag(self, event: tk.Event) -> None:
        self._drag_origin = (event.x_root - self.popup.winfo_x(), event.y_root - self.popup.winfo_y())

    def _drag_popup(self, event: tk.Event) -> None:
        if self._drag_origin:
            self.popup.geometry(f"+{event.x_root - self._drag_origin[0]}+{event.y_root - self._drag_origin[1]}")

    def show_settings(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._check_local_model_status()

    def hide_settings(self) -> None:
        self.root.withdraw()

    def _refresh_history(self) -> None:
        if not hasattr(self, "history_list"):
            return
        self.history_list.delete(0, "end")
        self.visible_history = filter_history(self.history, self.history_query.get())
        for item in self.visible_history:
            source = item.get("source", "").replace("\n", " ")
            translated = item.get("translation", "").replace("\n", " ")
            self.history_list.insert("end", f"{source[:42]}  →  {translated[:54]}")

    def _open_history_item(self, _event: tk.Event) -> None:
        selected = self.history_list.curselection()
        if not selected:
            return
        item = self.visible_history[selected[0]]
        self.active_config = replace(
            self.config, target_language=item.get("target", self.config.target_language),
            ollama_model=item.get("model") or self.config.ollama_model,
        )
        self.current_source = item.get("source", "")
        self.current_translation = item.get("translation", "")
        self.request_id += 1
        self.term_candidates = []
        self.term_status = '正在本地识别术语…'
        self.term_button.configure(text='句中术语…')
        self._extract_current_terms()
        self._set_text(self.source_text, self.current_source)
        self._set_text(self.result_text, self.current_translation)
        self.status_label.configure(text="历史记录", fg=MUTED)
        self._place_popup((self.root.winfo_x() + 60, self.root.winfo_y() + 80))

    def clear_history(self) -> None:
        if not self.history:
            return
        if messagebox.askyesno("清空历史", "确定清空全部翻译历史吗？", parent=self.root):
            self.history = []
            save_history(self.history)
            self._refresh_history()

    def _start_tray(self) -> None:
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((5, 5, 59, 59), radius=12, fill=(23, 107, 85, 255))
        draw.text((17, 11), "A", fill="white", stroke_width=0)
        draw.line((17, 45, 47, 45), fill="white", width=4)

        menu = pystray.Menu(
            pystray.MenuItem(
                "专业术语库",
                lambda _icon, _item: self.root.after(0, self.terms.show),
            ),
            pystray.MenuItem(
                "立即翻译 Ctrl+Shift+T",
                lambda _icon, _item: self.watcher.capture_now(),
                default=True,
            ),
            pystray.MenuItem(
                "设置",
                lambda _icon, _item: self.root.after(0, self.show_settings),
            ),
            pystray.MenuItem(
                "自动划词翻译",
                self._tray_toggle_auto,
                checked=lambda _item: self.config.auto_translate,
            ),
            pystray.MenuItem(
                "退出",
                lambda _icon, _item: self.root.after(0, self.shutdown),
            ),
        )
        self._tray = pystray.Icon("SelectionTranslator", image, "划词翻译", menu)
        threading.Thread(target=self._tray.run, daemon=True).start()

    def _tray_toggle_auto(self, _icon=None, _item=None) -> None:
        self.config.auto_translate = not self.config.auto_translate
        self.auto_var.set(self.config.auto_translate)
        self.config.save()

    def shutdown(self) -> None:
        self.watcher.stop()
        if self._tray:
            self._tray.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    enable_per_monitor_dpi_awareness()
    app = SelectionTranslatorApp()
    if "--terms" in sys.argv:
        app.root.after(250, app.terms.show)
    app.run()
