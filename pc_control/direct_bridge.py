"""Experimental persistent WebSocket bridge without Supabase or polling.

The hub is a session-scoped endpoint, normally behind Arena's TLS preview proxy.
It is not peer-to-peer. Both device and controller use separate bearer secrets.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

MAX_MESSAGE = 12 * 1024 * 1024
MAX_COMMAND = 1024 * 1024


def _valid_token(provided: str | None, expected: str) -> bool:
    # Constant-time comparison; never accept a missing/empty secret.
    return bool(provided and expected) and secrets.compare_digest(provided, 'Bearer ' + expected)


def validate_origin(origin: str, allow_local_http: bool = False) -> str:
    """Allow HTTPS only, with an explicit exception for loopback test servers."""
    parts = urlsplit(origin.strip())
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/'):
        raise ValueError('URL must be an origin only, with no credentials, path, query or fragment')
    if not parts.hostname or parts.scheme not in ('https', 'http'):
        raise ValueError('Enter a valid HTTPS preview origin')
    # Accessing .port validates malformed/out-of-range ports.
    _ = parts.port
    if parts.scheme == 'http':
        try:
            local = ipaddress.ip_address(parts.hostname).is_loopback
        except ValueError:
            local = parts.hostname.lower() == 'localhost'
        if not (allow_local_http and local):
            raise ValueError('Only HTTPS is allowed outside explicit loopback tests')
    return origin.strip().rstrip('/')


class DirectHub:
    def __init__(self, device_token: str, controller_token: str) -> None:
        if not device_token or not controller_token or device_token == controller_token:
            raise ValueError('Separate device and controller tokens are required')
        self.device_token = device_token
        self.controller_token = controller_token
        self.device: web.WebSocketResponse | None = None
        self.device_lock = asyncio.Lock()
        self.pending: dict[str, asyncio.Future] = {}
        self.command_lock = asyncio.Lock()

    def app(self) -> web.Application:
        app = web.Application(client_max_size=MAX_COMMAND)
        app.router.add_get('/health', self.health)
        app.router.add_get('/status', self.status)
        app.router.add_get('/device', self.connect_device)
        app.router.add_post('/execute', self.execute)
        app.on_shutdown.append(self.shutdown)
        return app

    async def health(self, request: web.Request) -> web.Response:
        return web.json_response({'ok': True, 'service': 'pc-control-direct'})

    async def status(self, request: web.Request) -> web.Response:
        if not _valid_token(request.headers.get('Authorization'), self.controller_token):
            raise web.HTTPUnauthorized()
        return web.json_response({'connected': self.device is not None and not self.device.closed,
                                  'busy': bool(self.pending)})

    async def connect_device(self, request: web.Request) -> web.StreamResponse:
        if not _valid_token(request.headers.get('Authorization'), self.device_token):
            raise web.HTTPUnauthorized()
        # Reserve the single device slot before the first await that upgrades it.
        async with self.device_lock:
            if self.device is not None and not self.device.closed:
                raise web.HTTPConflict(text='A device is already connected')
            ws = web.WebSocketResponse(heartbeat=20, max_msg_size=MAX_MESSAGE, compress=False)
            await ws.prepare(request)
            self.device = ws
        print('[Direct-Hub] Device connected.', flush=True)
        try:
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                        if not isinstance(data, dict) or data.get('type') != 'result':
                            continue
                        request_id = data.get('id')
                        if not isinstance(request_id, str):
                            continue
                        future = self.pending.pop(request_id, None)
                        if future is not None and not future.done():
                            future.set_result(data)
                    except (ValueError, TypeError):
                        continue
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    break
        finally:
            async with self.device_lock:
                if self.device is ws:
                    self.device = None
            for future in self.pending.values():
                if not future.done():
                    future.set_result({'type': 'error', 'error': 'Device disconnected; outcome may be unknown'})
            self.pending.clear()
            print('[Direct-Hub] Device disconnected.', flush=True)
        return ws

    async def execute(self, request: web.Request) -> web.Response:
        if not _valid_token(request.headers.get('Authorization'), self.controller_token):
            raise web.HTTPUnauthorized()
        try:
            data = await request.json()
            if not isinstance(data, dict) or not isinstance(data.get('action'), str):
                raise ValueError('action must be a string')
            action = data['action'].strip()
            params = data.get('params', {})
            if not action or len(action) > 100 or not isinstance(params, dict):
                raise ValueError('Invalid action or params')
            timeout = float(data.get('timeout', 30))
            if not 0.5 <= timeout <= 120:
                raise ValueError('timeout must be between 0.5 and 120 seconds')
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        async with self.command_lock:
            ws = self.device
            if ws is None or ws.closed:
                return web.json_response({'ok': False, 'error': 'Device not connected'}, status=503)
            # If a previous HTTP call timed out, its operation may still be running.
            if self.pending:
                return web.json_response({'ok': False, 'error': 'Previous action still pending; inspect before retrying'}, status=409)
            request_id = secrets.token_hex(16)
            future = asyncio.get_running_loop().create_future()
            self.pending[request_id] = future
            start = time.perf_counter()
            try:
                await ws.send_json({'type': 'execute', 'id': request_id, 'action': action, 'params': params})
            except (ConnectionError, RuntimeError):
                self.pending.pop(request_id, None)
                return web.json_response({'ok': False, 'error': 'Connection lost; outcome may be unknown'}, status=503)
            try:
                # A timeout does not cancel the PC action. Keep the slot occupied until
                # its result arrives or the device disconnects; never auto-retry.
                result = await asyncio.wait_for(asyncio.shield(future), timeout)
            except asyncio.TimeoutError:
                return web.json_response({'ok': False, 'error': 'Timed out; action outcome unknown. Do not retry blindly.'}, status=504)
            if result.get('type') != 'result':
                return web.json_response({'ok': False, 'error': result.get('error', 'Connection lost; outcome unknown')}, status=503)
            result.pop('type', None)
            result.pop('id', None)
            result['hub_roundtrip_ms'] = round((time.perf_counter() - start) * 1000, 1)
            return web.json_response(result)

    async def shutdown(self, app: web.Application) -> None:
        if self.device is not None:
            await self.device.close(code=1001, message=b'Hub shutdown')


async def run_device(origin: str, token: str, executor: Any, *, allow_local_http: bool = False,
                     reconnect_delay: float = 2.0) -> None:
    """Reconnect after disconnects; never replay any already-received commands."""
    origin = validate_origin(origin, allow_local_http)
    if not token:
        raise ValueError('Device pairing key is required')
    headers = {'Authorization': 'Bearer ' + token}
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.ws_connect(origin + '/device', headers=headers, heartbeat=20,
                                              max_msg_size=MAX_MESSAGE, compress=0) as ws:
                    print('[Direct-PC] Connected. Press Ctrl+C to disconnect.', flush=True)
                    worker = None

                    async def perform(cmd: dict) -> None:
                        print(f"[Direct-PC] -> {cmd['action']}", flush=True)
                        try:
                            res = await asyncio.to_thread(executor.execute, cmd['action'], cmd['params'])
                            payload = {'type': 'result', 'id': cmd['id'], 'ok': res.ok,
                                       'result': res.result, 'screenshot_b64': res.screenshot_b64,
                                       'error': res.error, 'duration_ms': res.duration_ms}
                            if not ws.closed:
                                await ws.send_json(payload)
                            print(f"[Direct-PC] <- {cmd['action']} ({res.duration_ms}ms) {'OK' if res.ok else 'ERROR'}", flush=True)
                        except (ConnectionError, RuntimeError, TypeError, ValueError) as exc:
                            print(f'[Direct-PC] Result could not be delivered: {type(exc).__name__}', flush=True)
                            await ws.close()

                    try:
                        async for msg in ws:
                            if msg.type != aiohttp.WSMsgType.TEXT:
                                continue
                            try:
                                cmd = json.loads(msg.data)
                                if (not isinstance(cmd, dict) or cmd.get('type') != 'execute'
                                        or not isinstance(cmd.get('id'), str)
                                        or not isinstance(cmd.get('action'), str)
                                        or not isinstance(cmd.get('params'), dict)):
                                    continue
                                if worker and not worker.done():
                                    await ws.close(message=b'Device busy')
                                    break
                                worker = asyncio.create_task(perform(cmd))
                            except (TypeError, ValueError, json.JSONDecodeError):
                                continue
                    finally:
                        # Never reconnect and accept another action while one is still running.
                        if worker:
                            await worker
            except aiohttp.WSServerHandshakeError as exc:
                if exc.status in (401, 403):
                    raise RuntimeError('Pairing rejected: check the session URL/key and start a fresh session') from exc
                print(f'[Direct-PC] Connection rejected ({exc.status}); retrying.', flush=True)
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
                print('[Direct-PC] Connection lost; reconnecting. No commands will be replayed.', flush=True)
            await asyncio.sleep(reconnect_delay)


def write_private(path: Path, content: str) -> None:
    """Create a private session file without placing keys in logs or arguments."""
    import os
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != 'nt':
        path.parent.chmod(0o700)
    # File is local to the sandbox's private session directory; also avoid symlinks.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, 'O_NOFOLLOW'):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    if os.name != 'nt':
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(content)
