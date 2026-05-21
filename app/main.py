from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import Application

from app.bot import register_handlers
from app.config import get_config
from app.db import init_db
from app.logging_config import configure_logging
from app.memory import ensure_profile_memory
from app.scheduler import schedule_reminder_checks

logger = logging.getLogger(__name__)


def build_application() -> Application:
    configure_logging()
    config = get_config()
    if not config.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required.")

    init_db()
    ensure_profile_memory(config.profile_memory_path)

    application = Application.builder().token(config.telegram_bot_token).build()
    register_handlers(application)
    schedule_reminder_checks(application)
    return application


def main() -> None:
    application = build_application()
    logger.info("Starting Telegram reminder bot in polling mode.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

