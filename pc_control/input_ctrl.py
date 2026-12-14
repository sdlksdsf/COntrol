"""Fast mouse and keyboard control with failsafe protection."""

from __future__ import annotations

import platform
from typing import Any


def _pag():
    import pyautogui

    # Move mouse to top-left corner (0, 0) at any time to abort immediately
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.03
    return pyautogui


def get_screen_size() -> dict[str, int]:
    pag = _pag()
    w, h = pag.size()
    x, y = pag.position()
    return {"width": int(w), "height": int(h), "cursor_x": int(x), "cursor_y": int(y)}


def click(
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    interval: float = 0.08,
) -> dict[str, Any]:
    pag = _pag()
    pag.click(x=int(x), y=int(y), button=button, clicks=int(clicks), interval=float(interval))
    return {"x": int(x), "y": int(y), "button": button, "clicks": int(clicks)}


def move(x: int, y: int, duration: float = 0.0) -> dict[str, Any]:
    pag = _pag()
    pag.moveTo(int(x), int(y), duration=float(duration))
    return {"x": int(x), "y": int(y)}


def drag(
    start_x: int,
    start_y: int,
    end_x: int,
    end_y: int,
    duration: float = 0.25,
    button: str = "left",
) -> dict[str, Any]:
    pag = _pag()
    pag.moveTo(int(start_x), int(start_y))
    pag.dragTo(int(end_x), int(end_y), duration=float(duration), button=button)
    return {"start": [int(start_x), int(start_y)], "end": [int(end_x), int(end_y)], "button": button}


def scroll(amount: int, x: int | None = None, y: int | None = None) -> dict[str, Any]:
    pag = _pag()
    if x is not None and y is not None:
        pag.scroll(int(amount), x=int(x), y=int(y))
    else:
        pag.scroll(int(amount))
    return {"amount": int(amount), "x": x, "y": y}


def type_text(text: str, interval: float = 0.01, use_clipboard: bool = False) -> dict[str, Any]:
    """Type text. Set use_clipboard=True for fast Unicode / long text pasting."""
    pag = _pag()
    if use_clipboard or not text.isascii():
        import pyperclip

        pyperclip.copy(text)
        mod = "command" if platform.system() == "Darwin" else "ctrl"
        pag.hotkey(mod, "v")
        return {"typed_chars": len(text), "method": "clipboard"}

    pag.write(text, interval=float(interval))
    return {"typed_chars": len(text), "method": "keystrokes"}


def press_key(key: str, presses: int = 1) -> dict[str, Any]:
    pag = _pag()
    pag.press(key, presses=int(presses))
    return {"key": key, "presses": int(presses)}


def hotkey(keys: list[str]) -> dict[str, Any]:
    pag = _pag()
    if not keys:
        raise ValueError("hotkey requires a non-empty list of keys")
    pag.hotkey(*keys)
    return {"keys": keys}


def hold_key(key: str, seconds: float = 0.5) -> dict[str, Any]:
    """Hold a key in the relay process and always release it, even on error."""
    import time
    pag = _pag()
    seconds = max(0.0, min(float(seconds), 10.0))
    try:
        pag.keyDown(key)
        time.sleep(seconds)
    finally:
        pag.keyUp(key)
    return {"key": key, "held_seconds": seconds}
