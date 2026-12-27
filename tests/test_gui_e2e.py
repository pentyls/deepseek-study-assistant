"""End-to-end GUI test running real Tk app, X11 screen capture, overlay crop, and mock DeepSeek SSE streaming.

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
from study_assistant.config import AppConfig
from study_assistant.ui.main_window import StudyAssistantWindow
from tests.test_deepseek_client import start_mock_deepseek_server


def _pump_tk(root: tk.Tk, duration_s: float = 0.15) -> None:
    deadline = time.perf_counter() + duration_s
    while time.perf_counter() < deadline:
        root.update()
        time.sleep(0.015)


def _create_sample_problem_image() -> Image.Image:
    """Create a realistic math problem card image for preview and capture testing."""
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
            hide_before_capture=False,
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp_dir.cleanup()

    def test_full_capture_overlay_and_streaming_answer_flow(self) -> None:
        app = StudyAssistantWindow(
            config_path=self.cfg_path,
            config_override=self.cfg,
            enable_global_hotkey=True,
        )
        try:
            _pump_tk(app, 0.25)
            # Global X11 hotkey manager should activate cleanly under Xvfb
            self.assertTrue(app._hotkey_manager.active)

            # 1. Exercise real screen capture + SnippingOverlay selection flow
            app.start_capture()
            _pump_tk(app, 0.2)
            self.assertIsNotNone(app._overlay)
            assert app._overlay is not None
            app._overlay.complete_selection(40, 40, 520, 320)
            _pump_tk(app, 0.6)

            # Wait until streaming completes
            for _ in range(40):
                _pump_tk(app, 0.05)
                if not app._is_streaming:
                    break

            self.assertFalse(app._is_streaming)
            self.assertEqual(len(self.state.requests), 1)
            self.assertIn("480 × 280 px", app.image_meta_var.get())
            rendered_text = app.answer_text.get("1.0", tk.END)
            self.assertIn("深度思考过程", rendered_text)
            self.assertIn("x = 2", rendered_text)
            self.assertIn("508 tokens", app.usage_var.get())

            # 2. Test folding/unfolding the Thinking section
            app.show_thinking_var.set(False)
            app._rerender_answer()
            _pump_tk(app, 0.05)
            folded_text = app.answer_text.get("1.0", tk.END)
            self.assertIn("已折叠深度思考过程", folded_text)

            app.show_thinking_var.set(True)
            app._rerender_answer()
            _pump_tk(app, 0.05)

            # 3. Test loading a crisp sample problem image + supplementary note + re-solve
            problem_img = _create_sample_problem_image()
            app.note_var.set("请用中文分步骤写出因式分解过程")
            app.set_image(problem_img, auto_solve=True)
            for _ in range(40):
                _pump_tk(app, 0.05)
                if not app._is_streaming:
                    break
            self.assertEqual(len(self.state.requests), 2)
            self.assertEqual(
                self.state.requests[1]["messages"][1]["content"][0]["text"],
                "请用中文分步骤写出因式分解过程",
            )

            # 4. Test Copy button
            app.copy_answer()
            _pump_tk(app, 0.05)
            self.assertIn("x = 2", app.clipboard_get())

            # Optional visual verification screenshot when env var is set
            screenshot_out = os.environ.get("STUDY_ASSISTANT_TEST_SCREENSHOT")
            if screenshot_out:
                _pump_tk(app, 0.2)
                snap = capture_virtual_screen()
                snap.image.save(screenshot_out)
        finally:
            app._on_close()

    def test_settings_dialog_connection_test_and_save(self) -> None:
        from study_assistant.config import load_config
        from study_assistant.ui.settings_dialog import SettingsDialog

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

            # Test live connection against mock server
            dialog._run_connection_test()
            for _ in range(30):
                _pump_tk(app, 0.05)
                if "连接成功" in dialog.test_status_var.get():
                    break
            self.assertIn("连接成功", dialog.test_status_var.get())

            # Modify thinking effort and save
            dialog.effort_var.set("max")
            dialog._save()
            _pump_tk(app, 0.1)

            self.assertEqual(app.config_data.thinking_effort, "max")
            reloaded = load_config(self.cfg_path, load_env=False)
            self.assertEqual(reloaded.thinking_effort, "max")
        finally:
            app._on_close()


if __name__ == "__main__":
    unittest.main()
