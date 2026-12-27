"""Direct script entry point: `python3 main.py`."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly without installing the package first
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from study_assistant.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
