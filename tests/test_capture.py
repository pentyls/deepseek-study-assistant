"""Unit tests for screen cropping, file loading, and API image encoding."""

from __future__ import annotations

import base64
import io
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from study_assistant.capture import (
    CaptureError,
    crop_image,
    encode_image_for_api,
    load_image_file,
    normalize_crop_box,
)
from study_assistant.hotkey import format_hotkey_display, parse_hotkey


class TestCaptureAndHotkey(unittest.TestCase):
    def test_normalize_crop_box_handles_reverse_drag_and_hidpi(self) -> None:
        box = normalize_crop_box(
            x1=200, y1=150, x2=50, y2=20,
            image_width=1000, image_height=800,
            scale_x=2.0, scale_y=2.0,
        )
        self.assertEqual(box, (100, 40, 400, 300))

    def test_crop_image_valid_and_too_small(self) -> None:
        img = Image.new("RGB", (400, 300), color=(30, 40, 50))
        cropped = crop_image(img, 20, 30, 220, 180)
        self.assertEqual(cropped.size, (200, 150))

        with self.assertRaises(CaptureError):
            crop_image(img, 10, 10, 13, 14)

    def test_encode_image_png_and_resize_and_jpeg_fallback(self) -> None:
        # Normal screenshot -> crisp lossless PNG
        img = Image.new("RGB", (600, 400), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle((40, 40, 560, 360), outline=(0, 0, 0), width=3)
        encoded = encode_image_for_api(img)
        self.assertEqual(encoded.mime_type, "image/png")
        self.assertTrue(encoded.data_url.startswith("data:image/png;base64,"))
        self.assertEqual((encoded.width, encoded.height), (600, 400))

        # Verify base64 decodes cleanly back to a valid image
        raw = base64.b64decode(encoded.data_url.split(",", 1)[1])
        decoded = Image.open(io.BytesIO(raw))
        self.assertEqual(decoded.size, (600, 400))

        # Oversized image -> downscaled preserving aspect ratio
        huge = Image.new("RGB", (4000, 2000), color=(10, 20, 30))
        shrunk = encode_image_for_api(huge, max_dimension=1000)
        self.assertEqual((shrunk.width, shrunk.height), (1000, 500))

        # Tight byte budget -> JPEG fallback
        noisy = Image.effect_noise((400, 400), 100).convert("RGB")
        compressed = encode_image_for_api(noisy, max_bytes=20_000)
        self.assertEqual(compressed.mime_type, "image/jpeg")
        self.assertTrue(compressed.data_url.startswith("data:image/jpeg;base64,"))

    def test_load_image_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "problem.png"
            Image.new("RGBA", (120, 80), color=(10, 20, 30, 255)).save(img_path)
            loaded = load_image_file(img_path)
            self.assertEqual(loaded.mode, "RGB")
            self.assertEqual(loaded.size, (120, 80))

            with self.assertRaises(CaptureError):
                load_image_file(Path(tmp) / "nonexistent.png")

    def test_hotkey_formatting_and_parsing(self) -> None:
        from study_assistant.hotkey import normalize_hotkey

        self.assertEqual(format_hotkey_display("<ctrl>+<alt>+s"), "Ctrl+Alt+S")
        self.assertEqual(normalize_hotkey("F2"), "<f2>")
        self.assertEqual(normalize_hotkey("Ctrl+F8"), "<ctrl>+<f8>")
        self.assertEqual(normalize_hotkey("Alt+Shift+F1"), "<alt>+<shift>+<f1>")
        self.assertEqual(format_hotkey_display("f2"), "F2")
        self.assertEqual(format_hotkey_display("ctrl+f8"), "Ctrl+F8")

        mods, key = parse_hotkey("<ctrl>+<shift>+f")
        self.assertEqual(mods, {"ctrl", "shift"})
        self.assertEqual(key, "f")

        f_mods, f_key = parse_hotkey("F2")
        self.assertEqual(f_mods, set())
        self.assertEqual(f_key, "f2")


if __name__ == "__main__":
    unittest.main()
