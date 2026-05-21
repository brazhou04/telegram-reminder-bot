from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    database_url: str
    default_timezone: str
    profile_memory_path: Path
    gemini_api_key: str
    gemini_model: str


@lru_cache(maxsize=1)
def get_config() -> Config:
    load_dotenv()

    return Config(
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        database_url=os.getenv("DATABASE_URL", "sqlite:///data/bot.db"),
        default_timezone=os.getenv("DEFAULT_TIMEZONE", "America/Los_Angeles"),
        profile_memory_path=Path("data/profile_memory.md"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
    )
