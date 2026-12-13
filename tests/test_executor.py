"""Automated unit tests for PC Control core modules and local HTTP bridge."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from pc_control.bridge_http import create_server
from pc_control.config import Config
from pc_control.executor import ActionExecutor


def _make_config(**overrides) -> Config:
    defaults = dict(
        supabase_url="",
        supabase_service_key="",
        device_id="test-pc",
        screen_max_width=1280,
        screen_jpeg_quality=70,
        control_mode="full",
        allow_shell=True,
        local_host="127.0.0.1",
        local_port=0,
        local_api_token="secret-token",
    )
    defaults.update(overrides)
    return Config(**defaults)


class TestActionExecutor(unittest.TestCase):
    def test_ping_and_system_info(self) -> None:
        ex = ActionExecutor(_make_config())
        res = ex.execute("ping")
        self.assertTrue(res.ok)
        self.assertEqual(res.result["device_id"], "test-pc")

        info = ex.execute("system_info")
        self.assertTrue(info.ok)
        self.assertIn("os", info.result)

    def test_file_operations_and_batch(self) -> None:
        ex = ActionExecutor(_make_config())
        with tempfile.TemporaryDirectory() as tmp:
            target = str(Path(tmp) / "hello.txt")
            batch_res = ex.execute(
                "batch",
                {
                    "steps": [
                        {"action": "write_file", "params": {"path": target, "content": "Hello world"}},
                        {
                            "action": "edit_file",
                            "params": {"path": target, "old_text": "world", "new_text": "PC Control"},
                        },
                        {"action": "read_file", "params": {"path": target}},
                    ]
                },
            )
            self.assertTrue(batch_res.ok)
            steps = batch_res.result["steps"]
            self.assertEqual(len(steps), 3)
            self.assertEqual(steps[2]["result"]["content"], "Hello PC Control")

    def test_shell_execution_and_blocking(self) -> None:
        ex_allowed = ActionExecutor(_make_config(allow_shell=True))
        res = ex_allowed.execute("shell", {"command": "echo pc-control-ok"})
        self.assertTrue(res.ok)
        self.assertIn("pc-control-ok", res.result["stdout"])

        ex_blocked = ActionExecutor(_make_config(allow_shell=False))
        res2 = ex_blocked.execute("shell", {"command": "echo nope"})
        self.assertFalse(res2.ok)
        self.assertIn("ALLOW_SHELL", res2.error or "")

    def test_observe_mode_blocks_writes(self) -> None:
        ex = ActionExecutor(_make_config(control_mode="observe"))
        self.assertTrue(ex.execute("ping").ok)
        blocked = ex.execute("click", {"x": 10, "y": 10})
        self.assertFalse(blocked.ok)
        self.assertIn("observe", blocked.error or "")

    def test_http_server_auth_and_execute(self) -> None:
        server = create_server(_make_config(local_port=0, local_api_token="tok123"))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            # Health endpoint
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                data = json.loads(resp.read().decode())
                self.assertTrue(data["ok"])

            # Execute with valid Bearer token
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/execute",
                data=json.dumps({"action": "ping", "params": {}}).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer tok123",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                self.assertTrue(data["ok"])
                self.assertTrue(data["result"]["pong"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
