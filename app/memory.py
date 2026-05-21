from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path


HEADER = "# Profile Memory\n\n"


def ensure_profile_memory(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(HEADER, encoding="utf-8")


def append_profile_memory(
    content: str,
    path: Path,
    now: datetime | None = None,
) -> str:
    ensure_profile_memory(path)
    timestamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    bullet = f"- {timestamp.isoformat(timespec='seconds')}: {content.strip()}"

    existing = path.read_text(encoding="utf-8")
    separator = "" if existing.endswith("\n") else "\n"
    path.write_text(f"{existing}{separator}{bullet}\n", encoding="utf-8")
    return bullet


def read_profile_memory(path: Path) -> str:
    ensure_profile_memory(path)
    return path.read_text(encoding="utf-8").strip()


def find_memory_bullets(keyword: str, path: Path) -> list[str]:
    ensure_profile_memory(path)
    needle = keyword.casefold()
    bullets: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("-") and needle in line.casefold():
            bullets.append(line)
    return bullets

