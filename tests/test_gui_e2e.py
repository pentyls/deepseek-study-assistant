"""End-to-end GUI test for Option 4 compact capsule, web search, opacity, and quick show/hide.

Run under Xvfb:
    xvfb-run -a -s "-screen 0 1280x800x24" python3 -m unittest tests.test_gui_e2e -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from study_assistant.capture import capture_virtual_screen
from study_assistant.config import AppConfig, load_config
from study_assistant.ui.main_window import CAPSULE_HEIGHT, CAPSULE_WIDTH, StudyAssistantWindow
from study_assistant.ui.settings_dialog import SettingsDialog
from tests.test_deepseek_client import start_mock_deepseek_server


def _pump_tk(root: tk.Tk, duration_s: float = 0.15) -> None:
    deadline = time.perf_counter() + duration_s
    while time.perf_counter() < deadline:
        root.update()
        time.sleep(0.015)


def _create_sample_problem_image() -> Image.Image:
    img = Image.new("RGB", (540, 260), color=(252, 253, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, 530, 250), outline=(59, 130, 246), width=3)
    draw.rectangle((10, 10, 530, 56), fill=(37, 99, 235))

    font_title = None
    font_body = None
    for candidate in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(candidate).exists():
            try:
                font_title = ImageFont.truetype(candidate, 20)
                font_body = ImageFont.truetype(candidate, 18)
                break
            except Exception:
                continue

    draw.text((28, 22), "Math Quiz · Quadratic Equation", fill=(255, 255, 255), font=font_title)
    draw.text((28, 86), "Problem 1: Solve the equation for real x:", fill=(15, 23, 42), font=font_body)
    draw.text((54, 134), "x^2 - 5x + 6 = 0", fill=(30, 64, 175), font=font_title)
    draw.text((28, 192), "Show each factorization step clearly.", fill=(71, 85, 105), font=font_body)
    return img


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires X11 DISPLAY (run via xvfb-run)")
class TestGuiEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.server, self.state, self.base_url = start_mock_deepseek_server()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self.tmp_dir.name) / "settings.json"
        self.cfg = AppConfig(
            api_key="sk-valid-key",
            base_url=self.base_url,
            model="deepseek-flash",
            thinking_enabled=True,
            thinking_effort="high",
            web_search_enabled=True,
            hide_before_capture=False,
            opacity=0.96,
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp_dir.cleanup()

    def test_capsule_expand_capture_web_search_opacity_and_boss_key(self) -> None:
        app = StudyAssistantWindow(
            config_path=self.cfg_path,
            config_override=self.cfg,
            enable_global_hotkey=True,
        )
        try:
            _pump_tk(app, 0.2)

            # Starts as ultra-compact collapsed capsule
            self.assertFalse(app._expanded)
            self.assertEqual(app.winfo_width(), CAPSULE_WIDTH)
            self.assertEqual(app.winfo_height(), CAPSULE_HEIGHT)
            self.assertTrue(app._hotkey_manager.active)

            # Optional screenshot of collapsed capsule
            capsule_shot = os.environ.get("STUDY_ASSISTANT_CAPSULE_SCREENSHOT")
            if capsule_shot:
                capture_virtual_screen().image.save(capsule_shot)

            # Test boss-key quick hide & show
            app.toggle_visibility()
            _pump_tk(app, 0.05)
            self.assertTrue(app._hidden_by_toggle)
            app.toggle_visibility()
            _pump_tk(app, 0.05)
            self.assertFalse(app._hidden_by_toggle)

            # Test opacity cycling (0.96 -> 0.65 -> 0.35 -> 0.15 -> 0.0 -> restore via boss-key)
            app.cycle_opacity()
            self.assertAlmostEqual(app.config_data.opacity, 0.65)
            app.cycle_opacity()
            self.assertAlmostEqual(app.config_data.opacity, 0.35)
            app.cycle_opacity()
            self.assertAlmostEqual(app.config_data.opacity, 0.15)
            app.cycle_opacity()
            self.assertAlmostEqual(app.config_data.opacity, 0.0)

            # Pressing boss-key at 0% opacity restores last visible opacity so user isn't stuck
            app.toggle_visibility()
            _pump_tk(app, 0.05)
            self.assertAlmostEqual(app.config_data.opacity, 0.15)

            # Restore to 100% for subsequent screenshot checks
            app.set_opacity(1.0)
            self.assertAlmostEqual(app.config_data.opacity, 1.0)

            # Real screen capture + SnippingOverlay -> auto-expands card and solves with Web Search
            app.start_capture()
            _pump_tk(app, 0.2)
            self.assertIsNotNone(app._overlay)
            assert app._overlay is not None
            app._overlay.complete_selection(40, 40, 520, 320)

            for _ in range(40):
                _pump_tk(app, 0.05)
                if not app._is_streaming:
                    break

            self.assertTrue(app._expanded)
            self.assertFalse(app._is_streaming)
            self.assertEqual(len(self.state.requests), 1)
            self.assertEqual(app.image_meta_var.get(), "480×280")
            rendered = app.answer_text.get("1.0", tk.END)
            self.assertIn("深度思考过程", rendered)
            self.assertIn("x = 2", rendered)
            self.assertIn("参考来源", rendered)
            self.assertIn("一元二次方程因式分解详解", rendered)
            self.assertIn("联网1次", app.usage_var.get())

            # Load crisp math image + note and re-solve
            app.note_var.set("请给出简洁步骤")
            app.set_image(_create_sample_problem_image(), auto_solve=True)
            for _ in range(40):
                _pump_tk(app, 0.05)
                if not app._is_streaming:
                    break
            self.assertEqual(len(self.state.requests), 2)

            # Copy answer
            app.copy_answer()
            _pump_tk(app, 0.05)
            self.assertIn("x = 2", app.clipboard_get())

            # Optional screenshot of expanded compact card
            card_shot = os.environ.get("STUDY_ASSISTANT_CARD_SCREENSHOT")
            if card_shot:
                _pump_tk(app, 0.15)
                capture_virtual_screen().image.save(card_shot)

            # Collapse back to mini capsule
            app.set_expanded(False)
            _pump_tk(app, 0.1)
            self.assertFalse(app._expanded)
            self.assertEqual(app.winfo_height(), CAPSULE_HEIGHT)
        finally:
            app._on_close()

    def test_settings_dialog_connection_test_and_save(self) -> None:
        app = StudyAssistantWindow(
            config_path=self.cfg_path,
            config_override=self.cfg,
            enable_global_hotkey=False,
        )
        try:
            _pump_tk(app, 0.15)
            dialog = SettingsDialog(
                parent=app,
                config=app.config_data,
                on_save=app._on_settings_saved,
                fonts=app.fonts,
            )
            _pump_tk(app, 0.1)

            dialog._run_connection_test()
            for _ in range(30):
                _pump_tk(app, 0.05)
                if "连接成功" in dialog.test_status_var.get():
                    break
            self.assertIn("连接成功", dialog.test_status_var.get())

            dialog.effort_var.set("max")
            dialog.web_search_var.set(False)
            dialog.opacity_var.set(80)
            dialog._save()
            _pump_tk(app, 0.1)

            self.assertEqual(app.config_data.thinking_effort, "max")
            self.assertFalse(app.config_data.web_search_enabled)
            self.assertAlmostEqual(app.config_data.opacity, 0.80)
            reloaded = load_config(self.cfg_path, load_env=False)
            self.assertEqual(reloaded.thinking_effort, "max")
            self.assertFalse(reloaded.web_search_enabled)
            self.assertAlmostEqual(reloaded.opacity, 0.80)
        finally:
            app._on_close()


if __name__ == "__main__":
    unittest.main()
