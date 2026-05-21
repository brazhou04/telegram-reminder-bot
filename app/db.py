from __future__ import annotations

from pathlib import Path
from typing import Iterable

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_config


class Base(DeclarativeBase):
    pass


def _sqlite_connect_args(database_url: str) -> dict[str, object]:
    if database_url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


def _ensure_sqlite_parent(database_url: str) -> None:
    if not database_url.startswith("sqlite:///"):
        return
    path = database_url.removeprefix("sqlite:///")
    if path and path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)


config = get_config()
_ensure_sqlite_parent(config.database_url)

engine = create_engine(
    config.database_url,
    connect_args=_sqlite_connect_args(config.database_url),
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(db_engine: Engine = engine) -> None:
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=db_engine)


def get_recent_messages(db: Session, user_id: int, limit: int = 20) -> list["Message"]:
    from app.models import Message

    messages: Iterable[Message] = db.scalars(
        select(Message)
        .where(Message.user_id == user_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    )
    return list(reversed(list(messages)))
