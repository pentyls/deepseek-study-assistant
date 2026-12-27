"""Visual design tokens, fonts, and ttk styling for Study Assistant."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Clean modern dark-slate + crisp academic accent palette
COLORS = {
    "bg_app": "#0F172A",          # Deep slate canvas
    "bg_panel": "#1E293B",        # Elevated card surface
    "bg_panel_alt": "#162033",    # Subtle secondary surface
    "bg_input": "#0B1220",        # Input / preview well
    "bg_code": "#0B1120",         # Code block surface
    "bg_thinking": "#17253B",     # Thinking process box surface
    "border": "#334155",          # Crisp hairline divider
    "border_focus": "#38BDF8",    # Active sky-blue border
    "text_primary": "#F1F5F9",    # High-contrast readable ink
    "text_secondary": "#94A3B8",  # Muted secondary labels
    "text_thinking": "#CBD5E1",   # Softer reasoning text
    "accent": "#2563EB",          # Primary action blue
    "accent_hover": "#3B82F6",    # Hover blue
    "accent_soft": "#1D4ED8",     # Pressed blue
    "cyan": "#38BDF8",            # Selection / highlight accent
    "success": "#10B981",         # Connected / done indicator
    "warning": "#F59E0B",         # Warning / thinking badge
    "danger": "#EF4444",          # Stop / error button
    "danger_hover": "#F87171",
    "btn_secondary": "#283548",   # Neutral toolbar button
    "btn_secondary_hover": "#374863",
}


def pick_fonts(root: tk.Misc) -> dict[str, str]:
    """Select the crispest available Chinese-capable UI and monospace fonts."""
    available = set(tkfont.families(root))

    if sys.platform == "win32":
        ui_candidates = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "SimHei"]
        mono_candidates = ["Cascadia Mono", "Consolas", "Courier New"]
    elif sys.platform == "darwin":
        ui_candidates = ["PingFang SC", "Hiragino Sans GB", "Helvetica Neue"]
        mono_candidates = ["SF Mono", "Menlo", "Monaco"]
    else:
        ui_candidates = [
            "Noto Sans CJK SC",
            "WenQuanYi Zen Hei",
            "Microsoft YaHei",
            "DejaVu Sans",
            "Sans",
        ]
        mono_candidates = [
            "Noto Sans Mono CJK SC",
            "JetBrains Mono",
            "DejaVu Sans Mono",
            "Monospace",
        ]

    ui_font = next((f for f in ui_candidates if f in available), "TkDefaultFont")
    mono_font = next((f for f in mono_candidates if f in available), "TkFixedFont")
    return {"ui": ui_font, "mono": mono_font}


def apply_theme(root: tk.Tk) -> dict[str, str]:
    """Configure ttk theme and return chosen font families."""
    fonts = pick_fonts(root)
    ui_font = fonts["ui"]

    root.configure(bg=COLORS["bg_app"])
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    style.configure(
        ".",
        background=COLORS["bg_app"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10),
        borderwidth=0,
        focuscolor=COLORS["cyan"],
    )

    style.configure("App.TFrame", background=COLORS["bg_app"])
    style.configure("Panel.TFrame", background=COLORS["bg_panel"])
    style.configure("Alt.TFrame", background=COLORS["bg_panel_alt"])

    style.configure(
        "Title.TLabel",
        background=COLORS["bg_app"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 12, "bold"),
    )
    style.configure(
        "PanelTitle.TLabel",
        background=COLORS["bg_panel"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10, "bold"),
    )
    style.configure(
        "Muted.TLabel",
        background=COLORS["bg_panel"],
        foreground=COLORS["text_secondary"],
        font=(ui_font, 9),
    )
    style.configure(
        "Status.TLabel",
        background=COLORS["bg_panel_alt"],
        foreground=COLORS["text_secondary"],
        font=(ui_font, 9),
    )

    # Primary CTA button
    style.configure(
        "Primary.TButton",
        background=COLORS["accent"],
        foreground="#FFFFFF",
        font=(ui_font, 10, "bold"),
        padding=(14, 7),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Primary.TButton",
        background=[
            ("disabled", "#334155"),
            ("pressed", COLORS["accent_soft"]),
            ("active", COLORS["accent_hover"]),
        ],
        foreground=[("disabled", "#64748B")],
    )

    # Secondary neutral button
    style.configure(
        "Secondary.TButton",
        background=COLORS["btn_secondary"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 9),
        padding=(11, 7),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Secondary.TButton",
        background=[
            ("disabled", "#1E293B"),
            ("active", COLORS["btn_secondary_hover"]),
        ],
        foreground=[("disabled", "#64748B")],
    )

    # Danger / Stop button
    style.configure(
        "Danger.TButton",
        background=COLORS["danger"],
        foreground="#FFFFFF",
        font=(ui_font, 9, "bold"),
        padding=(11, 7),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Danger.TButton",
        background=[("disabled", "#334155"), ("active", COLORS["danger_hover"])],
        foreground=[("disabled", "#64748B")],
    )

    # Checkbutton on toolbar
    style.configure(
        "Toolbar.TCheckbutton",
        background=COLORS["bg_panel"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 9),
        indicatorbackground=COLORS["bg_input"],
        indicatorforeground=COLORS["cyan"],
    )
    style.map(
        "Toolbar.TCheckbutton",
        background=[("active", COLORS["bg_panel"])],
        foreground=[("active", "#FFFFFF")],
    )

    # Entry / Combobox
    style.configure(
        "Dark.TEntry",
        fieldbackground=COLORS["bg_input"],
        foreground=COLORS["text_primary"],
        insertcolor=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        padding=(8, 6),
    )
    style.configure(
        "Dark.TCombobox",
        fieldbackground=COLORS["bg_input"],
        background=COLORS["btn_secondary"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        padding=(6, 5),
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", COLORS["bg_input"])],
        foreground=[("readonly", COLORS["text_primary"])],
    )

    # Scrollbar
    style.configure(
        "Dark.Vertical.TScrollbar",
        background=COLORS["btn_secondary"],
        troughcolor=COLORS["bg_input"],
        bordercolor=COLORS["bg_input"],
        darkcolor=COLORS["btn_secondary"],
        lightcolor=COLORS["btn_secondary"],
        arrowcolor=COLORS["text_secondary"],
        relief="flat",
        borderwidth=0,
        width=10,
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", COLORS["btn_secondary_hover"])],
    )

    # PanedWindow sash
    style.configure("Dark.TPanedwindow", background=COLORS["bg_app"])
    return fonts
