"""Shell command execution with timeout and output capping."""

from __future__ import annotations

import subprocess
from typing import Any


def run_command(
    command: str,
    cwd: str | None = None,
    timeout: int = 30,
    max_output_chars: int = 20000,
) -> dict[str, Any]:
    proc = subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=min(max(1, int(timeout)), 300),
    )
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout[:max_output_chars],
        "stderr": proc.stderr[:max_output_chars],
        "stdout_truncated": len(proc.stdout) > max_output_chars,
        "stderr_truncated": len(proc.stderr) > max_output_chars,
    }
