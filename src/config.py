from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "SelectionTranslator"
CONFIG_PATH = APP_DIR / "config.json"
HISTORY_PATH = APP_DIR / "history.json"


LANGUAGES = {
    "简体中文": "zh-CN",
    "繁體中文": "zh-TW",
    "英语": "en",
    "日语": "ja",
    "韩语": "ko",
    "法语": "fr",
    "德语": "de",
    "西班牙语": "es",
    "俄语": "ru",
    "藏语": "bo",
    "阿拉伯语": "ar",
}


@dataclass
class AppConfig:
    target_language: str = "zh-CN"
    engine: str = "academic"
    ollama_model: str = "qwen3:14b"
    deep_analysis: bool = True
    academic_mode_version: int = 1
    auto_translate: bool = True
    preserve_clipboard: bool = True
    popup_pinned: bool = False
    max_chars: int = 3000
    pdf_cleanup: bool = False

    @classmethod
    def load(cls) -> "AppConfig":
        APP_DIR.mkdir(parents=True, exist_ok=True)
        if not CONFIG_PATH.exists():
            return cls()
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            allowed = cls.__dataclass_fields__.keys()
            return cls(**{key: value for key, value in raw.items() if key in allowed})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def load_history() -> list[dict[str, str]]:
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_history(items: list[dict[str, str]]) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps(items[-100:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
