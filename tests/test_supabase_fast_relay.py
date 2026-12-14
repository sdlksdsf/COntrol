"""Supabase fast-path protocol tests using a local mock PostgREST endpoint."""
from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from pc_control.bridge_supabase import SupabaseRelay
from pc_control.executor import ExecutionResult
from test_executor import _make_config


class MockStore:
    def __init__(self):
        self.commands = [{'id': 'a-command', 'action': 'ping', 'params': {}, 'status': 'pending'}]
        self.saved = {}
        self.calls = []
        self.drop_first_complete = False
        self.missing = False


def serve(store):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers['Content-Length'])
            data = json.loads(self.rfile.read(n))
            store.calls.append((self.path, data, self.headers.get('apikey'), self.headers.get('Authorization')))
            if store.missing:
                self.send_response(404); self.end_headers(); return
            if self.path.endswith('/pc_claim_next_v1'):
                rows = [x for x in store.commands if x['status'] == 'pending'][:1]
                for row in rows:
                    row['status'] = 'running'
                out = rows
            elif self.path.endswith('/pc_complete_v1'):
                if data['p_command_id'] not in store.saved:
                    store.saved[data['p_command_id']] = data
                if store.drop_first_complete:
                    store.drop_first_complete = False
                    self.send_response(503); self.end_headers(); return
                out = True
            else:
                self.send_response(404); self.end_headers(); return
            body = json.dumps(out).encode()
            self.send_response(200); self.send_header('Content-Length', str(len(body)))
            self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
        def log_message(self, *args):
            pass
    return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


class FastRelayTests(unittest.TestCase):
    def setUp(self):
        self.store = MockStore()
        self.server = serve(self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.config = _make_config(supabase_url=f'http://127.0.0.1:{self.server.server_port}',
                                   supabase_service_key='jwt-test')
        self.relay = SupabaseRelay(self.config)

    def tearDown(self):
        self.relay.session.close()
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def test_claim_execute_complete_with_two_http_calls(self):
        cmd = self.relay._claim()
        self.assertEqual(cmd['id'], 'a-command')
        result = self.relay.executor.execute(cmd['action'], cmd['params'])
        self.relay._complete(cmd['id'], result)
        self.assertEqual(len(self.store.calls), 2)
        self.assertTrue(self.store.saved['a-command']['p_result']['pong'])
        self.assertEqual(self.store.calls[0][2:], ('jwt-test', 'Bearer jwt-test'))
        self.assertIsNone(self.relay._claim())

    def test_idempotent_completion_retry_never_executes_action_again(self):
        cmd = self.relay._claim()
        self.store.drop_first_complete = True
        res = ExecutionResult(ok=True, result={'completed': 1})
        with patch('pc_control.bridge_supabase.time.sleep') as sleep:
            self.relay._complete_until_saved(cmd['id'], res)
        sleep.assert_called_once_with(.5)
        self.assertEqual(len(self.store.saved), 1)
        self.assertEqual(len([c for c in self.store.calls if c[0].endswith('/pc_complete_v1')]), 2)
        self.assertEqual(len([c for c in self.store.calls if c[0].endswith('/pc_claim_next_v1')]), 1)

    def test_missing_rpc_fails_clearly(self):
        self.store.missing = True
        with self.assertRaisesRegex(RuntimeError, 'fast_relay.sql'):
            self.relay._claim()

    def test_secret_api_key_has_no_bearer(self):
        relay = SupabaseRelay(_make_config(supabase_url=self.config.supabase_url,
                                          supabase_service_key='sb_secret_test'))
        try:
            relay._claim()
            self.assertEqual(self.store.calls[-1][2:], ('sb_secret_test', None))
        finally:
            relay.session.close()

    def test_uncertain_claim_stops_without_fetching_or_executing_another(self):
        import requests
        with patch.object(self.relay, '_claim', side_effect=requests.Timeout('lost response')) as claim, \
             patch.object(self.relay.executor, 'execute') as execute:
            self.relay.run_forever(active_interval=.1, idle_interval=.25)
        claim.assert_called_once_with()
        execute.assert_not_called()

    def test_poll_interval_validation(self):
        with patch.dict('os.environ', {'PC_POLL_IDLE_SECONDS': 'nan'}):
            with self.assertRaises(ValueError):
                self.relay._interval('PC_POLL_IDLE_SECONDS', .25)
        with patch.dict('os.environ', {'PC_POLL_IDLE_SECONDS': '0.001'}):
            self.assertEqual(self.relay._interval('PC_POLL_IDLE_SECONDS', .25), .1)


if __name__ == '__main__':
    unittest.main()
