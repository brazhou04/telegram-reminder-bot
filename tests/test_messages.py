from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_recent_messages
from app.models import Message, User


def test_get_recent_messages_returns_oldest_to_newest_limited() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    with Session() as db:
        user = User(
            telegram_user_id=123,
            chat_id=456,
            username="tester",
            first_name="Test",
            timezone="America/Los_Angeles",
        )
        db.add(user)
        db.flush()
        db.add_all(
            [
                Message(user_id=user.id, role="user", content="one"),
                Message(user_id=user.id, role="assistant", content="two"),
                Message(user_id=user.id, role="user", content="three"),
            ]
        )
        db.commit()

        messages = get_recent_messages(db, user.id, limit=2)

    assert [message.content for message in messages] == ["two", "three"]

