import tempfile
import unittest
from pathlib import Path

from src.ollama_runtime import (
    find_ollama_executable,
    ollama_executable_candidates,
    ollama_models_directory,
)


class OllamaRuntimeTests(unittest.TestCase):
    def test_uses_configured_model_directory(self):
        directory = ollama_models_directory(
            {"OLLAMA_MODELS": r"D:\Models"},
            Path(r"C:\Users\reader"),
        )

        self.assertEqual(directory, Path(r"D:\Models"))

    def test_defaults_to_home_model_directory(self):
        directory = ollama_models_directory({}, Path(r"C:\Users\reader"))

        self.assertEqual(directory, Path(r"C:\Users\reader") / ".ollama" / "models")

    def test_configured_executable_has_priority(self):
        candidates = ollama_executable_candidates(
            {
                "OLLAMA_EXECUTABLE": r"D:\Apps\Ollama\ollama.exe",
                "PATH": "",
                "LOCALAPPDATA": r"C:\Users\reader\AppData\Local",
                "PROGRAMFILES": r"C:\Program Files",
            }
        )

        self.assertEqual(candidates[0], Path(r"D:\Apps\Ollama\ollama.exe"))

    def test_finds_existing_configured_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "ollama.exe"
            executable.touch()

            found = find_ollama_executable(
                {
                    "OLLAMA_EXECUTABLE": str(executable),
                    "PATH": "",
                    "LOCALAPPDATA": "",
                    "PROGRAMFILES": "",
                }
            )

        self.assertEqual(found, executable)


if __name__ == "__main__":
    unittest.main()
