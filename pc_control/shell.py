"""Shell command execution and instant detached app launching."""

from __future__ import annotations

import platform
import subprocess
from typing import Any


def launch_app(target: str, args: list[str] | None = None) -> dict[str, Any]:
    """Launch an executable/app detached so it returns immediately (<10ms)."""
    cmd = [target] + [str(a) for a in (args or [])]
    if platform.system() == "Windows":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    else:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    return {"launched": target, "pid": proc.pid}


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
