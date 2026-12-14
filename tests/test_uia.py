"""Windows UIA semantics tested with fake providers; no live Windows required."""
import types
import unittest
from unittest.mock import patch

from pc_control.uia import UIObserver
from pc_control.executor import ActionExecutor
from pc_control.screen import ScreenCapture
from tests.test_executor import _make_config


class Node:
    def __init__(self, name, role='Button', bounds=(10, 10, 40, 40), children=(), rid=(1,)):
        self.name, self.control_type, self.automation_id = name, role, ''
        self.rectangle = types.SimpleNamespace(**dict(zip(('left','top','right','bottom'), bounds)))
        self.visible = self.enabled = True
        self.runtime_id = rid
        self._children = list(children)
    def iter_children(self):
        return iter(self._children)


class UITests(unittest.TestCase):
    def setUp(self):
        self.child = Node('Search', rid=(2,))
        self.root = Node('Browser', 'Window', (0, 0, 500, 500), [self.child])
        self.hwnd = 12
        self.obs = UIObserver(lambda: (self.hwnd, self.root))

    def test_snapshot_and_click_visible_with_no_com_objects_retained(self):
        data = self.obs.observe()
        ref = data['elements'][0]['ref']
        self.assertEqual(data['elements'][0]['name'], 'Search')
        with patch('pc_control.uia.input_ctrl.move') as move, patch('pc_control.uia.input_ctrl.click') as click:
            result = self.obs.click_ref(ref)
            move.assert_called_once_with(25, 25, duration=0.35)
            click.assert_called_once_with(25, 25)
            self.assertEqual(result['clicked'], 'Search')
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.obs.click_ref(ref)

    def test_changed_element_or_window_fails_without_click(self):
        ref = self.obs.observe()['elements'][0]['ref']
        self.child.runtime_id = (3,)
        with patch('pc_control.uia.input_ctrl.click') as click:
            with self.assertRaisesRegex(ValueError, 'Stale'):
                self.obs.click_ref(ref)
            click.assert_not_called()
        ref = self.obs.observe()['elements'][0]['ref']
        self.hwnd = 13
        with self.assertRaisesRegex(ValueError, 'window changed'):
            self.obs.click_ref(ref)

    def test_bounds_and_timeout_and_snapshot_invalidation(self):
        ref = self.obs.observe()['elements'][0]['ref']
        self.obs._snapshot['created'] -= 31
        with self.assertRaisesRegex(ValueError, 'expired'):
            self.obs.click_ref(ref)
        ref = self.obs.observe()['elements'][0]['ref']
        self.obs.observe()
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.obs.click_ref(ref)
        self.child.rectangle.left = 600
        self.child.rectangle.right = 620
        ref = self.obs.observe()['elements'][0]['ref']
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.obs.click_ref(ref)

    def test_bounded_and_password_omitted(self):
        self.child._element = types.SimpleNamespace(CurrentIsPassword=True)
        self.assertEqual(self.obs.observe()['elements'], [])
        self.child._element.CurrentIsPassword = False
        data = self.obs.observe(max_nodes=1)
        self.assertTrue(data['truncated'])
        self.assertEqual(data['visited'], 1)

    def test_focus_changed_during_mouse_move_cancels(self):
        ref = self.obs.observe()['elements'][0]['ref']
        def move(*args, **kwargs):
            self.hwnd = 14
        with patch('pc_control.uia.input_ctrl.move', side_effect=move), patch('pc_control.uia.input_ctrl.click') as click:
            with self.assertRaisesRegex(ValueError, 'while moving'):
                self.obs.click_ref(ref)
            click.assert_not_called()

    def test_executor_batch_failure_and_observe_policy(self):
        ex = ActionExecutor(_make_config())
        r = ex.execute('batch', {'steps': [{'action':'not_real'}, {'action':'ping'}]})
        self.assertFalse(r.ok)
        self.assertEqual(len(r.result['steps']), 1)
        r = ex.execute('batch', {'steps': [{'action':'not_real'}, {'action':'ping'}], 'stop_on_error': False})
        self.assertFalse(r.ok)
        self.assertEqual(len(r.result['steps']), 2)
        observe = ActionExecutor(_make_config(control_mode='observe'))
        observe._observer = self.obs
        self.assertTrue(observe.execute('observe').ok)
        self.assertFalse(observe.execute('click_ref', {'ref':'anything'}).ok)
        self.assertFalse(ActionExecutor(_make_config(allow_shell=False)).execute('launch_app', {'target':'cmd'}).ok)

    def test_image_coords_require_capture_and_invalidate_after_action(self):
        ex = ActionExecutor(_make_config())
        self.assertFalse(ex.execute('click', {'x': 1, 'y': 2, 'coord_space': 'image'}).ok)
        ex._last_capture = ScreenCapture(b'', 200, 200, 100, 100, 0, 0)
        self.assertFalse(ex.execute('click', {'x': 100, 'y': 2, 'coord_space': 'image'}).ok)
        ex._last_capture = ScreenCapture(b'', 200, 200, 100, 100, 0, 0)
        with patch('pc_control.input_ctrl.click') as click:
            self.assertTrue(ex.execute('click', {'x': 10, 'y': 20, 'coord_space': 'image'}).ok)
            self.assertEqual(click.call_args.kwargs['x'], 20)
            self.assertFalse(ex.execute('click', {'x': 1, 'y': 2, 'coord_space': 'image'}).ok)

    def test_hold_key_releases_on_error(self):
        from pc_control.input_ctrl import hold_key
        fake = unittest.mock.Mock()
        with patch('pc_control.input_ctrl._pag', return_value=fake), patch('time.sleep', side_effect=RuntimeError('stop')):
            with self.assertRaises(RuntimeError):
                hold_key('w')
        fake.keyDown.assert_called_once_with('w')
        fake.keyUp.assert_called_once_with('w')

if __name__ == '__main__':
    unittest.main()
