#!/usr/bin/env python3
"""Controller-side helper for the session hub. Run only inside the hub sandbox."""
import argparse
import base64
import json
import time
import urllib.error
import urllib.request
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description='Control an attached device via the local direct hub')
    parser.add_argument('action', help='Action name, or status')
    parser.add_argument('--params', default='{}', help='JSON object')
    parser.add_argument('--timeout', type=float, default=30)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--session-dir', default='.arena/direct-session')
    args = parser.parse_args()
    folder = Path(args.session_dir)
    token = (folder / 'controller-key').read_text(encoding='utf-8').strip()
    headers = {'Authorization': 'Bearer ' + token}
    data = None
    path = '/status'
    if args.action != 'status':
        path = '/execute'
        params = json.loads(args.params)
        if not isinstance(params, dict):
            parser.error('--params must be a JSON object')
        data = json.dumps({'action': args.action, 'params': params, 'timeout': args.timeout}).encode()
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(f'http://127.0.0.1:{args.port}{path}', data=data, headers=headers)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=args.timeout + 5) as response:
            payload = json.load(response)
            code = response.status
    except urllib.error.HTTPError as exc:
        code = exc.code
        payload = json.load(exc)
    payload['controller_http_ms'] = round((time.perf_counter() - started) * 1000, 1)
    if payload.get('screenshot_b64'):
        target = folder / 'latest-screenshot.jpg'
        target.write_bytes(base64.b64decode(payload.pop('screenshot_b64'), validate=True))
        payload['screenshot_file'] = str(target)
    print(json.dumps(payload, indent=2))
    return 0 if code < 400 and payload.get('ok', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
