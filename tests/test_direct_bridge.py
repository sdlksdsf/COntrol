"""Integration tests: actual WebSocket device, HTTP controller, no Supabase."""
import asyncio
import json
import time
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp.test_utils import TestServer

from pc_control.direct_bridge import DirectHub, run_device, validate_origin
from pc_control.executor import ActionExecutor, ExecutionResult
from test_executor import _make_config


class DirectBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hub = DirectHub('device-secret', 'controller-secret')
        self.server = TestServer(self.hub.app())
        await self.server.start_server()
        self.origin = str(self.server.make_url('/')).rstrip('/')
        self.session = aiohttp.ClientSession()
        self.controller = {'Authorization': 'Bearer controller-secret'}
        self.task = None

    async def asyncTearDown(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        await self.session.close()
        await self.server.close()

    async def connect(self, executor):
        self.task = asyncio.create_task(run_device(self.origin, 'device-secret', executor,
                                                  allow_local_http=True, reconnect_delay=0.02))
        for _ in range(200):
            if self.hub.device is not None:
                return
            await asyncio.sleep(.005)
        self.fail('device did not connect')

    async def test_auth_real_executor_and_disconnect(self):
        async with self.session.get(self.origin + '/status') as r:
            self.assertEqual(r.status, 401)
        async with self.session.post(self.origin + '/execute', json={'action': 'ping'}) as r:
            self.assertEqual(r.status, 401)
        with self.assertRaises(aiohttp.WSServerHandshakeError):
            await self.session.ws_connect(self.origin + '/device', headers={'Authorization': 'Bearer wrong'})
        await self.connect(ActionExecutor(_make_config()))
        with self.assertRaises(aiohttp.WSServerHandshakeError) as conflict:
            await self.session.ws_connect(self.origin + '/device', headers={'Authorization': 'Bearer device-secret'})
        self.assertEqual(conflict.exception.status, 409)
        async with self.session.get(self.origin + '/status', headers=self.controller) as r:
            self.assertTrue((await r.json())['connected'])
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'ping'}) as r:
            data = await r.json()
            self.assertEqual(r.status, 200)
            self.assertTrue(data['ok'])
            self.assertTrue(data['result']['pong'])
            self.assertIn('hub_roundtrip_ms', data)
            self.assertIn('duration_ms', data)
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'read_file', 'params': []}) as r:
            self.assertEqual(r.status, 400)
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'not_real'}) as r:
            self.assertFalse((await r.json())['ok'])

    async def test_timeout_blocks_retry_until_action_finishes(self):
        class Slow:
            calls = 0
            def execute(self, action, params):
                self.calls += 1
                time.sleep(.75)
                return ExecutionResult(ok=True, result={'done': True})
        executor = Slow()
        await self.connect(executor)
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'slow', 'timeout': .5}) as r:
            self.assertEqual(r.status, 504)
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'again'}) as r:
            self.assertEqual(r.status, 409)
        await asyncio.sleep(.35)
        self.assertFalse(self.hub.pending)
        self.assertEqual(executor.calls, 1)
        async with self.session.post(self.origin + '/execute', headers=self.controller,
                                     json={'action': 'again'}) as r:
            self.assertTrue((await r.json())['ok'])
        self.assertEqual(executor.calls, 2)

    async def test_disconnect_returns_unknown(self):
        async with self.session.ws_connect(self.origin + '/device', headers={'Authorization': 'Bearer device-secret'}) as ws:
            request = asyncio.create_task(self.session.post(self.origin + '/execute', headers=self.controller,
                                                           json={'action': 'ping'}))
            await ws.receive()
            await ws.close()
            async with await request as r:
                self.assertEqual(r.status, 503)
                self.assertIn('unknown', (await r.json())['error'])


class UrlTests(unittest.TestCase):
    def test_url_policy(self):
        self.assertEqual(validate_origin('https://example.com/'), 'https://example.com')
        for url in ('http://example.com', 'https://u:p@example.com', 'https://example.com/path',
                    'https://example.com/?key=bad', 'file:///tmp/a', 'http://127.0.0.1'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_origin(url)
        self.assertEqual(validate_origin('http://127.0.0.1:8766', True), 'http://127.0.0.1:8766')

    def test_secrets_must_be_distinct(self):
        for a, b in (('', 'a'), ('a', ''), ('same', 'same')):
            with self.assertRaises(ValueError):
                DirectHub(a, b)


if __name__ == '__main__':
    unittest.main()
