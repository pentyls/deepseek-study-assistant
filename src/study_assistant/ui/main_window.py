"""Main floating desktop window for the DeepSeek Screenshot Study Assistant."""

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
from ..config import AppConfig, load_config, save_config
from ..deepseek_client import DeepSeekAPIError, DeepSeekClient, TokenUsage
from ..hotkey import GlobalHotkeyManager, format_hotkey_display
from .markdown_view import configure_markdown_tags, render_solution
from .overlay import SnippingOverlay
from .settings_dialog import SettingsDialog
from .theme import COLORS, apply_theme


class StudyAssistantWindow(tk.Tk):
    """Main floating window: capture screenshots and stream DeepSeek Vision answers."""

    def __init__(
        self,
        config_path: Optional[Path] = None,
        config_override: Optional[AppConfig] = None,
        enable_global_hotkey: bool = True,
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
        self.geometry("1040x680")
        self.minsize(780, 520)

        self.fonts = apply_theme(self)

        # Runtime state
        self._current_image: Optional[Image.Image] = None
        self._preview_photo: Optional[ImageTk.PhotoImage] = None
        self._overlay: Optional[SnippingOverlay] = None

        self._event_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._cancel_event: Optional[threading.Event] = None
        self._is_streaming = False
        self._stream_start_time = 0.0
        self._reasoning_buffer = ""
        self._answer_buffer = ""
        self._last_usage: Optional[TokenUsage] = None
        self._render_dirty = False
        self._poll_after_id: Optional[str] = None
        self._copy_after_id: Optional[str] = None

        # Tk control vars
        self.thinking_var = tk.BooleanVar(value=self.config_data.thinking_enabled)
        self.show_thinking_var = tk.BooleanVar(value=True)
        self.topmost_var = tk.BooleanVar(value=self.config_data.always_on_top)
        self.note_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="就绪")
        self.usage_var = tk.StringVar(value="")
        self.image_meta_var = tk.StringVar(value="尚未截取或导入图片")

        self._build_ui()
        self._apply_topmost()
        self._bind_local_shortcuts()

        # Global hotkey setup
        self._hotkey_manager = GlobalHotkeyManager(self._on_global_hotkey_fired)
        if self._enable_global_hotkey:
            self._register_global_hotkey()
        else:
            self.status_var.set("就绪（点击“框选截屏”或按 Ctrl+V 粘贴图片）")

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_events()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        ui_font = self.fonts["ui"]
        mono_font = self.fonts["mono"]

        # Header & Toolbar container
        top_bar = ttk.Frame(self, style="Panel.TFrame", padding=(14, 10))
        top_bar.pack(fill=tk.X)

        left_actions = ttk.Frame(top_bar, style="Panel.TFrame")
        left_actions.pack(side=tk.LEFT, fill=tk.Y)

        self.capture_btn = ttk.Button(
            left_actions,
            text=f"✂ 框选截屏 ({format_hotkey_display(self.config_data.hotkey)})",
            style="Primary.TButton",
            command=self.start_capture,
        )
        self.capture_btn.pack(side=tk.LEFT)

        self.paste_btn = ttk.Button(
            left_actions,
            text="粘贴图片 (Ctrl+V)",
            style="Secondary.TButton",
            command=self.paste_from_clipboard,
        )
        self.paste_btn.pack(side=tk.LEFT, padx=(8, 0))

        self.open_btn = ttk.Button(
            left_actions,
            text="打开图片",
            style="Secondary.TButton",
            command=self.open_image_dialog,
        )
        self.open_btn.pack(side=tk.LEFT, padx=(8, 0))

        right_actions = ttk.Frame(top_bar, style="Panel.TFrame")
        right_actions.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Checkbutton(
            right_actions,
            text="深度思考",
            variable=self.thinking_var,
            command=self._on_toggle_thinking,
            style="Toolbar.TCheckbutton",
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Checkbutton(
            right_actions,
            text="显示思考",
            variable=self.show_thinking_var,
            command=self._rerender_answer,
            style="Toolbar.TCheckbutton",
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Checkbutton(
            right_actions,
            text="窗口置顶",
            variable=self.topmost_var,
            command=self._on_toggle_topmost,
            style="Toolbar.TCheckbutton",
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.settings_btn = ttk.Button(
            right_actions,
            text="⚙ 设置",
            style="Secondary.TButton",
            command=self.open_settings,
        )
        self.settings_btn.pack(side=tk.LEFT)

        # Hairline separator
        tk.Frame(self, height=1, bg=COLORS["border"]).pack(fill=tk.X)

        # ---- Bottom Status Bar (packed BEFORE expanding workspace so it is always visible) ----
        status_bar = ttk.Frame(self, style="Alt.TFrame", padding=(14, 7))
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(self, height=1, bg=COLORS["border"]).pack(side=tk.BOTTOM, fill=tk.X)

        ttk.Label(status_bar, textvariable=self.status_var, style="Status.TLabel").pack(
            side=tk.LEFT
        )
        ttk.Label(status_bar, textvariable=self.usage_var, style="Status.TLabel").pack(
            side=tk.RIGHT
        )

        # Main split workspace (Left: Screenshot preview + optional prompt | Right: Answer)
        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL, style="Dark.TPanedwindow")
        paned.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        # ---- Left pane ----
        left_pane = ttk.Frame(paned, style="Panel.TFrame", padding=12)
        paned.add(left_pane, weight=4)

        left_header = ttk.Frame(left_pane, style="Panel.TFrame")
        left_header.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(left_header, text="题目截图", style="PanelTitle.TLabel").pack(side=tk.LEFT)
        ttk.Label(left_header, textvariable=self.image_meta_var, style="Muted.TLabel").pack(
            side=tk.RIGHT
        )

        # Preview canvas container
        preview_box = tk.Frame(
            left_pane,
            bg=COLORS["bg_input"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        preview_box.pack(fill=tk.BOTH, expand=True)

        self.preview_canvas = tk.Canvas(
            preview_box,
            bg=COLORS["bg_input"],
            highlightthickness=0,
            bd=0,
        )
        self.preview_canvas.pack(fill=tk.BOTH, expand=True)
        self.preview_canvas.bind("<Configure>", lambda _e: self._refresh_preview())

        # Optional note + re-solve bar
        prompt_area = ttk.Frame(left_pane, style="Panel.TFrame")
        prompt_area.pack(fill=tk.X, pady=(10, 0))

        ttk.Label(
            prompt_area, text="补充说明（可选，按 Enter 重新解答）：", style="Muted.TLabel"
        ).pack(anchor="w", pady=(0, 4))

        prompt_row = ttk.Frame(prompt_area, style="Panel.TFrame")
        prompt_row.pack(fill=tk.X)
        self.note_entry = ttk.Entry(prompt_row, textvariable=self.note_var, style="Dark.TEntry")
        self.note_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.note_entry.bind("<Return>", lambda _e: self.solve_current_image())

        self.resolve_btn = ttk.Button(
            prompt_row,
            text="解答",
            style="Primary.TButton",
            command=self.solve_current_image,
            state=tk.DISABLED,
        )
        self.resolve_btn.pack(side=tk.LEFT, padx=(8, 0))

        # ---- Right pane ----
        right_pane = ttk.Frame(paned, style="Panel.TFrame", padding=12)
        paned.add(right_pane, weight=6)

        right_header = ttk.Frame(right_pane, style="Panel.TFrame")
        right_header.pack(fill=tk.X, pady=(0, 8))

        self.model_badge = tk.Label(
            right_header,
            text=self._model_badge_text(),
            bg="#172554",
            fg="#93C5FD",
            font=(ui_font, 8, "bold"),
            padx=8,
            pady=3,
        )
        ttk.Label(right_header, text="DeepSeek 解析", style="PanelTitle.TLabel").pack(
            side=tk.LEFT
        )
        self.model_badge.pack(side=tk.LEFT, padx=(8, 0))

        self.copy_btn = ttk.Button(
            right_header,
            text="复制解答",
            style="Secondary.TButton",
            command=self.copy_answer,
            state=tk.DISABLED,
        )
        self.copy_btn.pack(side=tk.RIGHT)

        self.stop_btn = ttk.Button(
            right_header,
            text="停止生成",
            style="Danger.TButton",
            command=self.stop_generation,
            state=tk.DISABLED,
        )
        self.stop_btn.pack(side=tk.RIGHT, padx=(0, 8))

        # Scrollable answer viewer
        answer_box = tk.Frame(
            right_pane,
            bg=COLORS["bg_input"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        answer_box.pack(fill=tk.BOTH, expand=True)

        self.answer_text = tk.Text(
            answer_box,
            wrap=tk.WORD,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            selectbackground="#1D4ED8",
            selectforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=14,
            pady=12,
            state=tk.DISABLED,
            font=(ui_font, 10),
        )
        scrollbar = ttk.Scrollbar(
            answer_box,
            orient=tk.VERTICAL,
            command=self.answer_text.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.answer_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.answer_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        configure_markdown_tags(self.answer_text, ui_font=ui_font, mono_font=mono_font)
        self._show_welcome_message()

        # Draw initial empty canvas guidance once geometry settles
        self.after(50, self._refresh_preview)

    def _model_badge_text(self) -> str:
        mode = (
            f"思考:{self.config_data.thinking_effort}"
            if self.config_data.thinking_enabled
            else "极速模式"
        )
        return f"{self.config_data.model} · {mode}"

    def _show_welcome_message(self) -> None:
        self.answer_text.configure(state=tk.NORMAL)
        self.answer_text.delete("1.0", tk.END)
        hotkey_text = format_hotkey_display(self.config_data.hotkey)
        key_hint = (
            "已检测到 DeepSeek API Key，可直接开始截屏解题。"
            if self.config_data.effective_api_key()
            else "提示：请先点击右上角「⚙ 设置」填写 DeepSeek API Key。"
        )
        welcome = (
            "欢迎使用 DeepSeek 截屏学习助手\n\n"
            f"1. 点击左上角「✂ 框选截屏」或随时按全局快捷键 {hotkey_text} 截取屏幕题目；\n"
            "2. 也可以直接按 Ctrl+V 粘贴剪贴板截图，或点击「打开图片」导入本地题目图片；\n"
            "3. 截图将直接发送给 DeepSeek 原生视觉模型（deepseek-flash），流式输出推导过程与最终解答。\n\n"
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
        self.bind("<Escape>", lambda _e: self.stop_generation() if self._is_streaming else None)

    def _apply_topmost(self) -> None:
        try:
            self.attributes("-topmost", bool(self.topmost_var.get()))
        except tk.TclError:
            pass

    def _on_toggle_topmost(self) -> None:
        self.config_data.always_on_top = bool(self.topmost_var.get())
        self._apply_topmost()
        self._persist_config_quietly()

    def _on_toggle_thinking(self) -> None:
        self.config_data.thinking_enabled = bool(self.thinking_var.get())
        self.model_badge.configure(text=self._model_badge_text())
        self._persist_config_quietly()

    def _persist_config_quietly(self) -> None:
        try:
            save_config(self.config_data, self._config_path)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # Global Hotkey
    # ------------------------------------------------------------------
    def _register_global_hotkey(self) -> None:
        ok = self._hotkey_manager.start(self.config_data.hotkey)
        pretty = format_hotkey_display(self.config_data.hotkey)
        self.capture_btn.configure(text=f"✂ 框选截屏 ({pretty})")
        if ok:
            self.status_var.set(f"就绪 · 全局快捷键 {pretty} 已启用")
        else:
            self.status_var.set(f"就绪 · 可点击按钮截屏或 Ctrl+V 粘贴（全局快捷键未激活）")

    def _on_global_hotkey_fired(self) -> None:
        # Marshal from hotkey background thread back onto Tk main thread
        self._event_queue.put(("hotkey_capture", None))

    # ------------------------------------------------------------------
    # Capture, Paste & File Import
    # ------------------------------------------------------------------
    def start_capture(self) -> None:
        """Capture the screen and launch the interactive region selection overlay."""
        if self._overlay is not None and self._overlay.winfo_exists():
            return

        if self.config_data.hide_before_capture:
            self.withdraw()
            self.update_idletasks()
            # Give the window manager a brief moment to hide the window before grabbing pixels
            self.after(160, self._open_snipping_overlay)
        else:
            self._open_snipping_overlay()

    def _open_snipping_overlay(self) -> None:
        try:
            snapshot = capture_virtual_screen()
        except CaptureError as exc:
            self.deiconify()
            self.lift()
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
        self.deiconify()
        self.lift()
        self._apply_topmost()
        self.set_image(cropped, auto_solve=True)

    def _on_capture_cancelled(self) -> None:
        self._overlay = None
        self.deiconify()
        self.lift()
        self._apply_topmost()
        self.status_var.set("已取消截屏")

    def paste_from_clipboard(self) -> None:
        """Import an image directly from the clipboard and solve it."""
        # If focus is in the supplementary note input and clipboard has text, let normal paste run
        focused = self.focus_get()
        img = grab_clipboard_image()
        if img is None:
            if focused is not self.note_entry:
                self.status_var.set("剪贴板中没有检测到图片")
            return
        self.set_image(img, auto_solve=True)

    def open_image_dialog(self) -> None:
        """Open a local PNG/JPEG/WebP image file and solve it."""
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
            self._show_error(str(exc))
            return
        self.set_image(img, auto_solve=True)

    def set_image(self, image: Image.Image, auto_solve: bool = True) -> None:
        """Display `image` in the preview pane and optionally trigger DeepSeek solving."""
        self._current_image = image.convert("RGB")
        self.image_meta_var.set(f"{self._current_image.width} × {self._current_image.height} px")
        self.resolve_btn.configure(state=tk.NORMAL)
        self._refresh_preview()
        if auto_solve:
            self.solve_current_image()

    def _refresh_preview(self) -> None:
        canvas = self.preview_canvas
        canvas.delete("all")
        cw = max(canvas.winfo_width(), 240)
        ch = max(canvas.winfo_height(), 200)

        if self._current_image is None:
            canvas.create_text(
                cw // 2,
                ch // 2,
                text="截屏后将在此预览题目图片\n\n支持框选截屏 / Ctrl+V 粘贴 / 打开本地图片",
                fill=COLORS["text_secondary"],
                font=(self.fonts["ui"], 10),
                justify=tk.CENTER,
            )
            return

        pad = 16
        avail_w = max(40, cw - pad * 2)
        avail_h = max(40, ch - pad * 2)
        img = self._current_image
        ratio = min(avail_w / img.width, avail_h / img.height, 1.0)
        new_w = max(1, int(round(img.width * ratio)))
        new_h = max(1, int(round(img.height * ratio)))
        resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(resized)
        canvas.create_image(cw // 2, ch // 2, anchor=tk.CENTER, image=self._preview_photo)

    # ------------------------------------------------------------------
    # DeepSeek Streaming Solve Lifecycle
    # ------------------------------------------------------------------
    def solve_current_image(self) -> None:
        """Send the current image + optional note to DeepSeek Vision API."""
        if self._current_image is None:
            self.status_var.set("请先截屏或导入一张图片")
            return

        if not self.config_data.effective_api_key():
            self._show_error(
                "尚未配置 DeepSeek API Key。\n请点击右上角「⚙ 设置」填写 API Key，或设置环境变量 DEEPSEEK_API_KEY。"
            )
            return

        # Cancel any in-flight request cleanly
        if self._is_streaming:
            self.stop_generation()

        self._is_streaming = True
        self._stream_start_time = time.perf_counter()
        self._reasoning_buffer = ""
        self._answer_buffer = ""
        self._last_usage = None
        self._render_dirty = False

        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self.stop_btn.configure(state=tk.NORMAL)
        self.copy_btn.configure(state=tk.DISABLED)
        self.usage_var.set("")
        self.status_var.set(f"正在调用 {self.config_data.model} 识图解答...")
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
        """Stop the active streaming response immediately."""
        if self._cancel_event is not None:
            self._cancel_event.set()
        if self._is_streaming:
            self.status_var.set("正在停止生成...")

    def _poll_events(self) -> None:
        """Drain background worker events on the Tk main thread at ~25 FPS."""
        try:
            while True:
                kind, payload = self._event_queue.get_nowait()
                if kind == "hotkey_capture":
                    self.start_capture()
                elif kind == "chunk":
                    if payload.reasoning_delta:
                        self._reasoning_buffer += payload.reasoning_delta
                        self._render_dirty = True
                        if not self._answer_buffer:
                            self.status_var.set("DeepSeek 正在深度思考...")
                    if payload.content_delta:
                        self._answer_buffer += payload.content_delta
                        self._render_dirty = True
                        self.status_var.set("DeepSeek 正在输出解答...")
                    if payload.usage is not None:
                        self._last_usage = payload.usage
                elif kind == "done":
                    cancelled = bool(payload)
                    self._finish_stream(cancelled=cancelled)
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
            show_thinking=self.show_thinking_var.get(),
            is_streaming=self._is_streaming,
        )

    def _finish_stream(self, cancelled: bool) -> None:
        self._is_streaming = False
        self._render_dirty = False
        self.stop_btn.configure(state=tk.DISABLED)
        if self._answer_buffer or self._reasoning_buffer:
            self.copy_btn.configure(state=tk.NORMAL)
        self._rerender_answer()

        elapsed = time.perf_counter() - self._stream_start_time
        if cancelled:
            self.status_var.set(f"已手动停止（耗时 {elapsed:.1f}s）")
        else:
            self.status_var.set(f"解答完成 · 耗时 {elapsed:.1f}s")

        if self._last_usage is not None:
            u = self._last_usage
            parts = [f"输入 {u.prompt_tokens}", f"输出 {u.completion_tokens}"]
            if u.reasoning_tokens:
                parts.insert(1, f"思考 {u.reasoning_tokens}")
            self.usage_var.set(" · ".join(parts) + f"（共 {u.total_tokens} tokens）")

    def _finish_stream_with_error(self, message: str) -> None:
        self._is_streaming = False
        self._render_dirty = False
        self.stop_btn.configure(state=tk.DISABLED)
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
        """Copy the Markdown answer text to the system clipboard."""
        text = self._answer_buffer.strip() or self._reasoning_buffer.strip()
        if not text:
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self.copy_btn.configure(text="已复制 ✓")
        if self._copy_after_id is not None:
            try:
                self.after_cancel(self._copy_after_id)
            except tk.TclError:
                pass
        self._copy_after_id = self.after(
            1500, lambda: self.copy_btn.configure(text="复制解答") if self.winfo_exists() else None
        )

    def open_settings(self) -> None:
        """Open the modal Settings dialog."""
        SettingsDialog(
            parent=self,
            config=self.config_data,
            on_save=self._on_settings_saved,
            fonts=self.fonts,
        )

    def _on_settings_saved(self, new_config: AppConfig) -> None:
        old_hotkey = self.config_data.hotkey
        new_config.always_on_top = bool(self.topmost_var.get())
        self.config_data = new_config.normalized()
        self.thinking_var.set(self.config_data.thinking_enabled)
        self.model_badge.configure(text=self._model_badge_text())
        try:
            save_config(self.config_data, self._config_path)
            self.status_var.set("设置已保存")
        except OSError as exc:
            messagebox.showwarning("保存失败", f"无法写入配置文件：{exc}", parent=self)

        if self._enable_global_hotkey and self.config_data.hotkey != old_hotkey:
            self._register_global_hotkey()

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
