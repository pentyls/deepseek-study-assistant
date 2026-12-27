"""Rich Markdown + Thinking Mode + Web Citations renderer for Tkinter `tk.Text`."""

from __future__ import annotations

import re
import tkinter as tk
import webbrowser
from typing import Iterable, Sequence, Tuple

from ..deepseek_client import Citation
from .theme import COLORS

_INLINE_PATTERN = re.compile(
    r"(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*)"
)


def parse_inline_segments(text: str) -> list[Tuple[str, str]]:
    """Split a line of Markdown into `(segment_text, tag_name)` pairs."""
    segments: list[Tuple[str, str]] = []
    pos = 0
    for match in _INLINE_PATTERN.finditer(text):
        start, end = match.span()
        if start > pos:
            segments.append((text[pos:start], "body"))
        token = match.group(0)
        if token.startswith("`") and token.endswith("`"):
            segments.append((token[1:-1], "inline_code"))
        elif (token.startswith("**") and token.endswith("**")) or (
            token.startswith("__") and token.endswith("__")
        ):
            segments.append((token[2:-2], "bold"))
        elif token.startswith("*") and token.endswith("*"):
            segments.append((token[1:-1], "italic"))
        else:
            segments.append((token, "body"))
        pos = end
    if pos < len(text):
        segments.append((text[pos:], "body"))
    return segments or [("", "body")]


def configure_markdown_tags(text_widget: tk.Text, ui_font: str, mono_font: str) -> None:
    """Register compact, high-readability typography tags on a `tk.Text` widget."""
    text_widget.tag_configure(
        "body",
        font=(ui_font, 9),
        foreground=COLORS["text_primary"],
        spacing1=1,
        spacing3=3,
    )
    text_widget.tag_configure(
        "bold",
        font=(ui_font, 9, "bold"),
        foreground="#FFFFFF",
    )
    text_widget.tag_configure(
        "italic",
        font=(ui_font, 9, "italic"),
        foreground="#E2E8F0",
    )
    text_widget.tag_configure(
        "h1",
        font=(ui_font, 12, "bold"),
        foreground="#FFFFFF",
        spacing1=8,
        spacing3=4,
    )
    text_widget.tag_configure(
        "h2",
        font=(ui_font, 11, "bold"),
        foreground=COLORS["cyan"],
        spacing1=7,
        spacing3=3,
    )
    text_widget.tag_configure(
        "h3",
        font=(ui_font, 10, "bold"),
        foreground="#93C5FD",
        spacing1=5,
        spacing3=2,
    )
    text_widget.tag_configure(
        "inline_code",
        font=(mono_font, 9),
        foreground="#7DD3FC",
        background="#0B1120",
    )
    text_widget.tag_configure(
        "code_block",
        font=(mono_font, 8),
        foreground="#E2E8F0",
        background=COLORS["bg_code"],
        lmargin1=10,
        lmargin2=10,
        rmargin=10,
        spacing1=1,
        spacing3=1,
    )
    text_widget.tag_configure(
        "code_lang",
        font=(mono_font, 8, "bold"),
        foreground="#64748B",
        background=COLORS["bg_code"],
        lmargin1=10,
        lmargin2=10,
        spacing1=4,
    )
    text_widget.tag_configure(
        "quote",
        font=(ui_font, 9, "italic"),
        foreground="#CBD5E1",
        lmargin1=12,
        lmargin2=12,
        background="#162033",
        spacing1=2,
        spacing3=2,
    )
    text_widget.tag_configure(
        "list_item",
        font=(ui_font, 9),
        foreground=COLORS["text_primary"],
        lmargin1=10,
        lmargin2=22,
        spacing1=1,
        spacing3=2,
    )
    text_widget.tag_configure(
        "hr",
        foreground=COLORS["border"],
        spacing1=4,
        spacing3=4,
    )
    text_widget.tag_configure(
        "thinking_header",
        font=(ui_font, 8, "bold"),
        foreground=COLORS["warning"],
        background=COLORS["bg_thinking"],
        lmargin1=8,
        lmargin2=8,
        spacing1=5,
        spacing3=2,
    )
    text_widget.tag_configure(
        "thinking_body",
        font=(ui_font, 8),
        foreground=COLORS["text_thinking"],
        background=COLORS["bg_thinking"],
        lmargin1=10,
        lmargin2=10,
        rmargin=8,
        spacing1=1,
        spacing3=2,
    )
    text_widget.tag_configure(
        "citation_header",
        font=(ui_font, 8, "bold"),
        foreground=COLORS["cyan"],
        spacing1=8,
        spacing3=3,
    )
    text_widget.tag_configure(
        "citation_link",
        font=(ui_font, 8, "underline"),
        foreground="#60A5FA",
        lmargin1=10,
        lmargin2=10,
        spacing1=1,
        spacing3=2,
    )
    text_widget.tag_configure(
        "error",
        font=(ui_font, 9, "bold"),
        foreground="#FCA5A5",
        background="#3B1219",
        lmargin1=8,
        lmargin2=8,
        spacing1=5,
        spacing3=5,
    )
    text_widget.tag_configure(
        "placeholder",
        font=(ui_font, 9),
        foreground=COLORS["text_secondary"],
        spacing1=4,
        spacing3=3,
    )


