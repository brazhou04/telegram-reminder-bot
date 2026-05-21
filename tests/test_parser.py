from __future__ import annotations

from datetime import datetime, timezone

from app.parser import parse_reminder


def test_parse_in_30_minutes_move_laundry() -> None:
    now = datetime(2026, 5, 21, 16, 0, tzinfo=timezone.utc)

    parsed = parse_reminder("in 30 minutes move laundry", "America/Los_Angeles", now)

    assert parsed is not None
    assert parsed.text == "move laundry"
    assert (parsed.remind_at_utc - now.replace(tzinfo=None)).total_seconds() == 30 * 60


def test_parse_tomorrow_9am_email_drew() -> None:
    now = datetime(2026, 5, 21, 16, 0, tzinfo=timezone.utc)

    parsed = parse_reminder("tomorrow 9am email Drew", "America/Los_Angeles", now)

    assert parsed is not None
    assert parsed.text == "email Drew"
    assert parsed.remind_at_local.date().isoformat() == "2026-05-22"
    assert parsed.remind_at_local.hour == 9
    assert parsed.remind_at_local.minute == 0


def test_parse_next_friday_at_2pm_apply_to_role() -> None:
    now = datetime(2026, 5, 21, 16, 0, tzinfo=timezone.utc)

    parsed = parse_reminder("next Friday at 2pm apply to role", "America/Los_Angeles", now)

    assert parsed is not None
    assert parsed.text == "apply to role"
    assert parsed.remind_at_local.date().isoformat() == "2026-05-22"
    assert parsed.remind_at_local.hour == 14
    assert parsed.remind_at_local.minute == 0
