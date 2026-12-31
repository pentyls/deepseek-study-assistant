"""Settings dialog for configuring DeepSeek API, Web Search, opacity, and hotkeys."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from ..config import (
    AppConfig,
    DEFAULT_SYSTEM_PROMPT,
    VALID_EFFORTS,
    VALID_IMAGE_DETAILS,
)
from ..deepseek_client import DeepSeekClient
from .theme import COLORS


class SettingsDialog(tk.Toplevel):
    """Modal dialog for editing and testing Study Assistant settings."""

    def __init__(
        self,
        parent: tk.Misc,
        config: AppConfig,
        on_save: Callable[[AppConfig], None],
        fonts: dict[str, str],
    ) -> None:
        super().__init__(parent)
        self._on_save = on_save
        self._fonts = fonts

        self.title("设置 · DeepSeek 学习助手")
        self.configure(bg=COLORS["bg_app"])
        self.resizable(True, True)
        self.minsize(540, 610)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self.transient(parent)

        # Bound Tk variables
        self.api_key_var = tk.StringVar(value=config.api_key)
        self.show_key_var = tk.BooleanVar(value=False)
        self.base_url_var = tk.StringVar(value=config.base_url)
        self.model_var = tk.StringVar(value=config.model)
        self.thinking_var = tk.BooleanVar(value=config.thinking_enabled)
        self.effort_var = tk.StringVar(value=config.thinking_effort)
        self.web_search_var = tk.BooleanVar(value=config.web_search_enabled)
        self.detail_var = tk.StringVar(value=config.image_detail)
        self.hotkey_var = tk.StringVar(value=config.hotkey)
        self.toggle_hotkey_var = tk.StringVar(value=config.toggle_hotkey)
        self.opacity_var = tk.IntVar(value=int(round(config.opacity * 100)))
        self.hide_capture_var = tk.BooleanVar(value=config.hide_before_capture)
        self.timeout_var = tk.StringVar(value=str(int(config.timeout_seconds)))

        self._build_ui(config)

        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()
        self.focus_set()

    def _build_ui(self, config: AppConfig) -> None:
        ui_font = self._fonts["ui"]
        outer = ttk.Frame(self, style="App.TFrame", padding=16)
        outer.pack(fill=tk.BOTH, expand=True)

        card = ttk.Frame(outer, style="Panel.TFrame", padding=16)
        card.pack(fill=tk.BOTH, expand=True)
        card.columnconfigure(1, weight=1)

        row = 0
        ttk.Label(card, text="DeepSeek API 与功能配置", style="PanelTitle.TLabel").grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 10)
        )

        # API Key
        row += 1
        ttk.Label(card, text="API Key：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        self.api_key_entry = ttk.Entry(
            card, textvariable=self.api_key_var, show="•", style="Dark.TEntry"
        )
        self.api_key_entry.grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Checkbutton(
            card,
            text="显示",
            variable=self.show_key_var,
            command=self._toggle_key_visibility,
            style="Toolbar.TCheckbutton",
        ).grid(row=row, column=2, sticky="w", padx=(8, 0))

        # Base URL
        row += 1
        ttk.Label(card, text="Base URL：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        ttk.Entry(card, textvariable=self.base_url_var, style="Dark.TEntry").grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=4
        )

        # Model
        row += 1
        ttk.Label(card, text="视觉模型：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        ttk.Combobox(
            card,
            textvariable=self.model_var,
            values=("deepseek-flash", "deepseek-v4-flash-vision-exp"),
            style="Dark.TCombobox",
        ).grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)

        # Thinking + Effort
        row += 1
        ttk.Label(card, text="深度思考：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        think_row = ttk.Frame(card, style="Panel.TFrame")
        think_row.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Checkbutton(
            think_row,
            text="启用思考模式",
            variable=self.thinking_var,
            style="Toolbar.TCheckbutton",
        ).pack(side=tk.LEFT)
        ttk.Label(think_row, text="  强度：", style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Combobox(
            think_row,
            textvariable=self.effort_var,
            values=VALID_EFFORTS,
            state="readonly",
            width=8,
            style="Dark.TCombobox",
        ).pack(side=tk.LEFT)

        # Web Search
        row += 1
        ttk.Label(card, text="联网搜索：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        ttk.Checkbutton(
            card,
            text="启用 DeepSeek 服务端联网搜索（支持联网查题、以图搜图与引用来源）",
            variable=self.web_search_var,
            style="Toolbar.TCheckbutton",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=4)

        # Image detail & Timeout
        row += 1
        ttk.Label(card, text="图像细节：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        img_row = ttk.Frame(card, style="Panel.TFrame")
        img_row.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Combobox(
            img_row,
            textvariable=self.detail_var,
            values=VALID_IMAGE_DETAILS,
            state="readonly",
            width=10,
            style="Dark.TCombobox",
        ).pack(side=tk.LEFT)
        ttk.Label(img_row, text="   超时(秒)：", style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Entry(img_row, textvariable=self.timeout_var, width=8, style="Dark.TEntry").pack(
            side=tk.LEFT
        )

        # Opacity slider (0% - 100%)
        row += 1
        ttk.Label(card, text="窗口不透明度：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        op_row = ttk.Frame(card, style="Panel.TFrame")
        op_row.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        self.opacity_label = ttk.Label(
            op_row, text=f"{self.opacity_var.get()}%", style="Muted.TLabel", width=5
        )
        scale = tk.Scale(
            op_row,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.opacity_var,
            showvalue=False,
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            troughcolor=COLORS["bg_input"],
            activebackground=COLORS["cyan"],
            highlightthickness=0,
            bd=0,
            command=lambda val: self.opacity_label.configure(text=f"{int(float(val))}%"),
        )
        scale.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.opacity_label.pack(side=tk.LEFT, padx=(8, 0))

        # Capture Hotkey
        row += 1
        ttk.Label(card, text="截屏快捷键：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        ttk.Entry(card, textvariable=self.hotkey_var, style="Dark.TEntry").grid(
            row=row, column=1, sticky="ew", pady=4
        )
        ttk.Label(card, text="如 F2 / Ctrl+Alt+S", style="Muted.TLabel").grid(
            row=row, column=2, sticky="w", padx=(8, 0)
        )

        # Toggle Show/Hide Hotkey
        row += 1
        ttk.Label(card, text="显隐快捷键：", style="Muted.TLabel").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 8)
        )
        ttk.Entry(card, textvariable=self.toggle_hotkey_var, style="Dark.TEntry").grid(
            row=row, column=1, sticky="ew", pady=4
        )
        ttk.Label(card, text="如 F3 / Ctrl+Alt+H", style="Muted.TLabel").grid(
            row=row, column=2, sticky="w", padx=(8, 0)
        )

        # Hide before capture
        row += 1
        ttk.Checkbutton(
            card,
            text="框选截屏前自动隐藏悬浮窗（避免遮挡题目）",
            variable=self.hide_capture_var,
            style="Toolbar.TCheckbutton",
        ).grid(row=row, column=1, columnspan=2, sticky="w", pady=5)

        # System Prompt
        row += 1
        prompt_head = ttk.Frame(card, style="Panel.TFrame")
        prompt_head.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        ttk.Label(prompt_head, text="系统提示词（System Prompt）", style="PanelTitle.TLabel").pack(
            side=tk.LEFT
        )
        ttk.Button(
            prompt_head,
            text="恢复默认",
            style="Secondary.TButton",
            command=self._reset_prompt,
        ).pack(side=tk.RIGHT)

        row += 1
        self.prompt_text = tk.Text(
            card,
            height=5,
            wrap=tk.WORD,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            font=(ui_font, 9),
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["cyan"],
            padx=8,
            pady=6,
        )
        self.prompt_text.insert("1.0", config.system_prompt)
        self.prompt_text.grid(row=row, column=0, columnspan=3, sticky="nsew", pady=(0, 8))
        card.rowconfigure(row, weight=1)

        # Connection test status line
        row += 1
        self.test_status_var = tk.StringVar(value="")
        self.test_status_label = tk.Label(
            card,
            textvariable=self.test_status_var,
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=490,
        )
        self.test_status_label.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(0, 6))

        # Action buttons
        btn_bar = ttk.Frame(outer, style="App.TFrame")
        btn_bar.pack(fill=tk.X, pady=(10, 0))

        self.test_btn = ttk.Button(
            btn_bar,
            text="测试连接",
            style="Secondary.TButton",
            command=self._run_connection_test,
        )
        self.test_btn.pack(side=tk.LEFT)

        ttk.Button(
            btn_bar, text="取消", style="Secondary.TButton", command=self.destroy
        ).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(
            btn_bar, text="保存设置", style="Primary.TButton", command=self._save
        ).pack(side=tk.RIGHT)

    def _toggle_key_visibility(self) -> None:
        self.api_key_entry.configure(show="" if self.show_key_var.get() else "•")

    def _reset_prompt(self) -> None:
        self.prompt_text.delete("1.0", tk.END)
        self.prompt_text.insert("1.0", DEFAULT_SYSTEM_PROMPT)

    def build_config(self) -> AppConfig:
        """Read current dialog fields into a normalized AppConfig."""
        try:
            timeout = float(self.timeout_var.get().strip() or "120")
        except ValueError:
            timeout = 120.0
        return AppConfig(
            api_key=self.api_key_var.get(),
            base_url=self.base_url_var.get(),
            model=self.model_var.get(),
            thinking_enabled=self.thinking_var.get(),
            thinking_effort=self.effort_var.get(),
            web_search_enabled=self.web_search_var.get(),
            image_detail=self.detail_var.get(),
            system_prompt=self.prompt_text.get("1.0", tk.END).strip(),
            hotkey=self.hotkey_var.get(),
            toggle_hotkey=self.toggle_hotkey_var.get(),
            hide_before_capture=self.hide_capture_var.get(),
            opacity=self.opacity_var.get() / 100.0,
            timeout_seconds=timeout,
        ).normalized()

    def _run_connection_test(self) -> None:
        cfg = self.build_config()
        self.test_btn.configure(state=tk.DISABLED)
        self.test_status_label.configure(fg=COLORS["cyan"])
        self.test_status_var.set("正在连接 DeepSeek API 验证配置...")
        result_box: list[tuple[bool, str]] = []

        def worker() -> None:
            ok, msg, _models = DeepSeekClient(cfg).test_connection()
            result_box.append((ok, msg))

        def poll() -> None:
            if not self.winfo_exists():
                return
            if not result_box:
                self.after(40, poll)
                return
            ok, msg = result_box[0]
            self.test_btn.configure(state=tk.NORMAL)
            self.test_status_label.configure(
                fg=COLORS["success"] if ok else COLORS["danger"]
            )
            self.test_status_var.set(msg)

        threading.Thread(target=worker, daemon=True).start()
        self.after(40, poll)

    def _save(self) -> None:
        cfg = self.build_config()
        self._on_save(cfg)
        self.destroy()
