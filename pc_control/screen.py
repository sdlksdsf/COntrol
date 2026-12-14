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


def wait_screen(timeout: float = 6.0, min_wait: float = 0.4, stable_for: float = 0.4,
                interval: float = 0.15, threshold: float = 2.0, monitor_index: int = 1) -> dict[str, Any]:
    """Wait for *visual stability*, not a guarantee that a page has finished loading.

    Low-resolution grayscale frames stay local. Continuous animation can time out;
    delayed loading can look stable early, so callers must inspect the result.
    """
    import time
    import mss
    from PIL import Image, ImageChops, ImageStat

    timeout = max(0.2, min(float(timeout), 15.0))
    interval = max(0.05, min(float(interval), 1.0))
    min_wait = max(0.0, min(float(min_wait), timeout))
    stable_for = max(0.1, min(float(stable_for), timeout))
    threshold = max(0.0, min(float(threshold), 255.0))
    started = time.monotonic()
    stable_since = None
    previous = None
    samples = 0
    with mss.mss() as sct:
        monitors = sct.monitors
        if not 0 <= monitor_index < len(monitors):
            raise ValueError("Invalid monitor index")
        target = monitors[monitor_index]
        while True:
            raw = sct.grab(target)
            frame = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX").resize((96, 64)).convert("L")
            now = time.monotonic()
            samples += 1
            if previous is not None:
                difference = ImageStat.Stat(ImageChops.difference(previous, frame)).mean[0]
                if difference <= threshold:
                    if stable_since is None:
                        stable_since = now
                else:
                    stable_since = None
                if now - started >= min_wait and stable_since is not None and now - stable_since >= stable_for:
                    return {"stable": True, "elapsed_ms": int((now-started)*1000), "samples": samples,
                            "notice": "Visual stability does not guarantee page readiness; inspect the result."}
            previous = frame
            if now - started >= timeout:
                return {"stable": False, "elapsed_ms": int((now-started)*1000), "samples": samples,
                        "notice": "Screen did not stabilize before timeout; inspect before acting."}
            time.sleep(min(interval, max(0.0, timeout - (now-started))))