def _insert_inline(widget: tk.Text, line: str, base_tags: Iterable[str]) -> None:
    base = tuple(base_tags)
    for seg_text, seg_tag in parse_inline_segments(line):
        if seg_tag == "body":
            widget.insert(tk.END, seg_text, base)
        else:
            widget.insert(tk.END, seg_text, base + (seg_tag,))


def render_solution(
    widget: tk.Text,
    reasoning: str,
    answer: str,
    citations: Sequence[Citation] = (),
    show_thinking: bool = True,
    is_streaming: bool = False,
    status_hint: str = "",
) -> None:
    """Render DeepSeek reasoning, Markdown answer, and clickable web citations."""
    was_at_bottom = widget.yview()[1] >= 0.96
    old_top = widget.yview()[0]

    widget.configure(state=tk.NORMAL)
    widget.delete("1.0", tk.END)

    # Clean up old dynamic citation link tags
    for tag_name in widget.tag_names():
        if tag_name.startswith("cit_url_"):
            widget.tag_delete(tag_name)

    if reasoning:
        if show_thinking:
            label = "思考中..." if (is_streaming and not answer) else "深度思考过程"
            widget.insert(tk.END, f"▸ {label}\n", ("thinking_header",))
            widget.insert(tk.END, reasoning.rstrip() + "\n\n", ("thinking_body",))
        else:
            char_count = len(reasoning.strip())
            widget.insert(
                tk.END,
                f"▸ 已折叠深度思考（{char_count} 字）\n\n",
                ("thinking_header",),
            )

    if answer:
        in_code_block = False
        for raw_line in answer.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                if not in_code_block:
                    in_code_block = True
                    lang = stripped[3:].strip()
                    if lang:
                        widget.insert(tk.END, f"  {lang}\n", ("code_lang",))
                else:
                    in_code_block = False
                    widget.insert(tk.END, "\n", ("body",))
                continue

            if in_code_block:
                widget.insert(tk.END, raw_line + "\n", ("code_block",))
                continue

            if not stripped:
                widget.insert(tk.END, "\n", ("body",))
                continue

            if stripped in ("---", "***", "___"):
                widget.insert(tk.END, "─" * 34 + "\n", ("hr",))
                continue

            if stripped.startswith("### "):
                widget.insert(tk.END, stripped[4:] + "\n", ("h3",))
                continue
            if stripped.startswith("## "):
                widget.insert(tk.END, stripped[3:] + "\n", ("h2",))
                continue
            if stripped.startswith("# "):
                widget.insert(tk.END, stripped[2:] + "\n", ("h1",))
                continue

            if stripped.startswith("> "):
                _insert_inline(widget, stripped[2:], ("quote",))
                widget.insert(tk.END, "\n", ("quote",))
                continue

            bullet_match = re.match(r"^(\s*[-*+]\s+)(.*)$", raw_line)
            if bullet_match:
                widget.insert(tk.END, "• ", ("list_item", "bold"))
                _insert_inline(widget, bullet_match.group(2), ("list_item",))
                widget.insert(tk.END, "\n", ("list_item",))
                continue

            num_match = re.match(r"^(\s*\d+\.\s+)(.*)$", raw_line)
            if num_match:
                widget.insert(tk.END, num_match.group(1).lstrip(), ("list_item", "bold"))
                _insert_inline(widget, num_match.group(2), ("list_item",))
                widget.insert(tk.END, "\n", ("list_item",))
                continue

            _insert_inline(widget, raw_line, ("body",))
            widget.insert(tk.END, "\n", ("body",))

    if citations:
        widget.insert(tk.END, "\n参考来源：\n", ("citation_header",))
        for idx, cit in enumerate(citations, start=1):
            tag = f"cit_url_{idx}"
            label = cit.title if cit.title else cit.url
            if cit.site_name and cit.site_name not in label:
                label = f"{label} · {cit.site_name}"
            widget.insert(tk.END, f"[{idx}] {label}\n", ("citation_link", tag))
            widget.tag_bind(tag, "<Button-1>", lambda _e, u=cit.url: webbrowser.open(u))
            widget.tag_bind(tag, "<Enter>", lambda _e: widget.configure(cursor="hand2"))
            widget.tag_bind(tag, "<Leave>", lambda _e: widget.configure(cursor="xterm"))

    if is_streaming and not reasoning and not answer:
        msg = status_hint or "正在上传截图并等待 DeepSeek 响应..."
        widget.insert(tk.END, f"{msg}\n", ("placeholder",))

    widget.configure(state=tk.DISABLED)
    if was_at_bottom:
        widget.see(tk.END)
    else:
        widget.yview_moveto(old_top)
