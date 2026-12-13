"""Supabase Relay Daemon: lets remote AI agents (like Arena.ai) control your PC in real time."""

from __future__ import annotations

import sys
import time
from typing import Any

import requests

from .config import Config
from .executor import ActionExecutor


class SupabaseRelay:
    def __init__(self, config: Config) -> None:
        if not config.supabase_url or not config.supabase_service_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in .env for supabase-relay mode."
            )
        self.config = config
        self.executor = ActionExecutor(config)
        self.base_url = f"{config.supabase_url}/rest/v1"
        self.session = requests.Session()
        headers = {
            "apikey": config.supabase_service_key,
            "Content-Type": "application/json",
        }
        # Legacy service_role keys are JWTs (eyJ...) and use Bearer auth;
        # new sb_secret_... keys authenticate via the apikey header alone.
        if not config.supabase_service_key.startswith("sb_"):
            headers["Authorization"] = f"Bearer {config.supabase_service_key}"
        self.session.headers.update(headers)

    def _fetch_pending(self) -> list[dict[str, Any]]:
        resp = self.session.get(
            f"{self.base_url}/pc_commands",
            params={
                "device_id": f"eq.{self.config.device_id}",
                "status": "eq.pending",
                "order": "created_at.asc",
                "limit": "5",
            },
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json()

    def _update_status(self, command_id: str, status: str) -> None:
        resp = self.session.patch(
            f"{self.base_url}/pc_commands",
            params={"id": f"eq.{command_id}"},
            json={"status": status},
            timeout=10,
        )
        resp.raise_for_status()

    def _post_result(
        self,
        command_id: str,
        ok: bool,
        result: dict[str, Any],
        screenshot_b64: str | None,
        error: str | None,
        duration_ms: int,
    ) -> None:
        payload = {
            "command_id": command_id,
            "device_id": self.config.device_id,
            "ok": ok,
            "result": result,
            "screenshot_b64": screenshot_b64,
            "error": error,
            "duration_ms": duration_ms,
        }
        resp = self.session.post(f"{self.base_url}/pc_results", json=payload, timeout=30)
        resp.raise_for_status()

    def run_forever(self, active_interval: float = 0.15, idle_interval: float = 0.5) -> None:
        print(
            f"[PC-Control] Supabase Relay started | device_id='{self.config.device_id}' "
            f"| mode='{self.config.control_mode}' | shell={self.config.allow_shell}",
            flush=True,
        )
        print("[PC-Control] Press Ctrl+C (or move mouse to top-left corner) to stop.", flush=True)

        idle_streak = 0
        while True:
            try:
                commands = self._fetch_pending()
                if not commands:
                    idle_streak += 1
                    time.sleep(idle_interval if idle_streak > 20 else active_interval)
                    continue

                idle_streak = 0
                for cmd in commands:
                    cmd_id = cmd["id"]
                    action = cmd["action"]
                    params = cmd.get("params") or {}
                    print(f"[PC-Control] -> {action} ({cmd_id[:8]})", flush=True)
                    self._update_status(cmd_id, "running")

                    res = self.executor.execute(action, params)
                    self._post_result(
                        command_id=cmd_id,
                        ok=res.ok,
                        result=res.result,
                        screenshot_b64=res.screenshot_b64,
                        error=res.error,
                        duration_ms=res.duration_ms,
                    )
                    self._update_status(cmd_id, "done" if res.ok else "error")
                    status_label = "OK" if res.ok else f"ERR: {res.error}"
                    print(
                        f"[PC-Control] <- {action} ({res.duration_ms}ms) {status_label}",
                        flush=True,
                    )
            except KeyboardInterrupt:
                print("\n[PC-Control] Stopped by user.", flush=True)
                break
            except Exception as exc:
                print(f"[PC-Control] Relay error (retrying in 2s): {exc}", file=sys.stderr, flush=True)
                time.sleep(2.0)
