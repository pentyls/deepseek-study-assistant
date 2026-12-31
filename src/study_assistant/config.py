"""Configuration management for Study Assistant.

Handles persistent JSON user settings alongside `.env` and environment variable
overrides with zero third-party dependencies.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
DEFAULT_HOTKEY = "<ctrl>+<alt>+s"
DEFAULT_TOGGLE_HOTKEY = "<ctrl>+<alt>+h"
DEFAULT_IMAGE_DETAIL = "high"  # "low" | "high" | "original" | "auto"
DEFAULT_THINKING_EFFORT = "high"  # "none" | "low" | "high" | "max"
DEFAULT_OPACITY = 0.96

DEFAULT_SYSTEM_PROMPT = (
    "你是一位耐心、严谨且条理清晰的全学科学习助手。\n"
    "用户会发送一道题目、笔记、图表或代码的屏幕截图（可能附带补充说明）。\n"
    "请你：\n"
    "1. 先准确识别并简述截图中的核心题目或问题（若含公式请清晰写出）；\n"
    "2. 给出清晰、分步骤的解析与推导过程，突出关键思路和易错点；\n"
    "3. 在结尾给出明确的最终答案或结论；\n"
    "4. 如果图片模糊或信息不完整，请如实指出看不清的部分，不要凭空编造。\n"
    "默认使用简洁易读的中文和 Markdown 排版回答。"
)

VALID_EFFORTS = ("none", "low", "high", "max")
VALID_IMAGE_DETAILS = ("auto", "low", "high", "original")
OPACITY_PRESETS = (1.0, 0.65, 0.35, 0.15, 0.0)


def load_dotenv_file(dotenv_path: Path | None = None) -> dict[str, str]:
    """Parse a `.env` file and populate missing keys into `os.environ`."""
    candidates = [dotenv_path] if dotenv_path is not None else [Path.cwd() / ".env"]
    loaded: dict[str, str] = {}
    for path in candidates:
        if path is None or not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key:
                loaded[key] = value
                os.environ.setdefault(key, value)
    return loaded


def get_default_config_dir() -> Path:
    """Return the platform-appropriate user configuration directory."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "study_assistant"


def get_default_config_path() -> Path:
    """Return the default path to the persisted settings JSON file."""
    override = os.environ.get("STUDY_ASSISTANT_CONFIG")
    if override:
        return Path(override).expanduser()
    return get_default_config_dir() / "settings.json"


@dataclass
class AppConfig:
    """Application settings persisted locally."""

    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    thinking_enabled: bool = True
    thinking_effort: str = DEFAULT_THINKING_EFFORT
    web_search_enabled: bool = False
    image_detail: str = DEFAULT_IMAGE_DETAIL
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    hotkey: str = DEFAULT_HOTKEY
    toggle_hotkey: str = DEFAULT_TOGGLE_HOTKEY
    always_on_top: bool = True
    hide_before_capture: bool = True
    opacity: float = DEFAULT_OPACITY
    timeout_seconds: float = 120.0

    def normalized(self) -> "AppConfig":
        """Return a sanitized copy with valid enum/URL/opacity values."""
        effort = self.thinking_effort if self.thinking_effort in VALID_EFFORTS else DEFAULT_THINKING_EFFORT
        detail = self.image_detail if self.image_detail in VALID_IMAGE_DETAILS else DEFAULT_IMAGE_DETAIL
        base_url = (self.base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        model = (self.model or DEFAULT_MODEL).strip()
        hotkey = (self.hotkey or DEFAULT_HOTKEY).strip()
        toggle_hotkey = (self.toggle_hotkey or DEFAULT_TOGGLE_HOTKEY).strip()
        timeout = max(10.0, float(self.timeout_seconds or 120.0))
        try:
            opacity = float(self.opacity)
        except (TypeError, ValueError):
            opacity = DEFAULT_OPACITY
        opacity = max(0.0, min(1.0, opacity))
        return AppConfig(
            api_key=(self.api_key or "").strip(),
            base_url=base_url,
            model=model,
            thinking_enabled=bool(self.thinking_enabled),
            thinking_effort=effort,
            web_search_enabled=bool(self.web_search_enabled),
            image_detail=detail,
            system_prompt=(self.system_prompt or DEFAULT_SYSTEM_PROMPT).strip(),
            hotkey=hotkey,
            toggle_hotkey=toggle_hotkey,
            always_on_top=bool(self.always_on_top),
            hide_before_capture=bool(self.hide_before_capture),
            opacity=round(opacity, 2),
            timeout_seconds=timeout,
        )

    def effective_api_key(self) -> str:
        """Return configured API key, falling back to DEEPSEEK_API_KEY env var."""
        return (self.api_key or os.environ.get("DEEPSEEK_API_KEY", "")).strip()


def load_config(
    config_path: Path | None = None,
    load_env: bool = True,
    dotenv_path: Path | None = None,
) -> AppConfig:
    """Load settings from JSON file and overlay `.env` / environment defaults."""
    if load_env:
        load_dotenv_file(dotenv_path)

    path = config_path or get_default_config_path()
    data: dict[str, Any] = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except (OSError, json.JSONDecodeError):
            data = {}

    cfg = AppConfig(
        api_key=str(data.get("api_key", "")),
        base_url=str(data.get("base_url", os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL))),
        model=str(data.get("model", os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL))),
        thinking_enabled=bool(data.get("thinking_enabled", True)),
        thinking_effort=str(data.get("thinking_effort", DEFAULT_THINKING_EFFORT)),
        web_search_enabled=bool(data.get("web_search_enabled", False)),
        image_detail=str(data.get("image_detail", DEFAULT_IMAGE_DETAIL)),
        system_prompt=str(data.get("system_prompt", DEFAULT_SYSTEM_PROMPT)),
        hotkey=str(data.get("hotkey", os.environ.get("STUDY_ASSISTANT_HOTKEY", DEFAULT_HOTKEY))),
        toggle_hotkey=str(
            data.get(
                "toggle_hotkey",
                os.environ.get("STUDY_ASSISTANT_TOGGLE_HOTKEY", DEFAULT_TOGGLE_HOTKEY),
            )
        ),
        always_on_top=bool(data.get("always_on_top", True)),
        hide_before_capture=bool(data.get("hide_before_capture", True)),
        opacity=float(data.get("opacity", DEFAULT_OPACITY)),
        timeout_seconds=float(data.get("timeout_seconds", 120.0)),
    ).normalized()

    if not cfg.api_key:
        env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if env_key:
            cfg.api_key = env_key

    return cfg


def save_config(config: AppConfig, config_path: Path | None = None) -> Path:
    """Persist settings to JSON with restricted permissions on POSIX systems."""
    path = config_path or get_default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = config.normalized()
    payload = json.dumps(asdict(clean), ensure_ascii=False, indent=2)
    path.write_text(payload, encoding="utf-8")
    if os.name == "posix":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path
