"""Configuration loader for PC Control."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    supabase_url: str
    supabase_service_key: str
    device_id: str
    screen_max_width: int
    screen_jpeg_quality: int
    control_mode: str  # "full" | "observe"
    allow_shell: bool
    local_host: str
    local_port: int
    local_api_token: str

    @classmethod
    def load(cls, env_path: str | Path | None = None) -> "Config":
        if load_dotenv is not None:
            load_dotenv(dotenv_path=env_path)
        mode = os.getenv("CONTROL_MODE", "full").strip().lower()
        if mode not in ("full", "observe"):
            mode = "observe"
        return cls(
            supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
            supabase_service_key=os.getenv("SUPABASE_SERVICE_KEY", "").strip(),
            device_id=os.getenv("DEVICE_ID", "my-pc").strip() or "my-pc",
            screen_max_width=max(320, int(os.getenv("SCREEN_MAX_WIDTH", "1280"))),
            screen_jpeg_quality=min(95, max(20, int(os.getenv("SCREEN_JPEG_QUALITY", "70")))),
            control_mode=mode,
            allow_shell=_bool_env("ALLOW_SHELL", True),
            local_host=os.getenv("LOCAL_HOST", "127.0.0.1").strip(),
            local_port=int(os.getenv("LOCAL_PORT", "8765")),
            local_api_token=os.getenv("LOCAL_API_TOKEN", "").strip(),
        )
