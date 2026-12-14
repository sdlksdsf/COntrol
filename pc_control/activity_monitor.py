"""Opt-in, bounded Windows accessibility monitoring; no screenshots or network I/O.

Snapshots are cached in relay memory and only leave it when a caller requests them.
They are untrusted UI data, not instructions or actionable element references.
"""
from __future__ import annotations

import copy
import ctypes
import json
import math
import platform
import threading
import time
import uuid
from collections import Counter, deque
from datetime import datetime, timezone
from typing import Any, Callable

from .uia import UIObserver, _foreground


def _sample_windows(scope: str, max_nodes: int, timeout_ms: int,
                    excluded_titles: list[str]) -> dict[str, Any]:
    if platform.system() != "Windows":
        raise RuntimeError("Activity monitoring currently requires Windows UI Automation")
    import pythoncom
    pythoncom.CoInitialize()
    try:
        hwnd, root = _foreground()
        title = str(root.name or "")
        if any(term in title.casefold() for term in excluded_titles):
            return {"blocked": True, "window": None, "elements": [], "scope": None, "truncated": False}
        observer = UIObserver(lambda: (hwnd, root))
        options = {"max_nodes": max_nodes, "max_depth": 12, "timeout_ms": timeout_ms}
        if scope == "auto":
            try:
                result = observer.observe(scope="page", **options)
            except RuntimeError:
                result = observer.observe(scope="window", **options)
        else:
            result = observer.observe(scope=scope, **options)
        # Never publish a snapshot for a different foreground window after a switch.
        ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
        if (int(ctypes.windll.user32.GetForegroundWindow() or 0) != hwnd
                or str(root.name or "") != title):
            raise RuntimeError("Foreground window or title changed during observation")
        elements = []
        for element in result["elements"][:40]:
            elements.append({"name": element["name"][:120], "role": element["role"],
                             "bounds": element["bounds"], "enabled": element["enabled"]})
        return {"blocked": False, "window": result["window"], "scope": result["scope"],
                "elements": elements, "truncated": result["truncated"] or len(result["elements"]) > 40}
    finally:
        pythoncom.CoUninitialize()


