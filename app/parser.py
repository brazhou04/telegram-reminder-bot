from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import dateparser
from dateparser.search import search_dates


WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


@dataclass(frozen=True)
class ParsedReminder:
    remind_at_utc: datetime
    remind_at_local: datetime
    text: str
    matched_time_text: str


def parse_reminder(
    raw_text: str,
    timezone_name: str,
    now: datetime | None = None,
) -> ParsedReminder | None:
    raw_text = " ".join(raw_text.strip().split())
    if not raw_text:
        return None

    tz = ZoneInfo(timezone_name)
    now_local = _as_local(now, tz)

    extracted = _extract_common_form(raw_text)
    if extracted is None:
        extracted = _extract_with_dateparser_search(raw_text, timezone_name, now_local)
    if extracted is None:
        return None

    time_text, task_text = extracted
    if not task_text:
        return None

    parsed = _parse_time_text(time_text, timezone_name, now_local)
    if parsed is None:
        return None

    parsed_local = parsed.astimezone(tz)
    parsed_utc = parsed_local.astimezone(timezone.utc).replace(tzinfo=None)
    return ParsedReminder(
        remind_at_utc=parsed_utc,
        remind_at_local=parsed_local,
        text=task_text,
        matched_time_text=time_text,
    )


def format_reminder_time(dt: datetime) -> str:
    today = datetime.now(dt.tzinfo).date()
    date_part: str
    if dt.date() == today:
        date_part = "today"
    elif (dt.date() - today).days == 1:
        date_part = "tomorrow"
    else:
        date_part = dt.strftime("%A, %B %d").replace(" 0", " ")

    return f"{date_part} at {_format_clock(dt)}"


def _as_local(now: datetime | None, tz: ZoneInfo) -> datetime:
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc).astimezone(tz)
    return now.astimezone(tz)


def _extract_common_form(raw_text: str) -> tuple[str, str] | None:
    patterns = [
        r"^(in\s+\d+\s+(?:minute|minutes|hour|hours|day|days|week|weeks))\s+(.+)$",
        r"^(tomorrow(?:\s+at)?\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s+(.+)$",
        rf"^((?:next\s+)?(?:{'|'.join(WEEKDAYS)})(?:\s+at)?\s+\d{{1,2}}(?::\d{{2}})?\s*(?:am|pm)?)\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.match(pattern, raw_text, flags=re.IGNORECASE)
        if match:
            return match.group(1).strip(), match.group(2).strip()
    return None


def _extract_with_dateparser_search(
    raw_text: str,
    timezone_name: str,
    now_local: datetime,
) -> tuple[str, str] | None:
    settings = _dateparser_settings(timezone_name, now_local)
    found = search_dates(raw_text, settings=settings)
    if not found:
        return None

    time_text = found[0][0].strip()
    task_text = raw_text.replace(time_text, "", 1).strip(" ,:-")
    return time_text, task_text


def _parse_time_text(
    time_text: str,
    timezone_name: str,
    now_local: datetime,
) -> datetime | None:
    weekday_dt = _parse_weekday_time(time_text, timezone_name, now_local)
    if weekday_dt is not None:
        return weekday_dt

    parsed = dateparser.parse(
        time_text,
        settings=_dateparser_settings(timezone_name, now_local),
    )
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=ZoneInfo(timezone_name))
    return parsed


def _dateparser_settings(timezone_name: str, now_local: datetime) -> dict[str, object]:
    return {
        "TIMEZONE": timezone_name,
        "RETURN_AS_TIMEZONE_AWARE": True,
        "PREFER_DATES_FROM": "future",
        "RELATIVE_BASE": now_local,
    }


def _format_clock(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def _parse_weekday_time(
    time_text: str,
    timezone_name: str,
    now_local: datetime,
) -> datetime | None:
    match = re.match(
        rf"^(next\s+)?({'|'.join(WEEKDAYS)})(?:\s+at)?\s+"
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$",
        time_text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None

    has_next = bool(match.group(1))
    weekday_name = match.group(2).lower()
    reminder_time = _parse_clock_parts(match.group(3), match.group(4), match.group(5))
    if reminder_time is None:
        return None

    target_weekday = WEEKDAYS.index(weekday_name)
    days_ahead = (target_weekday - now_local.weekday()) % 7
    candidate_date = now_local.date() + timedelta(days=days_ahead)
    candidate = datetime.combine(
        candidate_date,
        reminder_time,
        tzinfo=ZoneInfo(timezone_name),
    )

    if candidate <= now_local or (has_next and days_ahead == 0):
        candidate += timedelta(days=7)
    return candidate


def _parse_clock_parts(
    hour_text: str,
    minute_text: str | None,
    meridiem: str | None,
) -> time | None:
    hour = int(hour_text)
    minute = int(minute_text or "0")
    if minute > 59:
        return None

    if meridiem:
        meridiem = meridiem.lower()
        if hour < 1 or hour > 12:
            return None
        if meridiem == "pm" and hour != 12:
            hour += 12
        if meridiem == "am" and hour == 12:
            hour = 0
    elif hour > 23:
        return None

    return time(hour=hour, minute=minute)
