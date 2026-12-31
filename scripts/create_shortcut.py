"""Generate a custom icon and create a Windows Desktop shortcut (no black console).

Run via `create_desktop_shortcut.bat` or `python scripts/create_shortcut.py`.
Pass `--startup` to also add the shortcut to Windows Startup folder.
"""

from __future__ import annotations

import argparse
import base64
import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ICON_PATH = PROJECT_ROOT / "assets" / "app_icon.ico"


def generate_app_icon(output_path: Path = ICON_PATH) -> Path:
    """Create a crisp blue rounded-badge `.ico` file using Pillow."""
    from PIL import Image, ImageDraw

    output_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded deep-blue badge background
    draw.rounded_rectangle((12, 12, 244, 244), radius=52, fill=(15, 23, 42, 255))
    draw.rounded_rectangle(
        (20, 20, 236, 236), radius=46, fill=(37, 99, 235, 255), outline=(56, 189, 248, 255), width=6
    )

    # Minimal viewfinder/crop corners in crisp white
    corner_color = (255, 255, 255, 255)
    w = 12
    # Top-left corner
    draw.rectangle((60, 62, 108, 62 + w), fill=corner_color)
    draw.rectangle((60, 62, 60 + w, 110), fill=corner_color)
    # Top-right corner
    draw.rectangle((148, 62, 196, 62 + w), fill=corner_color)
    draw.rectangle((196 - w, 62, 196, 110), fill=corner_color)
    # Bottom-left corner
    draw.rectangle((60, 194 - w, 108, 194), fill=corner_color)
    draw.rectangle((60, 146, 60 + w, 194), fill=corner_color)
    # Bottom-right corner
    draw.rectangle((148, 194 - w, 196, 194), fill=corner_color)
    draw.rectangle((196 - w, 146, 196, 194), fill=corner_color)

    # Center spark dot
    draw.ellipse((110, 110, 146, 146), fill=(125, 211, 252, 255))

    img.save(output_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    return output_path


def find_pythonw(python_exe: str | Path | None = None) -> Path:
    """Locate `pythonw.exe` next to the active Python interpreter."""
    exe = Path(python_exe or sys.executable)
    candidate = exe.with_name("pythonw.exe")
    if candidate.is_file():
        return candidate
    return exe


def build_shortcut_ps_script(
    shortcut_path: Path,
    target_exe: Path,
    arguments: str,
    working_dir: Path,
    icon_path: Path,
    description: str = "DeepSeek 截屏学习助手",
) -> str:
    """Build a PowerShell script that creates a `.lnk` shortcut cleanly."""
    def esc(val: str) -> str:
        return val.replace("'", "''")

    return (
        "$WshShell = New-Object -ComObject WScript.Shell\n"
        f"$Shortcut = $WshShell.CreateShortcut('{esc(str(shortcut_path))}')\n"
        f"$Shortcut.TargetPath = '{esc(str(target_exe))}'\n"
        f"$Shortcut.Arguments = '{esc(arguments)}'\n"
        f"$Shortcut.WorkingDirectory = '{esc(str(working_dir))}'\n"
        f"$Shortcut.IconLocation = '{esc(str(icon_path))},0'\n"
        f"$Shortcut.Description = '{esc(description)}'\n"
        "$Shortcut.Save()\n"
    )


def _run_powershell(script: str) -> None:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        check=True,
    )


def _get_windows_desktop() -> Path:
    # Query real Desktop path via PowerShell in case OneDrive redirected it
    ps = "[Environment]::GetFolderPath('Desktop')"
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        check=True,
    )
    out = proc.stdout.strip()
    if out:
        return Path(out)
    return Path.home() / "Desktop"


def _get_windows_startup() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def main() -> int:
    parser = argparse.ArgumentParser(description="创建 DeepSeek 学习助手 Windows 快捷方式")
    parser.add_argument("--startup", action="store_true", help="同时添加到 Windows 开机自启")
    args = parser.parse_args()

    if sys.platform != "win32":
        print("此脚本用于在 Windows 上创建桌面快捷方式。")
        return 1

    icon_file = generate_app_icon(ICON_PATH)
    pythonw = find_pythonw()
    target_script = PROJECT_ROOT / "start.pyw"
    arguments = f'"{target_script}"'

    desktop_lnk = _get_windows_desktop() / "DeepSeek学习助手.lnk"
    _run_powershell(
        build_shortcut_ps_script(
            shortcut_path=desktop_lnk,
            target_exe=pythonw,
            arguments=arguments,
            working_dir=PROJECT_ROOT,
            icon_path=icon_file,
        )
    )
    print(f"[完成] 已在桌面创建快捷方式：{desktop_lnk}")
    print("提示：以后直接双击桌面图标即可无黑框启动，也可以右键固定到任务栏。")

    if args.startup:
        startup_lnk = _get_windows_startup() / "DeepSeek学习助手.lnk"
        _run_powershell(
            build_shortcut_ps_script(
                shortcut_path=startup_lnk,
                target_exe=pythonw,
                arguments=arguments,
                working_dir=PROJECT_ROOT,
                icon_path=icon_file,
            )
        )
        print(f"[完成] 已添加到开机自启：{startup_lnk}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
