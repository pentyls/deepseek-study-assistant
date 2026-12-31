"""Fullscreen frameless snipping overlay for interactive region capture.

Displays the captured screen at 100% original brightness (no darkening or black
dimming) with a high-contrast selection border and live pixel size badge.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from PIL import Image, ImageTk

from ..capture import CaptureError, MIN_CROP_SIZE, ScreenSnapshot, crop_image
from .theme import COLORS


class SnippingOverlay(tk.Toplevel):
    """Fullscreen transparent-feel overlay allowing drag-selection without dimming."""

    def __init__(
        self,
        parent: tk.Misc,
        snapshot: ScreenSnapshot,
        on_captured: Callable[[Image.Image], None],
        on_cancelled: Callable[[], None],
        ui_font: str = "TkDefaultFont",
    ) -> None:
        super().__init__(parent)
        self._snapshot = snapshot
        self._on_captured = on_captured
        self._on_cancelled = on_cancelled
        self._ui_font = ui_font

        self._finished = False
        self._start_x: Optional[int] = None
        self._start_y: Optional[int] = None

        # Compute display geometry matching the captured virtual screen or Tk screen
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        disp_w = snapshot.width if snapshot.width >= screen_w else screen_w
        disp_h = snapshot.height if snapshot.height >= screen_h else screen_h
        self._disp_w = max(1, disp_w)
        self._disp_h = max(1, disp_h)

        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{self._disp_w}x{self._disp_h}+{snapshot.left}+{snapshot.top}")
        self.configure(cursor="crosshair")

        # Keep the screenshot at 100% original brightness (zero darkening)
        if (snapshot.image.width, snapshot.image.height) != (self._disp_w, self._disp_h):
            self._screen_display = snapshot.image.resize(
                (self._disp_w, self._disp_h), Image.Resampling.BILINEAR
            )
        else:
            self._screen_display = snapshot.image

        self._screen_photo = ImageTk.PhotoImage(self._screen_display)

        self.canvas = tk.Canvas(
            self,
            width=self._disp_w,
            height=self._disp_h,
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self._screen_photo)

        # Selection graphics items (created lazily on drag)
        self._rect_outer: Optional[int] = None
        self._rect_item: Optional[int] = None
        self._badge_bg: Optional[int] = None
        self._badge_text: Optional[int] = None

        # Event bindings
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", lambda _e: self.cancel())
        self.bind("<Escape>", lambda _e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        # Paint image before showing window to avoid any blank/black flash
        self.update_idletasks()
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass

    def _on_press(self, event: tk.Event) -> None:
        self._start_x = int(event.x)
        self._start_y = int(event.y)
        self._update_selection(self._start_x, self._start_y, self._start_x, self._start_y)

    def _on_drag(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None:
            return
        self._update_selection(self._start_x, self._start_y, int(event.x), int(event.y))

    def _on_release(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None:
            self.cancel()
            return
        self.complete_selection(self._start_x, self._start_y, int(event.x), int(event.y))

    def _update_selection(self, x1: int, y1: int, x2: int, y2: int) -> None:
        left = max(0, min(x1, x2))
        top = max(0, min(y1, y2))
        right = min(self._disp_w, max(x1, x2))
        bottom = min(self._disp_h, max(y1, y2))
        w = right - left
        h = bottom - top

        # Double-contrast border (dark outer + cyan inner) stays crisp on both light and dark screens
        if self._rect_outer is None:
            self._rect_outer = self.canvas.create_rectangle(
                left - 1, top - 1, right + 1, bottom + 1, outline="#0F172A", width=2
            )
            self._rect_item = self.canvas.create_rectangle(
                left, top, right, bottom, outline=COLORS["cyan"], width=2
            )
        else:
            self.canvas.coords(self._rect_outer, left - 1, top - 1, right + 1, bottom + 1)
            self.canvas.coords(self._rect_item, left, top, right, bottom)
            self.canvas.tag_raise(self._rect_outer)
            self.canvas.tag_raise(self._rect_item)

        # Dimension badge near top-left of selection
        scale_x = self._snapshot.image.width / self._disp_w
        scale_y = self._snapshot.image.height / self._disp_h
        phys_w = int(round(w * scale_x))
        phys_h = int(round(h * scale_y))
        badge_str = f" {phys_w} × {phys_h} px "
        badge_x = left
        badge_y = top - 24 if top >= 28 else bottom + 6

        if self._badge_bg is None:
            self._badge_bg = self.canvas.create_rectangle(
                badge_x, badge_y, badge_x + 112, badge_y + 22,
                fill="#0F172A", outline=COLORS["cyan"], width=1,
            )
            self._badge_text = self.canvas.create_text(
                badge_x + 56, badge_y + 11,
                text=badge_str, fill=COLORS["cyan"], font=(self._ui_font, 9, "bold"),
            )
        else:
            self.canvas.coords(self._badge_bg, badge_x, badge_y, badge_x + 112, badge_y + 22)
            self.canvas.coords(self._badge_text, badge_x + 56, badge_y + 11)
            self.canvas.itemconfigure(self._badge_text, text=badge_str)
            self.canvas.tag_raise(self._badge_bg)
            self.canvas.tag_raise(self._badge_text)

    def complete_selection(self, x1: int, y1: int, x2: int, y2: int) -> None:
        """Finalize selection coordinates, crop full-res snapshot, and emit image."""
        if self._finished:
            return
        scale_x = self._snapshot.image.width / self._disp_w
        scale_y = self._snapshot.image.height / self._disp_h
        try:
            cropped = crop_image(
                self._snapshot.image,
                x1,
                y1,
                x2,
                y2,
                scale_x=scale_x,
                scale_y=scale_y,
                min_size=MIN_CROP_SIZE,
            )
        except CaptureError:
            self.cancel()
            return

        self._finished = True
        self._close_overlay()
        self._on_captured(cropped)

    def cancel(self) -> None:
        """Abort capture and restore main window."""
        if self._finished:
            return
        self._finished = True
        self._close_overlay()
        self._on_cancelled()

    def _close_overlay(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass
