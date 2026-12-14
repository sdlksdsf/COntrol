"""Bounded page-scoping, synchronization and batch integration tests."""
import types
import unittest
from unittest.mock import patch
from pc_control.executor import ActionExecutor
from pc_control.screen import ScreenCapture, wait_screen
from pc_control.uia import UIObserver
from tests.test_executor import _make_config
from tests.test_uia import Node

class FastObservationTests(unittest.TestCase):
    def make_page(self):
        link = Node('View more', 'Hyperlink', (10, 10, 80, 40), rid=(10,))
        page = Node('Browser contents', 'Group', (0, 0, 500, 500), [link], rid=(9,))
        sidebar = Node('Browser sidebar', 'Group', (0, 0, 100, 500),
                       [Node('unused') for _ in range(190)])
        root = Node('Browser', 'Window', (0, 0, 500, 500),
                    [Node('Browser client', 'Group', (0, 0, 500, 500), [sidebar, page])])
        return root, link

    def test_page_scope_prunes_sidebar_and_ref_is_resolved_from_root(self):
        root, link = self.make_page()
        obs = UIObserver(lambda: (42, root))
        result = obs.observe(scope='page', max_nodes=10)
        self.assertEqual(result['scope'], 'page')
        match = next(e for e in result['elements'] if e['name'] == 'View more')
        self.assertFalse(any(e['name'] == 'unused' for e in result['elements']))
        with patch('pc_control.uia.input_ctrl.move'), patch('pc_control.uia.input_ctrl.click') as click:
            self.assertEqual(obs.click_ref(match['ref'])['clicked'], 'View more')
            click.assert_called_once_with(45, 25)

    def test_page_scope_failure_does_not_reuse_old_refs(self):
        root, _ = self.make_page()
        obs = UIObserver(lambda: (42, root))
        ref = obs.observe()['elements'][0]['ref']
        root._children = []
        with self.assertRaisesRegex(RuntimeError, 'not found'):
            obs.observe(scope='page')
        with self.assertRaisesRegex(ValueError, 'stale'):
            obs.click_ref(ref)

    def test_page_scope_bad_value(self):
        obs = UIObserver(lambda: (42, self.make_page()[0]))
        with self.assertRaises(ValueError):
            obs.observe(scope='other')

    def test_wait_screen_static_and_changing_frames(self):
        class Grabber:
            monitors = [None, {'left':0,'top':0,'width':2,'height':2}]
            def __init__(self, changing=False):
                self.changing, self.count = changing, 0
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def grab(self, target):
                self.count += 1
                value = (self.count % 2) * 255 if self.changing else 0
                return types.SimpleNamespace(size=(2,2), bgra=bytes([value,value,value,255])*4)
        with patch('mss.mss', return_value=Grabber()):
            r = wait_screen(timeout=.4, min_wait=.1, stable_for=.1, interval=.05)
            self.assertTrue(r['stable'])
            self.assertLess(r['elapsed_ms'], 400)
        with patch('mss.mss', return_value=Grabber(changing=True)):
            r = wait_screen(timeout=.2, min_wait=.1, stable_for=.1, interval=.05)
            self.assertFalse(r['stable'])

    def test_unstable_screen_stops_batch(self):
        ex = ActionExecutor(_make_config())
        with patch('pc_control.screen.wait_screen', return_value={'stable':False, 'notice':'not stable'}):
            r = ex.execute('batch', {'steps':[{'action':'wait_screen'}, {'action':'ping'}]})
        self.assertFalse(r.ok)
        self.assertEqual(len(r.result['steps']), 1)
        self.assertIn('not stable', r.result['steps'][0]['error'])

    def test_batch_final_screenshot_success_and_failure(self):
        ex = ActionExecutor(_make_config())
        cap = ScreenCapture(b'test', 200, 200, 100, 100, 0, 0)
        with patch('pc_control.screen.capture_screen', return_value=cap):
            r = ex.execute('batch', {'steps':[{'action':'ping'}], 'return_screenshot':True})
        self.assertTrue(r.ok)
        self.assertEqual(r.screenshot_b64, 'dGVzdA==')
        self.assertEqual(r.result['steps'][-1]['action'], 'screenshot')
        with patch('pc_control.screen.capture_screen', side_effect=RuntimeError('no screen')):
            r = ex.execute('batch', {'steps':[{'action':'ping'}], 'return_screenshot':True})
        self.assertFalse(r.ok)
        self.assertEqual(r.result['steps'][-1]['action'], 'screenshot')

if __name__ == '__main__':
    unittest.main()
