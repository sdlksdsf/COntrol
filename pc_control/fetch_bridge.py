"""Experimental encrypted command bridge for a GET-only web-fetch tool.

Bind only to loopback; expose only this server using a temporary TLS tunnel.
A prepared request URL is a short-lived, single-operation capability, not a
general-purpose API key. Requests and results are end-to-end authenticated and
encrypted; intermediaries still see URL, timing and sizes. GET is used because
Arena's fetch tool does not support POST. Do not use in production.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_REQUEST = 6000
MAX_RESULTS = 8 * 1024 * 1024
MAX_OPERATIONS = 10000
WINDOW_SECONDS = 120


def encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')


def decode(text: str) -> bytes:
    if not text or any(ch not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' for ch in text):
        raise ValueError('Invalid encoding')
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def parse_key(text: str) -> bytes:
    raw = decode(text.strip())
    if len(raw) != 32:
        raise ValueError('Pairing key must be a 32-byte base64url key')
    return raw


def derive(key: bytes, context: bytes) -> bytes:
    return hmac.new(key, b'pc-fetch-bridge-v1\0' + context, hashlib.sha256).digest()


def prepare(key: bytes, boot: str, action: str, params: dict, now: float | None = None) -> tuple[str, str]:
    if len(decode(boot)) != 16 or not isinstance(action, str) or not action or not isinstance(params, dict):
        raise ValueError('Invalid session, action or params')
    request_id = encode(secrets.token_bytes(16))
    data = json.dumps({'id': request_id, 'time': time.time() if now is None else now,
                       'action': action, 'params': params}, separators=(',', ':')).encode()
    nonce = os.urandom(12)
    payload = encode(nonce + AESGCM(derive(key, b'request')).encrypt(nonce, data, boot.encode()))
    if len(payload) > MAX_REQUEST:
        raise ValueError('Command is too large for this transport')
    return payload, request_id


def decrypt_response(key: bytes, boot: str, request_id: str, payload: str) -> dict:
    raw = decode(payload)
    if len(raw) < 28:
        raise ValueError('Invalid encrypted response')
    plaintext = AESGCM(derive(key, b'response')).decrypt(raw[:12], raw[12:], (boot + ':' + request_id).encode())
    result = json.loads(plaintext)
    if not isinstance(result, dict):
        raise ValueError('Invalid response')
    return result


class FetchBridge:
    def __init__(self, key: bytes, executor: Any):
        if len(key) != 32:
            raise ValueError('Invalid pairing key')
        self.key = key
        self.executor = executor
        self.boot = encode(secrets.token_bytes(16))
        self.lock = threading.Lock()
        self.seen: set[str] = set()
        self.cache: OrderedDict[str, str] = OrderedDict()

    def handle(self, token: str) -> str:
        if len(token) > MAX_REQUEST:
            raise ValueError('Invalid request')
        raw = decode(token)
        if len(raw) < 28:
            raise ValueError('Invalid request')
        plaintext = AESGCM(derive(self.key, b'request')).decrypt(raw[:12], raw[12:], self.boot.encode())
        cmd = json.loads(plaintext)
        if not isinstance(cmd, dict):
            raise ValueError('Invalid request')
        request_id, timestamp, action, params = cmd.get('id'), cmd.get('time'), cmd.get('action'), cmd.get('params')
        if not isinstance(request_id, str) or len(decode(request_id)) != 16:
            raise ValueError('Invalid request')
        if not isinstance(timestamp, (int, float)) or not abs(time.time() - timestamp) <= WINDOW_SECONDS:
            raise ValueError('Expired request')
        if not isinstance(action, str) or not 1 <= len(action) <= 100 or not isinstance(params, dict):
            raise ValueError('Invalid request')
        digest = hashlib.sha256(raw).hexdigest()
        # Serialize executions and keep a bounded replay cache. Never re-execute,
        # even when a response has been evicted. Stop when the set fills.
        with self.lock:
            if request_id in self.seen:
                if digest not in self.cache:
                    raise ValueError('Previously handled')
                return self.cache[digest]
            if len(self.seen) >= MAX_OPERATIONS:
                raise ValueError('Session exhausted; restart')
            self.seen.add(request_id)
            print(f'[Fetch-PC] -> {action}', flush=True)
            try:
                result = self.executor.execute(action, params)
                out = {'ok': result.ok, 'result': result.result, 'screenshot_b64': result.screenshot_b64,
                       'error': result.error, 'duration_ms': result.duration_ms}
                print(f'[Fetch-PC] <- {action} ({result.duration_ms}ms) {"OK" if result.ok else "ERROR"}', flush=True)
            except Exception:
                out = {'ok': False, 'error': 'Execution failed; inspect before retrying', 'result': {}}
                print('[Fetch-PC] Execution failed; inspect before retrying.', flush=True)
            body = json.dumps(out, separators=(',', ':'), ensure_ascii=True).encode()
            if len(body) > MAX_RESULTS:
                body = b'{"ok":false,"error":"Result exceeds bridge limit; action may have run","result":{}}'
            nonce = os.urandom(12)
            encrypted = encode(nonce + AESGCM(derive(self.key, b'response')).encrypt(
                nonce, body, (self.boot + ':' + request_id).encode()))
            self.cache[digest] = encrypted
            while len(self.cache) > 3:
                self.cache.popitem(last=False)
            return encrypted


def create_server(key: bytes, executor: Any, port: int = 8877) -> ThreadingHTTPServer:
    bridge = FetchBridge(key, executor)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path)
            try:
                if path.query or path.fragment:
                    raise ValueError('Unexpected query')
                if path.path == '/health':
                    obj = {'ok': True, 'service': 'pc-fetch-bridge', 'boot': bridge.boot}
                elif path.path.startswith('/v1/') and path.path.count('/') == 2:
                    obj = {'payload': bridge.handle(path.path[4:])}
                else:
                    raise ValueError('Not found')
                body = json.dumps(obj, separators=(',', ':')).encode('ascii')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Cache-Control', 'no-store, private')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ValueError, TypeError, InvalidTag, json.JSONDecodeError, UnicodeError):
                self.send_error(404, 'Not found')
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, format: str, *args: Any) -> None:
            # URLs contain short-lived encrypted command capabilities.
            pass

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    server.bridge = bridge  # type: ignore[attr-defined]
    return server