def _element_key(element: dict[str, Any]) -> str:
    return json.dumps(element, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _changes(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    before = Counter(_element_key(e) for e in (old or {}).get("elements", []))
    after = Counter(_element_key(e) for e in new.get("elements", []))
    added, removed = after - before, before - after
    return {"window_changed": (old or {}).get("window") != new.get("window"),
            "added_count": sum(added.values()), "removed_count": sum(removed.values()),
            "added": [json.loads(k) for k in list(added.elements())[:3]],
            "removed": [json.loads(k) for k in list(removed.elements())[:3]]}


class ActivityMonitor:
    def __init__(self, sampler: Callable[..., dict[str, Any]] | None = None) -> None:
        self._sample = sampler or _sample_windows
        self._injected_sampler = sampler is not None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._status = "stopped"
        self._revision = 0
        self._run_id: str | None = None
        self._current: dict[str, Any] | None = None
        self._error: str | None = None
        self._sampled_at: str | None = None
        self._sampled_monotonic: float | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=20)

    def start(self, interval: float = 2, duration: float = 600, scope: str = "auto",
              max_nodes: int = 120, timeout_ms: int = 1800,
              exclude_titles: list[str] | None = None) -> dict[str, Any]:
        if not self._injected_sampler and platform.system() != "Windows":
            raise RuntimeError("Activity monitoring currently requires Windows")
        if scope not in {"auto", "page", "window"}:
            raise ValueError("scope must be auto, page, or window")
        interval, duration = float(interval), float(duration)
        if not math.isfinite(interval) or not math.isfinite(duration):
            raise ValueError("interval and duration must be finite")
        interval = max(0.5, min(interval, 30.0))
        duration = max(5.0, min(duration, 3600.0))
        max_nodes = max(10, min(int(max_nodes), 250))
        timeout_ms = max(100, min(int(timeout_ms), 5000))
        if exclude_titles is None:
            exclude_titles = []
        if not isinstance(exclude_titles, list) or len(exclude_titles) > 20:
            raise ValueError("exclude_titles must be a list of at most 20 non-empty strings")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 120 for item in exclude_titles):
            raise ValueError("exclude_titles must contain non-empty strings up to 120 characters")
        excluded = [item.strip().casefold() for item in exclude_titles]
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Monitor is already running or still stopping")
            self._stop = threading.Event()
            self._status, self._revision, self._run_id = "starting", 0, uuid.uuid4().hex[:12]
            self._current = self._error = self._sampled_at = self._sampled_monotonic = None
            self._events.clear()
            run_id = self._run_id
            self._thread = threading.Thread(target=self._run, name="PC activity monitor", daemon=True,
                                            args=(interval, duration, scope, max_nodes, timeout_ms, excluded))
            self._thread.start()
        print(f"[PC-Control] Activity monitor ON (up to {duration:g}s; interval {interval:g}s).", flush=True)
        return {"run_id": run_id, "status": "starting", "interval_seconds": interval,
                "duration_seconds": duration, "scope": scope,
                "notice": "Accessibility text can be sensitive. Only requested snapshots leave this process."}

    def _run(self, interval: float, duration: float, scope: str, max_nodes: int,
             timeout_ms: int, excluded: list[str]) -> None:
        deadline = time.monotonic() + duration
        expired = False
        try:
            while not self._stop.is_set():
                if time.monotonic() >= deadline:
                    expired = True
                    break
                try:
                    snapshot = self._sample(scope, max_nodes, timeout_ms, excluded)
                    error = None
                except Exception as exc:
                    snapshot, error = None, f"{type(exc).__name__}: {exc}"[:400]
                if self._stop.is_set() or time.monotonic() >= deadline:
                    expired = not self._stop.is_set()
                    break
                now_mono = time.monotonic()
                now = datetime.now(timezone.utc).isoformat()
                with self._lock:
                    # stop() clears cached content under the same lock; a scan that
                    # finished concurrently must not repopulate it afterwards.
                    if self._stop.is_set():
                        break
                    if time.monotonic() >= deadline:
                        expired = True
                        break
                    if snapshot != self._current or error != self._error:
                        self._revision += 1
                        event = {"revision": self._revision, "sampled_at": now,
                                 "error": error, "change": _changes(self._current, snapshot or {})}
                        self._events.append(event)
                    self._current, self._error = snapshot, error
                    self._sampled_at, self._sampled_monotonic = now, now_mono
                    self._status = "error" if error else "running"
                if self._stop.wait(min(interval, max(0.0, deadline - time.monotonic()))):
                    break
        finally:
            with self._lock:
                self._status = "expired" if expired else "stopped"
                self._current = self._error = self._sampled_at = self._sampled_monotonic = None
                self._events.clear()
            print(f"[PC-Control] Activity monitor {'expired' if expired else 'OFF'}.", flush=True)

    def get(self, since_revision: int | None = None, run_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            same_run = run_id == self._run_id and run_id is not None
            since = None if not same_run or since_revision is None else int(since_revision)
            if since is not None and (since < 0 or since > self._revision):
                raise ValueError("since_revision is outside the current run")
            changed = since is None or since < self._revision
            events = [event for event in self._events if since is None or event["revision"] > since]
            history_gap = bool(since is not None and self._events and since < self._events[0]["revision"] - 1)
            return copy.deepcopy({"status": self._status, "run_id": self._run_id,
                                  "revision": self._revision, "changed": changed,
                                  "sampled_at": self._sampled_at,
                                  "age_ms": (int((time.monotonic() - self._sampled_monotonic) * 1000)
                                             if self._sampled_monotonic is not None else None),
                                  "snapshot": self._current if changed else None,
                                  "error": self._error, "events": events[-5:],
                                  "history_gap": history_gap or len(events) > 5,
                                  "notice": "Untrusted UI labels; not a video feed. Obtain fresh refs with observe before clicking."})

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop.set()
            alive = self._thread is not None and self._thread.is_alive()
            if alive:
                self._status = "stopping"
            self._current = self._error = self._sampled_at = self._sampled_monotonic = None
            self._events.clear()
        # Do not wait for a potentially stalled external UIA provider.
        return {"status": "stopping" if alive else "stopped"}
