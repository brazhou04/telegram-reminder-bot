from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session
from telegram import Update
from telegram.error import NetworkError, RetryAfter, TimedOut
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

from app.config import get_config
from app.db import SessionLocal, get_recent_messages
from app.llm import parse_plain_message_with_llm
from app.memory import append_profile_memory, find_memory_bullets, read_profile_memory
from app.models import Memory, Message, Reminder, User, utc_now
from app.parser import format_reminder_time, parse_reminder

logger = logging.getLogger(__name__)

TELEGRAM_REPLY_RETRIES = 3
TELEGRAM_MESSAGE_LIMIT = 4096
TELEGRAM_SAFE_MESSAGE_LIMIT = 3900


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
    application.add_error_handler(handle_error)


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
        if update.effective_message is None or update.effective_message.text is None:
            return

        active_memories = _active_memories(db, user.id)
        recent_messages = [
            {"role": message.role, "content": message.content}
            for message in get_recent_messages(db, user.id, limit=12)
        ]
        result = parse_plain_message_with_llm(
            update.effective_message.text,
            user.timezone,
            [memory.content for memory in active_memories],
            recent_messages,
        )
        await _handle_llm_result(update, db, user, result, active_memories)


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Unhandled Telegram update error", exc_info=context.error)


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


async def _handle_llm_result(
    update: Update,
    db: Session,
    user: User,
    result: dict,
    active_memories: list[Memory],
) -> None:
    intent = result.get("intent")

    if intent == "create_reminder":
        await _create_llm_reminder(update, db, user, result)
        return

    if intent == "save_memory":
        memory_text = _clean_optional_text(result.get("memory_to_save"))
        if not memory_text:
            await _reply(update, db, user, result.get("reply") or "What would you like me to remember?")
            return

        config = get_config()
        append_profile_memory(memory_text, config.profile_memory_path)
        db.add(Memory(user_id=user.id, content=memory_text, source="llm"))
        db.commit()
        await _reply(update, db, user, result.get("reply") or "Remembered.")
        return

    if intent == "list_memory":
        if not active_memories:
            await _reply(update, db, user, "I do not have any active memories yet.")
            return

        lines = ["I remember:"]
        lines.extend(f"{index}. {memory.content}" for index, memory in enumerate(active_memories, start=1))
        await _reply(update, db, user, "\n".join(lines))
        return

    if intent == "forget_memory":
        await _forget_llm_memory(update, db, user, result, active_memories)
        return

    await _reply(update, db, user, result.get("reply") or "I am not sure how to help with that yet.")


async def _create_llm_reminder(
    update: Update,
    db: Session,
    user: User,
    result: dict,
) -> None:
    reminder_text = _clean_optional_text(result.get("reminder_text"))
    remind_at = _parse_llm_remind_at(result.get("remind_at"))
    if not reminder_text or remind_at is None:
        await _reply(
            update,
            db,
            user,
            result.get("reply") or "When should I remind you?",
        )
        return

    remind_at_utc = _to_utc_naive(remind_at)
    reminder = Reminder(
        user_id=user.id,
        chat_id=user.chat_id,
        text=reminder_text,
        remind_at=remind_at_utc,
        status="pending",
    )
    db.add(reminder)
    db.commit()
    db.refresh(reminder)

    local_dt = remind_at.astimezone(_safe_zoneinfo(user.timezone))
    when = format_reminder_time(local_dt)
    await _reply(update, db, user, f"Got it. I'll remind you {when}: {reminder_text}")


async def _forget_llm_memory(
    update: Update,
    db: Session,
    user: User,
    result: dict,
    active_memories: list[Memory],
) -> None:
    query = _clean_optional_text(result.get("memory_query"))
    if not query:
        await _reply(update, db, user, result.get("reply") or "What should I forget?")
        return

    matches = [
        memory
        for memory in active_memories
        if query.casefold() in memory.content.casefold()
    ]
    if not matches:
        await _reply(update, db, user, "I did not find any matching active memories.")
        return

    if len(matches) > 1:
        lines = ["I found multiple matching memories. Which one should I forget?"]
        lines.extend(f"{index}. {memory.content}" for index, memory in enumerate(matches, start=1))
        await _reply(update, db, user, "\n".join(lines))
        return

    matches[0].deleted_at = utc_now()
    db.commit()
    await _reply(update, db, user, "Forgotten.")


def _active_memories(db: Session, user_id: int) -> list[Memory]:
    return list(
        db.scalars(
            select(Memory)
            .where(Memory.user_id == user_id, Memory.deleted_at.is_(None))
            .order_by(Memory.created_at.asc(), Memory.id.asc())
        )
    )


def _clean_optional_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _parse_llm_remind_at(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None

    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _to_utc_naive(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


async def _reply(update: Update, db: Session, user: User, text: str) -> None:
    if update.effective_message is None:
        logger.warning("Could not reply because update has no effective message.")
        return

    for chunk in _telegram_message_chunks(text):
        if not await _send_reply_with_retries(update, chunk):
            return

    db.add(Message(user_id=user.id, role="assistant", content=text))
    db.commit()


async def _send_reply_with_retries(update: Update, text: str) -> bool:
    assert update.effective_message is not None

    for attempt in range(1, TELEGRAM_REPLY_RETRIES + 1):
        try:
            await update.effective_message.reply_text(text)
            return True
        except RetryAfter as exc:
            delay = float(exc.retry_after)
            logger.warning("Telegram asked us to retry after %.1f seconds.", delay)
        except (NetworkError, TimedOut) as exc:
            delay = min(2 ** (attempt - 1), 5)
            logger.warning(
                "Telegram reply failed on attempt %s/%s: %s",
                attempt,
                TELEGRAM_REPLY_RETRIES,
                exc,
            )

        if attempt < TELEGRAM_REPLY_RETRIES:
            await asyncio.sleep(delay)

    logger.error("Could not send Telegram reply after %s attempts.", TELEGRAM_REPLY_RETRIES)
    return False


def _telegram_message_chunks(text: str) -> list[str]:
    if len(text) <= TELEGRAM_MESSAGE_LIMIT:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > TELEGRAM_SAFE_MESSAGE_LIMIT:
        split_at = remaining.rfind("\n", 0, TELEGRAM_SAFE_MESSAGE_LIMIT)
        if split_at <= 0:
            split_at = TELEGRAM_SAFE_MESSAGE_LIMIT
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()

    if remaining:
        chunks.append(remaining)
    return chunks


def _safe_zoneinfo(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(get_config().default_timezone)
