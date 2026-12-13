"""Fast local file system operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _resolve(path: str) -> Path:
    return Path(path).expanduser().resolve()


def read_file(path: str, max_chars: int = 50000) -> dict[str, Any]:
    p = _resolve(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    truncated = len(text) > max_chars
    return {
        "path": str(p),
        "content": text[:max_chars],
        "total_chars": len(text),
        "truncated": truncated,
    }


def write_file(path: str, content: str, create_parents: bool = True) -> dict[str, Any]:
    p = _resolve(path)
    if create_parents:
        p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return {"path": str(p), "bytes_written": len(content.encode("utf-8"))}


def edit_file(path: str, old_text: str, new_text: str, replace_all: bool = False) -> dict[str, Any]:
    p = _resolve(path)
    text = p.read_text(encoding="utf-8")
    count = text.count(old_text)
    if count == 0:
        raise ValueError(f"old_text not found in {p}")
    if count > 1 and not replace_all:
        raise ValueError(f"old_text matched {count} times in {p}; pass replace_all=true or more context")
    updated = text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1)
    p.write_text(updated, encoding="utf-8")
    return {"path": str(p), "replacements": count if replace_all else 1}


def list_dir(path: str = ".", max_entries: int = 200) -> dict[str, Any]:
    p = _resolve(path)
    entries = []
    for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:max_entries]:
        try:
            size = item.stat().st_size if item.is_file() else None
        except OSError:
            size = None
        entries.append(
            {
                "name": item.name,
                "is_dir": item.is_dir(),
                "size": size,
            }
        )
    return {"path": str(p), "entries": entries, "count": len(entries)}
