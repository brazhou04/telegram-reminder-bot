from __future__ import annotations

import logging
from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

from app.config import get_config
from app.db import SessionLocal
from app.memory import append_profile_memory, find_memory_bullets, read_profile_memory
from app.models import Memory, Message, Reminder, User
from app.parser import format_reminder_time, parse_reminder

logger = logging.getLogger(__name__)


HELP_TEXT = (
    "I can keep lightweight reminders and memory for you.\n\n"
    "/remind <time> <task>\n"
    "/list\n"
    "/cancel <id>\n"
    "/remember <text>\n"
    "/memory\n"
    "/forget <keyword>"
)


def register_handlers(application) -> None:
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("remind", remind))
    application.add_handler(CommandHandler("list", list_reminders))
    application.add_handler(CommandHandler("cancel", cancel_reminder))
    application.add_handler(CommandHandler("remember", remember))
    application.add_handler(CommandHandler("memory", memory))
    application.add_handler(CommandHandler("forget", forget))
    application.add_handler(MessageHandler(filters.COMMAND, unknown_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, plain_message))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        await _reply(update, db, user, HELP_TEXT)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        await _reply(update, db, user, HELP_TEXT)


async def remind(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    raw = " ".join(context.args)
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        if not raw:
            await _reply(
                update,
                db,
                user,
                "Try: /remind tomorrow 9am email Drew",
            )
            return

        parsed = parse_reminder(raw, user.timezone)
        if parsed is None:
            await _reply(
                update,
                db,
                user,
                "I could not understand that time. Try: /remind in 30 minutes move laundry",
            )
            return

        reminder = Reminder(
            user_id=user.id,
            chat_id=user.chat_id,
            text=parsed.text,
            remind_at=parsed.remind_at_utc,
            status="pending",
        )
        db.add(reminder)
        db.commit()
        db.refresh(reminder)

        when = format_reminder_time(parsed.remind_at_local)
        await _reply(update, db, user, f"Got it. I'll remind you {when}: {parsed.text}")


async def list_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        reminders = list(
            db.scalars(
                select(Reminder)
                .where(Reminder.user_id == user.id, Reminder.status == "pending")
                .order_by(Reminder.remind_at.asc())
            )
        )
        if not reminders:
            await _reply(update, db, user, "You have no pending reminders.")
            return

        tz = _safe_zoneinfo(user.timezone)
        lines = ["Pending reminders:"]
        for item in reminders:
            local_dt = item.remind_at.replace(tzinfo=timezone.utc).astimezone(tz)
            lines.append(f"{item.id}. {format_reminder_time(local_dt)} - {item.text}")

        await _reply(update, db, user, "\n".join(lines))


async def cancel_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        if not context.args:
            await _reply(update, db, user, "Try: /cancel 12")
            return

        try:
            reminder_id = int(context.args[0])
        except ValueError:
            await _reply(update, db, user, "Please send a numeric reminder id, like /cancel 12.")
            return

        reminder = db.scalar(
            select(Reminder).where(
                Reminder.id == reminder_id,
                Reminder.user_id == user.id,
                Reminder.status == "pending",
            )
        )
        if reminder is None:
            await _reply(update, db, user, "I could not find a pending reminder with that id.")
            return

        reminder.status = "cancelled"
        db.commit()
        await _reply(update, db, user, f"Cancelled reminder {reminder.id}.")


async def remember(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args).strip()
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        if not text:
            await _reply(update, db, user, "Try: /remember Drew prefers morning emails")
            return

        config = get_config()
        append_profile_memory(text, config.profile_memory_path)
        db.add(Memory(user_id=user.id, content=text, source="manual"))
        db.commit()
        await _reply(update, db, user, "Remembered.")


async def memory(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        profile = read_profile_memory(get_config().profile_memory_path)
        if profile.strip() == "# Profile Memory":
            profile = "No profile memory yet."
        await _reply(update, db, user, profile)


async def forget(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    keyword = " ".join(context.args).strip()
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        if not keyword:
            await _reply(update, db, user, "Try: /forget Drew")
            return

        matches = find_memory_bullets(keyword, get_config().profile_memory_path)
        if not matches:
            await _reply(update, db, user, "I did not find matching memory bullets.")
            return

        response = (
            "I found these matching memory notes:\n"
            + "\n".join(matches)
            + "\n\nFor now, please edit data/profile_memory.md manually. "
            "A confirmation flow can delete these later."
        )
        await _reply(update, db, user, response)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        await _reply(update, db, user, "I do not know that command yet. Try /help.")


async def plain_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as db:
        user = _record_inbound(update, db)
        await _reply(update, db, user, "Saved to conversation history. Try /help for commands.")


def _record_inbound(update: Update, db: Session) -> User:
    user = _get_or_create_user(update, db)
    if update.effective_message and update.effective_message.text:
        db.add(Message(user_id=user.id, role="user", content=update.effective_message.text))
    db.commit()
    return user


def _get_or_create_user(update: Update, db: Session) -> User:
    if update.effective_user is None or update.effective_chat is None:
        raise ValueError("Update has no effective Telegram user or chat.")

    config = get_config()
    user = db.scalar(
        select(User).where(User.telegram_user_id == update.effective_user.id)
    )
    if user is None:
        user = User(
            telegram_user_id=update.effective_user.id,
            chat_id=update.effective_chat.id,
            username=update.effective_user.username,
            first_name=update.effective_user.first_name,
            timezone=config.default_timezone,
        )
        db.add(user)
        db.flush()
    else:
        user.chat_id = update.effective_chat.id
        user.username = update.effective_user.username
        user.first_name = update.effective_user.first_name

    return user


async def _reply(update: Update, db: Session, user: User, text: str) -> None:
    if update.effective_message is None:
        logger.warning("Could not reply because update has no effective message.")
        return

    await update.effective_message.reply_text(text)
    db.add(Message(user_id=user.id, role="assistant", content=text))
    db.commit()


def _safe_zoneinfo(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(get_config().default_timezone)

