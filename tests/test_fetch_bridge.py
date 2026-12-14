"""Exercise the fetch bridge through real loopback HTTP and the actual executor."""
import json
import secrets
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from cryptography.exceptions import InvalidTag
from pc_control.executor import ActionExecutor, ExecutionResult
from pc_control.fetch_bridge import create_server, prepare, decrypt_response
from test_executor import _make_config


class FetchBridgeTests(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_bytes(32)
        self.executor = ActionExecutor(_make_config(control_mode='observe', allow_shell=False))
        self.server = create_server(self.key, self.executor, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = 'http://127.0.0.1:%d' % self.server.server_address[1]
        self.boot = self.server.bridge.boot

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def call(self, action, params=None):
        token, rid = prepare(self.key, self.boot, action, params or {})
        with urllib.request.urlopen(self.origin + '/v1/' + token, timeout=5) as r:
            raw = json.load(r)['payload']
        return decrypt_response(self.key, self.boot, rid, raw)

    def test_authenticated_ping_and_observe_policy(self):
        with urllib.request.urlopen(self.origin + '/health') as r:
            self.assertEqual(json.load(r)['boot'], self.boot)
        response = self.call('ping')
        self.assertTrue(response['ok'])
        self.assertTrue(response['result']['pong'])
        self.assertFalse(self.call('shell', {'command': 'echo blocked'})['ok'])
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.origin + '/v1/invalid')
        self.assertEqual(e.exception.code, 404)

    def test_duplicate_and_concurrent_request_executed_once(self):
        class Counting:
            calls = 0
            def execute(self, action, params):
                self.calls += 1
                time.sleep(.05)
                return ExecutionResult(True, {'number': self.calls})
        counter = Counting()
        self.server.bridge.executor = counter
        token, rid = prepare(self.key, self.boot, 'ping', {})
        def request(_):
            with urllib.request.urlopen(self.origin + '/v1/' + token, timeout=5) as r:
                return json.load(r)['payload']
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(request, range(4)))
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(counter.calls, 1)
        self.assertEqual(decrypt_response(self.key, self.boot, rid, results[0])['result']['number'], 1)
        for _ in range(4):
            self.call('ping')
        with self.assertRaises(urllib.error.HTTPError) as e:
            request(0)
        self.assertEqual(e.exception.code, 404)
        self.assertEqual(counter.calls, 5)

    def test_wrong_key_stale_request_boot_and_response_binding(self):
        for key, boot, now in ((secrets.token_bytes(32), self.boot, time.time()),
                               (self.key, self.boot, time.time() - 121),
                               (self.key, self.boot, time.time() + 121),
                               (self.key, 'AAAAAAAAAAAAAAAAAAAAAA', time.time())):
            token, _ = prepare(key, boot, 'ping', {}, now=now)
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(self.origin + '/v1/' + token)
        token, rid = prepare(self.key, self.boot, 'ping', {})
        with urllib.request.urlopen(self.origin + '/v1/' + token) as r:
            payload = json.load(r)['payload']
        with self.assertRaises(InvalidTag):
            decrypt_response(self.key, self.boot, 'wrong', payload)
        with self.assertRaises(InvalidTag):
            decrypt_response(secrets.token_bytes(32), self.boot, rid, payload)


if __name__ == '__main__':
    unittest.main()
