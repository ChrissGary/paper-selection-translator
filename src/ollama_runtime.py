from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path


def ollama_models_directory(
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    values = os.environ if environ is None else environ
    configured = values.get("OLLAMA_MODELS", "").strip()
    if configured:
        return Path(configured).expanduser()
    return (Path.home() if home is None else home) / ".ollama" / "models"


def ollama_executable_candidates(
    environ: Mapping[str, str] | None = None,
) -> list[Path]:
    values = os.environ if environ is None else environ
    candidates: list[Path] = []
    configured = values.get("OLLAMA_EXECUTABLE", "").strip()
    if configured:
        candidates.append(Path(configured).expanduser())

    command = shutil.which("ollama", path=values.get("PATH"))
    if command:
        candidates.append(Path(command))

    local_app_data = values.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe")

    program_files = values.get("PROGRAMFILES", "").strip()
    if program_files:
        candidates.append(Path(program_files) / "Ollama" / "ollama.exe")

    return list(dict.fromkeys(candidates))


def find_ollama_executable(
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    return next(
        (path for path in ollama_executable_candidates(environ) if path.is_file()),
        None,
    )
