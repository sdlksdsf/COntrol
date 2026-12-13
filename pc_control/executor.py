"""Unified JSON action dispatcher with coordinate scaling, batching, and safety modes."""

from __future__ import annotations

import platform
import time
from dataclasses import dataclass
from typing import Any

from . import browser, files, input_ctrl, screen, shell, windows
from .config import Config

READ_ONLY_ACTIONS = {
    "ping",
    "system_info",
    "screenshot",
    "list_windows",
    "read_file",
    "list_dir",
}


@dataclass
class ExecutionResult:
    ok: bool
    result: dict[str, Any]
    screenshot_b64: str | None = None
    error: str | None = None
    duration_ms: int = 0


class ActionExecutor:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._last_capture: screen.ScreenCapture | None = None

    def _map_coords(self, x: int, y: int, coord_space: str = "desktop") -> tuple[int, int]:
        """Convert screenshot-space coordinates to real OS desktop coordinates."""
        if coord_space == "image" and self._last_capture is not None:
            cap = self._last_capture
            real_x = int(round(x * cap.scale_x)) + cap.monitor_left
            real_y = int(round(y * cap.scale_y)) + cap.monitor_top
            return real_x, real_y
        return int(x), int(y)

    def execute(self, action: str, params: dict[str, Any] | None = None) -> ExecutionResult:
        t0 = time.perf_counter()
        params = params or {}
        action = action.strip().lower()

        if self.config.control_mode == "observe" and action not in READ_ONLY_ACTIONS:
            return ExecutionResult(
                ok=False,
                result={},
                error=f"Action '{action}' blocked: CONTROL_MODE is set to 'observe'",
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

        if action == "shell" and not self.config.allow_shell:
            return ExecutionResult(
                ok=False,
                result={},
                error="Action 'shell' blocked: ALLOW_SHELL is false",
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

        try:
            res, shot_b64 = self._dispatch(action, params)
            return ExecutionResult(
                ok=True,
                result=res,
                screenshot_b64=shot_b64,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                result={},
                error=f"{type(exc).__name__}: {exc}",
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

    def _dispatch(self, action: str, params: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        if action == "ping":
            return {"pong": True, "device_id": self.config.device_id, "mode": self.config.control_mode}, None

        if action == "system_info":
            info: dict[str, Any] = {
                "device_id": self.config.device_id,
                "os": platform.system(),
                "os_release": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "mode": self.config.control_mode,
                "allow_shell": self.config.allow_shell,
            }
            try:
                info["screen"] = input_ctrl.get_screen_size()
            except Exception:
                info["screen"] = None
            return info, None

        if action == "screenshot":
            cap = screen.capture_screen(
                monitor_index=int(params.get("monitor", 1)),
                max_width=int(params.get("max_width", self.config.screen_max_width)),
                quality=int(params.get("quality", self.config.screen_jpeg_quality)),
                region=params.get("region"),
            )
            self._last_capture = cap
            return cap.metadata(), cap.to_base64()

        if action == "click":
            x, y = self._map_coords(params["x"], params["y"], params.get("coord_space", "desktop"))
            res = input_ctrl.click(
                x=x,
                y=y,
                button=params.get("button", "left"),
                clicks=int(params.get("clicks", 1)),
            )
            return res, None

        if action == "move":
            x, y = self._map_coords(params["x"], params["y"], params.get("coord_space", "desktop"))
            return input_ctrl.move(x=x, y=y, duration=float(params.get("duration", 0.0))), None

        if action == "drag":
            cs = params.get("coord_space", "desktop")
            sx, sy = self._map_coords(params["start_x"], params["start_y"], cs)
            ex, ey = self._map_coords(params["end_x"], params["end_y"], cs)
            return input_ctrl.drag(sx, sy, ex, ey, duration=float(params.get("duration", 0.25))), None

        if action == "scroll":
            x = params.get("x")
            y = params.get("y")
            if x is not None and y is not None:
                x, y = self._map_coords(x, y, params.get("coord_space", "desktop"))
            return input_ctrl.scroll(amount=int(params["amount"]), x=x, y=y), None

        if action == "type":
            return (
                input_ctrl.type_text(
                    text=str(params["text"]),
                    interval=float(params.get("interval", 0.01)),
                    use_clipboard=bool(params.get("use_clipboard", False)),
                ),
                None,
            )

        if action == "press":
            return input_ctrl.press_key(key=str(params["key"]), presses=int(params.get("presses", 1))), None

        if action == "hotkey":
            return input_ctrl.hotkey(keys=[str(k) for k in params["keys"]]), None

        if action == "wait":
            secs = min(max(0.0, float(params.get("seconds", 0.5))), 30.0)
            time.sleep(secs)
            return {"waited_seconds": secs}, None

        if action == "list_windows":
            return {"windows": windows.list_windows()}, None

        if action == "focus_window":
            return windows.focus_window(str(params["title"])), None

        if action == "open_url":
            return browser.open_url(str(params["url"])), None

        if action == "browser_fetch":
            return (
                browser.playwright_fetch(
                    url=str(params["url"]),
                    wait_ms=int(params.get("wait_ms", 1000)),
                    headless=bool(params.get("headless", True)),
                ),
                None,
            )

        if action == "read_file":
            return files.read_file(str(params["path"]), max_chars=int(params.get("max_chars", 50000))), None

        if action == "write_file":
            return files.write_file(str(params["path"]), str(params["content"])), None

        if action == "edit_file":
            return (
                files.edit_file(
                    str(params["path"]),
                    str(params["old_text"]),
                    str(params["new_text"]),
                    replace_all=bool(params.get("replace_all", False)),
                ),
                None,
            )

        if action == "list_dir":
            return files.list_dir(str(params.get("path", ".")), max_entries=int(params.get("max_entries", 200))), None

        if action == "launch_app":
            return shell.launch_app(str(params["target"]), params.get("args")), None

        if action == "shell":
            return (
                shell.run_command(
                    command=str(params["command"]),
                    cwd=params.get("cwd"),
                    timeout=int(params.get("timeout", 30)),
                ),
                None,
            )

        if action == "batch":
            steps = params.get("steps", [])
            if not isinstance(steps, list) or not steps:
                raise ValueError("batch requires a non-empty 'steps' list")
            results = []
            last_shot: str | None = None
            for idx, step in enumerate(steps):
                step_action = str(step["action"])
                step_params = step.get("params", {})
                if step_action == "batch":
                    raise ValueError("Nested batch actions are not allowed")
                step_res = self.execute(step_action, step_params)
                results.append(
                    {
                        "index": idx,
                        "action": step_action,
                        "ok": step_res.ok,
                        "result": step_res.result,
                        "error": step_res.error,
                        "duration_ms": step_res.duration_ms,
                    }
                )
                if step_res.screenshot_b64:
                    last_shot = step_res.screenshot_b64
                if not step_res.ok and params.get("stop_on_error", True):
                    break
            return {"steps": results}, last_shot

        raise ValueError(f"Unknown action: '{action}'")
