"""Global keyboard shortcut listener supporting multiple hotkeys.

Uses `pynput` across Windows/macOS/Linux when available, and falls back to
direct X11 `XGrabKey` via `python-xlib` on Linux X11 sessions. Degrades
gracefully without crashing when global hotkeys are unsupported.
"""

from __future__ import annotations

import logging
import select
import sys
import threading
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def format_hotkey_display(hotkey: str) -> str:
    """Convert hotkey syntax like `<ctrl>+<alt>+s` to `Ctrl+Alt+S`."""
    mapping = {
        "<ctrl>": "Ctrl",
        "<alt>": "Alt",
        "<shift>": "Shift",
        "<cmd>": "Cmd",
        "<super>": "Super",
    }
    parts = [part.strip() for part in hotkey.split("+") if part.strip()]
    pretty = [mapping.get(p.lower(), p.strip("<>").upper()) for p in parts]
    return "+".join(pretty)


def parse_hotkey(hotkey: str) -> tuple[set[str], str]:
    """Parse `<ctrl>+<alt>+s` into normalized modifiers and main key string."""
    modifiers: set[str] = set()
    main_key = ""
    for raw in hotkey.split("+"):
        token = raw.strip().lower()
        if not token:
            continue
        if token in ("<ctrl>", "ctrl", "control"):
            modifiers.add("ctrl")
        elif token in ("<alt>", "alt"):
            modifiers.add("alt")
        elif token in ("<shift>", "shift"):
            modifiers.add("shift")
        elif token in ("<cmd>", "<super>", "cmd", "super", "win"):
            modifiers.add("super")
        else:
            main_key = token.strip("<>")
    if not main_key:
        raise ValueError(f"快捷键缺少主键：{hotkey}")
    return modifiers, main_key


class _X11MultiHotkeyThread(threading.Thread):
    """Lightweight X11 multi-hotkey listener using python-xlib."""

    def __init__(self, bindings: dict[str, Callable[[], None]]) -> None:
        super().__init__(daemon=True, name="x11-hotkey-listener")
        from Xlib import XK, X, display

        self._stop_event = threading.Event()
        self._display = display.Display()
        self._root = self._display.screen().root
        self._ignore_masks = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)
        self._relevant_mask = X.ControlMask | X.Mod1Mask | X.ShiftMask | X.Mod4Mask
        self._grabbed: list[tuple[int, int, Callable[[], None]]] = []

        try:
            self._root.change_attributes(event_mask=X.KeyPressMask)
            for hotkey, callback in bindings.items():
                modifiers, key_name = parse_hotkey(hotkey)
                keysym = XK.string_to_keysym(key_name) or XK.string_to_keysym(key_name.upper())
                if not keysym:
                    raise ValueError(f"无法识别的 X11 按键：{key_name}")
                keycode = self._display.keysym_to_keycode(keysym)
                if not keycode:
                    raise ValueError(f"无法映射 X11 keycode：{key_name}")

                mod_mask = 0
                if "ctrl" in modifiers:
                    mod_mask |= X.ControlMask
                if "alt" in modifiers:
                    mod_mask |= X.Mod1Mask
                if "shift" in modifiers:
                    mod_mask |= X.ShiftMask
                if "super" in modifiers:
                    mod_mask |= X.Mod4Mask

                for extra in self._ignore_masks:
                    self._root.grab_key(
                        keycode,
                        mod_mask | extra,
                        True,
                        X.GrabModeAsync,
                        X.GrabModeAsync,
                    )
                self._grabbed.append((keycode, mod_mask, callback))
            self._display.sync()
        except Exception:
            self._display.close()
            raise

    def run(self) -> None:
        from Xlib import X

        fd = self._display.fileno()
        try:
            while not self._stop_event.is_set():
                readable, _, _ = select.select([fd], [], [], 0.15)
                if not readable:
                    continue
                while self._display.pending_events():
                    ev = self._display.next_event()
                    if ev.type == X.KeyPress:
                        state = ev.state & self._relevant_mask
                        for keycode, mod_mask, callback in self._grabbed:
                            if ev.detail == keycode and state == mod_mask:
                                try:
                                    callback()
                                except Exception:
                                    logger.exception("Unhandled error in X11 hotkey callback")
        finally:
            try:
                for keycode, mod_mask, _cb in self._grabbed:
                    for extra in self._ignore_masks:
                        self._root.ungrab_key(keycode, mod_mask | extra)
                self._display.sync()
            except Exception:
                pass
            try:
                self._display.close()
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()


class GlobalHotkeyManager:
    """Manage one or more global keyboard shortcuts."""

    def __init__(self, on_trigger: Optional[Callable[[], None]] = None) -> None:
        self._default_trigger = on_trigger
        self._listener: Optional[object] = None
        self._bindings: dict[str, Callable[[], None]] = {}
        self._backend: str = ""
        self._active: bool = False
        self._last_error: str = ""

    @property
    def active(self) -> bool:
        return self._active

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self, hotkey: str) -> bool:
        """Start listening for a single hotkey (backwards-compatible helper)."""
        if self._default_trigger is None:
            return False
        return self.start_many({hotkey: self._default_trigger})

    def start_many(self, bindings: dict[str, Callable[[], None]]) -> bool:
        """Start listening for multiple `{hotkey: callback}` entries."""
        self.stop()
        cleaned = {k.strip(): v for k, v in bindings.items() if k and k.strip()}
        self._bindings = cleaned
        self._last_error = ""
        self._backend = ""
        if not cleaned:
            return False

        wrapped = {
            hk: (lambda cb=cb: self._safe_invoke(cb)) for hk, cb in cleaned.items()
        }
        errors: list[str] = []

        # Primary backend: pynput (cross-platform Windows / macOS / Linux)
        try:
            from pynput import keyboard

            listener = keyboard.GlobalHotKeys(wrapped)
            listener.daemon = True
            listener.start()
            self._listener = listener
            self._backend = "pynput"
            self._active = True
            return True
        except Exception as exc:
            errors.append(f"pynput: {exc}")

        # Secondary backend: Xlib on Linux X11
        if sys.platform.startswith("linux"):
            try:
                thread = _X11MultiHotkeyThread(wrapped)
                thread.start()
                self._listener = thread
                self._backend = "xlib"
                self._active = True
                return True
            except Exception as exc:
                errors.append(f"xlib: {exc}")

        self._last_error = "; ".join(errors)
        self._active = False
        self._listener = None
        logger.warning("Global hotkey registration failed: %s", self._last_error)
        return False

    def stop(self) -> None:
        """Stop the active global hotkey listener if running."""
        listener = self._listener
        self._listener = None
        self._active = False
        if listener is not None:
            try:
                listener.stop()  # type: ignore[attr-defined]
            except Exception:
                pass

    @staticmethod
    def _safe_invoke(callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            logger.exception("Unhandled error inside global hotkey callback")
