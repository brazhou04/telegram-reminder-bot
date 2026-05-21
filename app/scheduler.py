from __future__ import annotations

import logging

from sqlalchemy import select
from telegram.ext import Application, ContextTypes

from app.db import SessionLocal
from app.models import Message, Reminder, utc_now

logger = logging.getLogger(__name__)


async def check_due_reminders(context: ContextTypes.DEFAULT_TYPE) -> None:
    now = utc_now()
    with SessionLocal() as db:
        reminders = list(
            db.scalars(
                select(Reminder)
                .where(Reminder.status == "pending", Reminder.remind_at <= now)
                .order_by(Reminder.remind_at.asc())
                .limit(50)
            )
        )

        for reminder in reminders:
            try:
                text = f"Reminder: {reminder.text}"
                await context.bot.send_message(chat_id=reminder.chat_id, text=text)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to send reminder %s", reminder.id)
                reminder.status = "failed"
                reminder.error_message = str(exc)
            else:
                reminder.status = "sent"
                reminder.sent_at = utc_now()
                db.add(
                    Message(
                        user_id=reminder.user_id,
                        role="assistant",
                        content=text,
                    )
                )

        db.commit()


def schedule_reminder_checks(application: Application) -> None:
    if application.job_queue is None:
        logger.warning("JobQueue is not available. Install python-telegram-bot[job-queue].")
        return

    application.job_queue.run_repeating(
        check_due_reminders,
        interval=60,
        first=10,
        name="due-reminders",
    )

