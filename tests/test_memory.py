from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.memory import append_profile_memory, find_memory_bullets, read_profile_memory


def test_adding_memory_to_profile_memory_markdown() -> None:
    memory_path = Path(".pytest-tmp/test_profile_memory.md")
    memory_path.unlink(missing_ok=True)
    now = datetime(2026, 5, 21, 12, 0, tzinfo=timezone.utc)

    try:
        bullet = append_profile_memory("Drew prefers morning emails", memory_path, now)

        contents = read_profile_memory(memory_path)
        assert "# Profile Memory" in contents
        assert bullet in contents
        assert "Drew prefers morning emails" in contents
        assert find_memory_bullets("drew", memory_path) == [bullet]
    finally:
        memory_path.unlink(missing_ok=True)
