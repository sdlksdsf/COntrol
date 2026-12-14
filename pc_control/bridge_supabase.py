"""Supabase relay with an atomic single-request claim and completion path."""

from __future__ import annotations

import math
import os
import sys
import time
from typing import Any

import requests

from .config import Config
from .executor import ActionExecutor, ExecutionResult


class SupabaseRelay:
    def __init__(self, config: Config) -> None:
        if not config.supabase_url or not config.supabase_service_key:
            raise ValueError('SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in .env for supabase-relay mode.')
        self.config = config
        self.executor = ActionExecutor(config)
        self.base_url = f'{config.supabase_url}/rest/v1'
        self.session = requests.Session()
        headers = {'apikey': config.supabase_service_key, 'Content-Type': 'application/json'}
        if not config.supabase_service_key.startswith('sb_'):
            headers['Authorization'] = f'Bearer {config.supabase_service_key}'
        self.session.headers.update(headers)

    def _rpc(self, function: str, params: dict[str, Any], timeout: int = 10) -> Any:
        resp = self.session.post(f'{self.base_url}/rpc/{function}', json=params, timeout=timeout)
        if resp.status_code == 404:
            raise RuntimeError('Fast relay RPC unavailable. Apply supabase/fast_relay.sql in the project, then restart the relay.')
        resp.raise_for_status()
        return resp.json()

    def _claim(self) -> dict[str, Any] | None:
        records = self._rpc('pc_claim_next_v1', {'p_device_id': self.config.device_id})
        if not isinstance(records, list) or len(records) > 1 or any(not isinstance(row, dict) for row in records):
            raise ValueError('Unexpected claim response; command outcome may be unknown')
        return records[0] if records else None

    def _complete(self, command_id: str, result: ExecutionResult) -> None:
        response = self._rpc('pc_complete_v1', {
            'p_command_id': command_id, 'p_device_id': self.config.device_id,
            'p_ok': result.ok, 'p_result': result.result, 'p_screenshot_b64': result.screenshot_b64,
            'p_error': result.error, 'p_duration_ms': result.duration_ms,
        }, timeout=30)
        if response is not True:
            raise ValueError('Unexpected completion response; action may already have run')

    def _complete_until_saved(self, command_id: str, result: ExecutionResult) -> float:
        """Retry storage only, never execution. A crash loses this in-memory result."""
        start = time.perf_counter()
        delay = 0.5
        while True:
            try:
                self._complete(command_id, result)
                return (time.perf_counter() - start) * 1000
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                print(f'[PC-Control] Result not confirmed; retrying storage in {delay:g}s. '
                      f'Action will NOT be repeated. {type(exc).__name__}', file=sys.stderr, flush=True)
                time.sleep(delay)
                delay = min(5.0, delay * 2)

    @staticmethod
    def _interval(name: str, default: float) -> float:
        try:
            n = float(os.getenv(name, str(default)))
            if not math.isfinite(n):
                raise ValueError
            return max(0.1, min(n, 5.0))
        except ValueError:
            raise ValueError(f'{name} must be a finite number of seconds') from None

    def run_forever(self, active_interval: float | None = None, idle_interval: float | None = None) -> None:
        active_interval = self._interval('PC_POLL_ACTIVE_SECONDS', 0.12) if active_interval is None else active_interval
        idle_interval = self._interval('PC_POLL_IDLE_SECONDS', 0.25) if idle_interval is None else idle_interval
        print(f"[PC-Control] Supabase fast relay started | device_id='{self.config.device_id}' "
              f"| mode='{self.config.control_mode}' | shell={self.config.allow_shell}", flush=True)
        print(f'[PC-Control] Poll delay active={active_interval:g}s idle={idle_interval:g}s. '
              'Run only one relay per device ID. Ctrl+C stops.', flush=True)
        idle_streak = 0
        while True:
            try:
                started = time.perf_counter()
                cmd = self._claim()
                claim_ms = (time.perf_counter() - started) * 1000
                if cmd is None:
                    idle_streak += 1
                    time.sleep(idle_interval if idle_streak > 20 else active_interval)
                    continue
                idle_streak = 0
                cmd_id, action = cmd['id'], cmd['action']
                print(f'[PC-Control] -> {action} ({cmd_id[:8]}) | claim={claim_ms:.0f}ms', flush=True)
                result = self.executor.execute(action, cmd.get('params') or {})
                completion_ms = self._complete_until_saved(cmd_id, result)
                label = 'OK' if result.ok else f'ERR: {result.error}'
                print(f'[PC-Control] <- {action} | execute={result.duration_ms}ms '
                      f'| save={completion_ms:.0f}ms | {label}', flush=True)
            except KeyboardInterrupt:
                print('\n[PC-Control] Stopped by user.', flush=True)
                break
            except RuntimeError as exc:
                print(f'[PC-Control] {exc}', file=sys.stderr, flush=True)
                break
            except Exception as exc:
                # A failed claim may already have marked a command running. Do not
                # automatically reset or replay it; the outcome needs inspection.
                print(f'[PC-Control] Relay stopped: a claim or action outcome may be unknown '
                      f'({type(exc).__name__}). Inspect running commands and the PC before restarting.',
                      file=sys.stderr, flush=True)
                break
