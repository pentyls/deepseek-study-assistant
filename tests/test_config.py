"""Unit tests for configuration persistence and .env loading."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from study_assistant.config import (
    AppConfig,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    load_config,
    load_dotenv_file,
    save_config,
)


class TestConfig(unittest.TestCase):
    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            original = AppConfig(
                api_key="  sk-test-123  ",
                base_url="https://api.deepseek.com/",
                model="deepseek-flash",
                thinking_enabled=True,
                thinking_effort="max",
                web_search_enabled=True,
                image_detail="original",
                hotkey="<ctrl>+<shift>+a",
                toggle_hotkey="<ctrl>+<alt>+q",
                always_on_top=False,
                hide_before_capture=True,
                opacity=0.85,
                timeout_seconds=90.0,
            )
            saved = save_config(original, cfg_path)
            self.assertEqual(saved, cfg_path)
            if os.name == "posix":
                mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
                self.assertEqual(mode, 0o600)

            loaded = load_config(cfg_path, load_env=False)
            self.assertEqual(loaded.api_key, "sk-test-123")
            self.assertEqual(loaded.base_url, DEFAULT_BASE_URL)
            self.assertEqual(loaded.model, DEFAULT_MODEL)
            self.assertEqual(loaded.thinking_effort, "max")
            self.assertTrue(loaded.web_search_enabled)
            self.assertEqual(loaded.image_detail, "original")
            self.assertEqual(loaded.hotkey, "<ctrl>+<shift>+a")
            self.assertEqual(loaded.toggle_hotkey, "<ctrl>+<alt>+q")
            self.assertAlmostEqual(loaded.opacity, 0.85)
            self.assertFalse(loaded.always_on_top)

    def test_invalid_values_normalize_safely(self) -> None:
        cfg = AppConfig(
            base_url="",
            model="",
            thinking_effort="invalid-effort",
            image_detail="ultra-hd",
            opacity=-0.5,
            timeout_seconds=1.0,
        ).normalized()
        self.assertEqual(cfg.base_url, DEFAULT_BASE_URL)
        self.assertEqual(cfg.model, DEFAULT_MODEL)
        self.assertEqual(cfg.thinking_effort, "high")
        self.assertEqual(cfg.image_detail, "high")
        self.assertEqual(cfg.opacity, 0.0)
        self.assertEqual(cfg.timeout_seconds, 10.0)

    def test_dotenv_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dotenv = Path(tmp) / ".env"
            dotenv.write_text(
                '# comment\nDEEPSEEK_API_KEY="sk-from-dotenv"\nDEEPSEEK_MODEL=deepseek-flash\n',
                encoding="utf-8",
            )
            old_key = os.environ.pop("DEEPSEEK_API_KEY", None)
            try:
                parsed = load_dotenv_file(dotenv)
                self.assertEqual(parsed["DEEPSEEK_API_KEY"], "sk-from-dotenv")
                cfg = load_config(Path(tmp) / "missing.json", load_env=True, dotenv_path=dotenv)
                self.assertEqual(cfg.effective_api_key(), "sk-from-dotenv")
            finally:
                os.environ.pop("DEEPSEEK_API_KEY", None)
                if old_key is not None:
                    os.environ["DEEPSEEK_API_KEY"] = old_key


if __name__ == "__main__":
    unittest.main()
