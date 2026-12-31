"""Floating Mini Capsule + Expandable Card UI for DeepSeek Study Assistant.

Option 4 layout:
- Collapsed state: ultra-compact frameless floating capsule (~296 x 38 px)
- Expanded state: sleek compact card (~390 x 470 px, drag-resizable) with a
  36px thumbnail strip (click to view full image), streaming Markdown +
  Thinking + clickable Web Search citations, and supplementary prompt bar.
- Supports adjustable window opacity (100% / 88% / 75%) and global boss-key
  quick show/hide (`Ctrl+Alt+H`) alongside global capture (`Ctrl+Alt+S`).
"""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Optional

from PIL import Image, ImageTk

from ..capture import (
    CaptureError,
    capture_virtual_screen,
    grab_clipboard_image,
    load_image_file,
)
from ..config import AppConfig, OPACITY_PRESETS, load_config, save_config
from ..deepseek_client import Citation, DeepSeekAPIError, DeepSeekClient, TokenUsage
from ..hotkey import GlobalHotkeyManager, format_hotkey_display
from .markdown_view import configure_markdown_tags, render_solution
from .overlay import SnippingOverlay
from .settings_dialog import SettingsDialog
from .theme import COLORS, apply_theme

CAPSULE_WIDTH = 312
CAPSULE_HEIGHT = 40
DEFAULT_CARD_WIDTH = 396
DEFAULT_CARD_HEIGHT = 480
MIN_CARD_WIDTH = 320
MIN_CARD_HEIGHT = 310


