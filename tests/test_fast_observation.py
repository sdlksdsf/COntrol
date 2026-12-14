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

    def test_page_scope_prefers_real_document_over_chrome_and_tiny_fake_document(self):
        prompt = Node('Ask anything', 'Edit', (120, 160, 350, 200), rid=(51,))
        doc = Node('Active webpage', 'Document', (100, 100, 500, 500), [prompt], rid=(50,))
        fake_doc = Node('Loading', 'Document', (5, 5, 20, 20), rid=(20,))
        chrome = Node('Top bar container', 'Group', (0, 0, 500, 80),
                      [fake_doc] + [Node('unrelated') for _ in range(180)])
        page_container = Node('Page container', 'Group', (0, 80, 500, 500), [doc], rid=(49,))
        content = Node('Browser contents', 'Group', (0, 0, 500, 500), [chrome, page_container], rid=(48,))
        root = Node('Active webpage - Opera', 'Window', (0, 0, 500, 500), [content])
        observer = UIObserver(lambda: (42, root))
        result = observer.observe(scope='page', max_nodes=20, max_depth=8)
        self.assertEqual(result['page_root'], 'document')
        self.assertIn('Ask anything', [item['name'] for item in result['elements']])
        self.assertNotIn('unrelated', [item['name'] for item in result['elements']])
        ref = next(item['ref'] for item in result['elements'] if item['name'] == 'Ask anything')
        with patch('pc_control.uia.input_ctrl.move'), patch('pc_control.uia.input_ctrl.click') as click:
            observer.click_ref(ref)
            click.assert_called_once_with(235, 180)

    def test_page_scope_rejects_multiple_visible_documents(self):
        doc1 = Node('left', 'Document', (0, 80, 250, 500))
        doc2 = Node('right', 'Document', (250, 80, 500, 500))
        root = Node('left and right - Opera', 'Window', (0, 0, 500, 500), [doc1, doc2])
        with self.assertRaisesRegex(ValueError, 'Multiple visible page documents'):
            UIObserver(lambda: (42, root)).observe(scope='page')

    def test_page_scope_ignores_full_size_unnamed_or_wrong_document(self):
        blank = Node('', 'Document', (0, 80, 500, 500), [Node('', 'Pane')])
        unrelated = Node('Different tab', 'Document', (0, 80, 500, 500), [Node('Wrong', 'Button')])
        prompt = Node('Question', 'Edit', (120, 160, 350, 200))
        active = Node('Expected page', 'Document', (0, 80, 500, 500), [prompt])
        content = Node('Browser contents', 'Group', (0, 0, 500, 500), [blank, unrelated, active])
        root = Node('Expected page - Opera', 'Window', (0, 0, 500, 500), [content])
        result = UIObserver(lambda: (42, root)).observe(scope='page')
        self.assertEqual(result['page_root'], 'document')
        self.assertIn('Question', [e['name'] for e in result['elements']])
        self.assertNotIn('Wrong', [e['name'] for e in result['elements']])

    def test_page_scope_ignores_invisible_and_tiny_documents(self):
        fake = Node('loading', 'Document', (0, 0, 16, 16))
        hidden = Node('other tab', 'Document', (0, 80, 500, 500))
        hidden.visible = False
        page = Node('Browser contents', 'Group', (0, 0, 500, 500), [Node('Fallback', 'Button')])
        root = Node('Opera', 'Window', (0, 0, 500, 500), [fake, hidden, page])
        result = UIObserver(lambda: (42, root)).observe(scope='page')
        self.assertEqual(result['page_root'], 'browser_content_fallback')
        self.assertIn('Fallback', [e['name'] for e in result['elements']])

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

    def test_page_observation_defaults_are_broader_but_remain_configurable(self):
        ex = ActionExecutor(_make_config())
        with patch.object(ex._observer, 'observe', return_value={}) as observe:
            self.assertTrue(ex.execute('observe', {'scope': 'page'}).ok)
            self.assertEqual(observe.call_args.kwargs['max_nodes'], 250)
            self.assertEqual(observe.call_args.kwargs['max_depth'], 15)
            self.assertTrue(ex.execute('observe', {'scope': 'page', 'max_nodes': 50, 'max_depth': 4}).ok)
            self.assertEqual(observe.call_args.kwargs['max_nodes'], 50)
            self.assertEqual(observe.call_args.kwargs['max_depth'], 4)
            self.assertTrue(ex.execute('observe', {}).ok)
            self.assertEqual(observe.call_args.kwargs['max_nodes'], 120)
            self.assertEqual(observe.call_args.kwargs['max_depth'], 8)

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
