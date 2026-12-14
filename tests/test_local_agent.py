import os
import unittest
from unittest.mock import patch
from pc_control.executor import ExecutionResult
from pc_control.local_agent import LocalVisionAgent
from tests.test_executor import _make_config

class LocalAgentTests(unittest.TestCase):
    def test_accessibility_first_and_explicit_visual_fallback(self):
        with patch.dict(os.environ, {'LLM_API_KEY': 'test-key'}):
            agent = LocalVisionAgent(_make_config())
        calls = []
        def execute(action, params=None):
            calls.append(action)
            if action == 'observe':
                return ExecutionResult(True, {'elements': [{'name':'Search', 'ref':'1:1'}]})
            if action == 'screenshot':
                return ExecutionResult(True, {'img_width': 100, 'img_height': 50}, screenshot_b64='abcd')
            return ExecutionResult(True, {})
        agent.executor.execute = execute
        prompts = []
        def ask(messages):
            prompts.append(messages)
            return [{'action':'screenshot'}, {'action':'done','params':{'summary':'done'}}][len(prompts)-1]
        agent._ask_llm = ask
        self.assertEqual(agent.run_task('look'), 'done')
        self.assertEqual(calls, ['observe','screenshot','observe'])
        self.assertEqual(len(prompts[0][-1]['content']), 1)
        self.assertEqual(len(prompts[1][-1]['content']), 2)
        self.assertEqual(sum(m['role'] == 'system' for m in prompts[0]), 1)

    def test_visual_fallback_when_uia_unavailable(self):
        with patch.dict(os.environ, {'LLM_API_KEY': 'test-key'}):
            agent = LocalVisionAgent(_make_config())
        def execute(action, params=None):
            if action == 'observe':
                return ExecutionResult(False, {}, error='unsupported')
            return ExecutionResult(True, {'img_width': 100, 'img_height': 50}, screenshot_b64='abcd')
        agent.executor.execute = execute
        agent._ask_llm = lambda m: {'action':'done', 'params':{'summary':str(len(m[-1]['content']))}}
        self.assertEqual(agent.run_task('look'), '2')

if __name__ == '__main__':
    unittest.main()
