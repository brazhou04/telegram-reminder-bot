from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import get_config

logger = logging.getLogger(__name__)


FALLBACK_RESULT = {
    "intent": "unknown",
    "reply": "I had trouble understanding that. Try something like: remind me to stretch tomorrow at 9 AM.",
    "reminder_text": None,
    "remind_at": None,
    "memory_to_save": None,
    "memory_query": None,
    "confidence": 0,
}

VALID_INTENTS = {
    "create_reminder",
    "save_memory",
    "list_memory",
    "forget_memory",
    "chat",
    "unknown",
}


def parse_plain_message_with_llm(
    user_text: str,
    timezone_name: str,
    memories: list[str],
    recent_messages: list[dict[str, str]] | None = None,
) -> dict:
    config = get_config()
    if not config.gemini_api_key:
        return FALLBACK_RESULT.copy()

    try:
        from google import genai

        client = genai.Client()
        response = client.models.generate_content(
            model=config.gemini_model,
            contents=_build_prompt(user_text, timezone_name, memories, recent_messages),
        )
        return parse_llm_json_response(response.text or "")
    except Exception:  # noqa: BLE001
        logger.exception("Gemini plain-message parsing failed.")
        return FALLBACK_RESULT.copy()


def parse_llm_json_response(raw_text: str) -> dict:
    try:
        parsed = json.loads(strip_json_fences(raw_text))
    except json.JSONDecodeError:
        return FALLBACK_RESULT.copy()

    if not isinstance(parsed, dict):
        return FALLBACK_RESULT.copy()

    return _normalize_result(parsed)


def strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


def _normalize_result(parsed: dict[str, Any]) -> dict:
    result = FALLBACK_RESULT.copy()
    intent = parsed.get("intent")
    if intent in VALID_INTENTS:
        result["intent"] = intent

    for key in ("reply", "reminder_text", "remind_at", "memory_to_save", "memory_query"):
        value = parsed.get(key)
        if value is None or isinstance(value, str):
            result[key] = value

    confidence = parsed.get("confidence")
    if isinstance(confidence, int | float):
        result["confidence"] = max(0.0, min(1.0, float(confidence)))

    if not result["reply"]:
        result["reply"] = FALLBACK_RESULT["reply"]
    return result


def _build_prompt(
    user_text: str,
    timezone_name: str,
    memories: list[str],
    recent_messages: list[dict[str, str]] | None,
) -> str:
    now_local = _now_in_timezone(timezone_name)
    context = {
        "timezone": timezone_name,
        "now": now_local.isoformat(),
        "memories": memories,
        "recent_messages": recent_messages or [],
        "user_message": user_text,
    }
    schema = {
        "intent": "create_reminder | save_memory | list_memory | forget_memory | chat | unknown",
        "reply": "string",
        "reminder_text": "string or null",
        "remind_at": "ISO-8601 datetime string with timezone offset, or null",
        "memory_to_save": "string or null",
        "memory_query": "string or null",
        "confidence": 0.0,
    }
    return (
        "You classify plain text for a personal Telegram reminder bot.\n"
        "Return strict JSON only. Do not wrap it in markdown.\n"
        "Do not handle slash commands.\n\n"
        "Rules:\n"
        "- If the user asks for a reminder, set intent create_reminder and extract reminder_text and remind_at.\n"
        "- remind_at must be ISO-8601 and include a timezone offset using the user's timezone.\n"
        "- If the reminder time is ambiguous, set intent unknown and ask one short clarifying question in reply.\n"
        "- If the user says remember that, set intent save_memory.\n"
        "- If the user asks what the bot remembers, set intent list_memory.\n"
        "- If the user asks to forget something, set intent forget_memory.\n"
        "- For normal conversation, set intent chat.\n\n"
        f"Schema:\n{json.dumps(schema, indent=2)}\n\n"
        f"Context:\n{json.dumps(context, indent=2)}"
    )


def _now_in_timezone(timezone_name: str) -> datetime:
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(get_config().default_timezone)
    return datetime.now(tz)
