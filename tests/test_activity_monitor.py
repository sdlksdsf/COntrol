"""Thread lifecycle, privacy, bounded deltas, and executor contract."""
import sys
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

from pc_control.activity_monitor import ActivityMonitor, _sample_windows
from pc_control.executor import ActionExecutor
from tests.test_executor import _make_config


def sample(name='Search'):
    return {'blocked':False, 'window':{'title':'Browser','bounds':[0,0,500,500]},
            'scope':'page', 'elements':[{'name':name,'role':'Button',
                                        'bounds':[5,5,25,25], 'enabled':True}], 'truncated':False}


def wait_for(predicate, timeout=2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError('timed out waiting for monitor')


class MonitorTests(unittest.TestCase):
    def test_snapshots_deltas_and_stop_purge(self):
        current = [sample()]
        monitor = ActivityMonitor(lambda *args: current[0])
        started = monitor.start(interval=.5, duration=5)
        try:
            wait_for(lambda: monitor.get()['revision'] == 1)
            first = monitor.get()
            self.assertEqual(first['snapshot']['elements'][0]['name'], 'Search')
            self.assertNotIn('ref', first['snapshot']['elements'][0])
            unchanged = monitor.get(since_revision=1, run_id=started['run_id'])
            self.assertFalse(unchanged['changed'])
            self.assertIsNone(unchanged['snapshot'])
            current[0] = sample('Next')
            wait_for(lambda: monitor.get()['revision'] == 2)
            changed = monitor.get(since_revision=1, run_id=started['run_id'])
            self.assertEqual(changed['events'][0]['change']['added'][0]['name'], 'Next')
            self.assertEqual(changed['events'][0]['change']['removed'][0]['name'], 'Search')
            self.assertTrue(monitor.get(since_revision=0, run_id='old')['changed'])
            with self.assertRaisesRegex(ValueError, 'revision'):
                monitor.get(since_revision=100, run_id=started['run_id'])
            with self.assertRaisesRegex(RuntimeError, 'already running'):
                monitor.start()
        finally:
            monitor.stop()
            wait_for(lambda: monitor.get()['status'] == 'stopped')
        self.assertIsNone(monitor.get()['snapshot'])
        self.assertEqual(monitor.get()['events'], [])

    def test_stop_during_slow_scan_does_not_repopulate(self):
        entered, release = threading.Event(), threading.Event()
        def slow(*args):
            entered.set()
            release.wait(2)
            return sample('Private')
        monitor = ActivityMonitor(slow)
        monitor.start()
        self.assertTrue(entered.wait(1))
        self.assertEqual(monitor.stop()['status'], 'stopping')
        self.assertIsNone(monitor.get()['snapshot'])
        release.set()
        wait_for(lambda: monitor.get()['status'] == 'stopped')
        self.assertIsNone(monitor.get()['snapshot'])
        self.assertEqual(monitor.get()['events'], [])

    def test_errors_are_reported_and_no_stale_snapshot(self):
        results = [sample()]
        def read(*args):
            if results[0] is None:
                raise RuntimeError('UIA provider unavailable')
            return results[0]
        monitor = ActivityMonitor(read)
        monitor.start(interval=.5, duration=5)
        try:
            wait_for(lambda: monitor.get()['status'] == 'running')
            results[0] = None
            wait_for(lambda: monitor.get()['status'] == 'error')
            self.assertIsNone(monitor.get()['snapshot'])
            self.assertIn('UIA provider unavailable', monitor.get()['error'])
        finally:
            monitor.stop()
            wait_for(lambda: monitor.get()['status'] == 'stopped')

    def test_options_and_read_only_executor(self):
        monitor = ActivityMonitor(lambda *args: sample())
        with self.assertRaises(ValueError):
            monitor.start(exclude_titles=[''])
        with self.assertRaises(ValueError):
            monitor.start(scope='bad')
        with self.assertRaises(ValueError):
            monitor.start(interval=float('nan'))
        ex = ActionExecutor(_make_config(control_mode='observe'))
        ex._monitor = monitor
        result = ex.execute('watch_start', {'interval':.01, 'duration':1})
        try:
            self.assertTrue(result.ok)
            self.assertEqual(result.result['interval_seconds'], .5)
            self.assertEqual(result.result['duration_seconds'], 5)
            self.assertTrue(ex.execute('watch_get').ok)
        finally:
            self.assertTrue(ex.execute('watch_stop').ok)
            wait_for(lambda: monitor.get()['status'] == 'stopped')

    def test_automatic_expiry_clears_cached_content(self):
        monitor = ActivityMonitor(lambda *args: sample('temporary'))
        monitor.start(interval=.5, duration=5)
        wait_for(lambda: monitor.get()['revision'] >= 1)
        wait_for(lambda: monitor.get()['status'] == 'expired', timeout=6)
        self.assertIsNone(monitor.get()['snapshot'])
        self.assertEqual(monitor.get()['events'], [])

    def test_bounded_history_reports_gap(self):
        monitor = ActivityMonitor(lambda *args: sample())
        with monitor._lock:
            monitor._run_id = 'test'
            monitor._revision = 25
            for i in range(1, 26):
                monitor._events.append({'revision':i})
        data = monitor.get(since_revision=1, run_id='test')
        self.assertTrue(data['history_gap'])
        self.assertEqual(len(data['events']), 5)
        self.assertEqual(data['events'][-1]['revision'], 25)

    def test_platform_error_and_sanitized_windows_snapshot(self):
        with patch('pc_control.activity_monitor.platform.system', return_value='Linux'):
            with self.assertRaisesRegex(RuntimeError, 'Windows'):
                ActivityMonitor().start()
        raw = {'name':'Search', 'role':'Button', 'bounds':[1,2,3,4], 'enabled':True,
               'ref':'secret-snapshot-ref', 'automation_id':'not-returned'}
        result = {'elements':[raw], 'window':{'title':'Browser'}, 'scope':'page', 'truncated':False}
        fake_observer = Mock()
        fake_observer.observe.return_value = result
        com = types.SimpleNamespace(CoInitialize=Mock(), CoUninitialize=Mock())
        root = types.SimpleNamespace(name='Browser')
        fake_user32 = types.SimpleNamespace(GetForegroundWindow=Mock(return_value=42))
        fake_ctypes_windll = types.SimpleNamespace(user32=fake_user32)
        with patch('pc_control.activity_monitor.platform.system', return_value='Windows'), \
             patch.dict(sys.modules, {'pythoncom':com}), \
             patch('pc_control.activity_monitor._foreground', return_value=(42, root)), \
             patch('pc_control.activity_monitor.UIObserver', return_value=fake_observer), \
             patch('pc_control.activity_monitor.ctypes.windll', fake_ctypes_windll, create=True):
            data = _sample_windows('page', 100, 2000, [])
            self.assertNotIn('ref', data['elements'][0])
            self.assertNotIn('automation_id', data['elements'][0])
            blocked = _sample_windows('page', 100, 2000, ['brows'])
            self.assertTrue(blocked['blocked'])
            self.assertIsNone(blocked['window'])
            self.assertEqual(blocked['elements'], [])
            fake_user32.GetForegroundWindow.return_value = 43
            with self.assertRaisesRegex(RuntimeError, 'Foreground.*changed'):
                _sample_windows('page', 100, 2000, [])
            self.assertEqual(com.CoInitialize.call_count, 3)
            self.assertEqual(com.CoUninitialize.call_count, 3)

if __name__ == '__main__':
    unittest.main()
