#!/usr/bin/env python3
"""PC Control CLI entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pc_control.config import Config
from pc_control.executor import ActionExecutor


def cmd_doctor(config: Config) -> int:
    checks: dict[str, str] = {}
    for mod in ("mss", "PIL", "pyautogui", "requests", "dotenv", "pyperclip"):
        try:
            __import__(mod)
            checks[mod] = "OK"
        except Exception as exc:
            checks[mod] = f"MISSING ({exc})"
    checks["supabase_configured"] = "OK" if (config.supabase_url and config.supabase_service_key) else "NOT SET (.env)"
    checks["device_id"] = config.device_id
    checks["control_mode"] = config.control_mode
    checks["allow_shell"] = str(config.allow_shell)
    print(json.dumps(checks, indent=2))
    return 0


def cmd_test_shot(config: Config, out_path: str) -> int:
    from pc_control.screen import capture_screen

    cap = capture_screen(
        max_width=config.screen_max_width,
        quality=config.screen_jpeg_quality,
        save_path=out_path,
    )
    print(f"Saved screenshot to {Path(out_path).resolve()}")
    print(json.dumps(cap.metadata(), indent=2))
    return 0


def cmd_exec(config: Config, action: str, params_json: str) -> int:
    params = json.loads(params_json) if params_json else {}
    res = ActionExecutor(config).execute(action, params)
    out = {
        "ok": res.ok,
        "result": res.result,
        "has_screenshot": bool(res.screenshot_b64),
        "error": res.error,
        "duration_ms": res.duration_ms,
    }
    print(json.dumps(out, indent=2))
    return 0 if res.ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="PC Control: Fast AI desktop control daemon")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("supabase-relay", help="Start the Supabase real-time relay (for Arena.ai remote control)")
    sub.add_parser("local-server", help="Start the local / Tailscale HTTP server (zero Supabase)")
    p_agent = sub.add_parser("agent", help="Run the fast zero-Supabase local AI agent directly on your PC")
    p_agent.add_argument("task", nargs="*", help="Task to perform (leave empty for interactive prompt)")
    p_agent.add_argument("--max-steps", type=int, default=15, help="Max vision-action steps")
    sub.add_parser("doctor", help="Check installed dependencies and configuration")
    p_direct = sub.add_parser("direct-device", help="Connect this PC to an experimental WebSocket session (no Supabase)")
    p_direct.add_argument("--origin", help="HTTPS preview origin; prompted if omitted")
    p_direct.add_argument("--observe", action="store_true", help="Block all non-observation actions")
    p_direct.add_argument("--no-shell", action="store_true", help="Block shell and launch_app")
    p_fetch = sub.add_parser("fetch-device", help="Experimental encrypted GET bridge for a temporary tunnel")
    p_fetch.add_argument("--port", type=int, default=8877)
    p_fetch.add_argument("--observe", action="store_true", help="Block all non-observation actions")
    p_fetch.add_argument("--no-shell", action="store_true", help="Block shell and launch_app")
    p_hub = sub.add_parser("direct-hub", help="Start a session hub with fresh random keys")
    p_hub.add_argument("--port", type=int, default=8766)
    p_hub.add_argument("--session-dir", default=".arena/direct-session")

    p_shot = sub.add_parser("test-shot", help="Take a test screenshot and save to disk")
    p_shot.add_argument("-o", "--output", default="screenshots/test.jpg", help="Output JPEG path")

    p_exec = sub.add_parser("exec", help="Run a single action locally")
    p_exec.add_argument("action", help="Action name (e.g. ping, system_info, list_dir)")
    p_exec.add_argument("--params", default="{}", help="JSON object of action parameters")

    args = parser.parse_args()
    if args.command == "direct-hub":
        import secrets
        from aiohttp import web
        from pc_control.direct_bridge import DirectHub, write_private
        directory = Path(args.session_dir)
        device_key, controller_key = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        write_private(directory / "device-key", device_key)
        write_private(directory / "controller-key", controller_key)
        print(f"[Direct-Hub] Fresh session keys saved privately to {directory.resolve()}", flush=True)
        print("[Direct-Hub] Share only the device key with the PC owner; keep controller key private.", flush=True)
        web.run_app(DirectHub(device_key, controller_key).app(), host="0.0.0.0", port=args.port, access_log=None)
        return 0

    config = Config.load()
    if args.command == "fetch-device":
        import getpass
        from dataclasses import replace
        from pc_control.fetch_bridge import create_server, parse_key
        if args.observe:
            config = replace(config, control_mode="observe")
        if args.no_shell:
            config = replace(config, allow_shell=False)
        print(f"Control mode: {config.control_mode}; shell allowed: {config.allow_shell}.")
        print("Experimental: a temporary tunnel exposes an encrypted endpoint. Ctrl+C stops it.")
        try:
            key = parse_key(getpass.getpass("Pairing key (input hidden): "))
            server = create_server(key, ActionExecutor(config), port=args.port)
            print(f"[Fetch-PC] Ready on 127.0.0.1:{args.port}; keep this window open.", flush=True)
            try:
                server.serve_forever()
            finally:
                server.server_close()
        except KeyboardInterrupt:
            print("\n[Fetch-PC] Stopped.")
        except (ValueError, OSError) as exc:
            print(f"[Fetch-PC] {exc}", file=sys.stderr)
            return 1
        return 0
    if args.command == "direct-device":
        import asyncio
        import getpass
        from dataclasses import replace
        from pc_control.direct_bridge import run_device
        if args.observe:
            config = replace(config, control_mode="observe")
        if args.no_shell:
            config = replace(config, allow_shell=False)
        origin = args.origin or input("Session HTTPS URL: ").strip()
        print(f"Control mode: {config.control_mode}; shell allowed: {config.allow_shell}.")
        print("Anyone holding the session keys may control/read this PC. Press Ctrl+C to stop.")
        key = getpass.getpass("Device pairing key (input hidden): ").strip()
        try:
            asyncio.run(run_device(origin, key, ActionExecutor(config)))
        except KeyboardInterrupt:
            print("\n[Direct-PC] Stopped.")
        except (ValueError, RuntimeError) as exc:
            print(f"[Direct-PC] {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "doctor":
        return cmd_doctor(config)
    if args.command == "test-shot":
        return cmd_test_shot(config, args.output)
    if args.command == "exec":
        return cmd_exec(config, args.action, args.params)
    if args.command == "supabase-relay":
        from pc_control.bridge_supabase import SupabaseRelay

        SupabaseRelay(config).run_forever()
        return 0
    if args.command == "local-server":
        from pc_control.bridge_http import serve_forever

        serve_forever(config)
        return 0
    if args.command == "agent":
        from pc_control.local_agent import LocalVisionAgent

        agent = LocalVisionAgent(config)
        if args.task:
            agent.run_task(" ".join(args.task), max_steps=args.max_steps)
            return 0
        print("[Local-Agent] Interactive mode. Type a task (or 'exit' to quit).", flush=True)
        while True:
            try:
                task = input("\nTask> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not task or task.lower() in ("exit", "quit"):
                break
            agent.run_task(task, max_steps=args.max_steps)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
