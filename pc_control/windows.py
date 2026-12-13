"""Cross-platform window listing and focus management."""

from __future__ import annotations

import platform
import subprocess
from typing import Any


def list_windows() -> list[dict[str, Any]]:
    system = platform.system()
    if system in ("Windows", "Darwin"):
        try:
            import pygetwindow as gw

            windows = []
            for w in gw.getAllWindows():
                title = (w.title or "").strip()
                if not title:
                    continue
                windows.append(
                    {
                        "title": title,
                        "left": getattr(w, "left", 0),
                        "top": getattr(w, "top", 0),
                        "width": getattr(w, "width", 0),
                        "height": getattr(w, "height", 0),
                        "is_active": bool(getattr(w, "isActive", False)),
                    }
                )
            return windows
        except Exception as exc:
            return [{"error": f"pygetwindow failed: {exc}"}]

    # Linux fallback using wmctrl
    try:
        out = subprocess.check_output(["wmctrl", "-lG"], text=True, timeout=5)
        windows = []
        for line in out.splitlines():
            parts = line.split(None, 7)
            if len(parts) >= 8:
                windows.append(
                    {
                        "id": parts[0],
                        "left": int(parts[2]),
                        "top": int(parts[3]),
                        "width": int(parts[4]),
                        "height": int(parts[5]),
                        "title": parts[7],
                    }
                )
        return windows
    except Exception as exc:
        return [{"error": f"Install wmctrl for Linux window listing: {exc}"}]


def focus_window(title_contains: str) -> dict[str, Any]:
    needle = title_contains.strip().lower()
    if not needle:
        raise ValueError("title_contains must be non-empty")

    system = platform.system()
    if system in ("Windows", "Darwin"):
        import pygetwindow as gw

        for w in gw.getAllWindows():
            if needle in (w.title or "").lower():
                if getattr(w, "isMinimized", False):
                    w.restore()
                w.activate()
                return {"focused": w.title}
        return {"focused": None, "error": f"No window matching '{title_contains}'"}

    # Linux fallback
    subprocess.run(["wmctrl", "-a", title_contains], check=False, timeout=5)
    return {"focused": title_contains}
