from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.bot as bot
from app.db import Base
from app.models import Reminder, User


def test_parse_llm_remind_at_requires_timezone_offset() -> None:
    assert bot._parse_llm_remind_at("2026-05-22T09:00:00") is None

    parsed = bot._parse_llm_remind_at("2026-05-22T09:00:00-07:00")

    assert parsed is not None
    assert bot._to_utc_naive(parsed) == datetime(2026, 5, 22, 16, 0)


def test_llm_result_creates_reminder(monkeypatch) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    replies: list[str] = []

    async def fake_reply(update, db, user, text: str) -> None:
        replies.append(text)

    monkeypatch.setattr(bot, "_reply", fake_reply)
    monkeypatch.setattr(bot, "format_reminder_time", lambda value: "tomorrow at 9:00 AM")

    with Session() as db:
        user = User(
            telegram_user_id=123,
            chat_id=456,
            username="tester",
            first_name="Test",
            timezone="America/Los_Angeles",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        asyncio.run(
            bot._handle_llm_result(
                update=object(),
                db=db,
                user=user,
                result={
                    "intent": "create_reminder",
                    "reply": "Sure.",
                    "reminder_text": "email Drew",
                    "remind_at": "2026-05-22T09:00:00-07:00",
                },
                active_memories=[],
            )
        )

        reminder = db.scalar(select(Reminder))

    assert reminder is not None
    assert reminder.text == "email Drew"
    assert reminder.remind_at == datetime(2026, 5, 22, 16, 0)
    assert reminder.status == "pending"
    assert replies == ["Got it. I'll remind you tomorrow at 9:00 AM: email Drew"]
