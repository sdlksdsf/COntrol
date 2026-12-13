"""Ultra-fast screen capture using mss + Pillow with accurate coordinate scaling."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class ScreenCapture:
    jpeg_bytes: bytes
    orig_width: int
    orig_height: int
    img_width: int
    img_height: int
    monitor_left: int
    monitor_top: int

    @property
    def scale_x(self) -> float:
        return self.orig_width / self.img_width if self.img_width else 1.0

    @property
    def scale_y(self) -> float:
        return self.orig_height / self.img_height if self.img_height else 1.0

    def to_base64(self) -> str:
        return base64.b64encode(self.jpeg_bytes).decode("ascii")

    def metadata(self) -> dict[str, Any]:
        return {
            "orig_width": self.orig_width,
            "orig_height": self.orig_height,
            "img_width": self.img_width,
            "img_height": self.img_height,
            "monitor_left": self.monitor_left,
            "monitor_top": self.monitor_top,
            "scale_x": round(self.scale_x, 4),
            "scale_y": round(self.scale_y, 4),
            "bytes": len(self.jpeg_bytes),
        }


def capture_screen(
    monitor_index: int = 1,
    max_width: int = 1280,
    quality: int = 70,
    region: dict[str, int] | None = None,
    save_path: str | Path | None = None,
) -> ScreenCapture:
    """Capture a monitor (1 = primary, 0 = all monitors) or region as JPEG."""
    import mss
    from PIL import Image

    with mss.mss() as sct:
        if region:
            target = {
                "left": int(region["left"]),
                "top": int(region["top"]),
                "width": int(region["width"]),
                "height": int(region["height"]),
            }
        else:
            monitors = sct.monitors
            idx = monitor_index if 0 <= monitor_index < len(monitors) else 1
            target = monitors[idx]

        raw = sct.grab(target)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    orig_w, orig_h = img.size
    if max_width and orig_w > max_width:
        ratio = max_width / orig_w
        new_size = (max_width, max(1, int(orig_h * ratio)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    jpeg_bytes = buf.getvalue()

    if save_path is not None:
        out = Path(save_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(jpeg_bytes)

    return ScreenCapture(
        jpeg_bytes=jpeg_bytes,
        orig_width=orig_w,
        orig_height=orig_h,
        img_width=img.width,
        img_height=img.height,
        monitor_left=target["left"],
        monitor_top=target["top"],
    )
