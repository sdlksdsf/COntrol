"""Unified JSON action dispatcher with coordinate scaling, batching, and safety modes."""

from __future__ import annotations

import platform
import time
import threading
from dataclasses import dataclass
from typing import Any

from . import browser, files, input_ctrl, screen, shell, windows
from .uia import UIObserver
from .config import Config
from .activity_monitor import ActivityMonitor

READ_ONLY_ACTIONS = {
    "ping",
    "system_info",
    "screenshot",
    "list_windows",
    "read_file",
    "list_dir",
    "observe",
    "wait_window",
    "wait_screen",
    "watch_start",
    "watch_get",
    "watch_stop",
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
        self._observer = UIObserver()
        self._monitor = ActivityMonitor()
        self._lock = threading.RLock()

    def _map_coords(self, x: int, y: int, coord_space: str = "desktop") -> tuple[int, int]:
        """Convert screenshot-space coordinates to real OS desktop coordinates."""
        if coord_space not in {"desktop", "image"}:
            raise ValueError("coord_space must be desktop or image")
        if coord_space == "image":
            if self._last_capture is None:
                raise ValueError("No screenshot available for image coordinates")
            cap = self._last_capture
            if not (0 <= x < cap.img_width and 0 <= y < cap.img_height):
                raise ValueError("Image coordinates are outside the screenshot")
            real_x = int(round(x * cap.scale_x)) + cap.monitor_left
            real_y = int(round(y * cap.scale_y)) + cap.monitor_top
            return real_x, real_y
        return int(x), int(y)

    def execute(self, action: str, params: dict[str, Any] | None = None) -> ExecutionResult:
        # HTTP requests run on multiple threads; batches and snapshots must be atomic.
        with self._lock:
            return self._execute_locked(action, params)

    def _execute_locked(self, action: str, params: dict[str, Any] | None = None) -> ExecutionResult:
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

        if action in {"shell", "launch_app"} and not self.config.allow_shell:
            return ExecutionResult(
                ok=False,
                result={},
                error=f"Action '{action}' blocked: ALLOW_SHELL is false",
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

        try:
            if action not in READ_ONLY_ACTIONS and action not in {"click_ref", "batch"}:
                self._observer.invalidate()
            try:
                res, shot_b64 = self._dispatch(action, params)
            finally:
                if action not in READ_ONLY_ACTIONS and action != "batch":
                    self._last_capture = None
                    self._observer.invalidate()
            if action == "batch" and any(not step["ok"] for step in res["steps"]):
                return ExecutionResult(ok=False, result=res, screenshot_b64=shot_b64,
                                       error="One or more batch steps failed",
                                       duration_ms=int((time.perf_counter() - t0) * 1000))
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

    @staticmethod
    def _with_com(func, *args, **kwargs):
        # HTTP handlers use distinct threads; COM must be initialised on each one.
        if platform.system() != "Windows":
            return func(*args, **kwargs)
        import pythoncom
        pythoncom.CoInitialize()
        try:
            return func(*args, **kwargs)
        finally:
            pythoncom.CoUninitialize()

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

        if action == "watch_start":
            return self._monitor.start(
                interval=float(params.get("interval", 2)), duration=float(params.get("duration", 600)),
                scope=str(params.get("scope", "auto")), max_nodes=int(params.get("max_nodes", 120)),
                timeout_ms=int(params.get("timeout_ms", 1800)), exclude_titles=params.get("exclude_titles"),
            ), None

        if action == "watch_get":
            return self._monitor.get(params.get("since_revision"), params.get("run_id")), None

        if action == "watch_stop":
            return self._monitor.stop(), None

        if action == "observe":
            scope = str(params.get("scope", "window"))
            # Page documents are often deeper than ordinary desktop controls.
            # A broader default can avoid a second observation; callers may lower it.
            return self._with_com(self._observer.observe,
                max_nodes=int(params.get("max_nodes", 250 if scope == "page" else 120)),
                max_depth=int(params.get("max_depth", 15 if scope == "page" else 8)),
                interactive_only=bool(params.get("interactive_only", False)),
                timeout_ms=int(params.get("timeout_ms", 2500)),
                scope=scope,
            ), None

        if action == "click_ref":
            return self._with_com(self._observer.click_ref, str(params["ref"]), float(params.get("duration", 0.35))), None

        if action == "wait_window":
            needle = str(params["title"]).strip().lower()
            if not needle:
                raise ValueError("title must not be empty")
            timeout = max(0.0, min(float(params.get("timeout", 10)), 30.0))
            deadline = time.monotonic() + timeout
            while True:
                for window in windows.list_windows():
                    if needle in str(window.get("title", "")).lower():
                        return {"window": window}, None
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"No window matching {needle!r}")
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))

        if action == "wait_screen":
            state = screen.wait_screen(
                timeout=float(params.get("timeout", 6)),
                min_wait=float(params.get("min_wait", 0.4)),
                stable_for=float(params.get("stable_for", 0.4)),
                interval=float(params.get("interval", 0.15)),
                threshold=float(params.get("threshold", 2.0)),
                monitor_index=int(params.get("monitor", 1)),
            )
            if not state["stable"]:
                raise TimeoutError(state["notice"])
            return state, None

        if action == "screenshot":
            self._last_capture = None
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

        if action == "key_hold":
            return input_ctrl.hold_key(str(params["key"]), float(params.get("seconds", 0.5))), None

        if action == "hotkey":
            return input_ctrl.hotkey(keys=[str(k) for k in params["keys"]]), None

        if action == "wait":
            secs = min(max(0.0, float(params.get("seconds", 0.5))), 30.0)
            time.sleep(secs)
            return {"waited_seconds": secs}, None

        if action == "list_windows":
            return {"windows": windows.list_windows()}, None

        if action == "focus_window":
            result = windows.focus_window(str(params["title"]))
            if not result.get("focused"):
                raise ValueError(result.get("error", "Could not focus window"))
            return result, None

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
                if step_action.strip().lower() == "batch":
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
            if params.get("return_screenshot") and all(step["ok"] for step in results):
                shot = self.execute("screenshot", params.get("screenshot_params") or {})
                results.append({"index": len(results), "action": "screenshot", "ok": shot.ok,
                                "result": shot.result, "error": shot.error, "duration_ms": shot.duration_ms})
                if shot.ok:
                    last_shot = shot.screenshot_b64
            return {"steps": results}, last_shot

        raise ValueError(f"Unknown action: '{action}'")
