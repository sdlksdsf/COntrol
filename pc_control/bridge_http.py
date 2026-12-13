"""Fast local / Tailscale HTTP JSON server for direct low-latency PC control."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .config import Config
from .executor import ActionExecutor


def create_server(config: Config) -> ThreadingHTTPServer:
    executor = ActionExecutor(config)
    required_token = config.local_api_token

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _check_auth(self) -> bool:
            if not required_token:
                return True
            auth = self.headers.get("Authorization", "")
            return auth == f"Bearer {required_token}"

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "device_id": config.device_id,
                        "mode": config.control_mode,
                    },
                )
                return
            self._send_json(404, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:
            if self.path != "/execute":
                self._send_json(404, {"ok": False, "error": "Not found"})
                return
            if not self._check_auth():
                self._send_json(401, {"ok": False, "error": "Unauthorized"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                data = json.loads(raw.decode("utf-8"))
                action = str(data["action"])
                params = data.get("params") or {}
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"Invalid JSON request: {exc}"})
                return

            res = executor.execute(action, params)
            self._send_json(
                200 if res.ok else 400,
                {
                    "ok": res.ok,
                    "result": res.result,
                    "screenshot_b64": res.screenshot_b64,
                    "error": res.error,
                    "duration_ms": res.duration_ms,
                },
            )

        def log_message(self, format: str, *args: Any) -> None:
            print(f"[HTTP] {self.address_string()} - {format % args}", flush=True)

    return ThreadingHTTPServer((config.local_host, config.local_port), Handler)


def serve_forever(config: Config) -> None:
    server = create_server(config)
    print(
        f"[PC-Control] Local HTTP server listening on http://{config.local_host}:{config.local_port} "
        f"| mode='{config.control_mode}' | auth={'enabled' if config.local_api_token else 'disabled'}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PC-Control] Server stopped.", flush=True)
    finally:
        server.server_close()
