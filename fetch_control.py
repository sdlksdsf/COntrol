#!/usr/bin/env python3
"""Prepare a command URL and decrypt a fetch-tool response, without secrets in URLs."""
import argparse
import base64
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from pc_control.fetch_bridge import decode, decrypt_response, parse_key, prepare

FOLDER = Path('.arena/fetch-session')


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='mode', required=True)
    prep = sub.add_parser('prepare')
    prep.add_argument('origin')
    prep.add_argument('boot')
    prep.add_argument('action')
    prep.add_argument('--params', default='{}')
    res = sub.add_parser('result')
    res.add_argument('response_file')
    args = p.parse_args()
    key = parse_key((FOLDER / 'key').read_text().strip())
    if args.mode == 'prepare':
        u = urlsplit(args.origin)
        if u.scheme != 'https' or not u.hostname or not u.hostname.endswith('.trycloudflare.com') or u.path not in ('', '/') or u.query or u.fragment or u.username or u.password or u.port:
            p.error('Only an HTTPS trycloudflare.com origin is accepted')
        params = json.loads(args.params)
        token, request_id = prepare(key, args.boot, args.action, params)
        (FOLDER / 'pending.json').write_text(json.dumps({'boot': args.boot, 'id': request_id}), encoding='utf-8')
        print(args.origin.rstrip('/') + '/v1/' + token)
        print('One-operation encrypted URL; use promptly, do not publish it.')
    else:
        text = Path(args.response_file).read_text(encoding='utf-8').strip()
        if text.startswith('```'):
            text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text).strip()
        obj = json.loads(text)
        pending = json.loads((FOLDER / 'pending.json').read_text())
        result = decrypt_response(key, pending['boot'], pending['id'], obj['payload'])
        if result.get('screenshot_b64'):
            dest = FOLDER / 'latest-screenshot.jpg'
            dest.write_bytes(base64.b64decode(result.pop('screenshot_b64'), validate=True))
            result['screenshot_file'] = str(dest)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0 if result.get('ok') else 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