class _PillButton(tk.Label):
    """Lightweight flat pill button for the frameless capsule bar."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Any,
        font: tuple[Any, ...],
        bg: str = COLORS["btn_secondary"],
        fg: str = COLORS["text_primary"],
        hover_bg: str = COLORS["btn_secondary_hover"],
        padx: int = 8,
        pady: int = 3,
    ) -> None:
        super().__init__(
            parent,
            text=text,
            font=font,
            bg=bg,
            fg=fg,
            padx=padx,
            pady=pady,
            cursor="hand2",
        )
        self._command = command
        self._bg = bg
        self._fg = fg
        self._hover_bg = hover_bg
        self._disabled = False

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def set_colors(self, bg: str, fg: str, hover_bg: str) -> None:
        self._bg = bg
        self._fg = fg
        self._hover_bg = hover_bg
        if not self._disabled:
            self.configure(bg=bg, fg=fg)

    def set_disabled(self, disabled: bool) -> None:
        self._disabled = disabled
        if disabled:
            self.configure(bg="#1E293B", fg="#475569", cursor="arrow")
        else:
            self.configure(bg=self._bg, fg=self._fg, cursor="hand2")

    def _on_enter(self, _event: tk.Event) -> None:
        if not self._disabled:
            self.configure(bg=self._hover_bg)

    def _on_leave(self, _event: tk.Event) -> None:
        if not self._disabled:
            self.configure(bg=self._bg)

    def _on_click(self, _event: tk.Event) -> None:
        if not self._disabled and callable(self._command):
            self._command()


class StudyAssistantWindow(tk.Tk):
    """Compact floating capsule that expands into a sleek DeepSeek answer card."""

    def __init__(
        self,
        config_path: Optional[Path] = None,
        config_override: Optional[AppConfig] = None,
        enable_global_hotkey: bool = True,
        start_expanded: bool = False,
    ) -> None:
        super().__init__()
        self._config_path = config_path
        self.config_data: AppConfig = (
            config_override.normalized()
            if config_override is not None
            else load_config(config_path)
        )
        self._enable_global_hotkey = enable_global_hotkey

        self.title("DeepSeek 截屏学习助手")
        self.fonts = apply_theme(self)

        # Frameless floating window
        self.overrideredirect(True)

        # Window layout / drag / resize state
        self._expanded = False
        self._hidden_by_toggle = False
        self._last_visible_opacity = (
            self.config_data.opacity if self.config_data.opacity > 0.05 else 0.85
        )
        self._card_width = DEFAULT_CARD_WIDTH
        self._card_height = DEFAULT_CARD_HEIGHT
        self._drag_offset_x = 0
        self._drag_offset_y = 0
        self._resize_start_x = 0
        self._resize_start_y = 0
        self._resize_start_w = DEFAULT_CARD_WIDTH
        self._resize_start_h = DEFAULT_CARD_HEIGHT

        # Runtime solve state
        self._current_image: Optional[Image.Image] = None
        self._thumb_photo: Optional[ImageTk.PhotoImage] = None
        self._zoom_window: Optional[tk.Toplevel] = None
        self._zoom_photo: Optional[ImageTk.PhotoImage] = None
        self._overlay: Optional[SnippingOverlay] = None

        self._event_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._cancel_event: Optional[threading.Event] = None
        self._is_streaming = False
        self._stream_start_time = 0.0
        self._reasoning_buffer = ""
        self._answer_buffer = ""
        self._citations: list[Citation] = []
        self._status_hint = ""
        self._last_usage: Optional[TokenUsage] = None
        self._render_dirty = False
        self._poll_after_id: Optional[str] = None
        self._copy_after_id: Optional[str] = None

        # Tk control vars
        self.thinking_var = tk.BooleanVar(value=self.config_data.thinking_enabled)
        self.web_search_var = tk.BooleanVar(value=self.config_data.web_search_enabled)
        self.show_thinking_var = tk.BooleanVar(value=True)
        self.topmost_var = tk.BooleanVar(value=self.config_data.always_on_top)
        self.note_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="就绪")
        self.usage_var = tk.StringVar(value="")
        self.image_meta_var = tk.StringVar(value="未截屏")

        self._build_ui()
        self._position_initial_capsule()
        self._apply_window_attributes()
        self._bind_local_shortcuts()

        if start_expanded:
            self.set_expanded(True)

        # Global hotkeys: capture (Ctrl+Alt+S) & show/hide toggle (Ctrl+Alt+H)
        self._hotkey_manager = GlobalHotkeyManager()
        if self._enable_global_hotkey:
            self._register_global_hotkeys()
        else:
            self._update_idle_status()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_events()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        ui_font = self.fonts["ui"]
        mono_font = self.fonts["mono"]

        # Outer 1px border frame
        self.outer_frame = tk.Frame(
            self,
            bg=COLORS["bg_app"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.outer_frame.pack(fill=tk.BOTH, expand=True)

        # ============== 1. Top Floating Capsule Bar (always visible) ==============
        self.capsule_bar = tk.Frame(self.outer_frame, bg=COLORS["bg_panel"], height=CAPSULE_HEIGHT)
        self.capsule_bar.pack(fill=tk.X)
        self.capsule_bar.pack_propagate(False)

        # Drag handle
        self.drag_grip = tk.Label(
            self.capsule_bar,
            text="⋮⋮",
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 9, "bold"),
            padx=6,
            cursor="fleur",
        )
        self.drag_grip.pack(side=tk.LEFT, fill=tk.Y)

        for drag_widget in (self.capsule_bar, self.drag_grip):
            drag_widget.bind("<ButtonPress-1>", self._on_drag_start)
            drag_widget.bind("<B1-Motion>", self._on_drag_move)

        # Primary capture pill
        self.capture_btn = _PillButton(
            self.capsule_bar,
            text="✂ 截屏",
            command=self.start_capture,
            font=(ui_font, 9, "bold"),
            bg=COLORS["accent"],
            fg="#FFFFFF",
            hover_bg=COLORS["accent_hover"],
            padx=10,
            pady=3,
        )
        self.capture_btn.pack(side=tk.LEFT, padx=(2, 5), pady=5)

        # Web search toggle pill
        self.web_btn = _PillButton(
            self.capsule_bar,
            text="联网",
            command=self.toggle_web_search,
            font=(ui_font, 8, "bold"),
            padx=7,
            pady=3,
        )
        self.web_btn.pack(side=tk.LEFT, padx=(0, 4), pady=5)

        # Thinking toggle pill
        self.think_btn = _PillButton(
            self.capsule_bar,
            text="思考",
            command=self.toggle_thinking,
            font=(ui_font, 8, "bold"),
            padx=7,
            pady=3,
        )
        self.think_btn.pack(side=tk.LEFT, padx=(0, 4), pady=5)

        # Opacity cycle pill
        self.opacity_btn = _PillButton(
            self.capsule_bar,
            text="◐",
            command=self.cycle_opacity,
            font=(ui_font, 9),
            padx=6,
            pady=3,
        )
        self.opacity_btn.pack(side=tk.LEFT, padx=(0, 4), pady=5)

        # Right-side utility pills: Close, Expand/Collapse, Settings
        self.close_btn = _PillButton(
            self.capsule_bar,
            text="×",
            command=self._on_close,
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            hover_bg=COLORS["danger"],
            padx=7,
            pady=2,
        )
        self.close_btn.pack(side=tk.RIGHT, padx=(2, 4), pady=5)

        self.expand_btn = _PillButton(
            self.capsule_bar,
            text="▾",
            command=self.toggle_expanded,
            font=(ui_font, 9, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            hover_bg=COLORS["btn_secondary"],
            padx=6,
            pady=2,
        )
        self.expand_btn.pack(side=tk.RIGHT, padx=(2, 0), pady=5)

        self.settings_btn = _PillButton(
            self.capsule_bar,
            text="⚙",
            command=self.open_settings,
            font=(ui_font, 9),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            hover_bg=COLORS["btn_secondary"],
            padx=6,
            pady=2,
        )
        self.settings_btn.pack(side=tk.RIGHT, padx=(2, 0), pady=5)

        self._refresh_toggle_pills()

        # ============== 2. Expandable Card Body (hidden when collapsed) ==============
        self.card_body = tk.Frame(self.outer_frame, bg=COLORS["bg_app"])

        # Divider below capsule bar
        tk.Frame(self.card_body, height=1, bg=COLORS["border"]).pack(fill=tk.X)

        # ---- Bottom Status + Resize Strip (packed BEFORE expanding text) ----
        status_row = tk.Frame(self.card_body, bg=COLORS["bg_panel_alt"], height=24)
        status_row.pack(side=tk.BOTTOM, fill=tk.X)
        status_row.pack_propagate(False)
        tk.Frame(self.card_body, height=1, bg=COLORS["border"]).pack(side=tk.BOTTOM, fill=tk.X)

        self.resize_grip = tk.Label(
            status_row,
            text="◢",
            bg=COLORS["bg_panel_alt"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 8),
            padx=5,
            cursor="sizing",
        )
        self.resize_grip.pack(side=tk.RIGHT, fill=tk.Y)
        self.resize_grip.bind("<ButtonPress-1>", self._on_resize_start)
        self.resize_grip.bind("<B1-Motion>", self._on_resize_move)

        tk.Label(
            status_row,
            textvariable=self.usage_var,
            bg=COLORS["bg_panel_alt"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 8),
            padx=4,
        ).pack(side=tk.RIGHT)

        tk.Label(
            status_row,
            textvariable=self.status_var,
            bg=COLORS["bg_panel_alt"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 8),
            anchor="w",
            padx=8,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # ---- Slim Supplementary Prompt Row ----
        prompt_bar = tk.Frame(self.card_body, bg=COLORS["bg_panel"], padx=8, pady=6)
        prompt_bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.resolve_btn = _PillButton(
            prompt_bar,
            text="重问",
            command=self.solve_current_image,
            font=(ui_font, 8, "bold"),
            bg=COLORS["accent"],
            fg="#FFFFFF",
            hover_bg=COLORS["accent_hover"],
            padx=10,
            pady=4,
        )
        self.resolve_btn.pack(side=tk.RIGHT, padx=(6, 0))
        self.resolve_btn.set_disabled(True)

        self.note_entry = ttk.Entry(prompt_bar, textvariable=self.note_var, style="Dark.TEntry")
        self.note_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.note_entry.bind("<Return>", lambda _e: self.solve_current_image())

        # ---- Slim 34px Screenshot Strip + Quick Actions ----
        strip = tk.Frame(self.card_body, bg=COLORS["bg_panel_alt"], height=36, padx=8)
        strip.pack(fill=tk.X)
        strip.pack_propagate(False)

        self.thumb_label = tk.Label(
            strip,
            text="无图",
            bg=COLORS["bg_input"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 8),
            width=6,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.thumb_label.pack(side=tk.LEFT, pady=5)
        self.thumb_label.bind("<Button-1>", lambda _e: self._open_image_zoom())

        tk.Label(
            strip,
            textvariable=self.image_meta_var,
            bg=COLORS["bg_panel_alt"],
            fg=COLORS["text_secondary"],
            font=(ui_font, 8),
            padx=6,
        ).pack(side=tk.LEFT)

        # Compact right buttons on strip: Copy, Stop, Fold Thinking, Open, Paste
        self.copy_btn = _PillButton(
            strip,
            text="复制",
            command=self.copy_answer,
            font=(ui_font, 8),
            padx=7,
            pady=2,
        )
        self.copy_btn.pack(side=tk.RIGHT, padx=(4, 0), pady=6)
        self.copy_btn.set_disabled(True)

        self.stop_btn = _PillButton(
            strip,
            text="停止",
            command=self.stop_generation,
            font=(ui_font, 8, "bold"),
            bg=COLORS["danger"],
            fg="#FFFFFF",
            hover_bg=COLORS["danger_hover"],
            padx=7,
            pady=2,
        )
        self.stop_btn.pack(side=tk.RIGHT, padx=(4, 0), pady=6)
        self.stop_btn.set_disabled(True)

        self.fold_think_btn = _PillButton(
            strip,
            text="显思",
            command=self._toggle_show_thinking,
            font=(ui_font, 8),
            padx=6,
            pady=2,
        )
        self.fold_think_btn.pack(side=tk.RIGHT, padx=(4, 0), pady=6)

        self.open_btn = _PillButton(
            strip,
            text="打开",
            command=self.open_image_dialog,
            font=(ui_font, 8),
            padx=6,
            pady=2,
        )
        self.open_btn.pack(side=tk.RIGHT, padx=(4, 0), pady=6)

        self.paste_btn = _PillButton(
            strip,
            text="粘贴",
            command=self.paste_from_clipboard,
            font=(ui_font, 8),
            padx=6,
            pady=2,
        )
        self.paste_btn.pack(side=tk.RIGHT, padx=(4, 0), pady=6)

        tk.Frame(self.card_body, height=1, bg=COLORS["border"]).pack(fill=tk.X)

        # ---- Main Answer Text Area ----
        answer_wrap = tk.Frame(self.card_body, bg=COLORS["bg_input"])
        answer_wrap.pack(fill=tk.BOTH, expand=True)

        self.answer_text = tk.Text(
            answer_wrap,
            wrap=tk.WORD,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            selectbackground="#1D4ED8",
            selectforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=12,
            pady=10,
            state=tk.DISABLED,
            font=(ui_font, 9),
        )
        scrollbar = ttk.Scrollbar(
            answer_wrap,
            orient=tk.VERTICAL,
            command=self.answer_text.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.answer_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.answer_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        configure_markdown_tags(self.answer_text, ui_font=ui_font, mono_font=mono_font)
        self._show_welcome_message()

    def _position_initial_capsule(self) -> None:
        screen_w = self.winfo_screenwidth()
        x = max(16, screen_w - CAPSULE_WIDTH - 24)
        y = 24
        self.geometry(f"{CAPSULE_WIDTH}x{CAPSULE_HEIGHT}+{x}+{y}")

    def _apply_window_attributes(self) -> None:
        try:
            self.attributes("-topmost", bool(self.topmost_var.get()))
        except tk.TclError:
            pass
        try:
            self.attributes("-alpha", float(self.config_data.opacity))
        except tk.TclError:
            pass

    def _refresh_toggle_pills(self) -> None:
        # Web search pill
        if self.web_search_var.get():
            self.web_btn.set_colors("#0284C7", "#FFFFFF", "#0EA5E9")
        else:
            self.web_btn.set_colors(
                COLORS["btn_secondary"], COLORS["text_secondary"], COLORS["btn_secondary_hover"]
            )

        # Thinking pill
        if self.thinking_var.get():
            self.think_btn.set_colors("#4F46E5", "#FFFFFF", "#6366F1")
        else:
            self.think_btn.set_colors(
                COLORS["btn_secondary"], COLORS["text_secondary"], COLORS["btn_secondary_hover"]
            )

        # Opacity pill indicator
        pct = int(round(self.config_data.opacity * 100))
        if pct < 95:
            self.opacity_btn.set_colors("#0F766E", "#CCFBF1", "#14B8A6")
        else:
            self.opacity_btn.set_colors(
                COLORS["btn_secondary"], COLORS["text_secondary"], COLORS["btn_secondary_hover"]
            )

    def _show_welcome_message(self) -> None:
        self.answer_text.configure(state=tk.NORMAL)
        self.answer_text.delete("1.0", tk.END)
        cap_hk = format_hotkey_display(self.config_data.hotkey)
        tog_hk = format_hotkey_display(self.config_data.toggle_hotkey)
        key_hint = (
            "API Key 已就绪，随时截屏解题。"
            if self.config_data.effective_api_key()
            else "请先点击「⚙」填写 DeepSeek API Key。"
        )
        welcome = (
            f"• {cap_hk} 或点「✂ 截屏」框选题目\n"
            f"• Ctrl+V 直接粘贴剪贴板截图\n"
            f"• {tog_hk} 快速隐藏/显示悬浮窗\n"
            f"• 点「联网」开启 DeepSeek 联网搜题\n"
            f"• 点「◐」切换窗口透明度，按 Esc 收起胶囊\n\n"
            f"{key_hint}\n"
        )
        self.answer_text.insert(tk.END, welcome, ("placeholder",))
        self.answer_text.configure(state=tk.DISABLED)

    def _bind_local_shortcuts(self) -> None:
        self.bind("<Control-v>", lambda _e: self.paste_from_clipboard())
        self.bind("<Control-V>", lambda _e: self.paste_from_clipboard())
        self.bind("<Control-o>", lambda _e: self.open_image_dialog())
        self.bind("<Control-O>", lambda _e: self.open_image_dialog())
        self.bind("<Control-Shift-S>", lambda _e: self.start_capture())
        self.bind("<Control-MouseWheel>", self._on_ctrl_wheel)
        self.bind("<Control-Button-4>", lambda _e: self.adjust_opacity(0.05))
        self.bind("<Control-Button-5>", lambda _e: self.adjust_opacity(-0.05))
        self.bind("<Escape>", self._on_escape)

    def _on_ctrl_wheel(self, event: tk.Event) -> None:
        delta = 0.05 if getattr(event, "delta", 0) > 0 else -0.05
        self.adjust_opacity(delta)

    def _on_escape(self, _event: tk.Event) -> None:
        if self._is_streaming:
            self.stop_generation()
        elif self._expanded:
            self.set_expanded(False)

    # ------------------------------------------------------------------
    # Capsule Drag, Resize, Expand/Collapse, Opacity, Quick Show/Hide
    # ------------------------------------------------------------------
    def _on_drag_start(self, event: tk.Event) -> None:
        self._drag_offset_x = event.x_root - self.winfo_x()
        self._drag_offset_y = event.y_root - self.winfo_y()

    def _on_drag_move(self, event: tk.Event) -> None:
        new_x = event.x_root - self._drag_offset_x
        new_y = event.y_root - self._drag_offset_y
        self.geometry(f"+{new_x}+{new_y}")

    def _on_resize_start(self, event: tk.Event) -> None:
        self._resize_start_x = event.x_root
        self._resize_start_y = event.y_root
        self._resize_start_w = self.winfo_width()
        self._resize_start_h = self.winfo_height()

    def _on_resize_move(self, event: tk.Event) -> None:
        if not self._expanded:
            return
        dx = event.x_root - self._resize_start_x
        dy = event.y_root - self._resize_start_y
        new_w = max(MIN_CARD_WIDTH, self._resize_start_w + dx)
        new_h = max(MIN_CARD_HEIGHT, self._resize_start_h + dy)
        self._card_width = new_w
        self._card_height = new_h
        self.geometry(f"{new_w}x{new_h}+{self.winfo_x()}+{self.winfo_y()}")

    def set_expanded(self, expanded: bool) -> None:
        """Switch between the mini capsule and the expanded compact answer card."""
        if self._expanded == expanded:
            return
        self._expanded = expanded
        x = self.winfo_x()
        y = self.winfo_y()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()

        if expanded:
            self.card_body.pack(fill=tk.BOTH, expand=True)
            self.expand_btn.configure(text="▴")
            w = max(MIN_CARD_WIDTH, self._card_width)
            h = max(MIN_CARD_HEIGHT, self._card_height)
            # Keep expanded card inside screen bounds
            if x + w > screen_w - 8:
                x = max(8, screen_w - w - 12)
            if y + h > screen_h - 32:
                y = max(8, screen_h - h - 40)
            self.geometry(f"{w}x{h}+{x}+{y}")
        else:
            self.card_body.pack_forget()
            self.expand_btn.configure(text="▾")
            self.geometry(f"{CAPSULE_WIDTH}x{CAPSULE_HEIGHT}+{x}+{y}")

    def toggle_expanded(self) -> None:
        self.set_expanded(not self._expanded)

    def toggle_visibility(self) -> None:
        """Boss-key quick show/hide; also restores visibility if opacity was set to 0%."""
        if self._hidden_by_toggle or self.config_data.opacity <= 0.02:
            self._hidden_by_toggle = False
            if self.config_data.opacity <= 0.02:
                self.set_opacity(self._last_visible_opacity)
            self.deiconify()
            self.lift()
            self._apply_window_attributes()
        else:
            self._hidden_by_toggle = True
            self.withdraw()

    def set_opacity(self, value: float) -> None:
        """Set window opacity in [0.0, 1.0] (0% = fully transparent)."""
        clamped = round(max(0.0, min(1.0, float(value))), 2)
        if clamped > 0.05:
            self._last_visible_opacity = clamped
        self.config_data.opacity = clamped
        self._apply_window_attributes()
        self._refresh_toggle_pills()
        self._persist_config_quietly()
        self.status_var.set(f"不透明度：{int(round(clamped * 100))}%")

    def adjust_opacity(self, delta: float) -> None:
        """Adjust opacity incrementally (e.g. via Ctrl+MouseWheel)."""
        self.set_opacity(self.config_data.opacity + delta)

    def cycle_opacity(self) -> None:
        """Cycle window opacity through 100% -> 65% -> 35% -> 15% -> 0%."""
        current = self.config_data.opacity
        next_val = OPACITY_PRESETS[0]
        for idx, preset in enumerate(OPACITY_PRESETS):
            if abs(current - preset) < 0.04:
                next_val = OPACITY_PRESETS[(idx + 1) % len(OPACITY_PRESETS)]
                break
        else:
            next_val = OPACITY_PRESETS[1]

        self.set_opacity(next_val)

    def toggle_web_search(self) -> None:
        new_val = not self.web_search_var.get()
        self.web_search_var.set(new_val)
        self.config_data.web_search_enabled = new_val
        self._refresh_toggle_pills()
        self._persist_config_quietly()
        self.status_var.set("已开启联网搜索" if new_val else "已关闭联网搜索")

    def toggle_thinking(self) -> None:
        new_val = not self.thinking_var.get()
        self.thinking_var.set(new_val)
        self.config_data.thinking_enabled = new_val
        self._refresh_toggle_pills()
        self._persist_config_quietly()
        self.status_var.set("已开启深度思考" if new_val else "已切换极速模式")

    def _toggle_show_thinking(self) -> None:
        new_val = not self.show_thinking_var.get()
        self.show_thinking_var.set(new_val)
        self.fold_think_btn.configure(text="显思" if new_val else "藏思")
        self._rerender_answer()

    def _persist_config_quietly(self) -> None:
        try:
            save_config(self.config_data, self._config_path)
        except OSError:
            pass

    def _update_idle_status(self) -> None:
        pct = int(round(self.config_data.opacity * 100))
        self.status_var.set(f"就绪 · 透明 {pct}%")

    # ------------------------------------------------------------------
    # Global Hotkeys
    # ------------------------------------------------------------------
    def _register_global_hotkeys(self) -> None:
        bindings: dict[str, Any] = {}
        if self.config_data.hotkey:
            bindings[self.config_data.hotkey] = lambda: self._event_queue.put(("hotkey_capture", None))
        if self.config_data.toggle_hotkey and self.config_data.toggle_hotkey != self.config_data.hotkey:
            bindings[self.config_data.toggle_hotkey] = lambda: self._event_queue.put(("hotkey_toggle", None))

        ok = self._hotkey_manager.start_many(bindings)
        if ok:
            cap = format_hotkey_display(self.config_data.hotkey)
            tog = format_hotkey_display(self.config_data.toggle_hotkey)
            self.status_var.set(f"就绪 · 截屏 {cap} · 显隐 {tog}")
        else:
            self._update_idle_status()

    # ------------------------------------------------------------------
    # Capture, Paste, File Import & Thumbnail Zoom
    # ------------------------------------------------------------------
    def start_capture(self) -> None:
        """Capture the screen and launch the interactive region selection overlay."""
        if self._overlay is not None and self._overlay.winfo_exists():
            return

        if self.config_data.hide_before_capture:
            self.withdraw()
            self.update_idletasks()
            self.after(150, self._open_snipping_overlay)
        else:
            self._open_snipping_overlay()

    def _open_snipping_overlay(self) -> None:
        try:
            snapshot = capture_virtual_screen()
        except CaptureError as exc:
            self._hidden_by_toggle = False
            self.deiconify()
            self.lift()
            self.set_expanded(True)
            self._show_error(str(exc))
            return

        self._overlay = SnippingOverlay(
            self,
            snapshot=snapshot,
            on_captured=self._on_region_captured,
            on_cancelled=self._on_capture_cancelled,
            ui_font=self.fonts["ui"],
        )

    def _on_region_captured(self, cropped: Image.Image) -> None:
        self._overlay = None
        self._hidden_by_toggle = False
        self.deiconify()
        self.lift()
        self._apply_window_attributes()
        self.set_image(cropped, auto_solve=True)

    def _on_capture_cancelled(self) -> None:
        self._overlay = None
        if not self._hidden_by_toggle:
            self.deiconify()
            self.lift()
            self._apply_window_attributes()
        self.status_var.set("已取消截屏")

    def paste_from_clipboard(self) -> None:
        focused = self.focus_get()
        img = grab_clipboard_image()
        if img is None:
            if focused is not self.note_entry:
                self.status_var.set("剪贴板中没有检测到图片")
            return
        self.set_image(img, auto_solve=True)

    def open_image_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="选择题目截图",
            filetypes=[
                ("图片文件", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return
        try:
            img = load_image_file(path)
        except CaptureError as exc:
            self.set_expanded(True)
            self._show_error(str(exc))
            return
        self.set_image(img, auto_solve=True)

    def set_image(self, image: Image.Image, auto_solve: bool = True) -> None:
        """Store `image`, update compact thumbnail strip, expand card, and solve."""
        self._current_image = image.convert("RGB")
        self.image_meta_var.set(f"{self._current_image.width}×{self._current_image.height}")
        self.resolve_btn.set_disabled(False)
        self._update_thumbnail()
        self.set_expanded(True)
        if auto_solve:
            self.solve_current_image()

    def _update_thumbnail(self) -> None:
        if self._current_image is None:
            self.thumb_label.configure(image="", text="无图", width=6)
            return
        thumb = self._current_image.copy()
        thumb.thumbnail((48, 24), Image.Resampling.LANCZOS)
        self._thumb_photo = ImageTk.PhotoImage(thumb)
        self.thumb_label.configure(image=self._thumb_photo, text="", width=thumb.width)

    def _open_image_zoom(self) -> None:
        """Open a lightweight popup showing the full-size captured screenshot."""
        if self._current_image is None:
            return
        if self._zoom_window is not None and self._zoom_window.winfo_exists():
            self._zoom_window.lift()
            return

        win = tk.Toplevel(self)
        win.title(f"截图原图 ({self._current_image.width}×{self._current_image.height})")
        win.configure(bg=COLORS["bg_app"])
        win.attributes("-topmost", True)

        max_w = max(400, int(self.winfo_screenwidth() * 0.75))
        max_h = max(300, int(self.winfo_screenheight() * 0.75))
        disp = self._current_image.copy()
        disp.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        self._zoom_photo = ImageTk.PhotoImage(disp)

        lbl = tk.Label(win, image=self._zoom_photo, bg=COLORS["bg_input"], bd=8)
        lbl.pack()
        lbl.bind("<Button-1>", lambda _e: win.destroy())
        win.bind("<Escape>", lambda _e: win.destroy())
        self._zoom_window = win

    # ------------------------------------------------------------------
    # DeepSeek Streaming Solve Lifecycle
    # ------------------------------------------------------------------
    def solve_current_image(self) -> None:
        if self._current_image is None:
            self.status_var.set("请先截屏或粘贴图片")
            return

        self.set_expanded(True)

        if not self.config_data.effective_api_key():
            self._show_error(
                "尚未配置 DeepSeek API Key。\n请点击顶栏「⚙」填写 API Key，或设置环境变量 DEEPSEEK_API_KEY。"
            )
            return

        if self._is_streaming:
            self.stop_generation()

        self._is_streaming = True
        self._stream_start_time = time.perf_counter()
        self._reasoning_buffer = ""
        self._answer_buffer = ""
        self._citations = []
        self._status_hint = ""
        self._last_usage = None
        self._render_dirty = False

        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self.stop_btn.set_disabled(False)
        self.copy_btn.set_disabled(True)
        self.usage_var.set("")
        mode_tag = "联网+" if self.config_data.web_search_enabled else ""
        self.status_var.set(f"{mode_tag}{self.config_data.model} 识别中...")

        render_solution(
            self.answer_text,
            reasoning="",
            answer="",
            show_thinking=self.show_thinking_var.get(),
            is_streaming=True,
        )

        image_copy = self._current_image.copy()
        user_note = self.note_var.get().strip()
        cfg_snapshot = self.config_data.normalized()

        def worker() -> None:
            client = DeepSeekClient(cfg_snapshot)
            try:
                for chunk in client.stream_solve_image(
                    image=image_copy,
                    user_instruction=user_note,
                    cancel_event=cancel_event,
                ):
                    if cancel_event.is_set():
                        break
                    self._event_queue.put(("chunk", chunk))
                self._event_queue.put(("done", cancel_event.is_set()))
            except DeepSeekAPIError as err:
                self._event_queue.put(("error", str(err)))
            except Exception as exc:
                self._event_queue.put(("error", f"发生未预期错误：{exc}"))

        threading.Thread(target=worker, daemon=True, name="deepseek-stream-worker").start()

    def stop_generation(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
        if self._is_streaming:
            self.status_var.set("正在停止...")

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._event_queue.get_nowait()
                if kind == "hotkey_capture":
                    self.start_capture()
                elif kind == "hotkey_toggle":
                    self.toggle_visibility()
                elif kind == "chunk":
                    if payload.status_hint:
                        self._status_hint = payload.status_hint
                        self.status_var.set(payload.status_hint)
                        if not self._reasoning_buffer and not self._answer_buffer:
                            self._render_dirty = True
                    if payload.reasoning_delta:
                        self._reasoning_buffer += payload.reasoning_delta
                        self._render_dirty = True
                        if not self._answer_buffer and not payload.status_hint:
                            self.status_var.set("深度思考中...")
                    if payload.content_delta:
                        self._answer_buffer += payload.content_delta
                        self._render_dirty = True
                        self.status_var.set("正在输出解答...")
                    if payload.citations:
                        existing_urls = {c.url for c in self._citations}
                        for cit in payload.citations:
                            if cit.url not in existing_urls:
                                self._citations.append(cit)
                                existing_urls.add(cit.url)
                        self._render_dirty = True
                    if payload.usage is not None:
                        self._last_usage = payload.usage
                elif kind == "done":
                    self._finish_stream(cancelled=bool(payload))
                elif kind == "error":
                    self._finish_stream_with_error(str(payload))
        except queue.Empty:
            pass

        if self._render_dirty:
            self._render_dirty = False
            self._rerender_answer()

        if self.winfo_exists():
            self._poll_after_id = self.after(40, self._poll_events)

    def _rerender_answer(self) -> None:
        if not self._reasoning_buffer and not self._answer_buffer and not self._is_streaming:
            return
        render_solution(
            self.answer_text,
            reasoning=self._reasoning_buffer,
            answer=self._answer_buffer,
            citations=self._citations,
            show_thinking=self.show_thinking_var.get(),
            is_streaming=self._is_streaming,
            status_hint=self._status_hint,
        )

    def _finish_stream(self, cancelled: bool) -> None:
        self._is_streaming = False
        self._render_dirty = False
        self.stop_btn.set_disabled(True)
        if self._answer_buffer or self._reasoning_buffer:
            self.copy_btn.set_disabled(False)
        self._rerender_answer()

        elapsed = time.perf_counter() - self._stream_start_time
        if cancelled:
            self.status_var.set(f"已停止 ({elapsed:.1f}s)")
        else:
            self.status_var.set(f"完成 · {elapsed:.1f}s")

        if self._last_usage is not None:
            u = self._last_usage
            parts = [f"{u.total_tokens} tok"]
            searches = u.web_searches + u.image_searches
            if searches > 0:
                parts.insert(0, f"联网{searches}次")
            self.usage_var.set(" · ".join(parts))

    def _finish_stream_with_error(self, message: str) -> None:
        self._is_streaming = False
        self._render_dirty = False
        self.stop_btn.set_disabled(True)
        self._show_error(message)

    def _show_error(self, message: str) -> None:
        self.status_var.set("发生错误")
        self.answer_text.configure(state=tk.NORMAL)
        self.answer_text.delete("1.0", tk.END)
        self.answer_text.insert(tk.END, f"⚠ {message}\n", ("error",))
        self.answer_text.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Settings & Utilities
    # ------------------------------------------------------------------
    def copy_answer(self) -> None:
        text = self._answer_buffer.strip() or self._reasoning_buffer.strip()
        if not text:
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self.copy_btn.configure(text="已复制✓")
        if self._copy_after_id is not None:
            try:
                self.after_cancel(self._copy_after_id)
            except tk.TclError:
                pass
        self._copy_after_id = self.after(
            1500, lambda: self.copy_btn.configure(text="复制") if self.winfo_exists() else None
        )

    def open_settings(self) -> None:
        SettingsDialog(
            parent=self,
            config=self.config_data,
            on_save=self._on_settings_saved,
            fonts=self.fonts,
        )

    def _on_settings_saved(self, new_config: AppConfig) -> None:
        old_hotkeys = (self.config_data.hotkey, self.config_data.toggle_hotkey)
        new_config.always_on_top = bool(self.topmost_var.get())
        self.config_data = new_config.normalized()
        self.thinking_var.set(self.config_data.thinking_enabled)
        self.web_search_var.set(self.config_data.web_search_enabled)
        self._refresh_toggle_pills()
        self._apply_window_attributes()
        try:
            save_config(self.config_data, self._config_path)
            self.status_var.set("设置已保存")
        except OSError as exc:
            messagebox.showwarning("保存失败", f"无法写入配置文件：{exc}", parent=self)

        if self._enable_global_hotkey and (
            self.config_data.hotkey,
            self.config_data.toggle_hotkey,
        ) != old_hotkeys:
            self._register_global_hotkeys()

    def _on_close(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
        for aid in (self._poll_after_id, self._copy_after_id):
            if aid is not None:
                try:
                    self.after_cancel(aid)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._copy_after_id = None
        self._hotkey_manager.stop()
        self.destroy()
