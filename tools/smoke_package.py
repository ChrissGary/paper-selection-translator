"""隔离配置后检查 Windows 单文件程序能启动，结束时只关闭自己启动的进程树。"""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import AppConfig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    executable = args.executable.resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        app_dir = Path(directory) / "SelectionTranslator"
        app_dir.mkdir()
        config = AppConfig(auto_translate=False)
        (app_dir / "config.json").write_text(
            json.dumps(asdict(config), ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ, APPDATA=directory)
        process = subprocess.Popen([str(executable)], env=env,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            time.sleep(4)
            if process.poll() is not None:
                raise RuntimeError(f"Packaged app exited early: {process.returncode}")
            print("Packaged app stayed running with isolated data and automatic capture off.")
        finally:
            if process.poll() is None:
                # PyInstaller 单文件程序有解包父进程和实际子进程，需一起关闭。
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               check=True, capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            process.wait(timeout=10)


if __name__ == "__main__":
    main()
