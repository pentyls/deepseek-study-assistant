"""No-console double-click launcher for Windows (`pythonw.exe`).

Double-click `start.pyw` on Windows to launch the floating capsule directly
without opening a black command prompt window.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _run() -> int:
    try:
        from study_assistant.app import main

        return main()
    except Exception:
        # Show a visible error dialog instead of failing silently under pythonw.exe
        err_text = traceback.format_exc()
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "DeepSeek 学习助手启动失败",
                f"启动时发生错误，请确认已安装依赖（pip install -r requirements.txt）：\n\n{err_text}",
            )
            root.destroy()
        except Exception:
            sys.stderr.write(err_text)
        return 1


if __name__ == "__main__":
    raise SystemExit(_run())
