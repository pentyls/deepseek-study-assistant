"""Screen capture, clipboard import, cropping, and image encoding utilities.

Supports a 3-tier cross-platform capture chain:
1. `mss` (fastest multi-monitor virtual desktop capture on Windows/macOS/Linux)
2. `PIL.ImageGrab` (native Windows/macOS and XCB/scrot Linux)
3. `python-xlib` (direct X11 root-window capture fallback on Linux)
"""

from __future__ import annotations

import base64
import io
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

MIN_CROP_SIZE = 8
DEFAULT_MAX_DIMENSION = 2560
DEFAULT_MAX_INLINE_BYTES = 8 * 1024 * 1024  # 8 MiB (well below DeepSeek's 32 MiB limit)


@dataclass(frozen=True)
class ScreenSnapshot:
    """Full virtual desktop capture and its virtual-screen geometry."""

    image: Image.Image
    left: int
    top: int
    width: int
    height: int
    backend: str = "unknown"


@dataclass(frozen=True)
class EncodedImage:
    """Base64 Data URL representation ready for DeepSeek Vision API."""

    data_url: str
    mime_type: str
    width: int
    height: int
    byte_size: int


class CaptureError(RuntimeError):
    """Raised when screen capture, clipboard reading, or cropping fails."""


def _capture_with_mss() -> ScreenSnapshot:
    import mss

    with mss.mss() as sct:
        monitor = sct.monitors[0]
        raw = sct.grab(monitor)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return ScreenSnapshot(
            image=image,
            left=int(monitor["left"]),
            top=int(monitor["top"]),
            width=int(monitor["width"]),
            height=int(monitor["height"]),
            backend="mss",
        )


def _capture_with_imagegrab() -> ScreenSnapshot:
    from PIL import ImageGrab

    try:
        image = ImageGrab.grab(all_screens=True).convert("RGB")
    except TypeError:
        image = ImageGrab.grab().convert("RGB")
    return ScreenSnapshot(
        image=image,
        left=0,
        top=0,
        width=image.width,
        height=image.height,
        backend="PIL.ImageGrab",
    )


def _capture_with_xlib() -> ScreenSnapshot:
    from Xlib import X, display

    disp = display.Display()
    try:
        root = disp.screen().root
        geom = root.get_geometry()
        raw = root.get_image(0, 0, geom.width, geom.height, X.ZPixmap, 0xFFFFFFFF)
        data = raw.data if isinstance(raw.data, (bytes, bytearray)) else raw.data.encode("latin-1")
        image = Image.frombytes("RGB", (geom.width, geom.height), data, "raw", "BGRX")
        return ScreenSnapshot(
            image=image,
            left=0,
            top=0,
            width=int(geom.width),
            height=int(geom.height),
            backend="python-xlib",
        )
    finally:
        disp.close()


def capture_virtual_screen() -> ScreenSnapshot:
    """Capture the full virtual desktop across all monitors."""
    errors: list[str] = []
    for name, fn in (
        ("mss", _capture_with_mss),
        ("ImageGrab", _capture_with_imagegrab),
        ("Xlib", _capture_with_xlib),
    ):
        try:
            return fn()
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    detail = "; ".join(errors)
    raise CaptureError(
        f"无法截取屏幕（{detail}）。\n"
        "如果在 macOS 请授予“屏幕录制”权限；如果在 Linux Wayland 环境，"
        "可直接使用系统截屏后按 Ctrl+V 粘贴或点击“导入图片”。"
    )


def grab_clipboard_image() -> Optional[Image.Image]:
    """Read an image from the system clipboard if present, else return None."""
    try:
        from PIL import ImageGrab

        item = ImageGrab.grabclipboard()
        if isinstance(item, Image.Image):
            return item.convert("RGB")
        if isinstance(item, list):
            for entry in item:
                path = Path(entry)
                if path.is_file():
                    try:
                        return load_image_file(path)
                    except CaptureError:
                        continue
    except Exception:
        pass

    # Linux clipboard fallback via wl-paste or xclip
    if sys.platform.startswith("linux"):
        commands = []
        if shutil.which("wl-paste"):
            commands.append(["wl-paste", "--type", "image/png"])
        if shutil.which("xclip"):
            commands.append(["xclip", "-selection", "clipboard", "-t", "image/png", "-o"])
        for cmd in commands:
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=2, check=True)
                if proc.stdout:
                    with Image.open(io.BytesIO(proc.stdout)) as img:
                        return img.convert("RGB")
            except Exception:
                continue

    return None


def normalize_crop_box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    image_width: int,
    image_height: int,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> Tuple[int, int, int, int]:
    """Convert arbitrary drag coordinates into a clamped integer crop rectangle."""
    left = int(round(min(x1, x2) * scale_x))
    top = int(round(min(y1, y2) * scale_y))
    right = int(round(max(x1, x2) * scale_x))
    bottom = int(round(max(y1, y2) * scale_y))

    left = max(0, min(left, image_width))
    top = max(0, min(top, image_height))
    right = max(0, min(right, image_width))
    bottom = max(0, min(bottom, image_height))
    return left, top, right, bottom


def crop_image(
    image: Image.Image,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    min_size: int = MIN_CROP_SIZE,
) -> Image.Image:
    """Crop `image` using logical or physical coordinates with bounds checking."""
    box = normalize_crop_box(
        x1, y1, x2, y2, image.width, image.height, scale_x=scale_x, scale_y=scale_y
    )
    left, top, right, bottom = box
    if (right - left) < min_size or (bottom - top) < min_size:
        raise CaptureError(f"选区过小（需至少 {min_size}×{min_size} 像素），请重新框选。")
    return image.crop(box).convert("RGB")


def load_image_file(path: str | Path) -> Image.Image:
    """Open an image file from disk and convert it to RGB."""
    file_path = Path(path)
    if not file_path.exists():
        raise CaptureError(f"图片文件不存在：{file_path}")
    try:
        with Image.open(file_path) as img:
            return img.convert("RGB")
    except Exception as exc:
        raise CaptureError(f"无法读取图片文件：{exc}") from exc


def encode_image_for_api(
    image: Image.Image,
    max_dimension: int = DEFAULT_MAX_DIMENSION,
    max_bytes: int = DEFAULT_MAX_INLINE_BYTES,
) -> EncodedImage:
    """Encode a PIL image as a base64 Data URL suitable for DeepSeek Vision API.

    Uses lossless PNG by default so math symbols, subscripts, and small UI text
    stay crisp. Automatically downscales very large screenshots and falls back
    to JPEG if the PNG exceeds `max_bytes`.
    """
    working = image.convert("RGB")
    if max(working.width, working.height) > max_dimension:
        working = working.copy()
        working.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

    png_buf = io.BytesIO()
    working.save(png_buf, format="PNG", optimize=True)
    raw_bytes = png_buf.getvalue()
    mime_type = "image/png"

    if len(raw_bytes) > max_bytes:
        for quality in (92, 85, 75, 65):
            jpg_buf = io.BytesIO()
            working.save(jpg_buf, format="JPEG", quality=quality, optimize=True)
            raw_bytes = jpg_buf.getvalue()
            mime_type = "image/jpeg"
            if len(raw_bytes) <= max_bytes:
                break

    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return EncodedImage(
        data_url=f"data:{mime_type};base64,{b64}",
        mime_type=mime_type,
        width=working.width,
        height=working.height,
        byte_size=len(raw_bytes),
    )
